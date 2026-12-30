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

from gi.repository import GLib, Gtk

from gettext import gettext as _

from eolie.widget_space_switcher import SpaceSwitcher


class SpaceCard(Gtk.Box):
    """
        Space name, colour and page count, plus a new page in this space
    """
    __gtype_name__ = "EolieSpaceCard"

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.__window = window
        self.__compact = True
        self.add_css_class("space-card")
        self.set_hexpand(True)
        self.__switcher = SpaceSwitcher(window)
        self.__switcher.set_hexpand(True)
        self.__new_page = Gtk.Button.new_from_icon_name("list-add-symbolic")
        self.__new_page.add_css_class("flat")
        self.__new_page.add_css_class("space-new-page")
        self.__new_page.set_tooltip_text(_("New page"))
        self.__new_page.set_valign(Gtk.Align.CENTER)
        self.__new_page.set_halign(Gtk.Align.CENTER)
        image = self.__new_page.get_child()
        if image is not None:
            image.set_pixel_size(16)
        self.__new_page.connect("clicked", self.__on_new_page)
        self.append(self.__switcher)
        self.append(self.__new_page)
        self.set_compact(True)

    def do_measure(self, orientation, for_size):
        """
            The wide card puts the name beside the square. That line's
            minimum is wider than the 50 px rail, and the pane cannot
            shrink, so it would stay open. The name ellipsizes in
            whatever width the rail actually has.
            @param orientation as Gtk.Orientation
            @param for_size as int
            @return (int, int, int, int)
        """
        minimum, natural, minimum_baseline, natural_baseline = \
            Gtk.Box.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (0, natural, -1, -1)
        return (minimum, natural, minimum_baseline, natural_baseline)

    def set_compact(self, compact):
        """
            Square and "+" only, for the 50 px rail
            @param compact as bool
        """
        self.__compact = bool(compact)
        self.set_orientation(Gtk.Orientation.VERTICAL if self.__compact
                             else Gtk.Orientation.HORIZONTAL)
        self.__switcher.set_compact(self.__compact)

    def update(self):
        """
            Name and colour follow the window's space
        """
        self.__switcher.update()

    def set_count(self, count):
        """
            Pages in this window's space
            @param count as int
        """
        self.__switcher.set_count(count)

    @property
    def new_page_button(self):
        """
            "+" : a new page in this window's space
            @return Gtk.Button
        """
        return self.__new_page

#######################
# PRIVATE             #
#######################
    def __on_new_page(self, button):
        """
            Same as Ctrl+T: the start page, in the window's space
            @param button as Gtk.Button
        """
        self.__window.lookup_action("shortcut").activate(
            GLib.Variant("s", "new_page"))
