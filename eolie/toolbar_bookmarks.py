# Copyright (c) 2026 Excolo LLC <hello@eolie.io>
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
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, Gio, GLib, Pango, Adw, Gsk, Graphene

from gettext import gettext as _

from eolie.define import App, LoadingType


class BookmarksBar(Gtk.Box):
    """
        Horizontal bar of the bookmarks in the toolbar folder.
        Hidden when that folder is empty, the setting is off, or the
        window is fullscreen. Direct children keep position order:
        a link is a button, a folder opens a menu.
    """

    def __init__(self, window):
        """
            Init bar
            @param window as Window
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.HORIZONTAL,
                         spacing=2)
        # Kept after the box layout is removed. get_spacing() would
        # otherwise look that layout up and log a critical.
        self.__spacing = 2
        self.__window = window
        self.__items = []
        self.__guids = []
        self.__widths = []
        self.__row_height = 0
        self.__overflow_width = 0
        self.__overflow_guids = None
        self.__fullscreen = False
        self.__allocating = False
        self.add_css_class("bookmarks-bar")
        self.set_hexpand(True)
        self.set_visible(False)
        # Gtk.Box sizes through its layout manager and never calls
        # do_measure or do_size_allocate. With that left in place, every
        # bookmark is part of the window's minimum width.
        self.set_layout_manager(None)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.__overflow = Gtk.MenuButton()
        self.__overflow.add_css_class("flat")
        self.__overflow.set_icon_name("pan-end-symbolic")
        self.__overflow.set_tooltip_text(_("More bookmarks"))
        self.__overflow.set_visible(False)
        self.append(self.__overflow)
        action = Gio.SimpleAction.new("open-bookmark",
                                      GLib.VariantType.new("s"))
        action.connect("activate", self.__on_open_bookmark)
        window.add_action(action)
        # Right-click menu of a link on the bar (int64 bookmark id)
        for name, callback in (("bookmark-open-tab", self.__on_menu_open_tab),
                               ("bookmark-edit", self.__on_menu_edit),
                               ("bookmark-delete", self.__on_menu_delete)):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new("x"))
            action.connect("activate", callback)
            window.add_action(action)
        App().settings.connect("changed::show-bookmarks-bar",
                               self.__on_setting_changed)
        self.refresh()

    def get_spacing(self):
        """
            Space between bookmarks, in pixels
            @return int
        """
        return self.__spacing

    @property
    def buttons(self):
        """
            Direct children of the toolbar folder, in position order
            @return [Gtk.Widget]
        """
        return list(self.__items)

    @property
    def overflow(self):
        """
            Chevron for the children that do not fit
            @return Gtk.MenuButton
        """
        return self.__overflow

    def set_fullscreen(self, fullscreen):
        """
            Hide the bar while the window is fullscreen
            @param fullscreen as bool
        """
        self.__fullscreen = bool(fullscreen)
        self.__update_visibility()

    def show_link_menu(self, button):
        """
            Open in New Tab, Edit and Delete for a link on the bar
            @param button as Gtk.Button (from buttons)
            @return Gtk.PopoverMenu
        """
        target = GLib.Variant.new_int64(button.bookmark_id)
        menu = Gio.Menu()
        for label, action in ((_("Open in _New Tab"), "win.bookmark-open-tab"),
                              (_("_Edit…"), "win.bookmark-edit"),
                              (_("_Delete"), "win.bookmark-delete")):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value(action, target)
            menu.append_item(item)
        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_parent(button)
        popover.set_has_arrow(False)
        popover.connect("closed", lambda p: GLib.idle_add(
            lambda: p.unparent() and False))
        popover.popup()
        return popover

    def refit(self, width):
        """
            Show only the children that fit in width
            @param width as int
        """
        self.__fit(width)

    def refresh(self):
        """
            Rebuild from the toolbar folder
        """
        for button in self.__items:
            self.remove(button)
        self.__items = []
        self.__guids = []
        self.__widths = []
        self.__row_height = 0
        self.__overflow_guids = None
        if self.__overflow.get_parent() is self:
            self.remove(self.__overflow)
        bookmarks = App().bookmarks
        for guid in bookmarks.get_children("toolbar"):
            bookmark_id = bookmarks.get_id_by_guid(guid)
            if bookmark_id is None:
                continue
            title = bookmarks.get_title(bookmark_id) or ""
            if bookmarks.is_folder(bookmark_id):
                button = self.__folder_button(title, guid)
            else:
                button = self.__link_button(
                    title, bookmarks.get_uri(bookmark_id) or "", bookmark_id)
            button.bookmark_title = title
            self.__items.append(button)
            self.__guids.append(guid)
            self.append(button)
        self.append(self.__overflow)
        # A hidden widget measures 0, so measure while each child is shown.
        for button in self.__items:
            self.__set_child_visible(button, True)
            _minimum, natural, _min_baseline, _nat_baseline = button.measure(
                Gtk.Orientation.HORIZONTAL, -1)
            self.__widths.append(natural)
            _min_h, natural_h, _min_base_h, _nat_base_h = button.measure(
                Gtk.Orientation.VERTICAL, -1)
            self.__row_height = max(self.__row_height, natural_h)
        self.__set_child_visible(self.__overflow, True)
        _minimum, natural, _min_baseline, _nat_baseline = \
            self.__overflow.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.__overflow_width = natural
        _min_h, natural_h, _min_base_h, _nat_base_h = \
            self.__overflow.measure(Gtk.Orientation.VERTICAL, -1)
        self.__row_height = max(self.__row_height, natural_h)
        self.__set_child_visible(self.__overflow, False)
        self.__update_visibility()
        width = self.get_width()
        if width > 1:
            self.__fit(width)

    @staticmethod
    def refresh_all():
        """
            Rebuild every window's bar. The bookmark database has no
            change signal; callers refresh after an edit is saved.
        """
        app = App()
        if app is None:
            return
        for window in app.windows:
            bar = getattr(window, "bookmarks_bar", None)
            if bar is not None:
                bar.refresh()

#######################
# PRIVATE             #
#######################
    def __set_child_visible(self, widget, visible):
        """
            Set visibility once. Repeating it from size_allocate queues
            another allocate and the bar never settles.
            @param widget as Gtk.Widget
            @param visible as bool
        """
        if widget.get_visible() != visible:
            widget.set_visible(visible)

    def __update_visibility(self):
        """
            Show the bar only with something to show
        """
        show = (not self.__fullscreen and
                App().settings.get_boolean("show-bookmarks-bar") and
                bool(self.__items))
        self.__set_child_visible(self, show)

    def __fit(self, width):
        """
            Keep a prefix of the children and put the rest on the chevron
            @param width as int
        """
        if width <= 1:
            return
        count = len(self.__widths)
        spacing = self.__spacing

        def total(shown, with_overflow):
            if shown <= 0:
                return self.__overflow_width if with_overflow else 0
            size = sum(self.__widths[:shown]) + spacing * (shown - 1)
            if with_overflow:
                size += spacing + self.__overflow_width
            return size

        if total(count, False) <= width:
            shown = count
            show_overflow = False
        else:
            show_overflow = True
            shown = 0
            for candidate in range(count, -1, -1):
                if total(candidate, True) <= width:
                    shown = candidate
                    break
        for index, button in enumerate(self.__items):
            self.__set_child_visible(button, index < shown)
        hidden = tuple(self.__guids[shown:]) if show_overflow else ()
        if show_overflow and hidden != self.__overflow_guids:
            self.__overflow.set_menu_model(self.__menu_for(hidden, set()))
            self.__overflow_guids = hidden
        elif not show_overflow:
            self.__overflow_guids = ()
        self.__set_child_visible(self.__overflow, show_overflow)

    def __menu_for(self, guids, seen):
        """
            Menu of these bookmarks. Folders become submenus.
            @param guids as [str]
            @param seen as set
            @return Gio.Menu
        """
        menu = Gio.Menu()
        bookmarks = App().bookmarks
        for guid in guids:
            if not guid or guid in seen:
                continue
            bookmark_id = bookmarks.get_id_by_guid(guid)
            if bookmark_id is None:
                continue
            title = bookmarks.get_title(bookmark_id) or ""
            if bookmarks.is_folder(bookmark_id):
                submenu = self.__menu_for(
                    bookmarks.get_children(guid), seen | {guid})
                menu.append_item(Gio.MenuItem.new_submenu(title, submenu))
                continue
            uri = bookmarks.get_uri(bookmark_id) or ""
            item = Gio.MenuItem.new(title, None)
            item.set_action_and_target_value(
                "win.open-bookmark", GLib.Variant.new_string(uri))
            path = App().art.get_favicon_path(uri)
            if path:
                item.set_icon(Gio.FileIcon.new(Gio.File.new_for_path(path)))
            menu.append_item(item)
        return menu

    def __link_button(self, title, uri, bookmark_id):
        """
            Button that opens uri in the current tab. Right-click shows
            Open in New Tab, Edit and Delete.
            @param title as str
            @param uri as str
            @param bookmark_id as int
            @return Gtk.Button
        """
        button = Gtk.Button()
        button.add_css_class("flat")
        button.set_tooltip_text(title)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        image = Gtk.Image()
        image.set_pixel_size(16)
        path = App().art.get_favicon_path(uri)
        if path:
            image.set_from_file(path)
        else:
            image.set_from_icon_name("web-browser-symbolic")
        label = Gtk.Label(label=title)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(18)
        label.set_xalign(0)
        box.append(image)
        box.append(label)
        button.set_child(box)
        button.connect("clicked", self.__on_link_clicked, uri)
        button.bookmark_id = bookmark_id
        gesture = Gtk.GestureClick.new()
        gesture.set_button(Gdk.BUTTON_SECONDARY)
        gesture.connect("pressed", self.__on_link_secondary, button)
        button.add_controller(gesture)
        return button

    def __folder_button(self, title, guid):
        """
            Button that opens this folder's children
            @param title as str
            @param guid as str
            @return Gtk.MenuButton
        """
        button = Gtk.MenuButton()
        button.add_css_class("flat")
        button.set_label(title)
        button.set_always_show_arrow(True)
        button.set_tooltip_text(title)
        button.set_menu_model(self.__menu_for(
            App().bookmarks.get_children(guid), {guid}))
        return button

    def __open_uri(self, uri):
        """
            Open uri in the current tab
            @param uri as str
        """
        if uri and self.__window.container is not None:
            self.__window.container.load_uri(uri)

    def __on_link_clicked(self, button, uri):
        """
            Open the bookmark
            @param button as Gtk.Button
            @param uri as str
        """
        self.__open_uri(uri)

    def __on_link_secondary(self, gesture, n_press, x, y, button):
        """
            Right-click on a link: its menu
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
            @param button as Gtk.Button
        """
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.show_link_menu(button)

    def __on_menu_open_tab(self, action, param):
        """
            Open the bookmark in a new foreground tab
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        uri = App().bookmarks.get_uri(param.get_int64())
        if uri and self.__window.container is not None:
            self.__window.container.add_webview_for_uri(
                uri, LoadingType.FOREGROUND)

    def __on_menu_edit(self, action, param):
        """
            Open the library on this bookmark's editor
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        self.__window.show_bookmarks()
        self.__window.bookmarks_dialog.edit(param.get_int64())

    def __on_menu_delete(self, action, param):
        """
            Ask, then delete the bookmark
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        bookmark_id = param.get_int64()
        bookmarks = App().bookmarks
        title = bookmarks.get_title(bookmark_id) or \
            bookmarks.get_uri(bookmark_id) or ""
        alert = Adw.AlertDialog.new(_("Delete bookmark?"), title)
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("delete", _("_Delete"))
        alert.set_response_appearance("delete",
                                      Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_close_response("cancel")
        alert.connect("response", self.__on_delete_response, bookmark_id)
        alert.present(self.__window)

    def __on_delete_response(self, alert, response, bookmark_id):
        """
            Delete when confirmed, then refresh the bars, the library and
            the star
            @param alert as Adw.AlertDialog
            @param response as str
            @param bookmark_id as int
        """
        if response != "delete":
            return
        App().bookmarks.remove(bookmark_id)
        BookmarksBar.refresh_all()
        alert.close()
        library = getattr(self.__window, "bookmarks_dialog", None)
        if library is not None:
            library.reload()
        webview = self.__window.container.webview
        if webview is not None and webview.uri:
            self.__window.toolbar.title.entry.icons.set_bookmarked(
                App().bookmarks.get_id(webview.uri) is not None)

    def __on_open_bookmark(self, action, param):
        """
            Open a bookmark chosen from a folder or the overflow menu
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        if param is not None:
            self.__open_uri(param.get_string())

    def __on_setting_changed(self, settings, key):
        """
            Show or hide the bar, and keep the app-menu check in step
            when that action already exists
            @param settings as Gio.Settings
            @param key as str
        """
        action = App().lookup_action("bookmarks-bar")
        if action is not None:
            action.set_state(GLib.Variant.new_boolean(
                settings.get_boolean("show-bookmarks-bar")))
        self.__update_visibility()

    def do_measure(self, orientation, for_size):
        """
            A small horizontal size. ToolbarView takes the widest top
            bar as the window's minimum, so a sum of every bookmark
            opens the window wider than the screen.
            @param orientation as Gtk.Orientation
            @param for_size as int
            @return (int, int, int, int)
        """
        if orientation == Gtk.Orientation.HORIZONTAL:
            # CSS padding is added by GTK around this content size.
            width = max(self.__overflow_width, 1)
            return (width, width, -1, -1)
        height = self.__row_height or 1
        return (height, height, -1, -1)

    def do_size_allocate(self, width, height, baseline):
        """
            Fit the children to the width ToolbarView gave this bar,
            then place them. There is no layout manager to do it.
            @param width as int
            @param height as int
            @param baseline as int
        """
        if not self.__allocating:
            self.__allocating = True
            try:
                self.__fit(width)
                self.__place(width, height)
            finally:
                self.__allocating = False
        else:
            self.__place(width, height)

    def __place(self, width, height):
        """
            Put the visible children in a row. width and height are the
            content box, inside the CSS padding.
            @param width as int
            @param height as int
        """
        if width <= 0 or height <= 0:
            return
        spacing = self.__spacing
        row = self.__row_height or height
        child_h = min(row, height)
        y = max(0, (height - child_h) // 2)
        x = 0
        placed = False
        for index, button in enumerate(self.__items):
            if not button.get_visible():
                continue
            if index < len(self.__widths):
                child_w = self.__widths[index]
            else:
                child_w = button.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            if placed:
                x += spacing
            self.__allocate_at(button, x, y, child_w, child_h)
            x += child_w
            placed = True
        if self.__overflow.get_visible():
            if placed:
                x += spacing
            self.__allocate_at(self.__overflow, x, y,
                               self.__overflow_width, child_h)

    @staticmethod
    def __allocate_at(widget, x, y, width, height):
        """
            Give widget a size and a position in the bar
            @param widget as Gtk.Widget
            @param x as int
            @param y as int
            @param width as int
            @param height as int
        """
        if width <= 0 or height <= 0:
            return
        widget.allocate(
            width, height, -1,
            Gsk.Transform().translate(Graphene.Point().init(x, y)))
