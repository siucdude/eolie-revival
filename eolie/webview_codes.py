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

"""
Offer to fill a 2FA code when a code field is clicked.

Nothing in this module logs a setup key, an otpauth address, or a code.
"""

from gi.repository import Gdk, Gio, GLib, Gtk, WebKit

import json
import re
from time import time
from urllib.parse import urlparse

from eolie.helper_totp import TotpHelper
from eolie.logger import Logger
from eolie.menu_code import CodeMenu
from eolie.totp import get_code
from eolie.utils import get_baseuri, get_resource_path


def _address_allowed(uri):
    """
        https, or http on localhost / 127.0.0.1. A port is allowed.
        @param uri as str
        @return bool
    """
    parsed = urlparse(uri or "")
    if parsed.scheme == "https":
        return True
    return parsed.scheme == "http" and \
        parsed.hostname in ("localhost", "127.0.0.1")


class WebViewCodes:
    """
        2FA codes for one page
    """

    def __init__(self):
        """
            Init codes
        """
        self.__helper = TotpHelper()
        self.__popover = None
        self.__code_menu = None

    def show_code_menu(self):
        """
            Ask for this page's codes and show them. Nothing happens when
            this page is not the one on screen, the address is not allowed,
            or the menu is already open.
        """
        try:
            if self.window.container.webview is not self:
                return
            if not _address_allowed(self.uri):
                return
            if self.__menu_open():
                return
            hostname = get_baseuri(self.uri or "")
            self.__helper.get(hostname, self.__on_codes, hostname)
        except Exception:
            Logger.error("WebViewCodes::show_code_menu(): failed")

    def fill_code(self, item):
        """
            Type item's code into the field that was clicked. Nothing
            happens when the page is no longer that site.
            @param item as TotpItem
        """
        try:
            if item.hostname != get_baseuri(self.uri or ""):
                return
            if not _address_allowed(self.uri):
                return
            # Made now: the menu can stay open across a 30 s period
            code = get_code(item.key, time())
            self.__run_set_code(item.hostname, code)
        except Exception:
            Logger.error("WebViewCodes::fill_code(): failed")

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Watch code fields on the new document
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.STARTED:
            # The open menu belongs to the page that is leaving
            self.__close_menu()
        elif event == WebKit.LoadEvent.FINISHED:
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/CodeMenu.js", None, None)

#######################
# PRIVATE             #
#######################
    def __menu_open(self):
        """
            True while this page's code menu is showing
            @return bool
        """
        return self.__popover is not None and self.__popover.is_visible()

    def __close_menu(self):
        """
            Hide the code menu and drop its actions
        """
        popover = self.__popover
        menu = self.__code_menu
        self.__popover = None
        self.__code_menu = None
        if menu is not None:
            menu.dismiss()
        if popover is not None:
            popover.popdown()

    def __on_code_menu_closed(self, popover, menu):
        """
            The menu is gone. Do not keep its setup key. GTK closes the
            menu before it runs the row that was clicked, so wait for that.
            @param popover as Gtk.Popover
            @param menu as CodeMenu
        """
        GLib.idle_add(menu.dismiss)
        if self.__code_menu is menu:
            self.__code_menu = None
        if self.__popover is popover:
            self.__popover = None

    def __run_set_code(self, origin, code):
        """
            Fill the remembered field, if the page is still that origin
            @param origin as str
            @param code as str
        """
        path = get_resource_path("/org/gnome/Eolie/javascript/SetCode.js")
        f = Gio.File.new_for_path(path)
        (status, contents, tags) = f.load_contents(None)
        js = contents.decode("utf-8")
        values = {"@ORIGIN@": origin, "@CODE@": code}
        js = re.sub("|".join(values),
                    lambda match: json.dumps(values[match.group(0)]), js)
        self.run_javascript(js, None, None)

    def __on_codes(self, items, hostname):
        """
            Show the menu for the page that asked.
            None is a failed search: no menu, and nothing is filled.
            @param items as [TotpItem] or None
            @param hostname as str
        """
        try:
            if hostname != get_baseuri(self.uri or ""):
                return
            if self.window.container.webview is not self:
                return
            if not _address_allowed(self.uri):
                return
            if self.__menu_open():
                return
            # None: the search failed. []: nothing stored. Neither fills.
            if items is None or not items:
                return
            menu = CodeMenu(self, self.window)
            for item in items:
                menu.add_item(item)
            popover = Gtk.PopoverMenu.new_from_model(menu)
            # Opened from the page, not a click in the shell: must not
            # take the keyboard away from the code field
            popover.set_autohide(False)
            popover.set_parent(self)
            self.window.register(popover)
            popover.connect("closed", self.__on_code_menu_closed, menu)
            self.__code_menu = menu
            rect = Gdk.Rectangle()
            rect.x = self._last_click_event_x
            rect.y = self._last_click_event_y - 10
            rect.width = rect.height = 1
            popover.set_pointing_to(rect)
            self.__popover = popover
            popover.popup()
        except Exception:
            Logger.error("WebViewCodes::show_code_menu(): failed")
