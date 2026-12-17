# Copyright (c) 2017-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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

from gi.repository import Gtk, Adw, Gdk, Pango

from gettext import gettext as _

from eolie.define import App, LoadingType


class SidebarRow(Gtk.ListBoxRow):
    """
        One library section: all, popular, recent, unclassified, or a tag
    """

    def __init__(self, key, title):
        """
            Init row
            @param key as str or ("tag", int)
            @param title as str
        """
        super().__init__()
        self.key = key
        label = Gtk.Label.new(title)
        label.set_halign(Gtk.Align.START)
        label.set_margin_start(6)
        label.set_margin_end(6)
        label.set_margin_top(4)
        label.set_margin_bottom(4)
        self.set_child(label)


class LinkRow(Gtk.ListBoxRow):
    """
        One bookmark link
    """

    def __init__(self, bookmark_id, uri, title, on_click):
        """
            Init row
            @param bookmark_id as int
            @param uri as str
            @param title as str
            @param on_click as function(row, button)
        """
        super().__init__()
        self.bookmark_id = bookmark_id
        self.uri = uri
        self.__on_click = on_click
        self.__new_tab = False
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_box.set_margin_start(6)
        row_box.set_margin_end(6)
        row_box.set_margin_top(4)
        row_box.set_margin_bottom(4)
        image = Gtk.Image.new()
        image.set_valign(Gtk.Align.CENTER)
        path = App().art.get_favicon_path(uri)
        if path is not None:
            image.set_from_file(path)
        else:
            image.set_from_icon_name("user-bookmarks-symbolic")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_hexpand(True)
        name = Gtk.Label.new(title)
        name.set_halign(Gtk.Align.START)
        name.set_hexpand(True)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        address = Gtk.Label.new(uri)
        address.add_css_class("dim-label")
        address.set_halign(Gtk.Align.START)
        address.set_hexpand(True)
        address.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(name)
        box.append(address)
        row_box.append(image)
        row_box.append(box)
        self.set_child(row_box)
        # Button 0 hears every button. Plain button 1 is left for
        # row-activated so open_link runs once. Ctrl+click and buttons
        # 2 and 3 are claimed here so the list does not also activate.
        gesture = Gtk.GestureClick.new()
        gesture.set_button(0)
        gesture.connect("pressed", self.__on_click_pressed)
        gesture.connect("released", self.__on_click_released)
        self.add_controller(gesture)

    def __opens_new_tab(self, gesture):
        """
            True for button 2, button 3, or button 1 with Control
            @param gesture as Gtk.GestureClick
            @return bool
        """
        button = gesture.get_current_button()
        state = gesture.get_current_event_state()
        if state is None:
            state = 0
        if button in (2, 3):
            return True
        return (button == 1 and
                bool(state & Gdk.ModifierType.CONTROL_MASK))

    def __on_click_pressed(self, gesture, n_press, x, y):
        """
            Claim a new-tab click before the list box can activate the row
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
        """
        self.__new_tab = self.__opens_new_tab(gesture)
        if self.__new_tab:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def __on_click_released(self, gesture, n_press, x, y):
        """
            Open a foreground tab. Plain button 1 is not handled here.
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
        """
        new_tab = self.__new_tab or self.__opens_new_tab(gesture)
        self.__new_tab = False
        if not new_tab:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        button = gesture.get_current_button()
        # open_link(row, 1) is the current tab. Ctrl+click is still
        # button 1, so pass 2 to take the new-tab path once.
        self.__on_click(self, button if button != 1 else 2)


class BookmarksDialog:
    """
        Bookmark library: sidebar sections and a searchable link list
    """

    def __init__(self, window):
        """
            Init dialog
            @param window as Gtk.Window
        """
        self._window = window
        self.dialog = Adw.Dialog.new()
        self.dialog.set_title(_("Bookmarks"))
        self.dialog.set_content_width(720)
        self.dialog.set_content_height(560)
        self.sidebar = Gtk.ListBox.new()
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.connect("row-selected", self._on_sidebar_selected)
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_child(self.sidebar)
        side_scroll.set_min_content_width(200)
        self.bookmark_list = Gtk.ListBox.new()
        self.bookmark_list.connect("row-activated", self._on_row_activated)
        self.search_entry = Gtk.SearchEntry.new()
        self.search_entry.set_placeholder_text(_("Search bookmarks"))
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.count_label = Gtk.Label.new("")
        self.count_label.add_css_class("dim-label")
        self.count_label.set_halign(Gtk.Align.END)
        self.empty_label = Gtk.Label.new(_("No bookmarks yet"))
        self.empty_label.set_visible(False)
        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_vexpand(True)
        list_scroll.set_child(self.bookmark_list)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        content.set_margin_start(12)
        content.set_margin_end(12)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.append(self.search_entry)
        content.append(list_scroll)
        content.append(self.empty_label)
        content.append(self.count_label)
        split = Adw.NavigationSplitView.new()
        split.set_sidebar(Adw.NavigationPage.new(side_scroll, _("Bookmarks")))
        split.set_content(Adw.NavigationPage.new(content, _("Bookmarks")))
        split.set_show_content(True)
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(Adw.HeaderBar.new())
        toolbar.set_content(split)
        self.dialog.set_child(toolbar)
        self._fill_sidebar()

    def show(self):
        """
            Present the dialog on its window
        """
        self.dialog.present(self._window)

    def listed_uris(self):
        """
            URIs of the link rows currently in the list
            @return [str]
        """
        uris = []
        i = 0
        row = self.bookmark_list.get_row_at_index(i)
        while row is not None:
            uris.append(row.uri)
            i += 1
            row = self.bookmark_list.get_row_at_index(i)
        return uris

    def open_link(self, row, button):
        """
            button 1 loads row.uri in the current tab and closes the dialog.
            button 2 or 3 opens a new foreground tab and leaves the dialog up.
            Plain clicks call this once, from row-activated. Ctrl+click is
            passed as button 2 by the row gesture.
            @param row as LinkRow
            @param button as int
        """
        if button == 1:
            self._window.container.load_uri(row.uri)
            self.dialog.close()
            return
        self._window.container.add_webview_for_uri(
            row.uri, LoadingType.FOREGROUND)

#######################
# PRIVATE             #
#######################
    def _fill_sidebar(self):
        """
            All / popular / recent / unclassified, then every tag
        """
        for key, title in (
                ("all", _("All bookmarks")),
                ("popular", _("Popular")),
                ("recent", _("Recent")),
                ("unclassified", _("Unclassified"))):
            self.sidebar.append(SidebarRow(key, title))
        for (tag_id, title) in App().bookmarks.get_all_tags():
            self.sidebar.append(SidebarRow(("tag", tag_id), title))
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

    def _links_for(self, key):
        """
            Link rows for a sidebar key. Folder rows (uri == guid) stay out.
            @param key as str or ("tag", int)
            @return [(id, uri, title)]
        """
        db = App().bookmarks
        if key == "all":
            rows = []
            for (bookmark_id, uri, title) in db.get_bookmarks(None):
                if uri == db.get_guid(bookmark_id):
                    continue
                rows.append((bookmark_id, uri, title))
            return rows
        if key == "popular":
            return db.get_populars(50)
        if key == "recent":
            return db.get_recents()
        if key == "unclassified":
            return db.get_unclassified()
        return db.get_bookmarks(key[1])

    def _show_rows(self, rows):
        """
            Replace the link list
            @param rows as [(id, uri, title)]
        """
        while (child := self.bookmark_list.get_row_at_index(0)) is not None:
            self.bookmark_list.remove(child)
        for (bookmark_id, uri, title) in rows:
            self.bookmark_list.append(
                LinkRow(bookmark_id, uri, title, self.open_link))
        self.count_label.set_text(_("%s bookmarks") % len(rows))
        self.empty_label.set_visible(len(rows) == 0)
        self.bookmark_list.set_visible(len(rows) != 0)

    def _on_sidebar_selected(self, box, row):
        """
            Show the selected section, unless a search is active
            @param box as Gtk.ListBox
            @param row as SidebarRow or None
        """
        if row is None or self.search_entry.get_text():
            return
        self._show_rows(self._links_for(row.key))

    def _on_search_changed(self, entry):
        """
            Search title and address across the whole set. An empty
            search restores the sidebar selection.
            @param entry as Gtk.SearchEntry
        """
        text = entry.get_text().strip()
        if not text:
            selected = self.sidebar.get_selected_row()
            if selected is not None:
                self._show_rows(self._links_for(selected.key))
            return
        rows = []
        for (bookmark_id, title, uri) in App().bookmarks.search(text, 200):
            rows.append((bookmark_id, uri, title))
        self._show_rows(rows)

    def _on_row_activated(self, box, row):
        """
            Primary activation loads the link in the current tab
            @param box as Gtk.ListBox
            @param row as LinkRow
        """
        self.open_link(row, 1)
