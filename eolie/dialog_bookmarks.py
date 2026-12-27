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

from gi.repository import Gtk, Adw, Gdk, Gio, GLib, GObject, Pango

from gettext import gettext as _

from eolie.database_bookmarks import FOLDER_ROOTS
from eolie.define import App, LoadingType
from eolie.logger import Logger
from eolie.toolbar_bookmarks import BookmarksBar


def _drop_text(value):
    """
        Bookmark id carried by a drop. GTK passes a GValue; PyGObject
        has already turned a string GValue into str.
        @param value as GValue or str
        @return str or None
    """
    if hasattr(value, "get_string"):
        return value.get_string()
    return value


class SidebarRow(Gtk.ListBoxRow):
    """
        One library section: all bookmarks, a folder, or a tag
    """

    def __init__(self, key, title, depth=0, dialog=None):
        """
            Init row
            @param key as str or (str, str or int)
            @param title as str
            @param depth as int
            @param dialog as BookmarksDialog
        """
        super().__init__()
        self.key = key
        self.depth = depth
        self.__dialog = dialog
        self.set_title(title)
        # A folder row accepts a dragged bookmark. All and tags do not.
        if isinstance(key, tuple) and key[0] == "folder":
            drop_target = Gtk.DropTarget.new(GObject.TYPE_STRING,
                                             Gdk.DragAction.MOVE)
            drop_target.connect("drop", self.__on_drop)
            self.add_controller(drop_target)

    def __on_drop(self, target, value, x, y):
        """
            Move the dragged bookmark into this folder
            @param target as Gtk.DropTarget
            @param value as GValue or str
            @param x as float
            @param y as float
            @return bool
        """
        text = _drop_text(value)
        if self.__dialog is None or not text:
            return False
        return bool(self.__dialog.move_dropped(text, self.key[1]))

    def set_title(self, title):
        """
            Show title as the row label, indented for nested folders
            @param title as str
        """
        label = Gtk.Label.new(title)
        label.set_halign(Gtk.Align.START)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_margin_start(6 + 12 * self.depth)
        label.set_margin_end(6)
        label.set_margin_top(4)
        label.set_margin_bottom(4)
        self.set_child(label)


class LinkRow(Gtk.ListBoxRow):
    """
        One bookmark link
    """

    def __init__(self, bookmark_id, uri, title, on_click, kind="link",
                 dialog=None):
        """
            Init row
            @param bookmark_id as int
            @param uri as str
            @param title as str
            @param on_click as function(row, button)
            @param kind as str ("link" or "folder")
            @param dialog as BookmarksDialog
        """
        super().__init__()
        self.bookmark_id = bookmark_id
        self.uri = uri
        self.kind = kind
        self.__on_click = on_click
        self.__dialog = dialog
        self.__new_tab = False
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_box.set_margin_start(6)
        row_box.set_margin_end(6)
        row_box.set_margin_top(4)
        row_box.set_margin_bottom(4)
        image = Gtk.Image.new()
        image.set_valign(Gtk.Align.CENTER)
        if kind == "folder":
            image.set_from_icon_name("folder-symbolic")
        else:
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
        box.append(name)
        # Folders have a title and no address. A link keeps the dim URI.
        if kind != "folder":
            address = Gtk.Label.new(uri)
            address.add_css_class("dim-label")
            address.set_halign(Gtk.Align.START)
            address.set_hexpand(True)
            address.set_ellipsize(Pango.EllipsizeMode.END)
            box.append(address)
        row_box.append(image)
        row_box.append(box)
        self.set_child(row_box)
        drag_source = Gtk.DragSource.new()
        drag_source.set_actions(Gdk.DragAction.MOVE)
        drag_source.connect("prepare", self.__on_drag_prepare)
        self.add_controller(drag_source)
        # Folders take a move. A link in the same folder is reordered.
        drop_target = Gtk.DropTarget.new(GObject.TYPE_STRING,
                                         Gdk.DragAction.MOVE)
        drop_target.connect("drop", self.__on_drop)
        self.add_controller(drop_target)
        if kind == "folder":
            return
        # Button 0 hears every button. Plain button 1 is left for the
        # list (select, double-click opens). Ctrl+click and button 2 open
        # a new tab, button 3 the row menu: claimed so the list does not
        # also activate.
        gesture = Gtk.GestureClick.new()
        gesture.set_button(0)
        gesture.connect("pressed", self.__on_click_pressed)
        gesture.connect("released", self.__on_click_released)
        self.add_controller(gesture)

    def __opens_new_tab(self, gesture):
        """
            True for button 2, or button 1 with Control
            @param gesture as Gtk.GestureClick
            @return bool
        """
        button = gesture.get_current_button()
        state = gesture.get_current_event_state()
        if state is None:
            state = 0
        if button == 2:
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
        if self.__new_tab or gesture.get_current_button() == 3:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def __on_click_released(self, gesture, n_press, x, y):
        """
            Open a foreground tab, or the row menu on button 3.
            Plain button 1 is not handled here.
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
        """
        if gesture.get_current_button() == 3:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            if self.__dialog is not None:
                self.__dialog.show_row_menu(self, x, y)
            return
        new_tab = self.__new_tab or self.__opens_new_tab(gesture)
        self.__new_tab = False
        if not new_tab:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        button = gesture.get_current_button()
        # open_link(row, 1) is the current tab. Ctrl+click is still
        # button 1, so pass 2 to take the new-tab path once.
        self.__on_click(self, button if button != 1 else 2)

    def __on_drag_prepare(self, source, x, y):
        """
            Offer this bookmark id as drag data
            @param source as Gtk.DragSource
            @param x as float
            @param y as float
            @return Gdk.ContentProvider
        """
        return Gdk.ContentProvider.new_for_value("%s" % self.bookmark_id)

    def __on_drop(self, target, value, x, y):
        """
            Move into this folder, or reorder a link beside this one
            @param target as Gtk.DropTarget
            @param value as GValue or str
            @param x as float
            @param y as float
            @return bool
        """
        text = _drop_text(value)
        if self.__dialog is None or not text:
            return False
        if self.kind == "folder":
            guid = App().bookmarks.get_guid(self.bookmark_id)
            return bool(self.__dialog.move_dropped(text, guid))
        return bool(self.__dialog._drop_on_link(text, self.bookmark_id))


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
        # Room for the title between the buttons
        self.dialog.set_content_width(860)
        self.dialog.set_content_height(560)
        self.sidebar = Gtk.ListBox.new()
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.connect("row-selected", self._on_sidebar_selected)
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_child(self.sidebar)
        side_scroll.set_min_content_width(200)
        self.bookmark_list = Gtk.ListBox.new()
        # A click selects, so Edit and Delete have a row. A double-click
        # or Enter opens it (GTK4 activates on one click by default).
        self.bookmark_list.set_activate_on_single_click(False)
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
        self.new_bookmark_button = Gtk.Button.new_with_mnemonic(
            _("New _bookmark"))
        self.new_folder_button = Gtk.Button.new_with_mnemonic(
            _("New _folder"))
        self.import_button = Gtk.Button.new_with_mnemonic(_("_Import"))
        self.export_button = Gtk.Button.new_with_mnemonic(_("_Export"))
        self.edit_button = Gtk.Button.new_with_mnemonic(_("_Edit"))
        self.delete_button = Gtk.Button.new_with_mnemonic(_("_Delete"))
        self.edit_button.set_sensitive(False)
        self.delete_button.set_sensitive(False)
        self.new_bookmark_button.connect("clicked",
                                         self._on_new_bookmark_clicked)
        self.new_folder_button.connect("clicked", self._on_new_folder_clicked)
        self.import_button.connect("clicked", self._on_import_clicked)
        self.export_button.connect("clicked", self._on_export_clicked)
        self.edit_button.connect("clicked", self._on_edit_clicked)
        self.delete_button.connect("clicked", self._on_delete_clicked)
        header.pack_start(self.new_bookmark_button)
        header.pack_start(self.new_folder_button)
        for button in (self.import_button, self.export_button,
                       self.edit_button, self.delete_button):
            header.pack_end(button)
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(header)
        toolbar.set_content(split)
        self.dialog.set_child(toolbar)
        actions = Gio.SimpleActionGroup.new()
        for name, callback in (("open-tab", self._on_menu_open_tab),
                               ("edit", self._on_menu_edit),
                               ("delete", self._on_menu_delete)):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new("x"))
            action.connect("activate", callback)
            actions.add_action(action)
        self.dialog.insert_action_group("library", actions)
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
            # Folder rows are not links. All bookmarks never builds them.
            if getattr(row, "kind", "link") == "link":
                uris.append(row.uri)
            i += 1
            row = self.bookmark_list.get_row_at_index(i)
        return uris

    def open_link(self, row, button):
        """
            button 1 loads row.uri in the current tab and closes the dialog.
            button 2 opens a new foreground tab and leaves the dialog up.
            A double-click or Enter calls this once, from row-activated.
            Ctrl+click is passed as button 2 by the row gesture.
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

    def move_dropped(self, text, target_guid):
        """
            Move the dragged bookmark under target_guid and refresh.
            A folder dropped on itself is refused.
            @param text as str
            @param target_guid as str
            @return bool
        """
        try:
            bookmark_id = int(text)
        except (TypeError, ValueError):
            return False
        bookmarks = App().bookmarks
        moved = bookmarks.can_move(bookmark_id, target_guid)
        if moved:
            moved = bookmarks.move_bookmark(bookmark_id, target_guid)
        self.reload()
        return moved

    def reorder_dropped(self, parent_guid, ordered_ids):
        """
            Store this child order and refresh the library
            @param parent_guid as str
            @param ordered_ids as [int]
        """
        App().bookmarks.reorder_children(parent_guid, ordered_ids)
        self.reload()

#######################
# PRIVATE             #
#######################
    def _drop_on_link(self, text, target_id):
        """
            Same-folder drop onto a link: reorder, do not change parent.
            The dragged id moves to the target's index among link rows.
            @param text as str
            @param target_id as int
            @return bool
        """
        try:
            dragged_id = int(text)
        except (TypeError, ValueError):
            return False
        bookmarks = App().bookmarks
        parent = bookmarks.get_parent_guid(dragged_id)
        if parent != bookmarks.get_parent_guid(target_id):
            return False
        folders, links = bookmarks.list_children(parent)
        folder_ids = [bookmark_id for bookmark_id, unused_uri, unused_title
                      in folders]
        link_ids = [bookmark_id for bookmark_id, unused_uri, unused_title
                    in links]
        if target_id not in link_ids:
            return False
        target_index = link_ids.index(target_id)
        child_ids = folder_ids + link_ids
        if dragged_id not in child_ids:
            return False
        child_ids.remove(dragged_id)
        # Link index, counted after the folders that stay in front.
        # A dragged folder uses the link index on the whole child list.
        if dragged_id in link_ids:
            target_index += len(folder_ids)
        if target_index > len(child_ids):
            target_index = len(child_ids)
        child_ids.insert(target_index, dragged_id)
        self.reorder_dropped(parent, child_ids)
        return True

    def _fill_sidebar(self):
        """
            All bookmarks, the folder tree, then a separator and every tag.
            The three roots are sidebar rows only: no bookmark is created
            just to show them.
        """
        self.sidebar.append(SidebarRow("all", _("All bookmarks")))
        seen = set()
        for guid, unused_title in FOLDER_ROOTS:
            self._append_folder(guid, self._root_title(guid), 0, seen)
        tags = App().bookmarks.get_all_tags()
        if tags:
            separator = Gtk.ListBoxRow()
            separator.set_selectable(False)
            separator.set_activatable(False)
            # Every sidebar row is read as .key, including this one.
            separator.key = None
            line = Gtk.Separator.new(Gtk.Orientation.HORIZONTAL)
            # Filling the row, the line is a grey box
            line.set_valign(Gtk.Align.CENTER)
            separator.set_child(line)
            self.sidebar.append(separator)
        for (tag_id, title) in tags:
            self.sidebar.append(SidebarRow(("tag", tag_id), title))
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

    def _root_title(self, guid):
        """
            Translated display name for a root guid. Stored parent_name
            stays English.
            @param guid as str
            @return str
        """
        if guid == "menu":
            return _("Bookmarks Menu")
        if guid == "toolbar":
            return _("Bookmarks Toolbar")
        if guid == "unfiled":
            return _("Other Bookmarks")
        return guid

    def _append_folder(self, guid, title, depth, seen):
        """
            One folder row, then its child folders, depth first
            @param guid as str
            @param title as str
            @param depth as int
            @param seen as set
        """
        if not guid or guid in seen:
            return
        seen.add(guid)
        self.sidebar.append(SidebarRow(("folder", guid), title, depth, self))
        folders, unused_links = App().bookmarks.list_children(guid)
        for bookmark_id, uri, child_title in folders:
            child = App().bookmarks.get_guid(bookmark_id)
            self._append_folder(child, child_title, depth + 1, seen)

    def _links_for(self, key):
        """
            Rows for a sidebar key. All bookmarks is links only.
            A folder lists its subfolders first, then its links.
            @param key as str or (str, str or int)
            @return [(id, uri, title)] or [(id, uri, title, kind)]
        """
        db = App().bookmarks
        if key == "all":
            rows = []
            for (bookmark_id, uri, title) in db.get_bookmarks(None):
                if uri == db.get_guid(bookmark_id):
                    continue
                rows.append((bookmark_id, uri, title))
            return rows
        if isinstance(key, tuple) and key[0] == "folder":
            folders, links = db.list_children(key[1])
            rows = []
            for bookmark_id, uri, title in folders:
                rows.append((bookmark_id, "", title, "folder"))
            rows.extend(links)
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
            @param rows as [(id, uri, title)] or [(id, uri, title, kind)]
        """
        while (child := self.bookmark_list.get_row_at_index(0)) is not None:
            self.bookmark_list.remove(child)
        link_count = 0
        for item in rows:
            if len(item) == 4:
                bookmark_id, uri, title, kind = item
            else:
                bookmark_id, uri, title = item
                kind = "link"
            if kind == "link":
                link_count += 1
            self.bookmark_list.append(
                LinkRow(bookmark_id, uri, title, self.open_link, kind, self))
        self.count_label.set_text(_("%s bookmarks") % link_count)
        self.empty_label.set_visible(len(rows) == 0)
        self.bookmark_list.set_visible(len(rows) != 0)
        self._update_actions(self.bookmark_list.get_selected_row())

    def _on_sidebar_selected(self, box, row):
        """
            Show the selected section, unless a search is active.
            Leave the editor so the list (and this selection) is visible.
            @param box as Gtk.ListBox
            @param row as SidebarRow or None
        """
        if row is None:
            return
        self._show_bookmarks_page()
        if self.search_entry.get_text():
            return
        key = getattr(row, "key", None)
        if key is None:
            return
        self._show_rows(self._links_for(key))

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
            A folder selects its sidebar row. A link loads in this tab.
            @param box as Gtk.ListBox
            @param row as LinkRow
        """
        if getattr(row, "kind", "link") == "folder":
            guid = App().bookmarks.get_guid(row.bookmark_id)
            self._select_sidebar_key(("folder", guid))
            return
        self.open_link(row, 1)

    def _on_bookmark_selected(self, box, row):
        """
            Edit applies to a link. Delete applies to a link, a
            non-root folder row, or the open sidebar folder.
            @param box as Gtk.ListBox
            @param row as Gtk.ListBoxRow or None
        """
        self._update_actions(row)

    def _delete_target(self, row):
        """
            What Delete removes. A selected link wins. A selected
            non-root folder row wins. Otherwise the sidebar folder,
            when its key is ("folder", guid) and guid is not a root.
            All, tags, and the three roots are not deletable.
            @param row as LinkRow or None
            @return (bookmark id, "link" or "folder") or (None, None)
        """
        if isinstance(row, LinkRow) and row.kind == "link":
            return row.bookmark_id, "link"
        if isinstance(row, LinkRow) and row.kind == "folder":
            guid = App().bookmarks.get_guid(row.bookmark_id)
            if guid not in ("menu", "toolbar", "unfiled"):
                return row.bookmark_id, "folder"
        side = self.sidebar.get_selected_row()
        key = getattr(side, "key", None) if side is not None else None
        if (isinstance(key, tuple) and len(key) == 2 and
                key[0] == "folder" and
                key[1] not in ("menu", "toolbar", "unfiled")):
            bookmark_id = App().bookmarks.get_id_by_guid(key[1])
            if bookmark_id:
                return bookmark_id, "folder"
        return None, None

    def _update_actions(self, row):
        """
            Edit follows a selected link. Delete follows _delete_target.
            Opening a folder clears the list selection; Delete stays
            on for that sidebar folder, and stays off for a root.
            @param row as LinkRow or None
        """
        kind = self._delete_target(row)[1]
        self.edit_button.set_sensitive(kind == "link")
        self.delete_button.set_sensitive(kind is not None)

    def _selected_parent_guid(self):
        """
            Folder to file into. All bookmarks and tags use unfiled.
            @return str
        """
        row = self.sidebar.get_selected_row()
        key = getattr(row, "key", None) if row is not None else None
        if isinstance(key, tuple) and key[0] == "folder":
            return key[1]
        return "unfiled"

    def _select_sidebar_key(self, key):
        """
            Select the sidebar row for key
            @param key as str or tuple
            @return SidebarRow or None
        """
        row = self.sidebar.get_row_at_index(0)
        while row is not None:
            if getattr(row, "key", None) == key:
                self.sidebar.select_row(row)
                return row
            row = row.get_next_sibling()
        return None

    def _show_bookmarks_page(self):
        """
            Leave the editor without rebuilding the sidebar from its
            unmap handler. The caller updates the list.
        """
        if self.stack.get_visible_child() is self._bookmarks_page:
            return
        visible = self.stack.get_visible_child()
        # A colliding address keeps the editor up, error style and all.
        if visible is not None and hasattr(visible, "commit"):
            if not visible.commit():
                return
        if visible is not None:
            try:
                visible.disconnect_by_func(self._on_editor_unmapped)
            except TypeError:
                pass
        self.stack.set_visible_child(self._bookmarks_page)
        self._discard_editors()

    def _on_new_bookmark_clicked(self, button):
        """
            Add a bookmark in the selected folder, or open the row that
            already uses this address, and show the editor
            @param button as Gtk.Button
        """
        self._show_bookmarks_page()
        parent = self._selected_parent_guid()
        bookmark_id = App().bookmarks.get_exact_id("https://")
        if bookmark_id is None:
            bookmark_id = App().bookmarks.add(
                _("New bookmark"), "https://", None, [])
        App().bookmarks.move_bookmark(bookmark_id, parent)
        self._open_editor(bookmark_id)

    def _on_new_folder_clicked(self, button):
        """
            Add a folder under the selection and rename it in place
            @param button as Gtk.Button
        """
        self._show_bookmarks_page()
        parent = self._selected_parent_guid()
        bookmark_id = App().bookmarks.add_folder(_("New folder"), parent)
        guid = App().bookmarks.get_guid(bookmark_id)
        # Insert the row. Reloading the sidebar would drop the row
        # objects the caller is still holding.
        row = self._insert_folder_row(guid, _("New folder"), parent)
        if row is not None:
            self.sidebar.select_row(row)
            self._begin_folder_rename(row, bookmark_id)

    def _insert_folder_row(self, guid, title, parent_guid):
        """
            Add a folder sidebar row under parent_guid, after that
            folder's current children
            @param guid as str
            @param title as str
            @param parent_guid as str
            @return SidebarRow or None
        """
        parent_row = None
        row = self.sidebar.get_row_at_index(0)
        while row is not None:
            if getattr(row, "key", None) == ("folder", parent_guid):
                parent_row = row
                break
            row = row.get_next_sibling()
        if parent_row is None:
            self.reload()
            return self._select_sidebar_key(("folder", guid))
        parent_depth = getattr(parent_row, "depth", 0)
        nxt = parent_row.get_next_sibling()
        while nxt is not None and getattr(nxt, "depth", 0) > parent_depth:
            nxt = nxt.get_next_sibling()
        new_row = SidebarRow(("folder", guid), title, parent_depth + 1, self)
        if nxt is None:
            self.sidebar.append(new_row)
            return new_row
        index = 0
        cursor = self.sidebar.get_row_at_index(0)
        while cursor is not None and cursor is not nxt:
            index += 1
            cursor = cursor.get_next_sibling()
        self.sidebar.insert(new_row, index)
        return new_row

    def _begin_folder_rename(self, row, bookmark_id):
        """
            Replace the sidebar label with an entry, text selected
            @param row as SidebarRow
            @param bookmark_id as int
        """
        title = App().bookmarks.get_title(bookmark_id)
        entry = Gtk.Entry.new()
        entry.set_text(title)
        entry.set_hexpand(True)
        depth = getattr(row, "depth", 0)
        entry.set_margin_start(6 + 12 * depth)
        entry.set_margin_end(6)
        entry.set_margin_top(4)
        entry.set_margin_bottom(4)
        entry.connect("activate", self._on_folder_rename_activate,
                      row, bookmark_id)
        row.set_child(entry)
        # grab_focus() is true, so the idle callback must return false
        GLib.idle_add(self._focus_rename_entry, entry)

    def _focus_rename_entry(self, entry):
        """
            Focus the rename entry and select its text
            @param entry as Gtk.Entry
            @return False
        """
        if entry.get_parent() is None:
            return False
        entry.grab_focus()
        entry.select_region(0, -1)
        return False

    def _on_folder_rename_activate(self, entry, row, bookmark_id):
        """
            Store the folder title and show it as a label again
            @param entry as Gtk.Entry
            @param row as SidebarRow
            @param bookmark_id as int
        """
        title = entry.get_text()
        App().bookmarks.rename_folder(bookmark_id, title)
        if hasattr(row, "set_title"):
            row.set_title(title)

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
            Show the editor for the selected link
            @param button as Gtk.Button
        """
        row = self.bookmark_list.get_selected_row()
        if not isinstance(row, LinkRow) or row.kind != "link":
            return
        self._open_editor(row.bookmark_id)

    def _open_editor(self, bookmark_id):
        """
            Push the editor for bookmark_id. Its own unmap handler is
            connected first, so a save runs before the list is rebuilt.
            @param bookmark_id as int
        """
        from eolie.widget_bookmark_edit import BookmarkEditWidget
        self._show_bookmarks_page()
        self._discard_editors()
        editor = BookmarkEditWidget(bookmark_id, True)
        editor.show()
        editor.connect("unmap", self._on_editor_unmapped, bookmark_id)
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

    def show_row_menu(self, row, x, y):
        """
            Select a link row and show Open in New Tab, Edit and Delete
            @param row as LinkRow
            @param x as float
            @param y as float
            @return Gtk.PopoverMenu
        """
        self.bookmark_list.select_row(row)
        target = GLib.Variant.new_int64(row.bookmark_id)
        menu = Gio.Menu()
        for label, action in ((_("Open in _New Tab"), "library.open-tab"),
                              (_("_Edit"), "library.edit"),
                              (_("_Delete"), "library.delete")):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value(action, target)
            menu.append_item(item)
        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_parent(row)
        popover.set_has_arrow(False)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rect)
        popover.connect("closed", lambda p: GLib.idle_add(
            lambda: p.unparent() and False))
        popover.popup()
        return popover

    def _on_menu_open_tab(self, action, param):
        """
            Open the bookmark in a new foreground tab
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        uri = App().bookmarks.get_uri(param.get_int64())
        if uri:
            self._window.container.add_webview_for_uri(
                uri, LoadingType.FOREGROUND)

    def _on_menu_edit(self, action, param):
        """
            Show the editor for the bookmark
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        self._open_editor(param.get_int64())

    def _on_menu_delete(self, action, param):
        """
            Ask, then delete the bookmark
            @param action as Gio.SimpleAction
            @param param as GLib.Variant (int64 bookmark id)
        """
        self._confirm_delete_link(param.get_int64())

    def edit(self, bookmark_id):
        """
            Show the editor for bookmark_id
            @param bookmark_id as int
        """
        self._open_editor(bookmark_id)

    def _on_delete_clicked(self, button):
        """
            Ask, then delete the selected link or folder.
            With no deletable list row, that is the open sidebar folder.
            @param button as Gtk.Button
        """
        row = self.bookmark_list.get_selected_row()
        bookmark_id, kind = self._delete_target(row)
        if kind == "folder":
            self._confirm_delete_folder(bookmark_id)
            return
        if kind != "link":
            return
        self._confirm_delete_link(bookmark_id)

    def _confirm_delete_link(self, bookmark_id):
        """
            Ask before deleting a bookmark
            @param bookmark_id as int
        """
        title = App().bookmarks.get_title(bookmark_id) or \
            App().bookmarks.get_uri(bookmark_id) or ""
        self._present_alert(_("Delete bookmark?"), title,
                            self._on_delete_response, bookmark_id)

    def _confirm_delete_folder(self, bookmark_id):
        """
            Ask before moving the folder's bookmarks up and removing it
            @param bookmark_id as int
        """
        guid = App().bookmarks.get_guid(bookmark_id)
        if guid in ("menu", "toolbar", "unfiled"):
            return
        title = App().bookmarks.get_title(bookmark_id) or _("Folder")
        body = _("Bookmarks in \"%s\" move to the parent folder.") % title
        self._present_alert(_("Delete folder?"), body,
                            self._on_delete_folder_response, bookmark_id)

    def _present_alert(self, heading, body, callback, bookmark_id):
        """
            Confirm with Cancel and Delete
            @param heading as str
            @param body as str
            @param callback as function
            @param bookmark_id as int
        """
        alert = Adw.AlertDialog.new(heading, body)
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("delete", _("_Delete"))
        alert.set_response_appearance("delete",
                                      Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_close_response("cancel")
        alert.connect("response", callback, bookmark_id)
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
        BookmarksBar.refresh_all()
        alert.close()

    def _on_delete_folder_response(self, alert, response, bookmark_id):
        """
            Move the folder's children to its parent, then remove it
            @param alert as Adw.AlertDialog
            @param response as str
            @param bookmark_id as int
        """
        if response != "delete":
            return
        App().bookmarks.delete_folder(bookmark_id)
        self.reload()
        BookmarksBar.refresh_all()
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
            HTML or floccus XBEL. The choice stays on the button, which
            is still here when the file dialog opens.
            @param button as Gtk.Button
        """
        previous = getattr(self, "_export_popover", None)
        if previous is not None:
            previous.unparent()
            self._export_popover = None
        popover = Gtk.Popover.new()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for label, callback in (
                (_("HTML file"), self._on_export_html),
                (_("XBEL file"), self._on_export_xbel)):
            choice = Gtk.Button.new_with_label(label)
            choice.add_css_class("flat")
            choice.set_has_frame(False)
            choice.set_hexpand(True)
            choice.connect("clicked", callback)
            box.append(choice)
        popover.set_child(box)
        popover.set_parent(button)
        popover.connect("closed", self._on_export_popover_closed)
        self._export_popover = popover
        popover.popup()

    def _on_export_popover_closed(self, popover):
        """
            @param popover as Gtk.Popover
        """
        if popover.get_parent() is not None:
            popover.unparent()
        if getattr(self, "_export_popover", None) is popover:
            self._export_popover = None

    def _on_export_html(self, button):
        """
            Ask where to write bookmarks.html
            @param button as Gtk.Button
        """
        popover = getattr(self, "_export_popover", None)
        if popover is not None:
            popover.popdown()
        dialog = Gtk.FileDialog.new()
        dialog.set_initial_name("bookmarks.html")
        dialog.save(self._window, None, self._on_export_chosen)

    def _on_export_xbel(self, button):
        """
            Ask where to write bookmarks.xbel
            @param button as Gtk.Button
        """
        popover = getattr(self, "_export_popover", None)
        if popover is not None:
            popover.popdown()
        dialog = Gtk.FileDialog.new()
        dialog.set_initial_name("bookmarks.xbel")
        dialog.save(self._window, None, self._on_xbel_export_chosen)

    def _on_xbel_export_chosen(self, dialog, result):
        """
            Write the chosen XBEL file
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            chosen = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(),
                             Gtk.DialogError.DISMISSED):
                Logger.warning("BookmarksDialog::export: %s", e)
            return
        path = chosen.get_path() if chosen is not None else None
        if not path:
            return
        if not App().bookmarks.export_xbel(path):
            alert = Adw.AlertDialog.new(
                _("Could not write bookmarks"),
                _("If another program is updating that file, "
                  "try again in a few minutes."))
            alert.add_response("close", _("_Close"))
            alert.set_close_response("close")
            alert.present(self.dialog)

    def _on_export_chosen(self, dialog, result):
        """
            Write the chosen file. A failed save is logged; the library stays.
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            chosen = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(),
                             Gtk.DialogError.DISMISSED):
                Logger.warning("BookmarksDialog::export: %s", e)
            return
        path = chosen.get_path() if chosen is not None else None
        if not path:
            return
        try:
            self.export_to(path)
        except Exception as e:
            Logger.warning("BookmarksDialog::export: %s", e)
