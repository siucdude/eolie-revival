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

from gi.repository import Gtk, GLib, Pango

from gettext import gettext as _
from locale import strcoll
from time import time

from eolie.database_bookmarks import FOLDER_ROOTS
from eolie.define import App
from eolie.toolbar_bookmarks import BookmarksBar
from eolie.utils import get_resource_path
from eolie.widget_bookmark_rating import BookmarkRatingWidget
from eolie.utils import remove_widget


class TagWidget(Gtk.FlowBoxChild):
    """
        Tag widget with some visual effects
    """

    def __init__(self, title, bookmark_id):
        """
            Init widget
            @param title as str
            @param bookmark_id as int
        """
        Gtk.FlowBoxChild.__init__(self)
        self.__bookmark_id = bookmark_id
        self.__title = title
        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        grid.show()
        grid.add_css_class("linked")
        self.__entry = Gtk.Entry()
        self.__entry.add_css_class("tag")
        self.__entry.show()
        self.__entry.set_text(title)
        self.__button = Gtk.Button.new_from_icon_name("window-close-symbolic")
        self.__button.show()
        self.__button.add_css_class("tag")
        grid.append(self.__entry)
        grid.append(self.__button)
        self.set_child(grid)
        self.__entry.connect("changed", self.__on_entry_changed)
        self.__button.connect("clicked", self.__on_button_clicked)

    @property
    def label(self):
        """
            Get label
            @return str
        """
        return self.__entry.get_text()

#######################
# PRIVATE             #
#######################
    def __on_button_clicked(self, button):
        """
            Save/Remove tag
            @param button as Gtk.Button
        """
        if button.has_css_class("suggested-action"):
            title = self.__entry.get_text()
            App().bookmarks.rename_tag(self.__title, title)
            self.__entry.set_text(title)
            self.__title = title
            self.__on_entry_changed(self.__entry)
        else:
            tag_title = self.__entry.get_text()
            tag_id = App().bookmarks.get_tag_id(tag_title)
            if tag_id is not None:
                App().bookmarks.del_tag_from(tag_id, self.__bookmark_id)
            App().bookmarks.clean_tags()
            remove_widget(self)

    def __on_entry_changed(self, entry):
        """
            Update button state
            @param entry as Gtk.Entry
        """
        self.__button.set_sensitive(True)
        title = entry.get_text()
        tag_id = App().bookmarks.get_tag_id(title)
        if title == self.__title:
            self.__button.remove_css_class("suggested-action")
            self.__button.set_icon_name("window-close-symbolic")
        elif tag_id is not None or not title:
            self.__button.set_sensitive(False)
            self.__button.set_icon_name("dialog-error-symbolic")
        else:
            self.__button.add_css_class("suggested-action")
            self.__button.set_icon_name("object-select-symbolic")


class BookmarkEditWidget(Gtk.Box):
    """
        Widget allowing to edit a bookmark
    """

    def __init__(self, bookmark_id, back_enabled=True):
        """
            Init widget
            @param bookmark id as int
            @param enable back button as bool
        """
        Gtk.Box.__init__(self)
        self.__bookmark_id = bookmark_id
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/BookmarkEdit.ui"))
        self.__flowbox = builder.get_object("flowbox")
        self.__flowbox.set_sort_func(self.__sort_tags)
        self.__title_entry = builder.get_object("title_entry")
        self.__uri_entry = builder.get_object("uri_entry")
        self.__title_entry.set_text(App().bookmarks.get_title(bookmark_id))
        self.__uri_entry.set_text(App().bookmarks.get_uri(bookmark_id))
        builder.get_object("startup_button").set_active(
            App().bookmarks.get_startup(bookmark_id))
        self.__new_tag_entry = builder.get_object("new_tag_entry")
        # Existing tags matching the typed text (GTK3: EntryCompletion,
        # deprecated in GTK4)
        self.__all_tags = [title for (tag_id, title)
                           in App().bookmarks.get_all_tags()]
        self.__suggestions = Gtk.ListBox.new()
        self.__suggestions.add_css_class("navigation-sidebar")
        self.__suggestions.connect("row-activated",
                                   self.__on_suggestion_activated)
        self.__suggestions_popover = Gtk.Popover.new()
        # Shown while typing: must not take the keyboard from the entry
        self.__suggestions_popover.set_autohide(False)
        self.__suggestions_popover.set_has_arrow(False)
        self.__suggestions_popover.set_position(Gtk.PositionType.BOTTOM)
        self.__suggestions_popover.set_child(self.__suggestions)
        self.__suggestions_popover.set_parent(self.__new_tag_entry)
        self.__new_tag_entry.connect(
            "destroy", lambda e: self.__suggestions_popover.unparent())
        self.__new_tag_entry.connect("changed", self.__on_new_tag_changed)

        for title in App().bookmarks.get_tags(bookmark_id):
            tag = TagWidget(title, bookmark_id)
            tag.show()
            self.__flowbox.append(tag)
        if not back_enabled:
            builder.get_object("back_button").hide()
        bookmark_rating = BookmarkRatingWidget(bookmark_id)
        bookmark_rating.show()
        grid = builder.get_object("bookmark_grid")
        grid.attach(bookmark_rating, 2, 1, 1, 1)
        # Folder sits on the address row's line. The startup check moves
        # down so the two do not share a cell.
        startup = builder.get_object("startup_button")
        grid.remove(startup)
        self.__add_folder_chooser(grid)
        grid.attach(startup, 0, 4, 3, 1)
        self.append(builder.get_object("widget"))
        # Connect signals manually (GTK4: builder.connect_signals removed)
        back_button = builder.get_object("back_button")
        self.back_button = back_button
        if back_button:
            back_button.connect("clicked", self._on_back_clicked)
        self.__new_tag_entry.connect("activate", self._on_new_tag_entry_activate)
        self.__new_tag_entry.connect("icon-press", self._on_new_tag_entry_activate)
        self.__title_entry.connect("changed", self._on_entry_changed)
        self.__uri_entry.connect("changed", self._on_entry_changed)
        self.__uri_entry.connect("notify::has-focus", self.__on_uri_focus)
        del_button = builder.get_object("del_button")
        if del_button:
            del_button.connect("clicked", self._on_del_clicked)
        startup_button = builder.get_object("startup_button")
        if startup_button:
            startup_button.connect("toggled", self._on_load_at_startup_toggled)
        self.connect("unmap", self.__on_unmap)
        self.__updated = False

#######################
# PROTECTED           #
#######################
    def commit(self):
        """
            Save the title. Save the address unless another bookmark
            already has it. A collision keeps the previous address and
            marks the field while this editor is still on screen.
            @return bool, False when the address collides
        """
        if not self.__updated:
            return True
        App().bookmarks.set_title(self.__bookmark_id,
                                  self.__title_entry.get_text())
        uri = self.__uri_entry.get_text().strip()
        if not App().bookmarks.set_uri(self.__bookmark_id, uri):
            self.__uri_entry.add_css_class("error")
            self.__uri_entry.set_tooltip_text(
                _("A bookmark with this address already exists"))
            return False
        self.__uri_entry.remove_css_class("error")
        self.__uri_entry.set_tooltip_text("")
        App().bookmarks.clean_tags()
        self.__updated = False
        return True

    def _on_back_clicked(self, button):
        """
            Return to the list. A colliding address stays on this page.
            @param button as Gtk.Button
        """
        if not self.commit():
            return
        # hide() may return true, and idle_add would then repeat
        GLib.idle_add(lambda: self.hide() and False)
        GLib.timeout_add(2000, remove_widget, self)

    def _on_del_clicked(self, button):
        """
            Remove item
            @param button as Gtk.Button
        """
        self.disconnect_by_func(self.__on_unmap)
        App().bookmarks.remove(self.__bookmark_id)
        BookmarksBar.refresh_all()
        # A stack page (library, address bar list) goes back to the list.
        # The star's popover closes: GTK4 puts its child in a
        # GtkPopoverContent, not directly in the Gtk.Popover.
        parent = self.get_parent()
        if isinstance(parent, Gtk.Stack):
            parent.set_visible_child_name("bookmarks")
        else:
            popover = self.get_ancestor(Gtk.Popover)
            if popover is not None:
                popover.popdown()

    def _on_new_tag_entry_activate(self, entry, ignore1=None, ignore2=None):
        """
            Add new tag
            @param entry as Gtk.Entry
        """
        self.__suggestions_popover.popdown()
        tag_title = self.__new_tag_entry.get_text()
        if not tag_title:
            return
        if tag_title not in self.__all_tags:
            self.__all_tags.append(tag_title)
        if not App().bookmarks.has_tag(self.__bookmark_id, tag_title):
            tag_id = App().bookmarks.get_tag_id(tag_title)
            if tag_id is None:
                tag_id = App().bookmarks.add_tag(tag_title)
            App().bookmarks.add_tag_to(tag_id, self.__bookmark_id)
            tag = TagWidget(tag_title, self.__bookmark_id)
            tag.show()
            self.__flowbox.append(tag)
        entry.set_text("")

    def __on_new_tag_changed(self, entry):
        """
            Suggest existing tags containing the text
            @param entry as Gtk.Entry
        """
        text = entry.get_text().strip().lower()
        while (row := self.__suggestions.get_row_at_index(0)) is not None:
            self.__suggestions.remove(row)
        matches = [t for t in self.__all_tags
                   if text and text in t.lower() and t.lower() != text][:8]
        for title in matches:
            label = Gtk.Label.new(title)
            label.set_halign(Gtk.Align.START)
            self.__suggestions.append(label)
        # Only typing changes the text to a partial match (we clear it or
        # set a whole tag), so no focus check
        if matches and entry.get_mapped():
            self.__suggestions_popover.popup()
        else:
            self.__suggestions_popover.popdown()

    def __on_suggestion_activated(self, listbox, row):
        """
            Use the chosen tag
            @param listbox as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        self.__suggestions_popover.popdown()
        self.__new_tag_entry.set_text(row.get_child().get_label())
        self.__new_tag_entry.grab_focus()
        self.__new_tag_entry.set_position(-1)

    def _on_entry_changed(self, entry):
        """
            Mark bookmark as updated
            @param entry as Gtk.Entry
        """
        self.__updated = True

    def _on_load_at_startup_toggled(self, button):
        """
            Set bookmark startup state
            @param button as Gtk.ToggleButton
        """
        App().bookmarks.set_startup(self.__bookmark_id, button.get_active())

#######################
# PRIVATE             #
#######################
    def __add_folder_chooser(self, grid):
        """
            Folder row under the address. The button unfolds the folder
            list inline: a Gtk.DropDown opens a second popup, and inside
            the star's popover COSMIC then stops closing that popover on
            a click outside. Picking a row moves the bookmark.
            @param grid as Gtk.Grid
        """
        labels, self._folder_guids, titles = self.__folder_choices()
        self.__folder_titles = dict(zip(self._folder_guids, titles))
        parent = App().bookmarks.get_parent_guid(self.__bookmark_id)
        if parent not in self._folder_guids:
            parent = "unfiled"
        self.__folder_guid = parent
        self.__folder_label = Gtk.Label.new(self.__folder_titles[parent])
        self.__folder_label.set_xalign(0)
        self.__folder_label.set_hexpand(True)
        self.__folder_label.set_ellipsize(Pango.EllipsizeMode.END)
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        content.append(self.__folder_label)
        content.append(Gtk.Image.new_from_icon_name("pan-down-symbolic"))
        self.folder_button = Gtk.ToggleButton()
        self.folder_button.set_child(content)
        self.folder_button.set_hexpand(True)
        self.folder_button.connect("toggled", self.__on_folder_toggled)
        self.folder_list = Gtk.ListBox()
        self.folder_list.add_css_class("navigation-sidebar")
        for label, guid in zip(labels, self._folder_guids):
            row = Gtk.ListBoxRow()
            row.guid = guid
            text = Gtk.Label.new(label)
            text.set_xalign(0)
            text.set_ellipsize(Pango.EllipsizeMode.END)
            row.set_child(text)
            self.folder_list.append(row)
            if guid == parent:
                self.folder_list.select_row(row)
        self.folder_list.connect("row-activated", self.__on_folder_activated)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_max_content_height(180)
        scrolled.set_child(self.folder_list)
        self.__folder_revealer = Gtk.Revealer()
        self.__folder_revealer.set_child(scrolled)
        label = Gtk.Label.new(_("Folder:"))
        label.set_halign(Gtk.Align.START)
        grid.attach(label, 0, 2, 1, 1)
        grid.attach(self.folder_button, 1, 2, 2, 1)
        grid.attach(self.__folder_revealer, 0, 3, 3, 1)

    @property
    def folder_guid(self):
        """
            Folder the bookmark is in
            @return str
        """
        return self.__folder_guid

    def __folder_choices(self):
        """
            Depth-first folder labels, the guids they stand for, and the
            plain titles. Depth 0 is a leading space. Each deeper level
            adds an em dash.
            @return ([str], [str], [str])
        """
        labels = []
        guids = []
        titles = []

        def walk(guid, title, depth, seen):
            if not guid or guid in seen:
                return
            seen.add(guid)
            labels.append(("\u2014" * depth) + " " + title)
            guids.append(guid)
            titles.append(title)
            folders, unused_links = App().bookmarks.list_children(guid)
            for bookmark_id, uri, child_title in folders:
                child = App().bookmarks.get_guid(bookmark_id)
                walk(child, child_title, depth + 1, seen)

        seen = set()
        for guid, unused_title in FOLDER_ROOTS:
            walk(guid, self.__root_title(guid), 0, seen)
        return labels, guids, titles

    def __root_title(self, guid):
        """
            Translated root name. Stored parent_name stays English.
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

    def __on_folder_toggled(self, button):
        """
            Unfold or fold the folder list
            @param button as Gtk.ToggleButton
        """
        self.__folder_revealer.set_reveal_child(button.get_active())

    def __on_folder_activated(self, listbox, row):
        """
            Move the bookmark into the chosen folder and fold the list
            @param listbox as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        if row.guid != self.__folder_guid and App().bookmarks.move_bookmark(
                self.__bookmark_id, row.guid):
            self.__folder_guid = row.guid
            self.__folder_label.set_text(self.__folder_titles[row.guid])
        self.folder_button.set_active(False)

    def __sort_tags(self, child1, child2):
        """
            Sort tags
            @param child1 as TagWidget
            @param child2 as TagWidget
        """
        return strcoll(child1.label, child2.label)

    def __on_uri_focus(self, entry, pspec):
        """
            Show a colliding address while the field is still visible.
            Leaving the field is what a click on Back does first.
            @param entry as Gtk.Entry
            @param pspec as GParamSpec
        """
        if entry.has_focus():
            return
        self.commit()

    def __on_unmap(self, widget):
        """
            Save uri and title. Back and the library sidebar already
            refused to leave when the address collides, so this is the
            path that still runs when the popover or the dialog closes.
            @param widget as Gtk.Widget
        """
        self.__suggestions_popover.popdown()
        self.commit()
        BookmarksBar.refresh_all()
