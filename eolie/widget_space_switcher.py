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

from gi.repository import Gtk, Pango

from gettext import gettext as _

from eolie.define import App
from eolie.spaces import DEFAULT_SPACE


class SpaceSwitcher(Gtk.MenuButton):
    """
        Sidebar button: emoji and name of the window's space
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.MenuButton.__init__(self)
        self.__window = window
        self.__compact = True
        self.__label = Gtk.Label()
        self.__label.set_xalign(0)
        self.__label.set_ellipsize(Pango.EllipsizeMode.END)
        self.set_child(self.__label)
        self.add_css_class("flat")
        self.set_hexpand(True)
        self.set_margin_start(4)
        self.set_margin_end(4)
        self.set_margin_top(4)
        self.set_margin_bottom(4)
        # A custom child hides the arrow. With one space this button is the
        # only create control, and a bare "D" does not look like a menu.
        self.set_always_show_arrow(True)
        self.update()
        App().spaces.connect("changed", self.__on_spaces_changed)
        App().spaces.connect("removed", self.__on_spaces_changed)

    def set_compact(self, compact):
        """
            Emoji or first letter only, for the narrow sidebar
            @param compact as bool
        """
        self.__compact = compact
        self.__label.set_width_chars(1 if compact else 10)
        self.update()

    def update(self):
        """
            Label and menu follow the window's space
        """
        from eolie.menu_spaces import SpacesMenu
        space = App().spaces.get(self.__window.space)
        if space is None:
            space = App().spaces.get(DEFAULT_SPACE)
        if self.__compact:
            text = space.emoji or (space.name[:1] if space.name else "")
        else:
            text = ((space.emoji + " ") if space.emoji else "") + space.name
        self.__label.set_text(text)
        self.set_tooltip_text(
            _("%s. Click to switch or create a space") % space.name)
        self.set_menu_model(SpacesMenu(self.__window))

    def __on_spaces_changed(self, manager, *args):
        """
            A space was added, edited or removed
        """
        self.update()
