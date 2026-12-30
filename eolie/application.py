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

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('WebKit', '6.0')
gi.require_version('Soup', '3.0')
gi.require_version('Secret', '1')
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gio, GLib, Gdk, WebKit, Adw
import os
import tempfile

from threading import current_thread
from gettext import gettext as _
from pickle import dump, load
from urllib.parse import urlparse
from time import time
from getpass import getuser
from signal import signal, SIGINT, SIGTERM
import gc

from eolie.application_night import NightApplication
from eolie.settings import Settings
from eolie.window import Window
from eolie.art import Art
from eolie.content_blocker_ad import AdContentBlocker
from eolie.content_blocker_popups import PopupsContentBlocker
from eolie.content_blocker_images import ImagesContentBlocker
from eolie.content_blocker_medias import MediasContentBlocker
from eolie.content_blocker_scripts import ScriptsContentBlocker
from eolie.content_blocker import remove_old_filter
from eolie.phishing import PhishingProtection
from eolie.database_history import DatabaseHistory
from eolie.database_bookmarks import DatabaseBookmarks
from eolie.database_settings import DatabaseSettings
from eolie.user_scripts import UserScripts
from eolie.sqlcursor import SqlCursor
from eolie.search import Search
from eolie.download_manager import DownloadManager
from eolie.menu_pages import PagesMenu
from eolie.helper_task import TaskHelper
from eolie.define import EOLIE_DATA_PATH, TimeSpan, TimeSpanValues, LoadingType
from eolie.define import StartPage, default_user_agent
from eolie.utils import get_resource_path, set_data_dir, is_unity
from eolie.utils import wanted_loading_type, ask_confirmation
from eolie.utils import retry_flatpak_spawn
from eolie.logger import Logger
from eolie.spaces import SpacesManager
from eolie.webview_state import WebViewState
from eolie.telemetry import start as start_telemetry
from eolie.update_check import start as start_update_check


class Application(Gtk.Application, NightApplication):
    """
        Eolie application
    """

    __FAVICONS_PATH = "/tmp/eolie_%s" % getuser()

    def __init__(self, version, data_dir, app_id, base_id="org.gnome.Eolie"):
        """
            Create application
            @param version as str
            @param data_dir as str
            @param app_id as str (None: allow several instances)
            @param base_id as str, the installed id: names the icon and
                   desktop file (io.eolie.Eolie in the Flatpak)
        """
        self.__version = version
        self.__state_cache = []
        self.__save_state_id = None
        self.__quitting = False
        # Windows whose pages are being asked before closing
        self.__closing_windows = []
        self.__data_dir = data_dir
        set_data_dir(data_dir)
        if os.path.exists("/.flatpak-info"):
            retry_flatpak_spawn(os.environ)
        # Enchant only sees its own directories. Ship en_US, and inside
        # Flatpak the host's dictionaries, by linking anything it misses.
        try:
            from eolie.menu_languages import publish_bundled_dictionaries
            publish_bundled_dictionaries()
        except Exception as error:
            Logger.warning("Application: dictionaries: %s", error)
        self.__app_id = app_id
        self.__base_id = base_id
        self.__content_blockers = []
        signal(SIGINT, lambda a, b: self.quit())
        signal(SIGTERM, lambda a, b: self.quit())
        # Set main thread name
        # We force it to current python 3.6 name, to be sure in case of
        # change in python
        current_thread().setName("MainThread")
        # First check WebKit version
        if WebKit.MINOR_VERSION < 20:
            raise Exception("WebKit version error")
        Gtk.Application.__init__(
            self,
            application_id=app_id,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.set_property("register-session", True)
        # Fix proxy for python
        proxy = GLib.environ_getenv(GLib.get_environ(), "all_proxy")
        if proxy is not None and proxy.startswith("socks://"):
            proxy = proxy.replace("socks://", "socks4://")
            from os import environ
            environ["all_proxy"] = proxy
            environ["ALL_PROXY"] = proxy
        # Flatpak Hacks
        if GLib.file_test("/app", GLib.FileTest.EXISTS):
            # Set /tmp for GLib, /tmp not accessible in flatpak
            tmp = GLib.environ_getenv(GLib.get_environ(), "XDG_RUNTIME_DIR")
            GLib.setenv("TMPDIR", "%s/app/%s" % (tmp, base_id), True)
        self.show_tls = False
        self.cursors = {}
        GLib.set_application_name('Eolie')
        # WebKit names its data/cache dirs (local storage, IndexedDB,
        # favicons) after prgname: follow the app id so the dev build
        # (org.gnome.Eolie.Local) never shares them with the installed one
        GLib.set_prgname(app_id or base_id)
        self.add_main_option("private", b'p', GLib.OptionFlags.NONE,
                             GLib.OptionArg.NONE, "Add a private page",
                             None)
        self.add_main_option("new", b'n', GLib.OptionFlags.NONE,
                             GLib.OptionArg.NONE, "Add a new window",
                             None)
        self.add_main_option("disable-artwork-cache", b'a',
                             GLib.OptionFlags.NONE,
                             GLib.OptionArg.NONE, "Do not use cache for art",
                             None)
        self.add_main_option("show-tls", b't', GLib.OptionFlags.NONE,
                             GLib.OptionArg.NONE, "Show TLS info",
                             None)
        self.connect("activate", self.__on_activate)
        self.connect("handle-local-options", self.__on_handle_local_options)
        self.connect("command-line", self.__on_command_line)
        self.register(None)
        if GLib.environ_getenv(GLib.get_environ(), "DEBUG_LEAK") is not None:
            gc.set_debug(gc.DEBUG_LEAK)
        else:
            gc.disable()

    def history_clear_time(self):
        """
            Time before which history goes on quit (setting history-storage)
            @return int (seconds since epoch) or None to keep everything
        """
        # By nick: the enum's numbers (day=0...) are not TimeSpan's
        # (HOUR=0, DAY=1...); upstream compared them, so "forever" cleared
        # everything older than a year and "never" kept everything
        span = {"day": TimeSpan.DAY, "week": TimeSpan.WEEK,
                "4week": TimeSpan.FOUR_WEEK, "year": TimeSpan.YEAR,
                "never": TimeSpan.NEVER}.get(
                    self.settings.get_string("history-storage"))
        if span is None:
            return None   # forever
        if span == TimeSpan.NEVER:
            return int(time())
        return int(time() - TimeSpanValues[span] / 1000000)

    @property
    def base_id(self):
        """
            Installed app id: the icon and desktop file name
            @return str
        """
        return self.__base_id

    @property
    def version(self):
        """
            Eolie version (git revision when built from git)
            @return str
        """
        return self.__version

    def get_new_window(self):
        """
            Return a new window
            @return Window
        """
        size = (800, 600)
        is_maximized = False
        windows = self.get_windows()
        active_window = None
        if windows:
            active_window = self.active_window
            size = active_window.size
            is_maximized = active_window.is_maximized()
        window = Window(size, is_maximized)
        # The caller's first page is created in this space. set_space would
        # open a start page of its own.
        if active_window is not None:
            window.space = active_window.space
        window.connect('close-request', self.__on_close_request)
        window.show()
        return window

    def __window_for_pin(self, space_id):
        """
            A window already showing this space, otherwise the last one
            @param space_id as str
            @return Window or None
        """
        for win in self.windows:
            if win.space == space_id:
                return win
        if not self.windows:
            return None
        return self.windows[-1]

    def open_pins(self, window_for_space):
        """
            Open each pinned site in its space, unless that site is already
            open there. window_for_space(space_id) chooses the window.
            @param window_for_space as function
        """
        from eolie.utils import get_safe_netloc
        open_pairs = set()
        for win in self.windows:
            for page in win.container.webviews:
                uri = page.uri or ""
                if uri:
                    open_pairs.add((get_safe_netloc(uri), page.space))
        for netloc, space in self.websettings.get_pins():
            if (netloc, space) in open_pairs:
                continue
            target = window_for_space(space)
            if target is None:
                continue
            webview = target.container.add_webview_for_uri(
                "http://%s" % netloc, LoadingType.BACKGROUND, space=space)
            webview.set_shown(True)
            open_pairs.add((netloc, space))

    def set_setting(self, key, value):
        """
            Set setting for all view
            @param key as str
            @param value as GLib.Variant
        """
        for window in self.get_windows():
            for webview in window.container.webviews:
                webview.set_setting(key, value)

    def update_unity_badge(self, fraction=None):
        """
            Update unity badge count/fraction
            @param fraction as double
        """
        if self.__unity is not None:
            if fraction is None:
                count = 0
                for window in self.get_windows():
                    count += len(window.container.pages_manager.children)
                self.__unity.set_property("count", count)
                self.__unity.set_property("count_visible", True)
            else:
                self.__unity.set_property("progress", fraction)
                self.__unity.set_property("progress_visible", fraction != 1.0)

    def quit(self, vacuum=False):
        """
            Quit application
            @param vacuum as bool
        """
        self.__quitting = True
        self.__cancel_save_state()
        self.__save_state()
        for window in self.windows:
            window.hide()
        # Stop pending tasks
        self.download_manager.cancel()
        for content_blocker in self.__content_blockers:
            content_blocker.stop()
        self.user_scripts.flush()
        # Clear history
        clear_to = self.history_clear_time()
        if clear_to is not None:
            self.history.clear_to(clear_to)

        if GLib.environ_getenv(GLib.get_environ(), "DEBUG_LEAK") is not None:
            gc.collect()
            for x in gc.garbage:
                s = str(x)
                print(type(x), "\n  ", s)
        if vacuum:
            self.task_helper.run(
                        self.__vacuum,
                        callback=(lambda x: Gio.Application.quit(self),))
        else:
            Gio.Application.quit(self)

    def get_content_blocker(self, name):
        """
            Get content blocker by name
            @param name as str
            @return ContentBlocker
        """
        for content_blocker in self.__content_blockers:
            if content_blocker.name == name:
                return content_blocker

    @property
    def content_filters(self):
        """
            Get content filters
            @return [WebKit.UserContentFilter]
        """
        filters = []
        for content_blocker in self.__content_blockers:
            if content_blocker.enabled:
                filters.append(content_blocker.filter)
        return filters

    @property
    def start_page(self):
        """
            Get start page
            @return uri as str
        """
        value = self.settings.get_enum("start-page")
        if value in [StartPage.POPULARITY_HISTORY,
                     StartPage.POPULARITY_BOOKMARKS]:
            start_page = "populars://"
        elif value == StartPage.BLANK:
            start_page = "about:blank"
        elif value == StartPage.SEARCH:
            start_page = self.search.uri
        else:
            start_page = self.settings.get_value(
                "start-page-custom").get_string()
        return start_page

    @property
    def spaces(self):
        """
            Named spaces, each with its own login store
            @return SpacesManager
        """
        return self.__spaces

    @property
    def active_window(self):
        """
            Get active window
            @return Window
        """
        return self.get_active_window()

    @property
    def windows(self):
        """
            Get windows
            @return [Window]
        """
        return self.get_windows()

    @property
    def data_dir(self):
        """
            Get data dir
            @return str
        """
        return self.__data_dir

    @property
    def favicons_path(self):
        """
            Cookies sqlite DB path
            @return str
        """
        return self.__FAVICONS_PATH

#######################
# PRIVATE             #
#######################
    def __use_snap_icon_theme(self):
        """
            Toolbar icons follow the desktop theme. Pop!_OS asks for
            Cosmic, and that theme is not in the snap, so buttons whose
            icons exist only in Adwaita draw blank. Adwaita ships with
            the GNOME content snap. A settings file does not win: the
            desktop portal applies Cosmic after it. The desktop itself
            is unchanged.
        """
        if not os.environ.get("SNAP"):
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        theme = Gtk.IconTheme.get_for_display(display)
        needed = ("document-new-symbolic", "channel-secure-symbolic",
                  "view-paged-symbolic")
        if all(theme.has_icon(name) for name in needed):
            return
        settings = Gtk.Settings.get_default()
        if settings is None:
            return
        Logger.info("Snap icon theme: Adwaita (%s is not in the snap)",
                    theme.get_theme_name())
        settings.set_property("gtk-icon-theme-name", "Adwaita")

    def __on_font_dpi_changed(self, gtk_settings, *ignore):
        """
            A desktop that gives GTK no font DPI leaves it at 0 or -1.
            WebKit divides the zoom level by it: the zoom is NaN from then
            on, and a whole page can't be saved as an image. Use GTK's own
            default, 96 DPI.
            @param gtk_settings as Gtk.Settings
        """
        if gtk_settings.get_property("gtk-xft-dpi") > 0:
            return
        gtk_settings.set_property("gtk-xft-dpi", 96 * 1024)
        # The NaN stays until the zoom is set again
        for window in self.windows:
            for webview in window.container.webviews:
                webview.update_zoom_level()

    def __css_for_scheme(self, css, dark):
        """
            Keep the card colours for this scheme. Both blocks are in the
            file so a later `.site-mark` rule stays more specific than the
            mark's own colour. Loading both would let the dark block win.
            @param css as str
            @param dark as bool
            @return str
        """
        want = "dark" if dark else "light"
        kept = []
        skipping = False
        for line in css.splitlines(keepends=True):
            stripped = line.strip()
            if (stripped.startswith("/* @eolie-card ") and
                    stripped.endswith("*/")):
                which = stripped[len("/* @eolie-card "):-2].strip()
                if which == "end":
                    skipping = False
                else:
                    skipping = which != want
                continue
            if not skipping:
                kept.append(line)
        return "".join(kept)

    def __reload_application_css(self):
        """
            Parse application.css for the scheme that is on now
        """
        path = get_resource_path("/org/gnome/Eolie/application.css")
        css_file = Gio.File.new_for_path(path)
        css = css_file.load_contents(None)[1].decode("utf-8")
        dark = Adw.StyleManager.get_default().get_dark()
        styled = self.__css_for_scheme(css, dark)
        self.__css_provider.load_from_data(styled.encode("utf-8"))

    def __on_dark_changed(self, style_manager, pspec):
        """
            The card colours were parsed for the previous scheme
            @param style_manager as Adw.StyleManager
            @param pspec as GObject.ParamSpec
        """
        self.__reload_application_css()

    def __init(self):
        """
            Init main application
        """
        Adw.init()
        self.__use_snap_icon_theme()
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            self.__on_font_dpi_changed(gtk_settings)
            gtk_settings.connect("notify::gtk-xft-dpi",
                                 self.__on_font_dpi_changed)
        self.settings = Settings.new()
        NightApplication.__init__(self)

        self.__css_provider = Gtk.CssProvider()
        self.__reload_application_css()
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(
            display, self.__css_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        Adw.StyleManager.get_default().connect(
            "notify::dark", self.__on_dark_changed)
        # Devel version, load devel theme
        if self.__app_id is None:
            css = ".progressbar progress { background-color: red; }"
            cssProvider = Gtk.CssProvider()
            cssProvider.load_from_data(css.encode("utf-8"))
            display = Gdk.Display.get_default()
            Gtk.StyleContext.add_provider_for_display(
                display, cssProvider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.history = DatabaseHistory()
        self.bookmarks = DatabaseBookmarks()
        self.websettings = DatabaseSettings()
        self.user_scripts = UserScripts()
        for cls in [AdContentBlocker,
                    PopupsContentBlocker,
                    ImagesContentBlocker,
                    MediasContentBlocker,
                    ScriptsContentBlocker]:
            content_blocker = cls()
            content_blocker.connect("set-filter",
                                    self.__on_content_blocker_set_filter)
            content_blocker.connect("unset-filter",
                                    self.__on_content_blocker_unset_filter)
            self.__content_blockers.append(content_blocker)
        # Its list was last updated in March 2021
        remove_old_filter("block-phishing")
        self.phishing = PhishingProtection(
            "%s/phishing.list" % EOLIE_DATA_PATH)
        self.art = Art()

        # Search suggestions send the same user agent as pages
        self.search = Search(default_user_agent(self.__version))

        self.task_helper = TaskHelper()
        self.download_manager = DownloadManager()
        # Before any window: pages take their login store from here
        self.__spaces = SpacesManager()
        self.pages_menu = PagesMenu()

        # https://wiki.ubuntu.com/Unity/LauncherAPI
        self.__unity = None
        if is_unity():
            try:
                gi.require_version('Unity', '7.0')
                from gi.repository import Unity
                self.__unity = Unity.LauncherEntry.get_for_desktop_id(
                    "%s.desktop" % self.__base_id)
            except:
                pass

        shortcut_action = Gio.SimpleAction.new('shortcut',
                                               GLib.VariantType.new('s'))
        shortcut_action.connect('activate', self.__on_shortcut_action)
        self.add_action(shortcut_action)
        self.set_accels_for_action("win.shortcut::expose", ["<Alt>e"])
        # F9 is handled on the window, before the focused page. An
        # accelerator runs too late: the page takes the key.
        self.set_accels_for_action("win.shortcut::uri", ["<Control>l"])
        self.set_accels_for_action("win.shortcut::bookmarks", ["<Control>b"])
        self.set_accels_for_action("win.shortcut::new_page", ["<Control>t"])
        self.set_accels_for_action("win.shortcut::last_page",
                                   ["<Control><Shift>t"])
        self.set_accels_for_action("app.shortcut::new_window", ["<Control>n"])
        self.set_accels_for_action("win.shortcut::private",
                                   ["<Control><Shift>p"])
        self.set_accels_for_action("win.shortcut::close_page", ["<Control>w"])
        self.set_accels_for_action("win.shortcut::quit", ["<Control>q"])
        self.set_accels_for_action("win.shortcut::save", ["<Control><Shift>s"])
        self.set_accels_for_action("win.shortcut::filter", ["<Control>i"])
        self.set_accels_for_action("win.shortcut::reload",
                                   ["<Control>r", "F5"])
        self.set_accels_for_action("win.shortcut::home",
                                   ["<Control>Home"])
        self.set_accels_for_action("win.shortcut::find", ["<Control>f"])
        self.set_accels_for_action("win.shortcut::print", ["<Control>p"])
        self.set_accels_for_action("win.shortcut::source",
                                   ["<Control><Shift>c"])
        self.set_accels_for_action("win.shortcut::history", ["<Control>h"])
        self.set_accels_for_action("win.shortcut::search", ["<Control>k"])
        self.set_accels_for_action("win.shortcut::fullscreen", ["F11"])
        self.set_accels_for_action("win.shortcut::settings",
                                   ["<Control>comma"])
        self.set_accels_for_action("win.shortcut::backward",
                                   ["<Alt>Left", "Back"])
        self.set_accels_for_action("win.shortcut::forward",
                                   ["<Alt>Right", "Forward"])
        self.set_accels_for_action("win.shortcut::next",
                                   ["<Control>Tab",
                                    "<Control>Page_Down"])
        self.set_accels_for_action("win.shortcut::previous",
                                   ["<Control><Shift>Tab",
                                    "<Control>Page_Up"])
        self.set_accels_for_action("win.shortcut::next_space",
                                   ["<Control><Alt>Page_Down"])
        self.set_accels_for_action("win.shortcut::previous_space",
                                   ["<Control><Alt>Page_Up"])
        self.set_accels_for_action("win.shortcut::next_site",
                                   ["<Control>twosuperior"])
        self.set_accels_for_action("win.shortcut::previous_site",
                                   ["<Control><Shift>twosuperior"])
        self.set_accels_for_action("win.shortcut::zoom_in",
                                   ["<Control>KP_Add",
                                    "<Control>plus",
                                    "<Control>equal"])
        self.set_accels_for_action("win.shortcut::zoom_out",
                                   ["<Control>KP_Subtract", "<Control>minus"])
        self.set_accels_for_action("win.shortcut::zoom_default",
                                   ["<Control>KP_0", "<Control>0"])
        self.set_accels_for_action("win.shortcut::mse_enabled",
                                   ["<Control>m"])

    def __vacuum(self):
        """
            VACUUM DB
            @thread safe
        """
        try:
            with SqlCursor(self.bookmarks) as sql:
                sql.isolation_level = None
                sql.execute("VACUUM")
                sql.isolation_level = ""
            with SqlCursor(self.history) as sql:
                sql.isolation_level = None
                sql.execute("VACUUM")
                sql.isolation_level = ""
        except Exception as e:
            Logger.error("Application::__vacuum(): %s ", e)
        self.art.vacuum()

    def schedule_save_state(self):
        """
            Write the open pages soon. Quit still saves immediately.
            A kill never reaches quit(), so Restore session has to
            reach disk while the browser is running.
        """
        if self.__quitting:
            return
        if not self.settings.get_boolean("remember-session"):
            return
        if self.__save_state_id:
            return
        self.__save_state_id = GLib.timeout_add(
            1000, self.__on_save_state_timeout)

    def __cancel_save_state(self):
        """
            Drop a pending session write
        """
        if self.__save_state_id:
            GLib.source_remove(self.__save_state_id)
            self.__save_state_id = None

    def __on_save_state_timeout(self):
        """
            Write the session once
            @return False
        """
        self.__save_state_id = None
        if not self.__quitting:
            self.__save_state()
        return False

    def __save_state(self):
        """
            Save windows state
        """
        try:
            window_states = []
            for window in self.windows:
                state = window.state
                window_states.append(state)
            for window_state in self.__state_cache:
                window_states.append(window_state)
            # A kill mid-write must keep the previous file. "wb" would
            # truncate it before dump() finishes, and restore then skips
            # pins and startup pages. Write aside, fsync, then replace.
            directory = EOLIE_DATA_PATH
            path = os.path.join(directory, "session_states.bin")
            fd, tmp = tempfile.mkstemp(prefix=".session-", suffix=".bin",
                                       dir=directory)
            try:
                with os.fdopen(fd, "wb") as handle:
                    dump(window_states, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except Exception as e:
            Logger.error("Application::__save_state(): %s", e)

    def __clean_state_cache(self, window_id):
        """
            Remove window ID from cache
            @param window_id as str
        """
        for state in self.__state_cache:
            if state.wid == window_id:
                self.__state_cache.remove(state)
                self.schedule_save_state()
                break

    def __restore_state(self):
        """
            Restore state
            @return active window as Window
        """
        try:
            startup_uris = self.bookmarks.get_startup_uris()
            # Add saved webviews
            from eolie.window_state import WindowState, WindowStateStruct
            # No saved session (first run): still open pinned/startup pages.
            # The file is only written while Restore session is on, and it
            # is left in place when the person turns that off. A later
            # start must not bring those pages back.
            try:
                if self.settings.get_boolean("remember-session"):
                    with open(EOLIE_DATA_PATH + "/session_states.bin",
                              "rb") as f:
                        window_states = load(f)
                else:
                    window_states = []
            except FileNotFoundError:
                window_states = []
            from eolie.spaces import DEFAULT_SPACE, resolve_space
            state = WindowStateStruct()
            # A window is already open when this runs again (the setting
            # was turned off, or the file was missing). Startup pages
            # still need a window, and the name has to exist before the
            # loop that fills it from the file.
            window = self.active_window
            created = []
            for state in window_states:
                # If webview to restore
                if state.webview_states:
                    # Old session files have no space. A space that was
                    # deleted since the save comes back as Default.
                    state.space = resolve_space(
                        getattr(state, "space", DEFAULT_SPACE))
                    window = WindowState.new_from_state(state)
                    for webview_state in state.webview_states:
                        webview_state.space = resolve_space(
                            getattr(webview_state, "space", DEFAULT_SPACE))
                        if webview_state.uri in startup_uris:
                            startup_uris.remove(webview_state.uri)
                        webview = WebViewState.new_from_state(webview_state,
                                                              window)
                        webview.show()
                        webview.set_shown(True)
                        loading_type = wanted_loading_type(
                            len(window.container.webviews))
                        window.container.add_webview(webview, loading_type)
                        session = WebKit.WebViewSessionState(
                            GLib.Bytes.new(webview_state.session))
                        webview.restore_history(session)
                    window.connect("close-request", self.__on_close_request)
                    window.show()
                    created.append(window)
            # Add a default window
            if not self.windows:
                window = WindowState.new_from_state(state)
                window.connect("close-request", self.__on_close_request)
                window.show()
                created.append(window)
            # Show the space the window was saved on, not whichever page
            # was first in the stack. Chrome (badge, menu) follows too.
            for created_window in created:
                if created_window.container.webviews:
                    created_window.set_space(created_window.space)
            # A pin already open in that space is left as it is.
            # Open it in a window that is already showing that space.
            self.open_pins(self.__window_for_pin)
            # Add startup webpage. Nothing to attach them to if no
            # window was open and none was restored.
            if window is None:
                return
            for uri in startup_uris:
                webview = window.container.add_webview_for_uri(
                                                     uri,
                                                     LoadingType.BACKGROUND)
                webview.set_shown(True)
            # Startup and pin pages are background. If nothing from this
            # window's space is on screen, show the first page.
            if window.container.webviews:
                visible = window.container.webview
                own = window.container.space_webviews
                if visible not in own:
                    page = own[0] if own else window.container.webviews[0]
                    GLib.idle_add(
                        lambda w=window, target=page:
                        w.container.set_visible_webview(target) and False)
        except Exception as e:
            Logger.error("Application::__restore_state(): %s", e)

    def __on_handle_local_options(self, app, options):
        """
            Handle local options
            @param app as Gio.Application
            @param options as GLib.VariantDict
        """
        if options.contains("version"):
            Logger.info("Eolie %s", self.__version)
            return 0
        return -1

    def __on_command_line(self, app, app_cmd_line):
        """
            Handle command line
            @param app as Gio.Application
            @param options as Gio.ApplicationCommandLine
        """
        self.__externals_count = 0
        args = app_cmd_line.get_arguments()
        options = app_cmd_line.get_options_dict()
        if options.contains("show-tls"):
            self.show_tls = True
        if options.contains("disable-artwork-cache"):
            self.art.disable_cache()

        # FIXME
        # is_ephemeral = options.contains("private")

        # Only restore state on first run
        if not self.windows:
            self.__init()
            self.__restore_state()

        # Setup at least one window
        if not self.windows or options.contains("new"):
            active_window = self.get_new_window()
        else:
            active_window = self.windows[0]

        # Open command line args
        for uri in args[1:]:
            # Transform path to uri
            parsed = urlparse(uri)
            if not parsed.scheme:
                if uri.startswith('/'):
                    uri = "file://%s" % uri
                else:
                    uri = "http://%s" % uri
            loading_type = wanted_loading_type(
                len(active_window.container.webviews))
            active_window.container.add_webview_for_uri(uri, loading_type)

        # Add default start page
        if not active_window.container.webviews:
            loading_type = wanted_loading_type(
                len(active_window.container.webviews))
            active_window.container.add_webview_for_uri(self.start_page,
                                                        loading_type)
        # GTK4: Gdk.notify_startup_complete() removed, handled automatically
        active_window.present()
        start_telemetry(active_window)
        start_update_check(active_window)
        self.phishing.start()
        return 0

    def __close_window(self, window):
        """
            Close window
        """
        # Tear-off of the last pages closes this window from inside
        # drag-cancel. Destroying it there finalizes the drag widget
        # before GTK finishes the drag. Wait until that handler returns.
        if getattr(window, "defer_destroy", False):
            def later():
                if getattr(window, "defer_destroy", False):
                    return True
                self.__close_window(window)
                return False
            GLib.idle_add(later)
            return
        if len(self.get_windows()) > 1:
            state = window.state
            if state is not None:
                self.__state_cache.append(window.state)
                GLib.timeout_add(10000, self.__clean_state_cache, state.wid)
            window.destroy()
            self.schedule_save_state()
        else:
            self.quit(True)

    def __start_closing(self, window):
        """
            Close window, after one question about all its pages if text
            typed on them would be lost
            @param window as Window
        """
        # Closed again while the pages or the person are still being asked
        if window in self.__closing_windows:
            return
        self.__closing_windows.append(window)
        self.__try_closing(window, window.container.webviews, [])

    def __try_closing(self, window, webviews, typing):
        """
            Ask each page if somebody is typing on it, then close
            @param window as Window
            @param webviews as [WebView], pages left to ask
            @param typing as [WebView], pages with typed text
        """
        # A stuck page never answers: stop its process (it would outlive
        # the window) and skip it
        while webviews and window.container.webview_stuck(webviews[0]):
            webviews.pop(0).terminate_web_process()
        if webviews:
            webview = webviews.pop(0)
            # One answer per question: the reply or, if it hangs, the timeout
            asked = []
            # Only a box with text: many pages (web searches) put the
            # cursor in an empty one by themselves
            webview.run_javascript(
                "(e => e !== null && e.tagName === 'TEXTAREA' &&"
                " e.value.trim() !== '')(document.activeElement);", None,
                self.__on_get_typing, webviews, window, asked, typing)
            GLib.timeout_add(1000, self.__on_typing_timeout,
                             webview, webviews, window, asked, typing)
        elif typing and self.settings.get_boolean("confirm-quit"):
            self.__ask_closing(window, typing)
        else:
            self.__finish_closing(window)

    def __finish_closing(self, window):
        """
            Close window, nothing left to ask
            @param window as Window
        """
        self.__closing_windows.remove(window)
        self.__close_window(window)

    def __ask_closing(self, window, typing):
        """
            One question for the whole window, all its spaces together
            @param window as Window
            @param typing as [WebView]
        """
        lines = []
        for webview in typing[:5]:
            title = webview.title or webview.uri or ""
            if len(title) > 60:
                title = title[:60] + "…"
            space = self.spaces.get(webview.space)
            if len(self.spaces.spaces) > 1 and space is not None:
                title = "%s (%s)" % (title, space.name)
            lines.append("• " + title)
        if len(typing) > 5:
            lines.append("…")
        check = Gtk.CheckButton.new_with_mnemonic(_("_Don't ask again"))
        check.set_halign(Gtk.Align.CENTER)

        def close():
            if check.get_active():
                self.settings.set_boolean("confirm-quit", False)
            self.__finish_closing(window)

        last = len(self.get_windows()) == 1
        ask_confirmation(
            window,
            _("Do you really want to quit Eolie?") if last
            else _("Close this window?"),
            _("_Quit") if last else _("_Close"), close,
            body=_("Text you typed on these pages will be lost:") +
            "\n\n" + "\n".join(lines),
            extra_child=check,
            on_cancel=lambda: self.__closing_windows.remove(window))

    def __on_typing_timeout(self, webview, webviews, window, asked, typing):
        """
            The page did not answer in time: stop it, go on closing
            @param webview as WebView (the page asked)
            @param webviews as [WebView]
            @param window as Window
            @param asked as [bool]
            @param typing as [WebView]
        """
        if not asked:
            asked.append(True)
            webview.terminate_web_process()
            self.__try_closing(window, webviews, typing)
        return False

    def __on_get_typing(self, source, result, webviews, window, asked,
                        typing):
        """
            Remember the page if it has typed text, ask the next one
            @param source as GObject.Object
            @param result as Gio.AsyncResult
            @param webviews as [WebView]
            @param window as Window
            @param asked as [bool]
            @param typing as [WebView]
        """
        if asked:
            return
        asked.append(True)
        try:
            data = source.run_javascript_finish(result)
            if data.get_js_value().to_boolean():
                typing.append(source)
        except Exception as e:
            # One page that can't answer must not hide the others
            Logger.warning("Application::__on_get_typing(): %s", e)
        self.__try_closing(window, webviews, typing)

    def __on_close_request(self, window):
        """
            Exit application
            @param window as Window
        """
        # Ask for user if needed
        if len(self.get_windows()) == 1 and self.download_manager.active:
            ask_confirmation(window,
                             _("Downloads running,"
                               " are you sure you want quit?"),
                             _("_Quit"),
                             lambda: self.__start_closing(window))
        else:
            self.__start_closing(window)
        return True

    def __on_activate(self, application):
        """
            Call default handler, raise last window
            @param application as Gio.Application
        """
        if self.get_windows():
            self.active_window.present()

    def __on_shortcut_action(self, action, param):
        """
            Global shortcuts handler
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        string = param.get_string()
        if string == "new_window":
            window = self.get_new_window()
            window.container.add_webview_for_uri(
                self.start_page, LoadingType.FOREGROUND)

    def __apply_content_filters(self):
        """
            Put exactly the enabled filters on every page. Adding the new
            one and removing it later left an older copy in place, so
            turning a blocker off did not stop it.
        """
        filters = []
        for content_blocker in self.__content_blockers:
            if content_blocker.enabled and content_blocker.filter is not None:
                filters.append(content_blocker.filter)
        for window in self.windows:
            for webview in window.container.webviews:
                content_manager = webview.get_user_content_manager()
                content_manager.remove_all_filters()
                for content_filter in filters:
                    content_manager.add_filter(content_filter)

    def __on_content_blocker_set_filter(self, content_blocker, content_filter):
        """
            Add filter to content manager
            @param content_blocker as ContentBlocker
            @param content_filter as WebKit.UserContentFilter
        """
        self.__apply_content_filters()

    def __on_content_blocker_unset_filter(self, content_blocker,
                                          content_filter):
        """
            Remove filter from content manager
            @param content_blocker as ContentBlocker
            @param content_filter as WebKit.UserContentFilter
        """
        self.__apply_content_filters()
