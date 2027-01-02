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

from gi.repository import Gtk, Gdk, WebKit

from time import time
from uuid import uuid4
from urllib.parse import urlparse

from eolie.helper_passwords import PasswordsHelper
from eolie.define import App, HELPER_WORLD
from eolie.utils import get_resource_path, get_baseuri
from eolie.logger import Logger

# How long a login can take, and how long Eolie keeps offering to save it
OFFER_SECONDS = 60


class WebViewCredentials:
    """
        Implement WebView credentials
    """

    def __init__(self):
        """
            Init credentials
        """
        self.__user_form_name = ""
        self.__user_form_value = ""
        self.__pass_form_name = ""
        self.__pass_form_value = ""
        self.__form_uri = ""
        self.__hostname = ""
        self.__ctime = 0
        # A login was sent, the keyring does not have it, and it worked
        self.__pending = False
        self.__unknown = False
        self.__logged_in = False
        self.__helper = PasswordsHelper()

    def add_credentials(self, message):
        """
            Keep the login that the page just sent
            @param message as str
        """
        try:
            # The page always reports a submit. Save passwords is the
            # setting that decides whether Eolie offers to keep it.
            if not App().settings.get_value("remember-passwords"):
                return
            (user_form_name, user_form_value, pass_form_name,
             pass_form_value, form_uri) = message.split("\n")[1:6]
            self.__user_form_name = user_form_name
            self.__user_form_value = user_form_value
            self.__pass_form_name = pass_form_name
            self.__pass_form_value = pass_form_value
            self.__form_uri = get_baseuri(form_uri)
            self.__hostname = get_baseuri(self.uri)
            self.__ctime = int(time())
            self.__pending = True
            self.__unknown = False
            self.__logged_in = False
            # Its answer can come before or after the next page
            self.__helper.get(self.__hostname,
                              self.__user_form_name,
                              self.__pass_form_name,
                              self.__on_get_password,
                              self.__ctime)
        except Exception as e:
            Logger.error("WebViewCredentials::add_credentials(): %s", e)

    def confirm_credentials(self):
        """
            The page has no password field any more: the login worked
        """
        if self.__pending and time() - self.__ctime < OFFER_SECONDS:
            self.__logged_in = True
            self.__offer()

    def save_credentials(self):
        """
            Save credentials to secrets. This replaces an older password of
            the same login.
        """
        self.forget_credentials()
        self.__helper.store(self.__user_form_name,
                            self.__user_form_value,
                            self.__pass_form_name,
                            self.__pass_form_value,
                            self.__hostname,
                            self.__form_uri,
                            str(uuid4()))

    def forget_credentials(self):
        """
            Stop offering to save
        """
        self.__pending = False

    def show_form_menu(self, message):
        """
            Show form menu for message
            @param message as str
        """
        try:
            from eolie.menu_form import FormMenu
            split = message.split("\n")
            user_form_name = split[1]
            menu = FormMenu(self, self.window)
            self.__helper.get(get_baseuri(self.uri), user_form_name, None,
                              self.__on_menu_get_password,
                              menu,
                              user_form_name)
        except Exception as e:
            Logger.error("WebViewCredentials::show_form_menu(): %s", e)

    @property
    def credentials_uri(self):
        """
            Get credentials URI
            @return str
        """
        return self.__hostname

    @property
    def credentials_offered(self):
        """
            True while Eolie offers to save a login
            @return bool
        """
        return self.__pending and self.__unknown and self.__logged_in and\
            time() - self.__ctime < OFFER_SECONDS

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Run JS helper
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.FINISHED:
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/Submit.js",
                None, self.__on_submit_script,
                world=HELPER_WORLD)

#######################
# PRIVATE             #
#######################
    def __offer(self):
        """
            Ask to save the login, once everything is known
        """
        if self.credentials_offered and\
                self.window.container.webview is self:
            self.window.toolbar.title.entry.offer_credentials()

    def __on_submit_script(self, source, result):
        """
            A page without a password field after a login: it worked. A page
            that still asks for it most likely refused the login.
            @param source as GObject.Object
            @param result as Gio.AsyncResult
        """
        try:
            data = source.run_javascript_from_gresource_finish(result)
            if data is not None and\
                    data.get_js_value().to_string() == "0":
                self.confirm_credentials()
        except Exception as e:
            Logger.warning("WebViewCredentials::__on_submit_script(): %s", e)

    def __on_get_password(self, attributes, password, uri, index, count,
                          ctime):
        """
            Compare with what the keyring has
            @param attributes as {}, None if it has nothing
            @param password as str
            @param uri as str
            @param index as int
            @param count as int
            @param ctime as int, the login this is about
        """
        if ctime != self.__ctime:
            return
        if attributes is not None and\
                attributes["login"] == self.__user_form_value and\
                password == self.__pass_form_value:
            self.__pending = False
        elif index >= count - 1:
            self.__unknown = True
            self.__offer()

    def __on_menu_get_password(self, attributes, password,
                               uri, index, count, menu, user_form_name):
        """
            Append to menu
            @param attributes as {}
            @param password as str
            @param uri as str
            @param index as int
            @param count as int
            @param menu as FormMenu
            @param user_form_name as str
        """
        try:
            parsed = urlparse(uri)
            if attributes is not None and (
                    count > 0 or parsed.scheme == "http"):
                menu.add_attributes(attributes, uri)
                if index == 0:
                    popover = Gtk.PopoverMenu.new_from_model(menu)
                    # Shown while the user types in a login form: must not
                    # take keyboard focus from the page
                    popover.set_autohide(False)
                    popover.set_parent(self)
                    self.window.register(popover)
                    rect = Gdk.Rectangle()
                    rect.x = self._last_click_event_x
                    rect.y = self._last_click_event_y - 10
                    rect.width = rect.height = 1
                    popover.set_pointing_to(rect)
                    popover.popup()
        except Exception as e:
            Logger.error("WebViewCredentials::__on_get_password(): %s", e)
