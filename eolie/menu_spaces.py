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

from gi.repository import Gio, GLib

from gettext import gettext as _

from eolie.define import App


class SpacesMenu(Gio.Menu):
    """
        Space list plus New, Edit and Delete
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gio.Menu.__init__(self)
        spaces = Gio.Menu()
        for space in App().spaces.spaces:
            item = Gio.MenuItem.new(space.name, None)
            item.set_action_and_target_value(
                "win.space", GLib.Variant("s", space.id))
            spaces.append_item(item)
        self.append_section(None, spaces)
        actions = Gio.Menu()
        actions.append(_("New space…"), "win.space-new")
        actions.append(_("Edit space…"), "win.space-edit")
        actions.append(_("Delete space…"), "win.space-delete")
        self.append_section(None, actions)
