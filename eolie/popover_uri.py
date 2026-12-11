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

from gi.repository import Gtk, GLib, Gio, Graphene

from gettext import gettext as _
from time import mktime, time
from datetime import datetime
from locale import strcoll
from urllib.parse import urlparse

from eolie.helper_task import TaskHelper
from eolie.define import App, Type, TimeSpan, TimeSpanValues
from eolie.utils import get_resource_path
from eolie.popover_uri_row import Row
from eolie.popover_uri_events import UriPopoverEvents
from eolie.popover_uri_content import UriPopoverContent
from eolie.popover_uri_suggestions import UriPopoverSuggestions
from eolie.popover_uri_webviews import UriPopoverWebviews
from eolie.popover_uri_input import Input


class UriPopover(Gtk.Popover, UriPopoverEvents, UriPopoverContent,
                 UriPopoverSuggestions, UriPopoverWebviews):
    """
        Show user bookmarks or search
    """

    def __init__(self, window):
        """
            Init popover
            @param window as Window
        """
        Gtk.Popover.__init__(self)
        # GTK3 upstream: set_modal(False). With GTK4's default autohide the
        # popover grabs keyboard focus when it opens on the first typed key,
        # so the address bar stops taking input. The entry forwards
        # navigation keys to us; clicks on the page close us
        # (Window.close_popovers).
        self.set_autohide(False)
        UriPopoverEvents.__init__(self)
        UriPopoverContent.__init__(self)
        UriPopoverSuggestions.__init__(self)
        UriPopoverWebviews.__init__(self)
        self.__cancellable = Gio.Cancellable.new()
        self._task_helper = TaskHelper()
        window.register(self, False)
        self._window = window
        self.get_style_context().add_class("box-shadow")
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/PopoverUri.ui"))
        self.__scrolled_bookmarks = builder.get_object("scrolled_bookmarks")
        self.__infobar = builder.get_object("infobar")
        self.__infobar_content = builder.get_object("infobar_content_area")
        self.__infobar_action = builder.get_object("infobar_action_area")
        self.__infobar_confirm = Gtk.Button()
        self.__infobar_confirm.show()
        self.__infobar_confirm.connect("clicked", self.__on_infobar_confirm_clicked)
        self.__infobar_select_ids = []
        self.__infobar_select_model = Gtk.StringList.new([])
        self.__infobar_select = Gtk.DropDown.new(self.__infobar_select_model, None)
        self.__infobar_select.show()
        self.__infobar_content.append(self.__infobar_select)
        self.__infobar_action.append(self.__infobar_confirm)
        cancel_button = Gtk.Button.new_with_label(_("Cancel"))
        cancel_button.show()
        cancel_button.connect("clicked", self.__on_infobar_cancel_clicked)
        self.__infobar_action.append(cancel_button)
        self._history_box = builder.get_object("history_box")
        self._history_box.bind_model(self._history_model,
                                     self.__on_item_create)
        self._search_box = builder.get_object("search_box")
        self._stack = builder.get_object("stack")
        self.__tags = builder.get_object("tags")
        self._tags_box = builder.get_object("tags_box")
        self._tags_box.set_sort_func(self.__sort_tags)
        self._remove_button = builder.get_object("remove_button")
        self._bookmarks_count = builder.get_object("count")
        self._bookmarks_box = builder.get_object("bookmarks_box")
        self._bookmarks_box.bind_model(self._bookmarks_model,
                                       self.__on_item_create)
        self._calendar = builder.get_object("calendar")
        self.set_child(builder.get_object("widget"))
        # Connect signals manually (GTK4: builder.connect_signals removed)
        self._bookmarks_box.connect("row-selected", self._on_row_selected)
        self._bookmarks_box.connect("selected-rows-changed",
                                    self._on_selected_rows_changed)
        self._tags_box.connect("row-selected", self._on_row_selected)
        self._remove_button.connect("clicked", self._on_remove_button_clicked)
        import_button = builder.get_object("import_button")
        if import_button is not None:
            import_button.connect("clicked", self._on_import_button_clicked)
        self._search_box.connect("row-selected", self._on_row_selected)
        self._history_box.connect("row-selected", self._on_row_selected)
        self._calendar.connect("day-selected", self._on_day_selected)
        clear_history_button = builder.get_object("clear_history_button")
        if clear_history_button is not None:
            clear_history_button.connect("clicked", self._on_clear_history_clicked)
        # Use GtkStack visible-child notifications for page map events
        self._stack.connect("notify::visible-child",
                            self.__on_stack_visible_child_changed)
        self.connect("map", self.__on_map)
        self.connect("unmap", self.__on_unmap)

    def popup(self, child):
        """
            Popup popover and wanted child
            @param child as str
        """
        if not self.get_visible():
            self.__update_size()
        Gtk.Popover.popup(self)
        # Add a new view for importing bookmarks
        if child == "bookmarks" and App().bookmarks.is_empty():
            grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            image = Gtk.Image.new_from_icon_name("bookmark-new-symbolic")
            grid.append(image)
            button = Gtk.Button.new_with_label(_("Import bookmarks"))
            button.connect("clicked", self._on_import_button_clicked)
            grid.append(button)
            grid.set_property("valign", Gtk.Align.CENTER)
            grid.set_property("halign", Gtk.Align.CENTER)
            grid.show()
            self._stack.add_named(grid, None)
            self._stack.set_visible_child(grid)
        else:
            GLib.idle_add(self._stack.set_visible_child_name, child)

    def set_search_text(self, value):
        """
            Set search model
            @param value as str
        """
        self.__cancellable.cancel()
        self.__cancellable = Gio.Cancellable.new()
        child = self._search_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self._search_box.remove(child)
            child = next_child
        self.search_value(value, self.__cancellable)
        self.add_suggestions(value, self.__cancellable)
        self.add_webviews(value, self.__cancellable)
        self._stack.set_visible_child_name("search")

    @property
    def input(self):
        """
            Get input type
            @return Input
        """
        return self._input

#######################
# PROTECTED           #
#######################
    def _get_current_box(self):
        """
            Get current box
            @return Gtk.ListBox
        """
        name = self._stack.get_visible_child_name()
        box = None
        if name == "bookmarks":
            box = self._bookmarks_box
        elif name == "history":
            box = self._history_box
        elif name == "search":
            box = self._search_box
        return box

    def _get_current_input_box(self):
        """
            Get current box with input
            @return Gtk.ListBox
        """
        box = None
        if self._input == Input.SEARCH:
            box = self._search_box
        elif self._input == Input.TAGS:
            box = self._tags_box
        elif self._input == Input.BOOKMARKS:
            box = self._bookmarks_box
        return box

    def _on_import_button_clicked(self, button):
        """
            Sync with Firefox Sync
            @param button as Gtk.Button
        """
        self.hide()
        from eolie.dialog_import_bookmarks import ImportBookmarksDialog
        dialog = ImportBookmarksDialog(self._window)
        dialog.show()

    def _on_remove_button_clicked(self, button):
        """
            Remove bookmarks
            @param button as Gtk.Button
        """
        for row in self._bookmarks_box.get_selected_rows():
            item_id = row.item.get_property("id")
            if App().sync_worker is not None:
                guid = App().bookmarks.get_guid(item_id)
                App().sync_worker.remove_from_bookmarks(guid)
            App().bookmarks.remove(item_id)
            self._bookmarks_box.remove(row)
            self._remove_button.hide()
        App().bookmarks.clean_tags()

    def _on_selected_rows_changed(self, listbox):
        """
            Show delete button if needed
            @param listbox as Gtk.ListBox
        """
        self._remove_button.show()

    def _on_row_selected(self, listbox, row):
        """
            Scroll to row
            @param listbox as Gtk.ListBox
            @param row as Row
        """
        if row is None:
            return

        # Update titlebar
        if row.item.get_property("type") == Type.SUGGESTION:
            title = row.item.get_property("title")
            self._window.toolbar.title.entry.set_text_entry(title)
        else:
            uri = row.item.get_property("uri")
            if not uri:
                return
            parsed = urlparse(uri)
            if parsed.scheme not in ["http", "https", "file"]:
                uri = ""
            self._window.toolbar.title.entry.set_text_entry(uri)
        # Scroll to row
        scrolled = listbox.get_ancestor(Gtk.ScrolledWindow)
        if scrolled is None:
            return
        y = row.translate_coordinates(listbox, 0, 0)[1]
        adj = scrolled.get_vadjustment().get_value()
        if y + row.get_allocated_height() >\
                scrolled.get_allocated_height() + adj or\
                y - row.get_allocated_height() < 0 + adj:
            scrolled.get_vadjustment().set_value(y)

    def _on_search_map(self, widget):
        """
            Init search
            @param widget as Gtk.Widget
        """
        self._input = Input.NONE
        if self._search_box.get_first_child() is None:
            self.set_search_text("")

    def _on_history_map(self, widget):
        """
            Init search
            @param widget as Gtk.Widget
        """
        self._input = Input.NONE
        now = datetime.now()
        self._calendar.select_month(now.month - 1, now.year)
        self._calendar.select_day(now.day)

    def _on_close_map(self, widget):
        """
            Close popover
            @param widget as Gtk.Widget
        """
        self._window.close_popovers()

    def _on_bookmarks_map(self, widget):
        """
            Init bookmarks
            @param widget as Gtk.Widget/None
        """
        current = None
        row = self._tags_box.get_selected_row()
        if row is not None:
            current = row.item.get_property("id")
        self._input == Input.TAGS
        child = self._tags_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self._tags_box.remove(child)
            child = next_child
        static = [(Type.POPULARS,
                   # Translators: Plural
                   _("Popular")),
                  (Type.RECENTS,
                   # Translators: Plural
                   _("Recent")),
                  (Type.UNCLASSIFIED,
                   _("Unclassified"))]
        GLib.idle_add(self._add_tags,
                      static + App().bookmarks.get_all_tags(), current)

    def _on_day_selected(self, calendar):
        """
            Show history for day
            @param calendar as Gtk.Calendar
        """
        (year, month, day) = calendar.get_date()
        date = datetime(year, month + 1, day, 0, 0)
        atime = mktime(date.timetuple())
        result = App().history.get(atime)
        self._history_model.remove_all()
        GLib.idle_add(self._add_history_items, result, (year, month, day))
        self.__infobar.hide()

    def _on_clear_history_clicked(self, button):
        """
            Ask user for confirmation
            @param button as Gtk.Button
        """
        self.__infobar_confirm.set_label(button.get_label())
        items = [
            (TimeSpan.HOUR, _("From the past hour")),
            (TimeSpan.DAY, _("From the past day")),
            (TimeSpan.WEEK, _("From the past week")),
            (TimeSpan.FOUR_WEEK, _("From the past four weeks")),
            (TimeSpan.CUSTOM, _("From selected day")),
            (TimeSpan.FOREVER, _("From the beginning")),
        ]
        self.__infobar_select_ids = [item[0] for item in items]
        self.__infobar_select.set_model(
            Gtk.StringList.new([item[1] for item in items]))
        # Select HOUR (index 0) by default
        self.__infobar_select.set_selected(0)
        self.__infobar.show()

    def __on_infobar_confirm_clicked(self, button):
        """
            Handle confirm button click (replaces GtkInfoBar response_id=1)
            @param button as Gtk.Button
        """
        selected = self.__infobar_select.get_selected()
        active_id = self.__infobar_select_ids[selected] if selected < len(self.__infobar_select_ids) else TimeSpan.HOUR
        if active_id == TimeSpan.CUSTOM:
            (year, month, day) = self._calendar.get_date()
            date = "%02d/%02d/%s" % (day, month + 1, year)
            atime = mktime(
                datetime.strptime(date, "%d/%m/%Y").timetuple())
        else:
            atime = int(time() - TimeSpanValues[active_id] / 1000000)
        self._task_helper.run(self.__clear_history, atime)
        self.__infobar.hide()

    def __on_infobar_cancel_clicked(self, button):
        """
            Handle cancel button click (replaces GtkInfoBar response_id=2)
            @param button as Gtk.Button
        """
        self.__infobar.hide()

#######################
# PRIVATE             #
#######################
    def __clear_history(self, atime):
        """
            Clear history for wanted atime
            @param atime as double
            @thread safe
        """
        App().history.clear_from(atime)
        GLib.idle_add(self._on_day_selected, self._calendar)
        if App().sync_worker is not None:
            for history_id in App().history.get_empties():
                App().history.remove(history_id)

    def __sort_tags(self, row1, row2):
        """
            Sort tags
            @param row1 as Row
            @param row2 as Row
        """
        if row1.item.get_property("type") < 0:
            return False
        return strcoll(row1.item.get_property("title"),
                       row2.item.get_property("title"))

    def __update_size(self):
        """
            Size the popover to the window, before it maps
        """
        # Must run before popup(): resizing an already mapped Wayland popup
        # makes GDK unmap it, which GtkPopover reports as "closed" (the
        # address bar then cleared itself and dropped focus). Fit the
        # space below the address bar: GTK4 popovers are separate surfaces.
        width = min(800, self._window.get_width() - 20)
        below = self._window.get_height()
        parent = self.get_parent()
        if parent is not None:
            ok, point = parent.compute_point(
                self._window, Graphene.Point().init(0, parent.get_height()))
            if ok:
                below = self._window.get_height() - point.y
        height = int(max(150, min(700, below - 30)))
        self.set_size_request(width, height)
        self.__scrolled_bookmarks.set_size_request(int(width * 0.4), -1)

    def __on_map(self, widget):
        """
            Resize
            @param widget as Gtk.Widget
        """
        self._input = Input.NONE
        self._search_box.get_style_context().remove_class("kbd-input")
        self._bookmarks_box.get_style_context().remove_class("kbd-input")
        self._tags_box.get_style_context().remove_class("kbd-input")

    def __on_unmap(self, widget):
        """
            Switch to bookmarks
            @param widget as Gtk.Widget
        """
        self._stack.set_visible_child_name("bookmarks")
        self._bookmarks_model.remove_all()
        child = self._tags_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self._tags_box.remove(child)
            child = next_child
        child = self._search_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self._search_box.remove(child)
            child = next_child

    def __on_stack_visible_child_changed(self, stack, param):
        """
            Handle stack page changes (replaces UI map signals)
            @param stack as GtkStack
            @param param as GObject.ParamSpec
        """
        name = stack.get_visible_child_name()
        if name == "bookmarks":
            self._on_bookmarks_map(stack)
        elif name == "search":
            self._on_search_map(stack)
        elif name == "history":
            self._on_history_map(stack)

    def __on_row_edited(self, row):
        """
            Edit bookmark associated to row
            @param row as Row
        """
        from eolie.widget_bookmark_edit import BookmarkEditWidget
        widget = BookmarkEditWidget(row.item.get_property("id"))
        widget.show()
        self._stack.add_named(widget, None)
        self._stack.set_visible_child(widget)

    def __on_item_create(self, item):
        """
            Add child to box
            @param item as Item
        """
        child = Row(item, self._window)
        child.connect("edited", self.__on_row_edited)
        return child
