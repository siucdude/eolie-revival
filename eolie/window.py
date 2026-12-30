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

from gi.repository import Gtk, GLib, Gio, Gdk, Adw

from eolie.define import App, LoadingType
from eolie.spaces import DEFAULT_SPACE, resolve_space
from eolie.toolbar import Toolbar
from eolie.toolbar_bookmarks import BookmarksBar
from eolie.container import Container
from eolie.utils import get_resource_path, get_current_monitor_model, emit_signal
from eolie.helper_task import TaskHelper
from eolie.logger import Logger
from eolie.window_state import WindowState


class Window(Adw.ApplicationWindow, WindowState):
    """
        Main window
    """

    def __init__(self, size, is_maximized):
        """
            Init window
            @param app as Gtk.Application
            @param size as (int, int)
            @param is_maximized as bool
        """
        Adw.ApplicationWindow.__init__(self,
                                         application=App(),
                                         title="Eolie",
                                         icon_name=App().base_id)
        WindowState.__init__(self)
        self.__monitor_model = ""
        self.__popovers = []
        self.__zoom_level = 1.0
        self.__container = None
        self.__modifiers = 0
        self.__timeout_configure = None
        self.__size = self.__size_that_fits(size)
        self.__space = DEFAULT_SPACE
        self.__motion_ctrl = None
        self.set_default_size(self.__size[0], self.__size[1])
        self.__setup_content()
        self.connect("realize", self.__on_realize, is_maximized)
        self.connect("notify::fullscreened", self.__on_fullscreen_changed)
        self.connect("notify::maximized", self.__on_maximized_changed)
        self.connect("notify::default-width", self.__on_size_changed)
        self.connect("notify::default-height", self.__on_size_changed)
        self.__key_event_controller = Gtk.EventControllerKey.new()
        self.__key_event_controller.connect("key-pressed",
                                            self.__on_key_pressed)
        self.__key_event_controller.connect("key-released",
                                            self.__on_key_released)
        self.add_controller(self.__key_event_controller)
        # Before the page, so Escape can close an empty new tab. The page
        # would otherwise take the key.
        self.__escape_keys = Gtk.EventControllerKey.new()
        self.__escape_keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.__escape_keys.connect("key-pressed", self.__on_escape_pressed)
        self.add_controller(self.__escape_keys)
        # Key release is a second event. Settings already used this Escape.
        self.__settings_escape = False
        # An accelerator would run after the focused page, and the page
        # eats F9. Handle it here, before the page sees the key.
        self.__sidebar_keys = Gtk.EventControllerKey.new()
        self.__sidebar_keys.set_propagation_phase(
            Gtk.PropagationPhase.CAPTURE)
        self.__sidebar_keys.connect("key-pressed", self.__on_sidebar_key)
        self.__sidebar_keys.connect("key-released",
                                    self.__on_sidebar_key_released)
        self.add_controller(self.__sidebar_keys)

        # Set window actions
        shortcut_action = Gio.SimpleAction.new("shortcut",
                                               GLib.VariantType.new("s"))
        shortcut_action.connect("activate", self.__on_shortcut_action)
        self.add_action(shortcut_action)
        space_action = Gio.SimpleAction.new_stateful(
            "space", GLib.VariantType.new("s"),
            GLib.Variant("s", self.__space))
        space_action.connect("activate", self.__on_space_activate)
        self.add_action(space_action)
        for name, handler in (("space-new", self.__on_space_new),
                              ("space-edit", self.__on_space_edit),
                              ("space-delete", self.__on_space_delete)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)
        self.lookup_action("space-delete").set_enabled(False)
        App().spaces.connect("removed", self.__on_space_removed)
        self.set_auto_startup_notification(False)

    def update_zoom_level(self, force):
        """
            Update zoom level
            @param force as bool
        """
        try:
            monitor_model = get_current_monitor_model(self)
            if force or monitor_model != self.__monitor_model:
                # Update window default zoom level
                self.__update_zoom_level()
                self.__monitor_model = monitor_model
                # Update view zoom level
                for webview in self.__container.webviews:
                    webview.update_zoom_level()
        except Exception as e:
            Logger.error("Window::update_zoom_level(): %s", e)

    def fullscreen(self, force=True):
        """
            Prepare window to fullscreen and enter fullscreen
            @param force as bool
        """
        if self.__fullscreen_revealer is not None:
            return
        self.__fullscreen_toolbar = Toolbar(self, True)
        # Do not count container.webviews as destroy may be pending on somes
        count = str(len(self.__container.space_webviews))
        self.__fullscreen_toolbar.actions.count_label.set_text(count)
        self.__fullscreen_toolbar.show()
        self.__fullscreen_revealer = Gtk.Revealer.new()
        self.__fullscreen_revealer.set_property("valign", Gtk.Align.START)
        self.__fullscreen_revealer.set_child(self.__fullscreen_toolbar.headerbar)
        self.__fullscreen_revealer.show()
        self.__container.overlay.add_overlay(self.__fullscreen_revealer)
        self.__container.sites_manager.hide()
        self.__toolbar.hide()
        self.__bookmarks_bar.set_fullscreen(True)
        if force:
            Gtk.ApplicationWindow.fullscreen(self)
        self.__motion_ctrl = Gtk.EventControllerMotion.new()
        self.__motion_ctrl.connect("motion", self.__on_motion_notify_event)
        self.add_controller(self.__motion_ctrl)

    def unfullscreen(self, force=True):
        """
            Prepare window to unfullscreen and leave fullscreen
            @param force as bool
        """
        if self.__fullscreen_revealer is None:
            return
        if self.__motion_ctrl is not None:
            self.remove_controller(self.__motion_ctrl)
            self.__motion_ctrl = None
        GLib.idle_add(self.__fullscreen_revealer.unparent)
        self.__fullscreen_toolbar.release()
        self.__container.apply_sidebar(False)
        self.__fullscreen_toolbar = None
        self.__fullscreen_revealer = None
        self.__toolbar.show()
        self.__bookmarks_bar.set_fullscreen(False)
        # Do not count container.webviews as destroy may be pending on somes
        # Reason: we do not remove/destroy view to let stack animation run
        count = len(self.container.space_webviews)
        self.toolbar.actions.count_label.set_text(str(count))
        if force:
            Gtk.ApplicationWindow.unfullscreen(self)
        self.__container.webview.run_javascript(
            "document.webkitExitFullscreen();",
            None,
            None)

    def register(self, popover, monitor=True):
        """
            Add a popover to window
            @param popover as Gtk.Popover
            @param monitor as bool, check if closed
        """
        self.__popovers.append(popover)
        if monitor:
            popover.connect("closed", self.__on_popover_closed)

    def close_empty_new_tab(self):
        """
            Close the current tab when it is an empty new tab and another
            tab in this space is open
            @return bool
        """
        from eolie.addresses import is_empty_new_tab
        if self.container.in_expose or self.container.reading:
            return False
        find = self.container.find_widget
        if find is not None and find.get_search_mode():
            return False
        entries = [self.toolbar.title.entry]
        if self.__fullscreen_toolbar is not None:
            entries.append(self.__fullscreen_toolbar.title.entry)
        for entry in entries:
            if entry.widget.get_text().strip() or entry.popover.is_visible():
                return False
        webview = self.container.webview
        if not is_empty_new_tab(webview):
            return False
        same = [page for page in self.container.webviews
                if page.space == webview.space]
        if len(same) < 2:
            return False
        self.container.close_webview(webview)
        return True

    def close_popovers(self):
        """
            Close all popovers
            @return closed as bool
        """
        closed = False
        for popover in self.__popovers:
            if popover.is_visible():
                closed = True
            popover.popdown()
        return closed

    def show_bookmarks(self):
        """
            Present this window's bookmark library
        """
        dialog = getattr(self, "bookmarks_dialog", None)
        if dialog is None:
            from eolie.dialog_bookmarks import BookmarksDialog
            dialog = BookmarksDialog(self)
            self.bookmarks_dialog = dialog
            dialog.dialog.connect("closed", self._on_bookmarks_closed)
        dialog.show()

    def _on_bookmarks_closed(self, dialog):
        """
            Drop the library once it has closed
            @param dialog as Adw.Dialog
        """
        self.bookmarks_dialog = None
        BookmarksBar.refresh_all()

    def mark(self, mark):
        """
            Change window toolbar color
        """
        if mark:
            self.__toolbar.headerbar.add_css_class("toolbar-mark")
        else:
            self.__toolbar.headerbar.remove_css_class("toolbar-mark")

    @property
    def space(self):
        """
            Space this window is showing
            @return str
        """
        return self.__space

    @space.setter
    def space(self, space_id):
        """
            Remember the space. Switching the view is set_space.
            @param space_id as str
        """
        self.__space = space_id or DEFAULT_SPACE
        self.__sync_space_chrome()

    def __sync_space_chrome(self):
        """
            Badge, card and menu follow the stored space.
            Does not change which page is visible.
        """
        space_id = self.__space
        action = self.lookup_action("space")
        if action is not None:
            state = action.get_state()
            if state is None or state.get_string() != space_id:
                action.set_state(GLib.Variant("s", space_id))
        delete = self.lookup_action("space-delete")
        if delete is not None:
            delete.set_enabled(space_id != DEFAULT_SPACE)
        if self.__container is not None:
            self.__container.sites_manager.update_space()
        if self.__toolbar is not None:
            self.toolbar.title.update_space()

    def set_space(self, space_id):
        """
            Show one space: sidebar, overview, count and visible page
            @param space_id as str
        """
        space_id = resolve_space(space_id)
        self.space = space_id
        self.__container.sites_manager.refilter()
        self.__container.pages_manager.refilter()
        pages = self.__container.space_webviews
        if pages:
            self.__container.set_visible_webview(
                max(pages, key=lambda page: page.atime))
            self.__container.update_page_count()
        else:
            self.__container.add_webview_for_uri(
                App().start_page, LoadingType.FOREGROUND, space=space_id)

    @property
    def container(self):
        """
            Get window container
            @return Container
        """
        return self.__container

    @property
    def monitor_model(self):
        """
            Get current monitor model
        """
        self.__monitor_model

    @property
    def toolbar(self):
        """
            Get window toolbar
            @return Toolbar
        """
        if self.__fullscreen_toolbar is None:
            return self.__toolbar
        else:
            return self.__fullscreen_toolbar

    @property
    def bookmarks_bar(self):
        """
            Get the bookmarks toolbar
            @return BookmarksBar
        """
        return self.__bookmarks_bar

    @property
    def zoom_level(self):
        """
           Get zoom level for window
           @return float
        """
        return self.__zoom_level

    @property
    def is_fullscreen(self):
        """
            True if fullscreen
            @return bool
        """
        return Gtk.ApplicationWindow.is_fullscreen(self)

    @property
    def size(self):
        """
            Unis_maximized window size
            return (int, int)
        """
        return self.__size

############
# Private  #
############
    def __size_that_fits(self, size):
        """
            Keep a restored window on the screen. A bookmarks bar used to
            force a width of several thousand pixels, and that width was
            then saved.
            @param size as (int, int)
            @return (int, int)
        """
        width, height = size
        display = Gdk.Display.get_default()
        if display is None:
            return (width, height)
        max_w = 0
        max_h = 0
        monitors = display.get_monitors()
        for index in range(monitors.get_n_items()):
            geo = monitors.get_item(index).get_geometry()
            max_w = max(max_w, geo.width)
            max_h = max(max_h, geo.height)
        if max_w < 1 or max_h < 1:
            return (width, height)
        return (min(width, max_w), min(height, max_h))

    def __update_zoom_level(self):
        """
            Update zoom level for default screen
        """
        monitor_model = get_current_monitor_model(self)
        zoom_levels = App().settings.get_value(
            "default-zoom-level")
        user_zoom_level = False
        for zoom_level in zoom_levels:
            zoom_splited = zoom_level.split("@")
            if zoom_splited[0] == monitor_model:
                self.__zoom_level = float(zoom_splited[1])
                user_zoom_level = True
                break
        if not user_zoom_level:
            self.__zoom_level = 1.0

    def __setup_content(self):
        """
            Setup window content
        """
        self.__toolbar = Toolbar(self)
        self.__fullscreen_toolbar = None
        self.__fullscreen_revealer = None
        self.__toolbar.show()
        self.__container = Container(self)
        self.__container.show()
        self.__container.set_vexpand(True)
        # Use Adw.ToolbarView with the inner Adw.HeaderBar as the top bar.
        # ToolbarView must receive the HeaderBar directly (not a Gtk.Box wrapper)
        # for proper CSD integration, shadow, and title sizing.
        # The bookmarks bar is a second top bar, so it sits under the header.
        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(self.__toolbar.headerbar)
        self.__bookmarks_bar = BookmarksBar(self)
        toolbar_view.add_top_bar(self.__bookmarks_bar)
        toolbar_view.set_content(self.__container)
        toolbar_view.show()
        self.set_content(toolbar_view)
        # GTK4: style-context::changed removed; style updates handled by CSS

    def __setup_window(self, is_maximized):
        """
            Set window
            @param is_maximized as bool
        """
        try:
            if is_maximized:
                self.maximize()
        except Exception as e:
            Logger.error("Window::__setup_window(): %s", e)

    def __on_size_changed(self, window, param):
        """
            Delay size change handling
            @param: window as Gtk.Window
            @param: param as GObject.ParamSpec
        """
        width, height = window.get_default_size()
        self.toolbar.title.set_width(width / 5)
        if self.__timeout_configure:
            GLib.source_remove(self.__timeout_configure)
            self.__timeout_configure = None
        self.__timeout_configure = GLib.timeout_add(
            250,
            self.__on_configure_timeout)

    def __on_source_loaded(self, uri, status, content):
        """
            Show source code for uri
            @param uri as str
            @param status as bool
            @param content as bytes
        """
        try:
            (tmp, tmp_stream) = Gio.File.new_tmp("XXXXXX.html")
            tmp_stream.get_output_stream().write_all(content)
            tmp_stream.close()
            appinfo = Gio.app_info_get_default_for_type("text/plain", False)
            appinfo.launch([tmp], None)
        except Exception as e:
            Logger.error("Window::__on_source_loaded(): %s", e)

    def __on_configure_timeout(self):
        """
            Update zoom level
        """
        self.__timeout_configure = None
        self.update_zoom_level(False)
        if not self.is_maximized():
            self.__size = (self.get_width(), self.get_height())

    def __on_fullscreen_changed(self, window, param):
        """
            Handle fullscreen state change
            @param: window as Gtk.Window
            @param: param as GObject.ParamSpec
        """
        pass  # fullscreen/unfullscreen are driven by explicit calls

    def __on_maximized_changed(self, window, param):
        """
            Update toolbar width when maximized state changes
            @param: window as Gtk.Window
            @param: param as GObject.ParamSpec
        """
        if window.is_maximized():
            width, height = window.get_default_size()
            self.toolbar.title.set_width(width / 5)

    def __on_motion_notify_event(self, ctrl, x, y):
        """
            Reaveal/hide toolbar if needed
            @param: ctrl as Gtk.EventControllerMotion
            @param: x as float
            @param: y as float
        """
        if self.__fullscreen_revealer.get_reveal_child() and\
                not self.__fullscreen_revealer.get_child_revealed():
            return
        if y < self.__fullscreen_revealer.get_height():
            self.__fullscreen_revealer.set_reveal_child(True)
        else:
            lock = False
            for popover in self.__popovers:
                if popover.is_visible():
                    lock = True
                    break
            if not lock:
                self.__fullscreen_revealer.set_reveal_child(False)

    def __on_realize(self, widget, is_maximized):
        """
            Update zoom level
            @param widget as Gtk.Widget
            @param is_maximized as bool
        """
        self.__setup_window(is_maximized)
        self.update_zoom_level(False)

    def __on_sidebar_key(self, controller, keyval, keycode, state):
        """
            F9 hides or shows the sites column before the page sees it
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
            @return bool
        """
        if keyval != Gdk.KEY_F9:
            return False
        if state & (Gdk.ModifierType.CONTROL_MASK |
                    Gdk.ModifierType.ALT_MASK |
                    Gdk.ModifierType.SHIFT_MASK |
                    Gdk.ModifierType.SUPER_MASK):
            return False
        # Claim the key, including auto-repeat. The toggle is on
        # release, so holding F9 does not flip the column on every repeat.
        # An accelerator ran after the page, which ate F9.
        return True

    def __on_sidebar_key_released(self, controller, keyval, keycode, state):
        """
            One F9 press, one toggle
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
            @return bool
        """
        if keyval != Gdk.KEY_F9:
            return False
        if state & (Gdk.ModifierType.CONTROL_MASK |
                    Gdk.ModifierType.ALT_MASK |
                    Gdk.ModifierType.SHIFT_MASK |
                    Gdk.ModifierType.SUPER_MASK):
            return False
        self.lookup_action("shortcut").activate(
            GLib.Variant("s", "show_sidebar"))
        return True

    def __on_key_pressed(self, controller, keyval, keycode, state):
        """
            Update PagesManager sort on Ctrl<Tab>
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gtk.ModifierType
            @param event as Gdk.EventKey
        """
        if state & Gdk.ModifierType.CONTROL_MASK:
            if keyval == Gdk.KEY_Tab and not self.container.in_expose:
                self.container.pages_manager.update_sort()
            elif keyval == Gdk.KEY_z:
                self.container.webview.run_javascript_from_gresource(
                    "/org/gnome/Eolie/javascript/HandleInputPrev.js",
                    None, None)
            elif keyval == Gdk.KEY_Z:
                self.container.webview.run_javascript_from_gresource(
                    "/org/gnome/Eolie/javascript/HandleInputNext.js",
                    None, None)

    def __on_escape_pressed(self, controller, keyval, keycode, state):
        """
            Escape closes an empty new tab before the page sees the key
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
            @return bool
        """
        if keyval != Gdk.KEY_Escape:
            return False
        if state & (Gdk.ModifierType.CONTROL_MASK |
                    Gdk.ModifierType.ALT_MASK |
                    Gdk.ModifierType.SHIFT_MASK |
                    Gdk.ModifierType.SUPER_MASK):
            return False
        # A visible sub-page goes back first, then the search is cleared,
        # then settings close. Results cover the navigation view, so a
        # hidden sub-page does not take the Escape that clears the search.
        # The page behind is left alone.
        container = self.__container
        if container is not None and container.in_settings:
            # The release handler also sees Escape. It must not close the
            # overview or leave reading mode on the way out of settings.
            self.__settings_escape = True
            view = container.settings_view
            if view is not None and view.pop_subpage():
                return True
            entry = None if view is None else view.search_entry
            if entry is not None and entry.get_text():
                entry.set_text("")
                return True
            container.leave_settings()
            return True
        self.__settings_escape = False
        return self.close_empty_new_tab()

    def __on_key_released(self, controller, keyval, keycode, state):
        """
            Handle Esc/Ctrl release
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gtk.ModifierType
            @param event as Gdk.EventKey
        """
        if keyval == Gdk.KEY_Control_L:
            self.__container.ctrl_released()
        elif keyval == Gdk.KEY_Escape:
            if self.__settings_escape:
                self.__settings_escape = False
                return
            self.__container.set_expose(False)
            if self.__container.reading:
                self.__container.toggle_reading()

    def __on_shortcut_action(self, action, param):
        """
            Global shortcuts handler
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        string = param.get_string()
        # Settings cover the page. These shortcuts act on settings, or do
        # nothing, so the hidden page is not reloaded, printed or zoomed.
        if self.__container is not None and self.__container.in_settings:
            if string == "close_page":
                self.__container.leave_settings()
                return
            if string == "find":
                view = self.__container.settings_view
                entry = None if view is None else view.search_entry
                if entry is not None:
                    entry.grab_focus()
                return
            if string == "settings":
                self.__container.leave_settings()
                return
            allowed = {
                "uri", "bookmarks", "fullscreen", "quit", "new_page",
                "private", "last_page", "previous", "next", "previous_site",
                "next_site", "previous_space", "next_space", "history",
                "search", "expose", "show_sidebar",
            }
            if string not in allowed:
                return
        if string == "uri":
            if self.is_fullscreen and self.__fullscreen_revealer is not None:
                self.__fullscreen_revealer.set_reveal_child(True)
            self.toolbar.title.entry.focus()
        elif string == "bookmarks":
            self.show_bookmarks()
        elif string == "fullscreen":
            if self.is_fullscreen:
                self.unfullscreen()
            else:
                self.fullscreen()
        elif string == "quit":
            App().quit(True)
        elif string == "new_page":
            self.container.add_webview_for_uri(App().start_page,
                                               LoadingType.FOREGROUND)
            self.toolbar.title.start_search()
        elif string == "close_page":
            if self.is_fullscreen:
                emit_signal(self.container.webview, "leave-fullscreen")
                Gtk.ApplicationWindow.unfullscreen(self)
            self.__container.try_close_webview(self.container.webview)
        elif string == "reload":
            self.container.webview.reload()
        elif string == "settings":
            self.__container.show_settings()
        elif string == "home":
            self.container.webview.load_uri(App().start_page)
        elif string == "source":
            uri = self.container.webview.uri
            task_helper = TaskHelper()
            task_helper.load_uri_content(uri, None, self.__on_source_loaded)
        elif string == "find":
            find_widget = self.container.find_widget
            find_widget.set_search_mode(True)
            find_widget.search()
        elif string == "backward":
            self.toolbar.actions.backward()
        elif string == "forward":
            self.toolbar.actions.forward()
        elif string == "previous":
            self.__container.previous()
        elif string == "next":
            self.__container.next()
        elif string == "previous_site":
            self.__container.sites_manager.previous()
        elif string == "next_site":
            self.__container.sites_manager.next()
        elif string == "previous_space":
            self.set_space(App().spaces.cycle(self.space, -1))
        elif string == "next_space":
            self.set_space(App().spaces.cycle(self.space, 1))
        elif string == "print":
            self.container.webview.print()
        elif string == "private":
            self.container.add_webview_for_uri(App().start_page,
                                               LoadingType.FOREGROUND,
                                               True)
        elif string == "last_page":
            App().pages_menu.activate_last_action()
        elif string == "zoom_in":
            self.container.webview.zoom_in()
        elif string == "zoom_out":
            self.container.webview.zoom_out()
        elif string == "zoom_default":
            self.container.webview.zoom_default()
        elif string == "history":
            self.toolbar.title.entry.focus("history")
        elif string == "search":
            self.toolbar.title.entry.focus("search")
        elif string == "save":
            self.toolbar.end.save_page()
        elif string == "expose":
            active = self.toolbar.actions.view_button.get_active()
            self.toolbar.actions.view_button.set_active(not active)
        elif string == "show_sidebar":
            shown = App().settings.get_boolean("show-sidebar")
            App().settings.set_boolean("show-sidebar", not shown)
        elif string == "mse_enabled":
            self.container.webview.set_setting("enable-mediasource", True)
            self.container.webview.reload()

    def __on_space_activate(self, action, param):
        """
            Menu chose a space
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        if param is None:
            return
        action.set_state(param)
        self.set_space(param.get_string())

    def __on_space_new(self, action, param):
        """
            New space dialog
        """
        from eolie.dialog_space import SpaceDialog
        SpaceDialog(self, None).present()

    def __on_space_edit(self, action, param):
        """
            Edit the space this window is showing
        """
        from eolie.dialog_space import SpaceDialog
        SpaceDialog(self, App().spaces.get(self.space)).present()

    def __on_space_delete(self, action, param):
        """
            Confirm, then delete the space this window is showing
        """
        space = App().spaces.get(self.space)
        if space is None or space.id == DEFAULT_SPACE:
            return
        from eolie.dialog_space import confirm_delete_space
        confirm_delete_space(self, space)

    def __on_space_removed(self, manager, space_id):
        """
            Leave a deleted space and close its pages
            @param manager as SpacesManager
            @param space_id as str
        """
        if self.__container is None or self not in App().windows:
            return
        if self.space == space_id:
            self.set_space(DEFAULT_SPACE)
        for page in list(self.container.webviews):
            if page.space == space_id:
                self.container.close_webview(page)

    def __on_popover_closed(self, popover):
        """
            Remove popover from registered
            @param popover as Gtk.Popover
        """
        if popover in self.__popovers:
            self.__popovers.remove(popover)
            # GTK4: destroy() removed; unparent() releases the widget
            GLib.timeout_add(1000, popover.unparent)
