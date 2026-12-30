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

from gi.repository import Gtk, GLib

from eolie.sites_manager import SitesManager
from eolie.define import App


class SidebarContainer:
    """
        Sidebar management for container
    """

    # SitesManager's width-request. Narrower than this is the icon column
    # collapsed to nothing.
    __MIN_POSITION = 50

    def __init__(self):
        """
            Init container
        """
        self.__sites_manager = SitesManager(self._window)
        self.__applying_position = False
        self.set_orientation(Gtk.Orientation.HORIZONTAL)
        # GTK 4.22 treats position 0 as collapsed. Older GTK treated 0 as
        # "unset" and used the child's width, so a fresh profile (the schema
        # default) still showed the sites column. Pop!_OS 26 ships 4.22.
        saved = App().settings.get_value("sidebar-position").get_int32()
        self.__wanted_position = (saved if saved >= self.__MIN_POSITION
                                  else self.__MIN_POSITION)
        self.__sites_manager.show_labels(self.__wanted_position > 60)
        self.set_start_child(self.__sites_manager)
        # Don't let a drag hide the column. Hiding it is the sidebar switch.
        self.set_shrink_start_child(False)
        self.set_resize_start_child(False)
        self.connect("notify::position", self.__on_paned_notify_position)
        self.connect("map", self.__on_map)
        self.__apply_sidebar()
        App().settings.connect("changed::show-sidebar",
                               self.__on_show_sidebar_changed)
        App().settings.connect("changed::sidebar-position",
                               self.__on_sidebar_position_changed)

    def set_sidebar_wide(self, wide):
        """
            Site names at 220 px, or icons only at 50. One write: the
            separator moves while the save is ignored, then the key is set.
            @param wide as bool
        """
        position = 220 if wide else self.__MIN_POSITION
        self.__wanted_position = position
        self.__applying_position = True
        try:
            shown = (self.get_mapped() and not self._window.is_fullscreen and
                     App().settings.get_boolean("show-sidebar"))
            if shown and self.get_position() != position:
                self.set_position(position)
            self.__sites_manager.show_labels(position > 60)
            App().settings.set_value("sidebar-position",
                                     GLib.Variant("i", position))
        finally:
            self.__applying_position = False

    @property
    def sites_manager(self):
        """
            Get sites manager
            @return SitesManager
        """
        return self.__sites_manager

#######################
# PRIVATE             #
#######################
    def __apply_position(self):
        """
            Put the separator back where the user left it
        """
        self.__applying_position = True
        self.set_position(self.__wanted_position)
        self.__applying_position = False
        self.__sites_manager.show_labels(self.__wanted_position > 60)

    def __on_sidebar_position_changed(self, settings, key):
        """
            Another window saved a width. A stored 0 stays 0: GTK 4.22
            treats that as unset, and rewriting it would collapse the
            column on the next start.
            @param settings as Gio.Settings
            @param key as str
        """
        saved = settings.get_int("sidebar-position")
        if saved < self.__MIN_POSITION:
            return
        self.__wanted_position = saved
        if self.__applying_position or not self.get_mapped() or \
                self.in_destruction():
            return
        self.__sites_manager.show_labels(saved > 60)
        if self._window.is_fullscreen or \
                not settings.get_boolean("show-sidebar"):
            return
        if self.get_position() == saved:
            return
        self.__apply_position()

    def __on_map(self, paned):
        """
            Apply the saved width once the pane has an allocation.
            Setting it during init is discarded, and the notify that
            follows would store 0 and collapse the column for good.
            A hidden column stays at 0: restoring the saved width here
            would leave an empty strip until the next window.
            @param paned as Gtk.Paned
        """
        self.__apply_sidebar()

    def __on_paned_notify_position(self, paned, ignore):
        """
            Save position
            @param paned as Gtk.Paned
            @param ignore as GParamInt
        """
        position = paned.get_position()
        if self.__applying_position or not paned.get_mapped():
            return
        if position < self.__MIN_POSITION:
            return
        self.__wanted_position = position
        App().settings.set_value("sidebar-position",
                                 GLib.Variant("i", position))
        self.__sites_manager.show_labels(position > 60)

    def apply_sidebar(self, fullscreen=None):
        """
            Show or hide the sites column for the saved setting.
            Fullscreen keeps the column hidden until the window leaves it.
            @param fullscreen as bool or None (None: the window's flag)
        """
        self.__apply_sidebar(fullscreen)

    def __apply_sidebar(self, fullscreen=None):
        """
            Show the sites column at the saved width, or give that
            width to the page
            @param fullscreen as bool or None
        """
        if fullscreen is None:
            fullscreen = self._window.is_fullscreen
        # Fullscreen hides the column itself. A button press only
        # remembers the choice for when the window leaves fullscreen.
        if fullscreen:
            self.__sites_manager.hide()
            return
        if App().settings.get_boolean("show-sidebar"):
            self.__sites_manager.show()
            self.__apply_position()
            return
        self.__sites_manager.hide()
        # get_position() otherwise stays at the old width. A later
        # resize can then keep an empty column.
        self.__applying_position = True
        self.set_position(0)
        self.__applying_position = False

    def __on_show_sidebar_changed(self, settings, key):
        """
            Show/hide panel
            @param settings as Gio.Settings
            @param key as str
        """
        self.__apply_sidebar()
        # F9 and the header button write the setting. The app-menu
        # check has its own action and would stay ticked.
        action = App().lookup_action("sidebar")
        shown = settings.get_boolean("show-sidebar")
        if action is not None:
            state = action.get_state()
            if state is None or state.get_boolean() != shown:
                action.set_state(GLib.Variant.new_boolean(shown))
