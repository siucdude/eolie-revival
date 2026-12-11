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

from gettext import gettext as _

from eolie.define import App
from eolie.utils import get_resource_path


class GeolocationPopover(Gtk.Popover):
    """
        Show JavaScript message
        @warning: will block current execution
    """

    def __init__(self, uri, request, window):
        """
            Init popover
            @param uri as str
            @param request as WebKit.PermissionRequest
            @param window as window
        """
        Gtk.Popover.__init__(self)
        # Opens without a click (page/download event): must not grab focus
        # (GTK3 upstream: set_modal(False)); Window.close_popovers() hides it
        self.set_autohide(False)
        window.register(self)
        self.__uri = uri
        self.__request = request
        self.__window = window
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/PopoverGeolocation.ui"))
        self.__switch = builder.get_object("switch")
        widget = builder.get_object("widget")
        label = builder.get_object("label")
        label.set_text(_("Grant this page access to your location?"))
        self.set_child(widget)
        ok_button = builder.get_object("ok_button")
        if ok_button:
            ok_button.connect("clicked", self._on_ok_button_clicked)
        cancel_button = builder.get_object("cancel_button")
        if cancel_button:
            cancel_button.connect("clicked", self._on_cancel_button_clicked)

#######################
# PROTECTED           #
#######################
    def _on_ok_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        self.__request.allow()
        self.hide()
        if self.__switch.get_active():
            # (upstream also called toolbar.title.show_indicator(), which
            # never existed: "remember" raised AttributeError)
            App().websettings.set("geolocation", self.__uri, True)

    def _on_cancel_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        self.__request.deny()
        self.hide()

#######################
# PRIVATE             #
#######################
