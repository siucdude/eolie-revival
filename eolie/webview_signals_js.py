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

from eolie.define import App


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
        # These alerts are how the page talks to Eolie. WebKit 6 does not
        # let alert() return until the dialog is closed, so a login submit
        # and the night-mode stylesheet walk would wait forever.
        if message.startswith("@EOLIE_CSS_URI@"):
            webview.load_css_uri(message)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_CSS_TEXT@"):
            webview.load_css_text(message)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_SUBMIT@"):
            webview.add_credentials(message)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_LOGGED_IN@"):
            webview.confirm_credentials()
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_FORM_MENU_MESSAGE@"):
            webview.show_form_menu(message)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_CODE_MENU@"):
            webview.show_code_menu()
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_FOCUS_MESSAGE@"):
            self.window.toolbar.title.show_input_warning(self)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_OPENSEARCH@"):
            uri = message.replace("@EOLIE_OPENSEARCH@", "")
            App().search.install_engine(uri, self.window)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_HIDE_BOOKMARK_POPULARS@"):
            uri = message.replace("@EOLIE_HIDE_BOOKMARK_POPULARS@", "")
            App().bookmarks.reset_popularity(uri)
            dialog.ref()
            GLib.idle_add(_release_script_dialog, dialog)
        elif message.startswith("@EOLIE_HIDE_HISTORY_POPULARS@"):
            uri = message.replace("@EOLIE_HIDE_HISTORY_POPULARS@", "")
            App().history.reset_popularity(uri)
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
