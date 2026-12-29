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

from gi.repository import WebKit, Gio, GLib
import math
import os

from urllib.parse import urlparse
from time import time
from gettext import gettext as _

from eolie.define import App, LoadingType, LoadingState
from eolie.context import Context
from eolie.webview_errors import WebViewErrors
from eolie.webview_navigation import WebViewNavigation
from eolie.webview_signals import WebViewSignals
from eolie.webview_artwork import WebViewArtwork
from eolie.webview_state import WebViewState
from eolie.webview_credentials import WebViewCredentials
from eolie.webview_codes import WebViewCodes
from eolie.webview_helpers import WebViewHelpers
from eolie.webview_night_mode import WebViewNightMode
from eolie.webview_user_scripts import WebViewUserScripts
from eolie.list import LinkedList
from eolie.utils import get_resource_path, emit_signal, font_family
from eolie.logger import Logger


class _JSResultWrapper:
    """
        Wraps WebKit6 JSCValue to mimic WebKit3 JavascriptResult API
        WebKit3: result.get_js_value().to_string()
        WebKit6: evaluate_javascript_finish returns JSCValue directly
    """
    def __init__(self, jsc_value):
        self.__jsc_value = jsc_value

    def get_js_value(self):
        return self.__jsc_value


class WebView(WebKit.WebView):
    """
        WebKit view
    """

    def new(window, space=None):
        """
            New webview
            @param window as Window
            @param space as str
        """
        from eolie.spaces import resolve_space
        space = resolve_space(space)
        # process_swap_on_cross_site_navigation_enabled removed in WebKit2GTK6
        context = WebKit.WebContext()
        Context(context)

        # WebKit6: the login store is fixed at construction. Pass the
        # space's session (Default is the existing shared store).
        webview = WebKit.WebView(
            web_context=context,
            network_session=App().spaces.network_session(space))
        webview.__class__ = WebViewMeta
        webview.__init(None, window, space)
        return webview

    def new_ephemeral(window, space=None):
        """
            New ephemeral webview
            @param window as Window
            @param space as str
        """
        from eolie.spaces import connect_downloads, resolve_space
        space = resolve_space(space)
        # WebKit6: ephemeral uses NetworkSession instead of WebContext.
        # Private pages keep this session (not the space's logins) but
        # remember which space's sidebar they belong to.
        network_session = WebKit.NetworkSession.new_ephemeral()
        connect_downloads(network_session)
        context = WebKit.WebContext()
        Context(context, is_ephemeral=True, network_session=network_session)
        webview = WebKit.WebView(network_session=network_session,
                                 web_context=context)
        webview.__class__ = WebViewMeta
        webview.__init(None, window, space)
        return webview

    def new_with_related_view(related, window):
        """
            Create a new WebView related to view
            @param related as WebView
            @param window as Window
            @return WebView
        """
        # WebKit6: the "related-view" construct property replaces
        # new_with_related_view(): shares the web process, WebContext (Eolie's
        # URI schemes, spell checking), network session and settings.
        # The child stays in the parent's space because the session cannot
        # be changed after creation.
        webview = WebKit.WebView(related_view=related)
        webview.__class__ = WebViewMeta
        webview.__init(related, window, related.space)
        return webview

    def run_javascript(self, script, cancellable, callback, *user_data):
        """
            Run javascript (WebKit6 compat wrapper for evaluate_javascript)
            @param script as str
            @param cancellable as Gio.Cancellable
            @param callback as function
            @param user_data
        """
        # WebKit6: run_javascript -> evaluate_javascript
        self.evaluate_javascript(script, -1, None, None, cancellable,
                                 callback, *user_data)

    def run_javascript_finish(self, result):
        """
            Finish javascript run (WebKit6 compat wrapper)
            @param result as Gio.AsyncResult
            @return _JSResultWrapper
        """
        try:
            jsc_value = self.evaluate_javascript_finish(result)
            return _JSResultWrapper(jsc_value)
        except Exception as e:
            Logger.warning("WebView::run_javascript_finish(): %s", e)
            return None

    def run_javascript_from_gresource(self, resource_path, cancellable,
                                      callback, *user_data):
        """
            Run javascript from gresource
            @param resource_path as str
            @param cancellable as Gio.Cancellable
            @param callback as function
        """
        try:
            with open(get_resource_path(resource_path), "r") as f:
                script = f.read()
            self.run_javascript(script, cancellable, callback, *user_data)
        except Exception as e:
            Logger.error("WebView::run_javascript_from_gresource(): %s", e)

    def run_javascript_from_gresource_finish(self, result):
        """
            Finish javascript run from gresource
            @param result as Gio.AsyncResult
            @return WebKit.JavascriptResult
        """
        return self.run_javascript_finish(result)

    def set_setting(self, key, value):
        """
            Set setting to value
            @param key as str
            @param value as GLib.Variant
        """
        settings = self.get_settings()
        if key == 'use-system-fonts':
            self.__set_system_fonts(settings)
        else:
            settings.set_property(key, value)

    def reload_bypass_cache(self):
        """
            Reload page, destroy night mode cache
        """
        self.remove_night_mode_cache()
        WebKit.WebView.reload_bypass_cache(self)

    def update_zoom_level(self):
        """
            Update zoom level
        """
        try:
            if self.__related is not None:
                zoom_level = self.__related.window.zoom_level
            else:
                zoom_level = self.window.zoom_level
                _zoom_level = App().websettings.get("zoom", self.uri)
                if _zoom_level is not None:
                    zoom_level = _zoom_level / 100
        except Exception as e:
            Logger.error("WebView::update_zoom_level(): %s", e)
        Logger.debug("Update zoom level: %s", zoom_level)
        self.set_zoom_level(zoom_level)

    def is_playing_audio(self):
        """
            Do not return True if sound disabled
        """
        value = App().websettings.get("audio", self.uri)
        if value:
            return WebKit.WebView.is_playing_audio(self)
        else:
            return False

    def update_sound_policy(self):
        """
            Mute this page when its site disallows audio or this tab is muted.
            The visible page is left alone: this used to mute whichever
            page was on screen, including when called for a background one.
        """
        self.__apply_mute()
        self.__emit_playing()

    @property
    def tab_muted(self):
        """
            True when this tab was muted from its speaker button
            @return bool
        """
        return self.__tab_muted

    @property
    def audible(self):
        """
            True once this page has made sound since the last navigation
            @return bool
        """
        return self.__audible

    def wants_audio_button(self):
        """
            The speaker shows while the page is audible or the tab is muted
            @return bool
        """
        return self.__audible or self.__tab_muted

    def set_tab_muted(self, muted):
        """
            Mute or unmute this tab. The site's Allow audio switch is kept.
            @param muted as bool
        """
        self.__tab_muted = bool(muted)
        self.__apply_mute()
        self.__emit_playing()

    def note_audible(self, playing):
        """
            Remember that this page made sound, so the speaker stays while
            the tab is muted. WebKit may report that a muted page stopped.
            A page that stops on its own hides the speaker again.
            @param playing as bool
        """
        if playing:
            self.__audible = True
        elif not self.__tab_muted:
            self.__audible = False

    def clear_audible(self):
        """
            A new load is not the page that was just playing
        """
        self.__audible = False

    def __apply_mute(self):
        """
            Effective mute is the site switch off, or this tab muted
        """
        site_on = bool(App().websettings.get("audio", self.uri))
        # set_is_muted notifies is-playing-audio. That handler only
        # emits the custom signal; it must not call set_is_muted again.
        self.set_is_muted((not site_on) or self.__tab_muted)

    def __emit_playing(self):
        """
            Tell the tab strip whether this page is making sound
        """
        site_on = bool(App().websettings.get("audio", self.uri))
        playing = bool(site_on and WebKit.WebView.is_playing_audio(self))
        if playing:
            self.__audible = True
        emit_signal(self, "is-playing-audio", playing)

    def print(self):
        """
            Show print dialog for current page
        """
        p = WebKit.PrintOperation.new(self)
        p.run_dialog()

    def get_zoom_percent(self):
        """
            Current zoom
            WebKitGTK 2.52 on GTK 4.22 can report a NaN zoom level after a
            cross-site navigation, even right after set_zoom_level(): then
            use the zoom Eolie set (the site's, else the window's).
            @return int (100 is 100 %)
        """
        level = self.get_zoom_level()
        if math.isfinite(level) and level > 0:
            return round(level * 100)
        saved = App().websettings.get("zoom", self.uri)
        if saved is not None:
            return saved
        return round(self.window.zoom_level * 100)

    def zoom_in(self):
        """
            Zoom in view
            @return current zoom after zoom in
        """
        current = self.get_zoom_percent() + 10
        App().websettings.set("zoom", self.uri, current)
        self.set_zoom_level(current / 100)
        return current

    def zoom_out(self):
        """
            Zoom out view
            @return current zoom after zoom out
        """
        current = self.get_zoom_percent() - 10
        if current == 0:
            return 10
        App().websettings.set("zoom", self.uri, current)
        self.set_zoom_level(current / 100)
        return current

    def zoom_default(self):
        """
            Reset zoom level
            @return current zoom after zoom out
        """
        current = int(self.window.zoom_level * 100)
        App().websettings.set("zoom", self.uri, None)
        self.set_zoom_level(current / 100)
        return current

    def update_spell_checking(self, uri):
        """
            Update spell checking
            @param uri as str
        """
        from eolie.menu_languages import default_spell_languages
        context = self.get_context()
        codes = App().websettings.get_languages(uri)
        # None: the site has no saved languages. A locale that is not an
        # installed dictionary would leave WebKit's list empty.
        if codes is None:
            codes = default_spell_languages()
        if codes is None:
            return
        if list(context.get_spell_checking_languages() or []) != list(codes):
            context.set_spell_checking_languages(codes)

    def add_text_entry(self, text):
        """
            Add an uri to text entry list
            @param text as str
        """
        if text and text != self.__text_entry.value:
            item = LinkedList(text, None, self.__text_entry)
            self.__text_entry = item

    def clear_text_entry(self):
        """
            Clear text entry history
        """
        self.__text_entry = LinkedList("", None, None)

    def get_current_text_entry(self):
        """
            Get currnet text entry value
            @return text as str
        """
        current = None
        if self.__text_entry is not None:
            current = self.__text_entry.value
        return current

    def get_prev_text_entry(self, current_value=None):
        """
            Get previous text entry value
            @param current_value as str
            @return text as str
        """
        previous = None
        if self.__text_entry.prev is not None:
            # Append current to list as it is missing
            if current_value != self.__text_entry.value:
                item = LinkedList(current_value, None, self.__text_entry)
                self.__text_entry.set_next(item)
                previous = self.__text_entry.value
            else:
                current = self.__text_entry
                previous = self.__text_entry.prev.value
                if previous is not None:
                    self.__text_entry = self.__text_entry.prev
                    self.__text_entry.set_next(current)
        return previous

    def get_next_text_entry(self):
        """
            Get next text entry value
            @return text as str
        """
        next = None
        if self.__text_entry.next is not None:
            next = self.__text_entry.next.value
            if next is not None:
                self.__text_entry = self.__text_entry.next
        return next

    def new_page(self, uri, loading_type):
        """
            Open a new page
            @param uri as uri
            @param loading_type as Gdk.LoadingType
        """
        if self.is_ephemeral:
            webview = WebView.new_ephemeral(self.window, self.space)
        else:
            webview = WebView.new(self.window, self.space)
        webview.show()
        webview.load_uri(uri)
        if loading_type == LoadingType.POPOVER:
            self.window.container.popup_webview(webview)
        else:
            self.window.container.add_webview(webview, loading_type)
            webview.set_parent(self)
            self.add_child(webview)

    def set_parent(self, parent):
        """
            Set webview parent
            @param parent as WebView
        """
        self.__parent = parent

    def set_atime(self, atime):
        """
            Update access time
            @param atime as int
        """
        self.__atime = atime

    def add_child(self, child):
        """
            Add a child to webview
            @param child as WebView
        """
        if child not in self.__children:
            self.__children.insert(0, child)
            child.connect("destroy", self.__on_child_destroy)

    def set_shown(self, shown):
        """
            Set webview as shown
            @param shown as bool
        """
        self.__shown = shown

    def set_window(self, window):
        """
            Update GTK window
            @param window as Window
        """
        self.__window = window

    def stop_loading(self):
        """
            Stop loading webview
        """
        self._loading_state = LoadingState.STOPPED
        self.cancel_pending_load()
        WebKit.WebView.stop_loading(self)

    @property
    def loading_state(self):
        """
            Get loading state
            @return LoadingState
        """
        return self._loading_state

    @property
    def atime(self):
        """
            Get access time
            @return int
        """
        return self.__atime

    @property
    def children(self):
        """
            Get page children
            @return [WebView]
        """
        return self.__children

    @property
    def parent(self):
        """
            Get page parent
            @return WebView/None
        """
        return self.__parent

    @property
    def shown(self):
        """
            True if page already shown on screen (one time)
            @return bool
        """
        return self.__shown

    @property
    def netloc(self):
        """
            Get netloc
            @return str
        """
        uri = self.uri
        parsed = urlparse(uri)
        return parsed.netloc or ""

    @property
    def is_ephemeral(self):
        """
            True if view is private/ephemeral
            @return bool
        """
        # WebKit6: is-ephemeral moved to NetworkSession
        try:
            return self.get_network_session().is_ephemeral()
        except Exception:
            return False

    @property
    def related(self):
        """
            Get related webview
            @return WebView
        """
        return self.__related

    @property
    def window(self):
        """
            Get window
            @return Gtk.Window
        """
        return self.__window

    @property
    def space(self):
        """
            Space this page belongs to. Fixed at creation.
            @return str
        """
        return self.__space

#######################
# PRIVATE             #
#######################
    def __init(self, related, window, space=None):
        """
            Init WebView
            @param related as WebView
            @param window as Window
            @param space as str
        """
        from eolie.spaces import resolve_space
        WebViewHelpers.__init__(self)
        WebViewNightMode.__init__(self)
        WebViewState.__init__(self)
        WebViewErrors.__init__(self)
        WebViewNavigation.__init__(self)
        WebViewSignals.__init__(self)
        WebViewArtwork.__init__(self)
        WebViewCredentials.__init__(self)
        WebViewCodes.__init__(self)
        WebViewUserScripts.__init__(self)
        self.__window = window
        self.__space = resolve_space(space)
        self.__atime = 0
        self._loading_state = LoadingState.NONE
        self.__children = []
        self.__parent = None
        self._title = None
        self.__related = related
        self.__shown = False
        # Tab mute is not the site's Allow audio switch, and it is not saved.
        self.__tab_muted = False
        self.__audible = False
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.clear_text_entry()
        content_manager = self.get_user_content_manager()
        for content_filter in App().content_filters:
            if content_filter is not None:
                content_manager.add_filter(content_filter)
        if related is None:
            # Set settings
            settings = self.get_settings()
            settings.set_property("minimum-font-size",
                                  App().settings.get_value(
                                      "min-font-size").get_int32())
            if App().settings.get_value("use-system-fonts"):
                self.__set_system_fonts(settings)
            else:
                for key, prop in [("font-monospace", "monospace-font-family"),
                                  ("font-sans-serif", "sans-serif-font-family"),
                                  ("font-serif", "serif-font-family")]:
                    settings.set_property(prop, font_family(
                        App().settings.get_value(key).get_string()))
            settings.set_property("auto-load-images", True)
            # settings.set_hardware_acceleration_policy(
            #    WebKit.HardwareAccelerationPolicy.NEVER)
            settings.set_property("enable-site-specific-quirks", True)
            settings.set_property("allow-universal-access-from-file-urls",
                                  False)
            settings.set_property("allow-file-access-from-file-urls", False)
            settings.set_property("enable-javascript", True)
            settings.set_property("enable-media-stream", True)
            settings.set_property("enable-mediasource", True)
            autoplay_videos = App().settings.get_value('autoplay-videos')
            # Setting option to False make video playback buggy
            if not autoplay_videos:
                settings.set_property("media-playback-requires-user-gesture",
                                      True)
            if App().settings.get_value("developer-extras"):
                settings.set_property("enable-developer-extras", True)
                settings.set_enable_write_console_messages_to_stdout(
                    App().settings.get_value("debug"))
            # enable-offline-web-application-cache deprecated/removed in WebKit 6
            settings.set_property("enable-page-cache", True)
            settings.set_property("enable-resizable-text-areas", True)
            settings.set_property(
                "enable-smooth-scrolling",
                App().settings.get_value("enable-smooth-scrolling"))
            settings.set_property("enable-webaudio", True)
            settings.set_property("enable-webgl", True)
            # True lets every page read the clipboard at any time. Without it
            # a page can still copy when the person clicks.
            settings.set_property("javascript-can-access-clipboard", False)
            settings.set_property("javascript-can-open-windows-automatically",
                                  True)
            settings.set_property("media-playback-allows-inline", True)
            if WebKit.get_minor_version() > 22:
                settings.set_property(
                    "enable-back-forward-navigation-gestures", True)
        self.connect("create", self.__on_create)
        self.connect("load-changed", self._on_load_changed)
        self.connect("notify::is-playing-audio",
                     self.__on_notify_is_playing_audio)
        self.connect("destroy", self.__on_destroy)

    def __set_system_fonts(self, settings):
        """
            Set system font
            @param settings as WebKit.Settings
            @param system as Gio.Settings("org.gnome.desktop.interface")
        """
        # GNOME stores "Family Size" (e.g. "Cantarell 11"); WebKit wants a
        # family name only
        system = Gio.Settings.new("org.gnome.desktop.interface")
        settings.set_property(
            "monospace-font-family",
            font_family(system.get_value("monospace-font-name").get_string()))
        settings.set_property(
            "sans-serif-font-family",
            font_family(system.get_value("document-font-name").get_string()))
        settings.set_property(
            "serif-font-family",
            font_family(system.get_value("font-name").get_string()))

    def __on_create(self, related, navigation_action):
        """
            Create a new view for action
            @param related as WebView
            @param navigation_action as WebKit.NavigationAction
        """
        # WebKit 2.50 bug: after create() returns a WebView, WebKit unconditionally
        # dereferences optional<WindowFeatures> which may be nullopt, causing a
        # libstdc++ assertion (SIGILL / IOT). Workaround: return None so WebKit never
        # touches WindowFeatures. Instead, open the URI in a new tab directly here.
        uri = navigation_action.get_request().get_uri()
        webview = WebView.new_with_related_view(related, self.window)
        webview.set_atime(related.atime - 1)
        webview.set_parent(self)
        self.add_child(webview)
        webview.show()
        webview.load_uri(uri)
        if navigation_action.is_user_gesture():
            self.window.container.add_webview(webview, LoadingType.FOREGROUND)
        else:
            self.window.container.add_webview(webview, LoadingType.BACKGROUND)
        return None

    def __on_destroy(self, webview):
        """
            Prevent GC
            @param webview as WebView
        """
        self.__parent = None
        self.__related = None
        for child in self.__children:
            child.disconnect_by_func(self.__on_child_destroy)

    def __on_notify_is_playing_audio(self, webview, param):
        """
            Send custom signal. Do not mute from here: set_is_muted notifies
            this property, and muting again would recurse.
            @param webview as WebView
            @param param as GParam
        """
        self.__emit_playing()

    def __on_child_destroy(self, webview):
        """
            Remove from children
            @param webview as WebView
        """
        if webview in self.__children:
            self.__children.remove(webview)


class WebViewMeta(WebViewNavigation, WebView, WebViewErrors,
                  WebViewSignals, WebViewArtwork, WebViewState,
                  WebViewCredentials, WebViewCodes, WebViewHelpers,
                  WebViewNightMode, WebViewUserScripts):

    def __init__(self):
        pass

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Update internals
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.STARTED:
            self.clear_audible()
        WebViewUserScripts._on_load_changed(self, webview, event)
        WebViewCredentials._on_load_changed(self, webview, event)
        WebViewCodes._on_load_changed(self, webview, event)
        WebViewHelpers._on_load_changed(self, webview, event)
        WebViewNavigation._on_load_changed(self, webview, event)
        WebViewArtwork._on_load_changed(self, webview, event)
        WebViewNightMode._on_load_changed(self, webview, event)
        if event == WebKit.LoadEvent.FINISHED:
            App().schedule_save_state()


def apply_site_audio(uri):
    """
        Apply Allow audio to every open page of that site, not only the
        one on screen.
        @param uri as str
    """
    from eolie.utils import get_safe_netloc
    netloc = get_safe_netloc(uri)
    for window in App().windows:
        for webview in list(window.container.webviews):
            if get_safe_netloc(webview.uri or "") == netloc:
                webview.update_sound_policy()


def sync_audio_button(button, webviews):
    """
        Show the speaker while a page is audible or muted from its tab.
        @param button as Gtk.Button
        @param webviews as [WebView]
    """
    pages = [webview for webview in webviews if webview.wants_audio_button()]
    if not pages:
        button.set_visible(False)
        return
    if all(webview.tab_muted for webview in pages):
        button.set_icon_name("audio-volume-muted-symbolic")
        button.set_tooltip_text(_("Unmute tab"))
    else:
        button.set_icon_name("audio-speakers-symbolic")
        button.set_tooltip_text(_("Mute tab"))
    button.set_visible(True)


def toggle_tab_mute(webviews):
    """
        Mute the pages that show a speaker, or unmute them when all are muted
        @param webviews as [WebView]
    """
    pages = [webview for webview in webviews if webview.wants_audio_button()]
    if not pages:
        return
    mute = any(not webview.tab_muted for webview in pages)
    for webview in pages:
        webview.set_tab_muted(mute)
