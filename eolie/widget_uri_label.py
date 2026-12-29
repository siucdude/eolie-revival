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

from gi.repository import Gtk, Pango, GLib


class UriLabelWidget(Gtk.Box):
    """
        Small label trying to not be under mouse pointer
    """

    def __init__(self):
        """
            Init label
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.__label = Gtk.Label.new()
        self.__label.set_ellipsize(Pango.EllipsizeMode.END)
        self.__label.add_css_class("urilabel")
        self.__label.show()
        self.append(self.__label)
        # Hidden until there is an address: a GTK4 widget starts visible,
        # and this one would cover the top of the page
        self.set_visible(False)
        self.set_halign(Gtk.Align.END)
        self.set_valign(Gtk.Align.END)
        motion_ctrl = Gtk.EventControllerMotion.new()
        motion_ctrl.connect("enter", self.__on_enter_notify)
        self.add_controller(motion_ctrl)

    def set_text(self, text):
        """
            Set label text
            @param text as str
        """
        if text == self.__label.get_text():
            return
        self.set_property("halign", Gtk.Align.END)
        self.set_property("valign", Gtk.Align.END)
        self.__label.add_css_class("bottom-right")
        self.__label.remove_css_class("bottom-left")
        self.__label.remove_css_class("top-left")
        self.__label.set_text(text)

#######################
# PRIVATE             #
#######################
    def __on_enter_notify(self, ctrl, x, y):
        """
            Try to go away from mouse cursor
            @param ctrl as Gtk.EventControllerMotion
            @param x as float
            @param y as float
        """
        GLib.idle_add(self.hide)
        # Move label at the right
        if self.get_property("halign") == Gtk.Align.END:
            self.set_property("halign", Gtk.Align.START)
            self.__label.add_css_class("bottom-left")
            self.__label.remove_css_class("bottom-right")
            self.__label.remove_css_class("top-left")
        # Move label at top
        else:
            self.set_property("halign", Gtk.Align.END)
            self.set_property("valign", Gtk.Align.END)
            self.__label.add_css_class("top-left")
            self.__label.remove_css_class("bottom-left")
            self.__label.remove_css_class("bottom-right")
        GLib.idle_add(self.show)
