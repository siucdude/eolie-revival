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

from gi.repository import Gtk

from eolie.define import App
from eolie.spaces import DEFAULT_SPACE, PALETTE


class SpaceBadge(Gtk.MenuButton):
    """
        Header-bar mark for the window's space. Hidden when only Default exists.
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.MenuButton.__init__(self)
        self.__window = window
        self.__color_class = None
        self.__label = Gtk.Label()
        self.set_child(self.__label)
        self.add_css_class("space-badge")
        self.set_valign(Gtk.Align.CENTER)
        self.update()
        App().spaces.connect("changed", self.__on_spaces_changed)
        App().spaces.connect("removed", self.__on_spaces_changed)

    def update(self):
        """
            Show the emoji or first letter, only when there is a choice of space
        """
        from eolie.menu_spaces import SpacesMenu
        self.set_visible(len(App().spaces.spaces) > 1)
        space = App().spaces.get(self.__window.space)
        if space is None:
            space = App().spaces.get(DEFAULT_SPACE)
        self.__label.set_text(
            space.emoji or (space.name[:1] if space.name else ""))
        if self.__color_class is not None:
            self.remove_css_class(self.__color_class)
        index = PALETTE.index(space.color) if space.color in PALETTE else 0
        self.__color_class = "space-c%d" % index
        self.add_css_class(self.__color_class)
        self.set_menu_model(SpacesMenu(self.__window))

    def __on_spaces_changed(self, manager, *args):
        """
            A space was added, edited or removed
        """
        self.update()
