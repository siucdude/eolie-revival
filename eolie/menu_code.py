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

from gi.repository import Gio

from hashlib import sha256
from gettext import gettext as _

from eolie.define import App


class CodeMenu(Gio.Menu):
    """
        Menu of saved 2FA codes for one page
    """

    def __init__(self, webview, window):
        """
            Init menu
            @param webview as WebView
            @param window as Window
        """
        Gio.Menu.__init__(self)
        self.__webview = webview
        self.__window = window
        self.__section = Gio.Menu()
        self.__actions = {}
        self.append_section(_("2FA code"), self.__section)

    def add_item(self, item):
        """
            Add one saved login. The code is made when the row is chosen.
            The action name carries this page, so another page cannot retarget it.
            @param item as TotpItem
        """
        # id() is this page for as long as the view lives. A second window
        # opening the same login must not replace this action.
        encoded = "code-%x-%s" % (
            id(self.__webview),
            sha256(("%s\n%s" % (item.hostname, item.login)).encode(
                "utf-8")).hexdigest())
        if App().lookup_action(encoded) is not None:
            App().remove_action(encoded)
        action = Gio.SimpleAction.new(encoded, None)
        App().add_action(action)
        self.__actions[encoded] = action
        action.connect("activate", self.__on_action_clicked, item)
        # A setup key with no login still needs a row the person can choose
        label = (item.login or _("Fill in the code")).replace("_", "__")
        self.__section.append_item(Gio.MenuItem.new(label, "app.%s" % encoded))

    def dismiss(self):
        """
            Remove this menu's actions so the setup key is not kept
        """
        actions = self.__actions
        self.__actions = {}
        app = App()
        if app is None:
            return
        for name, action in actions.items():
            # A newer menu of this page uses the same names
            if app.lookup_action(name) is action:
                app.remove_action(name)

#######################
# PRIVATE             #
#######################
    def __on_action_clicked(self, action, variant, item):
        """
            Fill in the code for this moment, not the moment the menu opened
            @param action as Gio.SimpleAction
            @param variant as GLib.Variant
            @param item as TotpItem
        """
        self.__webview.fill_code(item)
