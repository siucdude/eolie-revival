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

from gettext import gettext as _

from gi.repository import Adw, Gtk, GLib, WebKit, GObject, Pango

from eolie.define import App, MARGIN_SMALL
from eolie.logger import Logger
from eolie.spaces import DEFAULT_SPACE
from eolie.utils import get_resource_path, emit_signal


class Row(Gtk.ListBoxRow):
    """
        A row with a title and a checkbox
    """

    def __init__(self, item, manager):
        """
            Init Row
            @param item as WebKit.WebsiteData
            @param manager as WebKit.WebsiteDataManager
        """
        Gtk.ListBoxRow.__init__(self)
        self.__item = item
        self.__manager = manager
        label = Gtk.Label.new(item.get_name())
        label.show()
        label.set_halign(Gtk.Align.START)
        label.set_margin_start(MARGIN_SMALL)

        label.set_margin_end(MARGIN_SMALL)

        label.set_margin_top(MARGIN_SMALL)

        label.set_margin_bottom(MARGIN_SMALL)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        self.set_child(label)

    @property
    def item(self):
        """
            Get title
            @return WebKit.WebsiteData
        """
        return self.__item

    @property
    def manager(self):
        """
            The data manager that produced this row
            @return WebKit.WebsiteDataManager
        """
        return self.__manager


class ClearDataDialog(Gtk.Box):
    """
        A clear data dialog
        THANKS TO EPIPHANY DEVS FOR UI FILE!
    """

    __gsignals__ = {
        "destroy-me": (GObject.SignalFlags.RUN_FIRST, None, ())
    }

    def __init__(self):
        """
            Init widget
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.__search = ""
        self.__generation = 0
        self.__space_ids = []
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/DialogClearData.ui"))
        self.__search_bar = builder.get_object("search_bar")
        self.__remove_button = builder.get_object("remove_button")
        self.__listbox = builder.get_object("listbox")
        self.__listbox.set_sort_func(self.__sort_func)
        self.__listbox.set_filter_func(self.__filter_func)
        self.__listbox.connect("row-selected", self._on_row_selected)
        if self.__remove_button:
            self.__remove_button.connect("clicked", self._on_remove_clicked)
        back_button = builder.get_object("back_button")
        if back_button:
            back_button.connect("clicked", self._on_back_clicked)
        search_button = builder.get_object("search_button")
        if search_button:
            search_button.connect("toggled", self._on_search_toggled)
        search_entry = builder.get_object("search_entry")
        if search_entry:
            search_entry.connect("search-changed", self._on_search_changed)
        self.__combo = Adw.ComboRow()
        self.__combo.set_title(_("Space"))
        self.__model = Gtk.StringList()
        self.__combo.set_model(self.__model)
        self.__fill_chooser()
        widget = builder.get_object("widget")
        widget.get_first_child().prepend(self.__combo)
        self.__combo.connect("notify::selected", self.__on_space_selected)
        self.__reload()
        self.append(widget)

#######################
# PROTECTED           #
#######################
    def _on_back_clicked(self, button):
        """
            Ask to be destroyed
            @param button as Gtk.Button
        """
        emit_signal(self, "destroy-me")

    def _on_search_changed(self, entry):
        """
            Filter model
            @param entry as Gtk.SearchEntry
        """
        self.__search = entry.get_text()
        self.__listbox.invalidate_filter()

    def _on_remove_clicked(self, button):
        """
            Clear data
            @param button as Gtk.Button
        """
        rows = self.__listbox.get_selected_rows()
        # A WebsiteData belongs to the manager that fetched it.
        groups = []
        for row in rows:
            for manager, items in groups:
                if manager == row.manager:
                    items.append(row.item)
                    break
            else:
                groups.append((row.manager, [row.item]))
        for manager, items in groups:
            manager.remove(WebKit.WebsiteDataTypes.ALL, items, None)
        for row in rows:
            self.__listbox.remove(row)

    def _on_search_toggled(self, button):
        """
            Show entry
            @param button as Gtk.Button
        """
        self.__search_bar.set_search_mode(button.get_active())

    def _on_row_selected(self, listbox, row):
        """
            Update clear button state
            @param listbox as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        self.__remove_button.set_sensitive(
            len(listbox.get_selected_rows()) != 0)

#######################
# PRIVATE             #
#######################
    def __sort_func(self, rowa, rowb):
        """
            Sort listbox
            @param rowa as Row
            @param rowb as Row
            @return bool
        """
        return rowa.item.get_name() > rowb.item.get_name()

    def __filter_func(self, row):
        """
            Filter listbox
            @param row as Row
            @return bool
        """
        return row.item.get_name().find(self.__search) != -1

    def __fill_chooser(self):
        """
            List every space, then All spaces. Select the window's space.
        """
        window = App().active_window
        current = window.space if window is not None else DEFAULT_SPACE
        selected = 0
        for index, space in enumerate(App().spaces.spaces):
            self.__model.append(space.name)
            self.__space_ids.append(space.id)
            if space.id == current:
                selected = index
        self.__model.append(_("All spaces"))
        self.__space_ids.append(None)
        self.__combo.set_selected(selected)

    def __on_space_selected(self, combo, pspec):
        """
            Repopulate for the chosen space
            @param combo as Adw.ComboRow
            @param pspec as GParamSpec
        """
        self.__reload()

    def __reload(self):
        """
            Drop the list and fetch the chosen space, or every space
        """
        index = self.__combo.get_selected()
        if index >= len(self.__space_ids):
            return
        self.__generation += 1
        generation = self.__generation
        self.__clear_list()
        space_id = self.__space_ids[index]
        if space_id is None:
            space_ids = [space.id for space in App().spaces.spaces]
        else:
            space_ids = [space_id]
        for sid in space_ids:
            manager = App().spaces.network_session(
                sid).get_website_data_manager()
            manager.fetch(WebKit.WebsiteDataTypes.ALL, None,
                          lambda m, result, gen=generation:
                          self.__on_data_manager_fetch(m, result, gen))

    def __clear_list(self):
        """
            Remove every row
        """
        child = self.__listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.__listbox.remove(child)
            child = nxt

    def __add_items(self, items, generation, manager):
        """
            Add items to model. A fetch from the previous space stops here.
            @param items as [WebKit.WebsiteData]
            @param generation as int
            @param manager as WebKit.WebsiteDataManager
            @return bool
        """
        if generation != self.__generation or not items:
            return False
        item = items.pop(0)
        row = Row(item, manager)
        row.show()
        self.__listbox.append(row)
        GLib.idle_add(self.__add_items, items, generation, manager)
        return False

    def __on_data_manager_fetch(self, data_manager, result, generation):
        """
            Get fetch result
            @param data_manager as WebKit.WebsiteDataManager
            @param result as Gio.AsyncResult
            @param generation as int
        """
        try:
            items = data_manager.fetch_finish(result)
        except Exception as e:
            Logger.error("ClearDataDialog::__on_data_manager_fetch(): %s", e)
            return
        if generation != self.__generation:
            return
        self.__add_items(list(items), generation, data_manager)
