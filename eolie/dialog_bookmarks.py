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

from gi.repository import Gtk, Adw, Gdk, Gio, GLib, Pango

from gettext import gettext as _

from eolie.define import App, LoadingType
from eolie.logger import Logger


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
        self.bookmark_list.connect("row-selected", self._on_bookmark_selected)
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
        # "bookmarks", not "list": the editor's delete button calls
        # set_visible_child_name("bookmarks") on a non-popover parent.
        self.stack = Gtk.Stack.new()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self._bookmarks_page = content
        self.stack.add_named(content, "bookmarks")
        self._closing_editor = False
        split = Adw.NavigationSplitView.new()
        split.set_sidebar(Adw.NavigationPage.new(side_scroll, _("Bookmarks")))
        split.set_content(Adw.NavigationPage.new(self.stack, _("Bookmarks")))
        split.set_show_content(True)
        header = Adw.HeaderBar.new()
        self.import_button = Gtk.Button.new_with_mnemonic(_("_Import"))
        self.export_button = Gtk.Button.new_with_mnemonic(_("_Export"))
        self.edit_button = Gtk.Button.new_with_mnemonic(_("_Edit"))
        self.delete_button = Gtk.Button.new_with_mnemonic(_("_Delete"))
        self.edit_button.set_sensitive(False)
        self.delete_button.set_sensitive(False)
        self.import_button.connect("clicked", self._on_import_clicked)
        self.export_button.connect("clicked", self._on_export_clicked)
        self.edit_button.connect("clicked", self._on_edit_clicked)
        self.delete_button.connect("clicked", self._on_delete_clicked)
        for button in (self.import_button, self.export_button,
                       self.edit_button, self.delete_button):
            header.pack_end(button)
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(header)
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

    def export_to(self, path):
        """
            Write every link as a Netscape bookmark file
            @param path as str
        """
        App().bookmarks.export_html(path)

    def reload(self):
        """
            Refill the sidebar and the current list, keeping the section
        """
        selected = self.sidebar.get_selected_row()
        key = selected.key if selected is not None else None
        while (child := self.sidebar.get_row_at_index(0)) is not None:
            self.sidebar.remove(child)
        self._fill_sidebar()
        if key is not None:
            row = self.sidebar.get_row_at_index(0)
            while row is not None and row.key != key:
                row = row.get_next_sibling()
            if row is not None:
                self.sidebar.select_row(row)
        self._show_current()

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

    def _show_current(self):
        """
            Search results, or the selected sidebar section when the
            search box is empty
        """
        text = self.search_entry.get_text().strip()
        if text:
            rows = []
            for (bookmark_id, title, uri) in App().bookmarks.search(text, 200):
                rows.append((bookmark_id, uri, title))
            self._show_rows(rows)
            return
        selected = self.sidebar.get_selected_row()
        if selected is not None:
            self._show_rows(self._links_for(selected.key))

    def _on_search_changed(self, entry):
        """
            Search title and address across the whole set. An empty
            search restores the sidebar selection.
            @param entry as Gtk.SearchEntry
        """
        self._show_current()

    def _on_row_activated(self, box, row):
        """
            Primary activation loads the link in the current tab
            @param box as Gtk.ListBox
            @param row as LinkRow
        """
        self.open_link(row, 1)

    def _on_bookmark_selected(self, box, row):
        """
            Edit and Delete apply only to a selected link
            @param box as Gtk.ListBox
            @param row as Gtk.ListBoxRow or None
        """
        link = isinstance(row, LinkRow)
        self.edit_button.set_sensitive(link)
        self.delete_button.set_sensitive(link)

    def _discard_editors(self):
        """
            Drop a previous editor page. The list page stays.
        """
        child = self.stack.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            if child is not self._bookmarks_page:
                try:
                    child.disconnect_by_func(self._on_editor_unmapped)
                except TypeError:
                    pass
                self.stack.remove(child)
            child = nxt

    def _ensure_mapped(self, widget):
        """
            Map widget even if Adw has not mapped the page yet.
            map() warns unless the widget is child-visible.
            @param widget as Gtk.Widget
        """
        parent = widget.get_parent()
        if parent is not None and not parent.get_mapped():
            self._ensure_mapped(parent)
        if not widget.get_visible():
            return
        if not widget.get_child_visible():
            widget.set_child_visible(True)
        if not widget.get_mapped():
            widget.map()

    def _on_edit_clicked(self, button):
        """
            Show the editor for the selected bookmark
            @param button as Gtk.Button
        """
        row = self.bookmark_list.get_selected_row()
        if not isinstance(row, LinkRow):
            return
        from eolie.widget_bookmark_edit import BookmarkEditWidget
        self._discard_editors()
        editor = BookmarkEditWidget(row.bookmark_id, True)
        editor.show()
        # Widget __on_unmap is connected first, so the save runs before
        # this handler rebuilds the list and re-selects the same id.
        editor.connect("unmap", self._on_editor_unmapped, row.bookmark_id)
        self.stack.add_named(editor, "edit")
        self.stack.set_visible_child(editor)
        # Adw.Dialog maps its page on a later frame. unmap() saves only
        # when the editor is already mapped.
        self._ensure_mapped(editor)

    def _on_editor_unmapped(self, editor, bookmark_id):
        """
            Show the list again. reload() rebuilds the rows, so select
            this bookmark before unmap returns: Delete uses the selection.
            @param editor as Gtk.Widget
            @param bookmark_id as int
        """
        if self._closing_editor:
            return
        self._closing_editor = True
        try:
            # Closing the dialog unmaps the page first. Rebuilding then
            # runs against a dialog that is going away.
            if not self.dialog.get_mapped() or not self.stack.get_mapped():
                return
            if self.stack.get_visible_child() is editor:
                self.stack.set_visible_child_name("bookmarks")
            self.reload()
            self._select_bookmark(bookmark_id)
        finally:
            self._closing_editor = False

    def _select_bookmark(self, bookmark_id):
        """
            Select the link row for bookmark_id, if it is listed
            @param bookmark_id as int
        """
        row = self.bookmark_list.get_row_at_index(0)
        while row is not None and row.bookmark_id != bookmark_id:
            row = row.get_next_sibling()
        if row is not None:
            self.bookmark_list.select_row(row)

    def _on_delete_clicked(self, button):
        """
            Ask, then delete the selected bookmark
            @param button as Gtk.Button
        """
        row = self.bookmark_list.get_selected_row()
        if not isinstance(row, LinkRow):
            return
        bookmark_id = row.bookmark_id
        title = App().bookmarks.get_title(bookmark_id) or row.uri
        alert = Adw.AlertDialog.new(_("Delete bookmark?"), title)
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("delete", _("_Delete"))
        alert.set_response_appearance("delete",
                                      Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_close_response("cancel")
        alert.connect("response", self._on_delete_response, bookmark_id)
        alert.present(self.dialog)

    def _on_delete_response(self, alert, response, bookmark_id):
        """
            Remove the bookmark when confirmed
            @param alert as Adw.AlertDialog
            @param response as str
            @param bookmark_id as int
        """
        if response != "delete":
            return
        App().bookmarks.remove(bookmark_id)
        self.reload()
        alert.close()

    def _on_import_clicked(self, button):
        """
            Open the import dialog and refresh when it closes
            @param button as Gtk.Button
        """
        from eolie.dialog_import_bookmarks import ImportBookmarksDialog
        importer = ImportBookmarksDialog(self._window)
        importer.connect_closed(lambda dialog: self.reload())
        importer.show()

    def _on_export_clicked(self, button):
        """
            Ask where to write bookmarks.html
            @param button as Gtk.Button
        """
        dialog = Gtk.FileDialog.new()
        dialog.set_initial_name("bookmarks.html")
        dialog.save(self._window, None, self._on_export_chosen)

    def _on_export_chosen(self, dialog, result):
        """
            Write the chosen file. A failed save is logged; the library stays.
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            chosen = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED):
                Logger.warning("BookmarksDialog::export: %s", e)
            return
        path = chosen.get_path() if chosen is not None else None
        if not path:
            return
        try:
            self.export_to(path)
        except Exception as e:
            Logger.warning("BookmarksDialog::export: %s", e)
