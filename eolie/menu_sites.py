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
from eolie.menu_move_to import MoveToMenu, _install


class SitesMenu(Gio.Menu):
    """
        Menu linked to a SitesManagerChild
    """

    def __init__(self, webviews, window):
        """
            Init menu
            @param webviews as [WebView]
            @param window as Window
        """
        Gio.Menu.__init__(self)
        self.__window = window
        self.__webviews = list(webviews)

        action = Gio.SimpleAction.new("switch_page",
                                      GLib.VariantType.new("s"))
        action.connect("activate", self.__on_action_activate)
        _install(window, action)

        pages = Gio.Menu()
        for webview in self.__webviews:
            uri = webview.uri
            if uri is None:
                continue
            item = Gio.MenuItem.new(webview.title or "", None)
            item.set_action_and_target_value(
                "win.switch_page", GLib.Variant("s", str(webview)))
            pages.append_item(item)
        self.append_section(None, pages)

        close = Gio.SimpleAction.new("close_site", None)
        close.connect("activate", self.__on_close_activate)
        _install(window, close)

        move_space = Gio.SimpleAction.new("move_space",
                                          GLib.VariantType.new("s"))
        move_space.connect("activate", self.__on_move_space_activate)
        _install(window, move_space)
        move_new = Gio.SimpleAction.new("move_space_new", None)
        move_new.connect("activate", self.__on_move_space_new)
        _install(window, move_new)
        own = self.__webviews[0].space if self.__webviews else window.space
        listed = Gio.Menu()
        for space in App().spaces.spaces:
            if space.id == own:
                continue
            item = Gio.MenuItem.new(space.name, None)
            item.set_action_and_target_value(
                "win.move_space", GLib.Variant("s", space.id))
            listed.append_item(item)
        # Never an empty submenu: with only this page's space, New space…
        # is the whole menu. Saving it moves these pages into that space.
        space_menu = Gio.Menu()
        if listed.get_n_items():
            space_menu.append_section(None, listed)
        create = Gio.Menu()
        create.append(_("New space…"), "win.move_space_new")
        space_menu.append_section(None, create)

        uri = self.__webviews[0].uri
        pinned = App().websettings.is_pinned(uri, window.space)
        pin = Gio.SimpleAction.new_stateful(
            "pinned", None, GLib.Variant.new_boolean(pinned))
        pin.connect("change-state", self.__on_pinned_change_state, uri)
        _install(window, pin)

        if App().settings.get_boolean("developer-extras"):
            ua = Gio.SimpleAction.new("user_agent", None)
            ua.connect("activate", self.__on_modify_ua_activate)
            _install(window, ua)

        bottom = Gio.Menu()
        bottom.append(_("Close site"), "win.close_site")
        bottom.append_submenu(_("Move to space"), space_menu)
        bottom.append_submenu(_("Move to window"),
                              MoveToMenu(self.__webviews, window))
        bottom.append(_("Pinned site"), "win.pinned")
        if App().settings.get_boolean("developer-extras"):
            bottom.append(_("Modify user agent"), "win.user_agent")
        self.append_section(None, bottom)

#######################
# PRIVATE             #
#######################
    def __on_pinned_change_state(self, action, param, uri):
        """
            Set option value
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
            @param uri as str
        """
        action.set_state(param)
        App().websettings.set_pinned(uri, self.__window.space,
                                     param.get_boolean())

    def __on_move_space_activate(self, action, variant):
        """
            Recreate this site's pages in the chosen space
            @param action as Gio.SimpleAction
            @param variant as GLib.Variant
        """
        space_id = variant.get_string()
        for webview in list(self.__webviews):
            self.__window.container.move_to_space(webview, space_id)

    def __on_move_space_new(self, action, param):
        """
            Create a space, then move this site's pages into it
            @param action as Gio.SimpleAction
            @param param as None
        """
        from eolie.dialog_space import SpaceDialog
        webviews = list(self.__webviews)
        window = self.__window

        def created(space):
            moved = False
            for webview in webviews:
                if webview not in window.container.webviews:
                    continue
                window.container.move_to_space(webview, space.id)
                moved = True
            if not moved:
                window.set_space(space.id)

        SpaceDialog(window, None, on_created=created).present()

    def __on_close_activate(self, action, param):
        """
            Close every page of this site
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        for webview in self.__webviews:
            self.__window.container.try_close_webview(webview)

    def __on_modify_ua_activate(self, action, param):
        """
            Show a dialog allowing user to update User Agent
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        if self.__webviews:
            from eolie.dialog_modify_ua import ModifyUADialog
            dialog = ModifyUADialog(self.__webviews[0].uri, self.__window)
            dialog.show()

    def __on_action_activate(self, action, variant):
        """
            Switch view
            @param action as Gio.SimpleAction
            @param variant as GLib.Variant
        """
        webview_str = variant.get_string()
        for webview in self.__window.container.webviews:
            if webview_str == str(webview):
                self.__window.container.set_visible_webview(webview)
                break
