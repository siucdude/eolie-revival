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

from gi.repository import Adw

from gettext import gettext as _
from urllib.parse import urlparse

from eolie.logger import Logger
from eolie.utils import open_uri


class ExternalApp:
    """
        Asks before a page opens another app
    """

    # Contents of a page, not addresses of an app
    __NOT_APPS = ("", "data", "blob", "javascript")
    # What a press on such a link is for
    __EXPECTED = ("mailto",)
    __MAX_LENGTH = 200

    def __init__(self, webview):
        """
            Init for a page
            @param webview as WebView
        """
        self.__webview = webview
        self.__dialog = None
        self.__refused = set()

    def ask(self, uri, pressed):
        """
            Open uri with its app, if the person agrees
            @param uri as str
            @param pressed as bool, True if the person did something
        """
        scheme = urlparse(uri).scheme
        if scheme in self.__NOT_APPS:
            return
        window = self.__webview.window
        if scheme in self.__EXPECTED and pressed:
            open_uri(window, uri)
            return
        site = urlparse(self.__webview.get_uri() or "").hostname or ""
        # One question at a time, none from a page nobody looks at, and
        # none again from a site that was refused, until a link is pressed
        if self.__dialog is not None or \
                window.container.webview is not self.__webview or \
                (site in self.__refused and not pressed):
            Logger.warning("%s wanted to open a %s: address", site, scheme)
            return
        self.__dialog = Adw.AlertDialog.new(
            _("Open another app?"),
            _("%(site)s wants to open this address with another app:\n"
              "%(address)s") % {"site": site or _("This page"),
                                "address": self.__shorten(uri)})
        self.__dialog.add_response("cancel", _("_Cancel"))
        self.__dialog.add_response("open", _("_Open"))
        self.__dialog.set_default_response("cancel")
        self.__dialog.set_close_response("cancel")
        self.__dialog.connect("response", self.__on_response, uri, site)
        self.__dialog.present(window)

#######################
# PRIVATE             #
#######################
    def __shorten(self, uri):
        """
            The address, as it can be shown in a question
            @param uri as str
            @return str
        """
        uri = "".join(c for c in uri if c.isprintable())
        if len(uri) > self.__MAX_LENGTH:
            uri = uri[:self.__MAX_LENGTH] + "…"
        return uri

    def __on_response(self, dialog, response, uri, site):
        """
            Open the app or remember the refusal
            @param dialog as Adw.AlertDialog
            @param response as str
            @param uri as str
            @param site as str
        """
        self.__dialog = None
        if response == "open":
            self.__refused.discard(site)
            open_uri(self.__webview.window, uri)
        else:
            self.__refused.add(site)
