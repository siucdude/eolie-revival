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

from gi.repository import Gtk, GLib, Gdk

from gettext import gettext as _
from random import randint
from time import time

from eolie.popover_webview import WebViewPopover
from eolie.define import App, DONATE_URL
from eolie.container_sidebar import SidebarContainer
from eolie.container_expose import ExposeContainer
from eolie.container_stack import StackContainer
from eolie.container_overlay import OverlayContainer
from eolie.container_webview import WebViewContainer
from eolie.container_reading import ReadingContainer
from eolie.container_responsive import ResponsiveContainer
from eolie.container_settings import SettingsContainer
from eolie.utils import open_uri


class Container(Gtk.Paned,
                OverlayContainer, StackContainer,
                SidebarContainer, ExposeContainer,
                WebViewContainer, ReadingContainer, ResponsiveContainer,
                SettingsContainer):
    """
        Main Eolie view
    """

    # Raise to show the donation bar once more (2: Linux Foundation)
    __DONATION = 2

    def __init__(self, window):
        """
            Ini.container
            @param window as Window
        """
        self._window = window
        Gtk.Paned.__init__(self)
        SettingsContainer.__init__(self)
        StackContainer.__init__(self)
        OverlayContainer.__init__(self)
        SidebarContainer.__init__(self)
        ExposeContainer.__init__(self)
        WebViewContainer.__init__(self)
        ReadingContainer.__init__(self)
        ResponsiveContainer.__init__(self)
        self.__popover = WebViewPopover(window)
        # Show donation notification after one hour
        if App().settings.get_value("donation").get_int32() != self.__DONATION:
            GLib.timeout_add_seconds(randint(3600, 7200),
                                     self.__show_donation)

    def load_uri(self, uri):
        """
            Load uri in current view
            @param uri as str
        """
        self.leave_settings()
        if self.webview is not None:
            self.webview.load_uri(uri)

    def popup_webview(self, webview):
        """
            Show webview in popopver
            @param webview as WebView
        """
        self.__popover.add_webview(webview)
        if not self.__popover.is_visible():
            # (Toolbar is not a widget: its header bar is; the popover is
            # reused, so only parent it once)
            if self.__popover.get_parent() is None:
                self.__popover.set_parent(self._window.toolbar.headerbar)
            self.__popover.set_position(Gtk.PositionType.BOTTOM)
            self.__popover.popup()

    def set_visible_webview(self, webview):
        """
            Set visible webview
            @param webview as WebView
        """
        webview.set_shown(True)
        webview.set_atime(time())
        self.sites_manager.update_shown_state(webview)
        self.pages_manager.update_shown_state(webview)
        StackContainer.set_visible_webview(self, webview)
        WebViewContainer.set_visible_webview(self, webview)
        ReadingContainer.set_visible_webview(self, webview)

#######################
# PRIVATE             #
#######################
    def __show_donation(self):
        """
            Show a notification telling user to donate a little
        """
        from eolie.container_notification import ContainerNotification
        notification = ContainerNotification(
            _("Eolie is free software. Please consider a donation "
              "to the Linux Foundation"),
            [_("Donate")],
            [lambda: open_uri(App().active_window, DONATE_URL)])
        self.overlay.add_overlay(notification)
        notification.show()
        notification.set_reveal_child(True)
        App().settings.set_value("donation",
                                 GLib.Variant("i", self.__DONATION))
