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
from eolie.utils import get_resource_path


class MessagePopover(Gtk.Popover):
    """
        Show message (non-blocking, GTK4)
    """

    def __init__(self, message, window, callback=None, *args):
        """
            Init popover
            @param message as str
            @param window as window
            @param callback as function
        """
        Gtk.Popover.__init__(self)
        # Opens without a click (page/download event): must not grab focus
        # (GTK3 upstream: set_modal(False)); Window.close_popovers() hides it
        self.set_autohide(False)
        window.register(self)
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/PopoverJavaScript.ui"))
        widget = builder.get_object("widget")
        label = builder.get_object("label")
        image = builder.get_object("image")
        image.set_from_icon_name("dialog-warning-symbolic")
        label.set_text(message)
        self.set_child(widget)
        if callback is not None:
            self.__callback = callback
            self.__args = args
            ok_button = builder.get_object("ok_button")
            cancel_button = builder.get_object("cancel_button")
            ok_button.show()
            cancel_button.show()
            # Connect signals manually (GTK4: builder.connect_signals removed)
            ok_button.connect("clicked", self._on_ok_button_clicked)
            cancel_button.connect("clicked", self._on_cancel_button_clicked)

    def popup(self):
        """
            Show popover (non-blocking)
        """
        Gtk.Popover.popup(self)

#######################
# PROTECTED           #
#######################
    def _on_ok_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        self.__callback(*self.__args)
        self.hide()

    def _on_cancel_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        self.hide()

