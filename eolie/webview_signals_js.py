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

from gi.repository import GLib

from gettext import gettext as _
from urllib.parse import urljoin

from eolie.define import App, HELPER_WORLD
from eolie.utils import get_safe_netloc


def _release_script_dialog(dialog):
    """
        Let alert() return. Closing from inside the script-dialog
        handler crashes WebKit, so this runs on the next idle.
        The dialog is ref'd until then: the handler returning used
        to drop it, and alert() never came back.
        @param dialog as WebKit.ScriptDialog
        @return False
    """
    dialog.close()
    dialog.unref()
    return False


class WebViewJsSignals:
    """
        Handle webview scripts signals
    """

    def __init__(self):
        """
            Init class
        """
        self.__js_blocker_count = 0
        self.__js_blocker_timeout_id = None
        self.connect("script-dialog", self.__on_script_dialog)
        manager = self.get_user_content_manager()
        self.__message_id = manager.connect(
            "script-message-received::eolie", self.__on_helper_message)
        manager.register_script_message_handler("eolie", HELPER_WORLD)
        self.connect("destroy", self.__on_destroy)

#######################
# PROTECTED           #
#######################

#######################
# PRIVATE             #
#######################
    def __reset_js_blocker(self):
        """
            Reset js blocker
        """
        self.__js_blocker_count = 0
        self.__js_blocker_timeout_id = None

    def __page_message(self, message):
        """
            What a page may ask with alert(). Any page can write the words,
            so this is only what it may have.
            @param message as str
            @return bool, False if it is for the person
        """
        uri = self.get_uri() or ""
        if message.startswith("@EOLIE_OPENSEARCH@"):
            engine = urljoin(uri, message.replace("@EOLIE_OPENSEARCH@", ""))
            # Of its own site, and on screen: Eolie asks for it, not the page
            if self.window.container.webview is self and \
                    engine.startswith(("http://", "https://")) and \
                    get_safe_netloc(engine) == get_safe_netloc(uri):
                App().search.install_engine(engine, self.window)
            return True
        # The start page is Eolie's own
        if not uri.startswith("populars:"):
            return False
        for (start, database) in (
                ("@EOLIE_HIDE_BOOKMARK_POPULARS@", App().bookmarks),
                ("@EOLIE_HIDE_HISTORY_POPULARS@", App().history)):
            if message.startswith(start):
                database.reset_popularity(message.replace(start, ""))
                return True
        return False

    def __on_helper_message(self, manager, value):
        """
            Eolie's own code in the page says something
            @param manager as WebKit.UserContentManager
            @param value as JavaScriptCore.Value
        """
        message = value.to_string()
        if message.startswith("@EOLIE_CSS_URI@"):
            self.load_css_uri(message)
        elif message.startswith("@EOLIE_CSS_TEXT@"):
            self.load_css_text(message)
        elif message.startswith("@EOLIE_SUBMIT@"):
            self.add_credentials(message)
        elif message.startswith("@EOLIE_LOGGED_IN@"):
            self.confirm_credentials()
        elif message.startswith("@EOLIE_FORM_MENU_MESSAGE@"):
            self.show_form_menu(message)
        elif message.startswith("@EOLIE_FOCUS_MESSAGE@"):
            self.window.toolbar.title.show_input_warning(self)

    def __on_destroy(self, webview):
        """
            Let go of what points here
            @param webview as WebView
        """
        if self.__message_id is None:
            return
        manager = self.get_user_content_manager()
        manager.disconnect(self.__message_id)
        manager.unregister_script_message_handler("eolie", HELPER_WORLD)
        self.__message_id = None

    def __on_script_dialog(self, webview, dialog):
        """
            Show message to user
            @param webview as WebView
            @param dialog as WebKit.ScriptDialog
        """
        if self.__js_blocker_timeout_id is not None:
            GLib.source_remove(self.__js_blocker_timeout_id)
            self.__js_blocker_timeout_id = None
        message = dialog.get_message()
        # WebKit 6 does not let alert() return until the dialog is closed
        if self.__page_message(message):
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        # Here we handle JS flood
        elif self.__js_blocker_count > 5:
            self.__js_blocker_count = 0
            self.window.toolbar.title.show_message(
                _("Eolie is going to close this page because it is broken"))
            self.window.container.close_webview(self.view)
        # Webpage message
        else:
            self.window.toolbar.title.show_javascript(dialog)
            self.__js_blocker_count += 1
            self.__js_blocker_timeout_id = GLib.timeout_add(
                1000,
                self.__reset_js_blocker)
        return True
