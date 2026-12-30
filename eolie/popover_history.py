# Copyright (c) 2026 ExColo <hello@eolie.io>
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
from urllib.parse import urlparse

from eolie.define import App, LoadingType


class HistoryPopover(Gtk.Popover):
    """
        Newest pages, from this computer's history
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.Popover.__init__(self)
        self.__window = window
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        self.__list = Gtk.ListBox()
        self.__list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.__list.set_activate_on_single_click(False)
        self.__list.add_css_class("background")
        self.__empty = Gtk.Label(label=_("No history yet"))
        self.__empty.set_margin_top(6)
        self.__empty.set_margin_bottom(6)
        self.__all = Gtk.Button.new_with_label(_("All history"))
        self.__all.connect("clicked", self.__on_all_clicked)
        box.append(self.__list)
        box.append(self.__empty)
        box.append(self.__all)
        self.set_child(box)
        # Visible by default. Parenting it before the window has a
        # surface makes present() run with no popup.
        self.set_visible(False)

    def popup(self):
        """
            Show the ten newest addresses
        """
        self.__populate()
        parent = self.get_parent()
        # Realizing with no parent builds a popup surface from NULL and
        # the process dies in gdk_surface_set_widget().
        if parent is None or parent.get_root() is None:
            return
        Gtk.Popover.popup(self)

#######################
# PRIVATE             #
#######################
    def __populate(self):
        """
            Replace the rows from the last visit of each address
        """
        row = self.__list.get_first_child()
        while row is not None:
            nxt = row.get_next_sibling()
            self.__list.remove(row)
            row = nxt
        recent = App().history.get_recent(10)
        self.__empty.set_visible(not recent)
        self.__list.set_visible(bool(recent))
        for _history_id, title, uri in recent:
            self.__list.append(self.__row(title, uri))

    def __row(self, title, uri):
        """
            One address: title, site, left click and middle click
            @param title as str
            @param uri as str
            @return Gtk.ListBoxRow
        """
        row = Gtk.ListBoxRow()
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        text.set_margin_top(4)
        text.set_margin_bottom(4)
        text.set_margin_start(8)
        text.set_margin_end(8)
        name = Gtk.Label(label=title or uri)
        name.set_xalign(0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_max_width_chars(40)
        site = Gtk.Label(label=urlparse(uri).netloc)
        site.set_xalign(0)
        site.add_css_class("dim-label")
        site.set_ellipsize(Pango.EllipsizeMode.END)
        site.set_max_width_chars(40)
        text.append(name)
        text.append(site)
        row.set_child(text)
        left = Gtk.GestureClick()
        left.set_button(1)
        left.connect("released", self.__on_left, uri)
        row.add_controller(left)
        middle = Gtk.GestureClick()
        middle.set_button(2)
        middle.connect("released", self.__on_middle, uri)
        row.add_controller(middle)
        return row

    def __open(self, uri, new_tab):
        """
            Load an address here, or in a new tab
            @param uri as str
            @param new_tab as bool
        """
        self.popdown()
        if new_tab:
            self.__window.container.add_webview_for_uri(
                uri, LoadingType.FOREGROUND)
            return
        # load_uri leaves settings before the address changes. Loading
        # the view directly keeps settings open over the new page.
        self.__window.container.load_uri(uri)
        self.__window.container.set_expose(False)

    def __on_left(self, _gesture, _n_press, _x, _y, uri):
        """
            Open in the current tab
        """
        self.__open(uri, False)

    def __on_middle(self, _gesture, _n_press, _x, _y, uri):
        """
            Open in a new tab
        """
        self.__open(uri, True)

    def __on_all_clicked(self, _button):
        """
            The same history page as Ctrl+H
        """
        self.popdown()
        self.__window.lookup_action("shortcut").activate(
            GLib.Variant("s", "history"))
