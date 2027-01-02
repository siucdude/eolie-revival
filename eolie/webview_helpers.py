# Copyright (c) 2017-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

from gi.repository import Gio, WebKit

import json
import re
from urllib.parse import urlparse

from eolie.helper_passwords import PasswordsHelper
from eolie.define import App, HELPER_WORLD
from eolie.utils import get_resource_path, get_baseuri, emit_signal
from eolie.logger import Logger


class WebViewHelpers:
    """
        JS helpers for webview
    """

    def __init__(self):
        """
            Init helpers
        """
        self.__readability_status = False
        self.__passwords_helper = PasswordsHelper()

    def set_forms_content(self, uuid):
        """
            Set input forms for uuid
            @parma uuid as str
        """
        self.__passwords_helper.get_by_uuid(uuid, self.__on_get_password_by)

    def check_readability(self):
        """
            Check webview readability
            @param webview as WebView
        """
        # Load Readability
        js1 = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/Readability-readerable.js"))
        js2 = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/Readability_check.js"))
        (status, content1, tags) = js1.load_contents()
        (status, content2, tags) = js2.load_contents()
        script = content1.decode("utf-8") + content2.decode("utf-8")
        self.run_javascript(script, None, self.__on_readability_status)

    @property
    def readability_status(self):
        """
            True if webview readable
            @return bool
        """
        return self.__readability_status

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Run JS helpers
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.FINISHED:
            user_script = App().settings.get_value(
                "user-script-uri").get_string()
            f = Gio.File.new_for_uri(user_script)
            if f.query_exists():
                try:
                    (status, contents, tags) = f.load_contents(None)
                    self.run_javascript(contents.decode("utf-8"), None, None)
                except Exception as e:
                    Logger.warning("User script %s: %s", user_script, e)
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/Extensions.js", None, None)
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/HandleInput.js", None, None)
            self.__run_insecure(webview.uri)
            self.__run_set_forms(webview.uri)

#######################
# PRIVATE             #
#######################
    def __run_insecure(self, uri):
        """
            Run a script checking for password inputs while in http
            @parma uri as str
        """
        parsed = urlparse(uri)
        if parsed.scheme == "http":
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/Insecure.js", None, None,
                world=HELPER_WORLD)

    def __run_set_forms(self, uri):
        """
            Set input forms for current uri
            @parma uri as str
        """
        self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/FormMenu.js",
                None, self.__on_get_forms,
                world=HELPER_WORLD)

    def __on_readability_status(self, source, result):
        """
            Get readability status
            @param source as GObject.Object
            @param result as Gio.AsyncResult
        """
        try:
            data = source.run_javascript_from_gresource_finish(result)
            # No answer: the page was closed or stopped meanwhile
            if data is None:
                return
            self.__readability_status = bool(data.get_js_value().to_string())
            emit_signal(self, "readability-status", self.__readability_status)
        except Exception as e:
            Logger.error("WebViewHelpers::__on_readability_status(): %s", e)

    def __on_get_forms(self, source, result):
        """
            Start search with selection
            @param source as GObject.Object
            @param result as Gio.AsyncResult
        """
        try:
            data = source.run_javascript_from_gresource_finish(result)
            message = data.get_js_value().to_string()
            split = message.split("\n")
            for user_form_name in split:
                self.__passwords_helper.get(get_baseuri(self.uri),
                                            user_form_name,
                                            None,
                                            self.__on_get_password_by)
        except Exception as e:
            Logger.warning("WebViewHelpers::__on_get_forms(): %s", e)

    def __on_get_password_by(self, attributes, password,
                             ignored, index, count):
        """
            Set login/password input
            @param attributes as {}
            @param password as str
            @param ignored
            @param index as int
            @param count as int
        """
        if attributes is None or count > 1:
            return
        f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/javascript/SetForms.js"))
        (status, contents, tags) = f.load_contents(None)
        js = contents.decode("utf-8")
        # As JSON: a quote or backslash in a password broke the script
        values = {"@ORIGIN@": attributes.get("hostname", ""),
                  "@INPUT_NAME@": attributes["userform"],
                  "@INPUT_PASSWORD@": attributes["passform"],
                  "@USERNAME@": attributes["login"],
                  "@PASSWORD@": password}
        js = re.sub("|".join(values),
                    lambda match: json.dumps(values[match.group(0)]), js)
        self.evaluate_javascript(js, -1, HELPER_WORLD, None, None, None)
