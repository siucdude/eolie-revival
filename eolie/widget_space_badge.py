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

from eolie.define import App
from eolie.spaces import DEFAULT_SPACE, PALETTE


class SpaceBadge(Gtk.MenuButton):
    """
        Header-bar mark for the window's space. Shown only while the
        sidebar is hidden, and only when there is more than one space.
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.MenuButton.__init__(self)
        self.__window = window
        self.__color_class = None
        self.__sidebar = None
        self.__sidebar_signal = None
        self.__released = False
        self.__label = Gtk.Label()
        self.set_child(self.__label)
        self.add_css_class("space-badge")
        self.set_valign(Gtk.Align.CENTER)
        self.__space_signals = [
            App().spaces.connect("changed", self.__on_spaces_changed),
            App().spaces.connect("removed", self.__on_spaces_changed)]
        # The toolbar is built before the sites column. Fullscreen builds
        # its toolbar after, so the column is already there.
        self.__watch_sidebar()
        self.update()

    def release(self):
        """
            Drop handlers. A fullscreen toolbar is thrown away on the way
            out, and a handler would keep it.
        """
        self.__released = True
        for signal in self.__space_signals:
            App().spaces.disconnect(signal)
        self.__space_signals = []
        if self.__sidebar is not None and self.__sidebar_signal is not None:
            self.__sidebar.disconnect(self.__sidebar_signal)
        self.__sidebar = None
        self.__sidebar_signal = None

    def update(self):
        """
            Emoji or first letter. Hidden while the sidebar is showing,
            and while there is only one space. notify::visible covers the
            sidebar setting and fullscreen, which hides the column too.
        """
        from eolie.menu_spaces import SpacesMenu
        sidebar_hidden = (self.__sidebar is not None and
                          not self.__sidebar.get_visible())
        self.set_visible(sidebar_hidden and len(App().spaces.spaces) > 1)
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

    def __watch_sidebar(self):
        """
            Follow the sites column. One idle when it does not exist yet.
            @return bool
        """
        if self.__released or self.__sidebar is not None:
            return False
        container = getattr(self.__window, "container", None)
        if container is None:
            GLib.idle_add(self.__watch_sidebar)
            return False
        self.__sidebar = container.sites_manager
        self.__sidebar_signal = self.__sidebar.connect(
            "notify::visible", self.__on_sidebar_visible)
        self.update()
        return False

    def __on_sidebar_visible(self, manager, param):
        """
            The column was shown or hidden
            @param manager as SitesManager
            @param param as GParamSpec
        """
        self.update()

    def __on_spaces_changed(self, manager, *args):
        """
            A space was added, edited or removed
        """
        self.update()
