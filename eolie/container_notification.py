# Copyright (c) 2014-2018 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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
from eolie.utils import remove_widget


class ContainerNotification(Gtk.Revealer):
    """
        Show a notification to user with a button connected to an action
    """

    def __init__(self, label, button_labels, actions, on_close=None):
        """
            Init notification
            @param label as str
            @param button_label as [str]
            @param action as [callback]
            @param on_close as callback(notification), for the close button
        """
        Gtk.Revealer.__init__(self)
        self.__on_close = on_close
        widget = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        widget.add_css_class("app-notification")
        widget.append(Gtk.Label.new(label))
        for i in range(0, len(button_labels)):
            button = Gtk.Button.new()
            button.set_label(button_labels[i])
            button.connect("clicked", self.__on_button_clicked, actions[i])
            widget.append(button)
        button = Gtk.Button.new_from_icon_name("window-close-symbolic")
        button.connect("clicked", self.__on_button_clicked, None)
        widget.append(button)
        self.set_child(widget)
        self.set_property("halign", Gtk.Align.CENTER)
        self.set_property("valign", Gtk.Align.START)

    def dismiss(self):
        """
            Hide the notification and remove it
        """
        if self.get_reveal_child():
            self.set_reveal_child(False)
            GLib.timeout_add(1000, remove_widget, self)

#######################
# PRIVATE             #
#######################
    def __on_button_clicked(self, button, action=None):
        """
            Execute action
            @param button as Gtk.Button
            @param action as callback
        """
        self.dismiss()
        if action is not None:
            action()
        elif self.__on_close is not None:
            self.__on_close(self)
