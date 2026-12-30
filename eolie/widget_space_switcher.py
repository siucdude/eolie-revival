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

from gi.repository import Gtk, Pango

from gettext import gettext as _

from eolie.define import App
from eolie.sites_manager_child import EolieSiteName
from eolie.spaces import DEFAULT_SPACE, PALETTE


class SpaceSwitcher(Gtk.MenuButton):
    """
        Sidebar button: the space's square, name and page count
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.MenuButton.__init__(self)
        self.__window = window
        self.__compact = True
        self.__color_class = None
        self.__square = Gtk.Box()
        self.__square.add_css_class("space-square")
        # The 50 px rail has room for the square and the menu arrow, not
        # for a square that grows with a wide emoji.
        self.__square.set_size_request(24, 24)
        self.__square.set_halign(Gtk.Align.CENTER)
        self.__square.set_valign(Gtk.Align.CENTER)
        self.__letter = Gtk.Label()
        self.__letter.add_css_class("space-letter")
        self.__letter.set_halign(Gtk.Align.CENTER)
        self.__letter.set_valign(Gtk.Align.CENTER)
        self.__letter.set_width_chars(1)
        self.__letter.set_max_width_chars(1)
        self.__square.append(self.__letter)
        # EolieSiteName's minimum width is 0, so a long name does not
        # push the rail past 50 px.
        self.__label = EolieSiteName()
        self.__label.add_css_class("space-name")
        self.__label.set_xalign(0)
        self.__label.set_ellipsize(Pango.EllipsizeMode.END)
        self.__label.set_hexpand(True)
        self.__count = Gtk.Label()
        self.__count.add_css_class("space-count")
        self.__count.set_halign(Gtk.Align.END)
        self.__count.set_valign(Gtk.Align.CENTER)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.append(self.__square)
        box.append(self.__label)
        box.append(self.__count)
        self.set_child(box)
        self.add_css_class("flat")
        self.add_css_class("space-switcher")
        self.set_hexpand(True)
        # A custom child hides the arrow. With one space this button is the
        # only create control, and a bare letter does not look like a menu.
        self.set_always_show_arrow(True)
        self.update()
        App().spaces.connect("changed", self.__on_spaces_changed)
        App().spaces.connect("removed", self.__on_spaces_changed)

    def set_compact(self, compact):
        """
            Square only. The name and the count would widen the 50 px rail
            @param compact as bool
        """
        self.__compact = bool(compact)
        self.update()

    def set_count(self, count):
        """
            Pages in this window's space
            @param count as int
        """
        self.__count.set_text(str(count))

    def update(self):
        """
            Square, name and menu follow the window's space
        """
        from eolie.menu_spaces import SpacesMenu
        space = App().spaces.get(self.__window.space)
        if space is None:
            space = App().spaces.get(DEFAULT_SPACE)
        self.__letter.set_text(
            space.emoji or (space.name[:1] if space.name else ""))
        self.__label.set_text(
            ((space.emoji + " ") if space.emoji else "") + space.name)
        self.__label.set_visible(not self.__compact)
        self.__count.set_visible(not self.__compact)
        if self.__color_class is not None:
            self.__square.remove_css_class(self.__color_class)
        index = PALETTE.index(space.color) if space.color in PALETTE else 0
        self.__color_class = "space-c%d" % index
        self.__square.add_css_class(self.__color_class)
        self.set_tooltip_text(
            _("%s. Click to switch or create a space") % space.name)
        self.set_menu_model(SpacesMenu(self.__window))

    def __on_spaces_changed(self, manager, *args):
        """
            A space was added, edited or removed
        """
        self.update()
