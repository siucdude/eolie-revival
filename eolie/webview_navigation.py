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

from gi.repository import GLib, Gtk, Gio, WebKit, Gdk

from gettext import gettext as _
from urllib.parse import urlparse
from time import time

from eolie.define import App, LoadingType, LoadingState, default_user_agent
from eolie.utils import get_resource_path, get_ftp_cmd, emit_signal
from eolie.logger import Logger
from eolie.external_app import ExternalApp
from eolie.user_script import UserScript, is_script_uri
from eolie.user_script_install import Downloader, install, may_fetch
from eolie.utils import open_uri


def _web_page(uri):
    """
        The address of a page, empty for a file: that is the person's own
        @param uri as str
        @return str
    """
    return uri if uri.startswith(("http://", "https://")) else ""


def may_ask_for(uri, page):
    """
        True if a link to a script may be followed by a question. A page of
        the web has nothing of this computer's network downloaded.
        @param uri as str
        @param page as str, where the link is
        @return bool
    """
    return is_script_uri(uri) is not None and may_fetch(uri, _web_page(page))


class WebViewNavigation:
    """
        Implement WebView navigation (uri, title, readable, ...)
        Should be inherited by a WebView
    """

    __MIMES = ["text/html", "text/xml", "application/xhtml+xml",
               "x-scheme-handler/http", "x-scheme-handler/https",
               "multipart/related", "application/x-mimearchive",
               "application/x-extension-html"]

    def __init__(self):
        """
            Init navigation
        """
        self.__loaded_uri = None
        self.__load_id = None
        self.__insecure_content_detected = False
        self.__external_app = ExternalApp(self)
        self.connect("decide-policy", self.__on_decide_policy)
        self.connect("insecure-content-detected",
                     self.__on_insecure_content_detected)
        self.__session_restored = False
        self.__script_asked = False  # A script is on its way, or asked about
        self.__script_dialog = None
        self.__pages = 0  # How many were shown
        self.connect("run-as-modal", self.__on_run_as_modal)
        self.connect("permission_request", self.__on_permission_request)

    def go_back(self):
        """
            Go back, past the addresses that just failed
        """
        item = self.item_before_failed()
        if item is None:
            WebKit.WebView.go_back(self)
        else:
            self.go_to_back_forward_list_item(item)

    def load_uri(self, uri):
        """
            Load uri
            @param uri as str
        """
        parsed = urlparse(uri)
        # If not an URI, start a search
        is_uri = parsed.scheme in ["about", "http",
                                   "https", "file", "populars"]
        if not is_uri and\
                not uri.startswith("/") and\
                App().search.is_search(uri):
            uri = App().search.get_search_uri(uri)
        parsed = urlparse(uri)
        if uri == "about:blank":
            WebKit.WebView.load_plain_text(self, "")
        # We are not a ftp browser, fall back to env
        elif parsed.scheme == "ftp":
            argv = [get_ftp_cmd(), uri, None]
            GLib.spawn_sync(None, argv, None,
                            GLib.SpawnFlags.SEARCH_PATH, None)
        else:
            if uri.startswith("/"):
                uri = "file://" + uri
            elif parsed.scheme == "javascript":
                # To bypass popup blocker
                self._last_click_time = time()
                uri = GLib.uri_unescape_string(uri, None)
                self.run_javascript(uri.replace("javascript:", ""), None, None)
            elif parsed.scheme not in ["http", "https", "file",
                                       "populars"]:
                uri = "http://" + uri
            # Reset bad tls certificate
            self.reset_bad_tls()
            self.__insecure_content_detected = False
            if parsed.scheme in ("http", "https"):
                # The next document only sees filters and the night-mode
                # sheet that are already on the view when the previous
                # load is stopped. A change made after stop_loading()
                # is not the one that page uses.
                self._apply_document_rules(uri)
            self.stop_loading()
            self.set_uri(uri)
            self.__loaded_uri = self.uri
            # Only the newest address: while Eolie starts, an older one can
            # still be waiting, and WebKit could end up on that
            if self.__load_id is not None:
                GLib.source_remove(self.__load_id)
                self.__load_id = None
            # Before the site is asked for anything: a request alone says
            # that the link in a message was opened
            if App().phishing.is_listed(uri):
                self.warn_phishing(uri)
                return
            self.__load_id = GLib.idle_add(self.__load, uri)

    def restore_history(self, session):
        """
            Restore the Back/Forward list. WebKit does not load anything
            then: the next load_uri() shows the restored page.
            @param session as WebKit.WebViewSessionState
        """
        WebKit.WebView.restore_session_state(self, session)
        self.__session_restored = True

    def _apply_document_rules(self, uri):
        """
            Enabled content blockers, then the night-mode sheet
            @param uri as str
        """
        manager = self.get_user_content_manager()
        manager.remove_all_filters()
        for content_filter in App().content_filters:
            if content_filter is not None:
                manager.add_filter(content_filter)
        self.night_style_for_new_page(uri)

    @property
    def loaded_uri(self):
        """
            Get loaded uri
            @return str/None
        """
        return self.__loaded_uri

#######################
# PROTECTED           #
#######################
    def _set_user_agent(self, uri):
        """
            Set user agent for uri
            @param uri as str
        """
        user_agent = App().websettings.get("user_agent", uri)
        settings = self.get_settings()
        if user_agent:
            settings.set_user_agent(user_agent)
        else:
            # Owner's choice (0.10.0): an Eolie token, to count Eolie users.
            # If a site warns about an unsupported browser, its per-site
            # user agent (Firefox/Chrome/Safari presets) works around it.
            settings.set_user_agent(default_user_agent(App().version))

    def _on_load_changed(self, webview, event):
        """
            Update internals
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        parsed = urlparse(webview.uri)
        if event == WebKit.LoadEvent.STARTED:
            self._loading_state = LoadingState.LOADING
        elif event == WebKit.LoadEvent.COMMITTED:
            self.__session_restored = False
            self.__pages += 1
            # It was about a link of the last page
            dialog = self.__script_dialog
            if dialog is not None:
                # libadwaita 1.5 ignores a close in the moment it opens
                GLib.timeout_add(500, self.__close_script_dialog, dialog)
                dialog.close()
            if parsed.scheme in ["http", "https"]:
                emit_signal(self, "title-changed", webview.uri)
                self.update_zoom_level()
                self.update_sound_policy()
        elif event == WebKit.LoadEvent.FINISHED:
            if self._loading_state not in [LoadingState.STOPPED,
                                           LoadingState.ERROR]:
                self._loading_state = LoadingState.NONE
            App().history.set_page_state(self.uri)
            self.__update_bookmark_metadata(self.uri)
            self.update_spell_checking(self.uri)
            if App().show_tls:
                (valid, tls, errors) = webview.get_tls_info()
                if tls is not None:
                    Logger.info("***************************************"
                                "***************************************")
                    Logger.info("Subject: %s", tls.get_subject_name())
                    Logger.info("Issuer: %s", tls.get_issuer_name())
                    start = tls.get_not_valid_before()
                    end = tls.get_not_valid_after()
                    Logger.info("Valid from %s to %s",
                                start.format_iso8601() if start else None,
                                end.format_iso8601() if end else None)
                    Logger.info(tls.get_property("certificate-pem"))
                    Logger.info("***************************************"
                                "***************************************")

#######################
# PRIVATE             #
#######################
    def __load(self, uri):
        """
            Load uri. The page a restored list is on is already in it:
            loading it as a new page would add it a second time.
            @param uri as str
            @return False so an idle source does not repeat
        """
        self.__load_id = None
        # Showing a page can ask for it twice, so this holds until it commits
        if self.__session_restored:
            item = self.get_back_forward_list().get_current_item()
            if item is not None and \
                    (item.get_uri() or "").rstrip("/") == uri.rstrip("/"):
                self.go_to_back_forward_list_item(item)
                return False
        WebKit.WebView.load_uri(self, uri)
        return False

    def __update_bookmark_metadata(self, uri):
        """
            Update bookmark access time/popularity
            @param uri as str
        """
        if App().bookmarks.get_id(uri) is not None:
            App().bookmarks.set_access_time(uri, round(time(), 2))
            App().bookmarks.set_more_popular(uri)

    def __is_script_link(self, action):
        """
            True if the person clicked a link to a user script. A page
            cannot ask by itself.
            @param action as WebKit.NavigationAction
            @return bool
        """
        request = action.get_request()
        # A click anywhere lets a page move itself: that is not a link
        return action.is_user_gesture() and not action.is_redirect() and \
            action.get_navigation_type() == \
            WebKit.NavigationType.LINK_CLICKED and \
            request.get_http_method() in ("GET", None) and \
            may_ask_for(request.get_uri(), self.get_uri() or "")

    def __close_script_dialog(self, dialog):
        """
            Close the question about a script if it is still open
            @param dialog as Adw.AlertDialog
            @return False
        """
        if self.__script_dialog is dialog:
            dialog.close()
        return False

    def __install_script(self, uri, new_window):
        """
            Get a user script and offer to add it
            @param uri as str
            @param new_window as bool, the link opens a new page
        """
        def on_closed(_dialog):
            self.__script_asked = False
            self.__script_dialog = None

        def on_files(files, failed):
            self.__script_asked = False
            # The person went on to another page, and did not ask for this
            if self.get_root() is None or self.__pages != page or \
                    self.window.container.webview is not self:
                return
            is_style = is_script_uri(uri) == "style"
            text = files[uri][1].decode("utf-8", "replace") \
                if failed is None else ""
            if UserScript(text, is_style).has_header:
                # Files it needs are beside where it really is
                self.__script_asked = True
                self.__script_dialog = install(
                    self.window, text, is_style, downloader.address)
                self.__script_dialog.connect("closed", on_closed)
            # Not a script: GitHub's page about one has the same ending
            elif new_window:
                self.new_page(uri, LoadingType.FOREGROUND)
            else:
                self.load_uri(uri)
        # One question at a time
        if self.__script_asked or self.window.container.webview is not self:
            return
        self.__script_asked = True
        page = self.__pages
        downloader = Downloader([uri], on_files,
                                _web_page(self.get_uri() or ""))

    def __on_run_as_modal(self, webview):
        Logger.info("WebView::__on_run_as_modal(): TODO")

    def __on_insecure_content_detected(self, webview, event):
        """
            @param webview as WebView
            @param event as WebKit.InsecureContentEvent
        """
        self.__insecure_content_detected = True

    def __on_permission_request(self, webview, request):
        """
            Handle Webkit permissions
            @param webview as WebKit.WebView
            @param request as WebKit.PermissionRequest
        """
        def on_allow_notifications(parsed):
            values = list(App().settings.get_value("notification-domains"))
            values.append("%s;%s" % (parsed.scheme, parsed.netloc))
            App().settings.set_value("notification-domains",
                                     GLib.Variant("as", values))
            request.allow()

        if isinstance(request, WebKit.GeolocationPermissionRequest):
            if self.is_ephemeral:
                request.deny()
            else:
                uri = webview.uri
                self.window.toolbar.title.show_geolocation(uri, request)
        elif isinstance(request, WebKit.NotificationPermissionRequest):
            parsed = urlparse(webview.uri)
            from eolie.container_notification import ContainerNotification
            notification = ContainerNotification(
                _("Allow notifications for %s") % parsed.netloc,
                [_("Allow")],
                [lambda: on_allow_notifications(parsed)])
            self.window.container.overlay.add_overlay(notification)
            notification.show()
            notification.set_reveal_child(True)
        return True

    def __on_decide_policy(self, webview, decision, decision_type):
        """
            Navigation policy
            @param webview as WebKit.WebView
            @param decision as WebKit.NavigationPolicyDecision
            @param decision_type as WebKit.PolicyDecisionType
            @return bool
        """
        # Always accept response
        if decision_type == WebKit.PolicyDecisionType.RESPONSE:
            response = decision.get_response()
            mime_type = response.props.mime_type
            uri = response.get_uri()
            parsed = urlparse(uri)
            # Seen already when the load started. This is for what has no
            # such moment, and nothing of the page has been shown yet.
            if decision.is_main_frame_main_resource() and \
                    App().phishing.is_listed(uri):
                decision.ignore()
                self.warn_phishing(uri)
                return True
            if mime_type in self.__MIMES:
                decision.use()
                return False
            elif parsed.scheme == "file":
                f = Gio.File.new_for_uri(uri)
                info = f.query_info("standard::type",
                                    Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                                    None)
                if info.get_file_type() == Gio.FileType.REGULAR:
                    try:
                        open_uri(self.window, uri)
                    except Exception as e:
                        Logger.error("""WebViewNavigation::
                                        __on_decide_policy(): %s""", e)
                    decision.ignore()
                    return True
                else:
                    decision.use()
                    return False
            elif self.can_show_mime_type(mime_type):
                decision.use()
                return False
            else:
                decision.download()
                return True

        navigation_action = decision.get_navigation_action()
        navigation_uri = navigation_action.get_request().get_uri()
        mouse_button = navigation_action.get_mouse_button()
        parsed_navigation = urlparse(navigation_uri)
        # The button of the certificate warning. Any page can open this
        # scheme, but only the warning knows the address that is accepted.
        if parsed_navigation.scheme == "accept":
            decision.ignore()
            if not self.answer_phishing(navigation_uri):
                self.accept_bad_tls(navigation_uri)
            return True
        # Before the page is asked for: it is given the scripts as they are
        self.apply_user_scripts()
        self.clear_text_entry()
        if self.__is_script_link(navigation_action):
            self.__install_script(
                navigation_uri,
                decision_type == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION)
            decision.ignore()
            return True
        if parsed_navigation.scheme not in ["http", "https", "file", "about",
                                            "populars"]:
            decision.ignore()
            self.__external_app.ask(navigation_uri,
                                    navigation_action.is_user_gesture())
            return True
        elif mouse_button == 0:
            # Prevent opening empty pages
            if navigation_uri == "about:blank":
                self.reset_last_click_event()
                decision.use()
                return False
            elif decision_type == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
                decision.use()
                return False
            else:
                decision.use()
                return False
        elif mouse_button == 1:
            modifiers = navigation_action.get_modifiers()
            if decision_type == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
                decision.use()
                return False
            elif modifiers == Gdk.ModifierType.CONTROL_MASK:
                self.new_page(navigation_uri, LoadingType.BACKGROUND)
                decision.ignore()
                return True
            elif modifiers == Gdk.ModifierType.SHIFT_MASK:
                self.new_page(navigation_uri, LoadingType.POPOVER)
                decision.ignore()
                return True
            else:
                self.__loaded_uri = navigation_uri.rstrip("/")
                emit_signal(self, "title-changed", navigation_uri)
                decision.use()
                return False
        else:
            self.new_page(navigation_uri, LoadingType.BACKGROUND)
            decision.ignore()
            return True
