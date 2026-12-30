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
from eolie.widget_uri_entry import UriEntry
from eolie.widget_space_badge import SpaceBadge


class ToolbarTitle(Gtk.Box):
    """
        Title toolbar
    """

    def __init__(self, window):
        """
            Init toolbar
            @param window as Window
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.HORIZONTAL)
        self.set_hexpand(True)
        self.__window = window
        self.__width = -1
        self.__input_warning_shown = False
        self.__entry = UriEntry(window)
        # Fill the space the header bar gives the title (GTK3 headerbars
        # stretched a custom title; a GTK4 box keeps it at natural width)
        self.__entry.set_hexpand(True)
        self.__entry.show()
        self.__badge = SpaceBadge(window)
        self.append(self.__badge)
        self.append(self.__entry)

    def update_space(self):
        """
            Header-bar badge follows the window's space
        """
        self.__badge.update()

    def release(self):
        """
            Drop the badge's handlers before a fullscreen toolbar is discarded
        """
        self.__badge.release()

    def start_search(self):
        """
            Focus widget without showing
            popover allowing user to start a search
        """
        if not self.__entry.widget.is_focus():
            self.__entry.widget.grab_focus()

    def show_javascript(self, dialog):
        """
            Show a popover with javascript message
            @param dialog as WebKit.ScriptDialog
        """
        if dialog.get_message():
            container = self.__window.container
            if container.in_settings:
                # The handler's return used to drop the dialog. Hold it
                # until settings close, then show it on the page.
                dialog.ref()

                def later(held=dialog):
                    self.show_javascript(held)
                    held.unref()
                container.defer_page_question(later)
                return
            from eolie.popover_javascript import JavaScriptPopover
            popover = JavaScriptPopover(dialog, self.__window)
            popover.set_parent(self)
            popover.popup()

    def show_geolocation(self, uri, request):
        """
            Show a popover allowing geolocation
            @param uri as str
            @param request as WebKit.PermissionRequest
        """
        if App().websettings.get("geolocation", uri):
            request.allow()
            self.icons.show_geolocation(True)
        else:
            from eolie.popover_geolocation import GeolocationPopover
            popover = GeolocationPopover(uri, request, self.__window)
            popover.set_parent(self)
            popover.popup()

    def show_message(self, message):
        """
            Show a message to user
            @param webview as WebView
            @param msg as str
        """
        from eolie.popover_message import MessagePopover
        popover = MessagePopover(message, self.__window)
        popover.set_parent(self)
        popover.popup()

    def show_input_warning(self, webview):
        """
            Show a message to user about password input field over HTTP
            @param webview as WebView
        """
        if self.__input_warning_shown:
            return
        self.__input_warning_shown = True
        self.show_message(_(
            "Heads-up: This page is insecure.\n"
            "If you type your password,\nit will be "
            "visible to cybercriminals!"))

    def do_measure(self, orientation, for_size):
        """
            Fixed preferred width
        """
        (min_size, nat_size, min_baseline, nat_baseline) = \
            Gtk.Box.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            if self.__width != -1:
                nat_size = self.__width
            return (min_size, nat_size, min_baseline, nat_baseline)
        return (min_size, nat_size, min_baseline, nat_baseline)

    def set_width(self, width):
        """
            Set Gtk.Entry width
            @param width as int
        """
        self.__width = width
        self.queue_resize()

    @property
    def entry(self):
        """
            Get entry
            @return UriEntry
        """
        return self.__entry

#######################
# PRIVATE             #
#######################
