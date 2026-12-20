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

from eolie.define import App, LoadingType


def _install(window, action):
    """
        Replace a window action so a freshly built menu owns its handler
        @param window as Window
        @param action as Gio.Action
    """
    name = action.get_name()
    if window.lookup_action(name) is not None:
        window.remove_action(name)
    window.add_action(action)


def move_webviews(webviews, source, target):
    """
        Move pages from one window to another.
        An empty window takes the first page's space and shows it.
        A window that already has pages keeps its space and parks the rest.
        @param webviews as [WebView]
        @param source as Window
        @param target as Window
    """
    if target is None:
        return
    # A window with no pages takes the page's space. A window that
    # already has pages keeps its own space and parks the page.
    empty = not target.container.webviews
    parked = None
    for webview in list(webviews):
        title = webview.title
        space_id = webview.space
        source.container.remove_webview(webview)
        webview.set_window(target)
        if empty:
            # set_space() on an empty window would open a start page.
            target.space = space_id
            target.container.add_webview(webview, LoadingType.FOREGROUND)
            target.set_space(space_id)
            empty = False
        else:
            target.container.add_webview(webview, LoadingType.OFFLOAD)
            if title:
                webview.set_title(title)
            parked = webview
    if parked is not None:
        space = App().spaces.get(parked.space)
        name = space.name if space is not None else parked.space
        target.toolbar.title.show_message(
            _("Moved to this window, in “%s”") % name)


class MoveToMenu(Gio.Menu):
    """
        Menu allowing to move webviews to a window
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

        action = Gio.SimpleAction.new("switch_window",
                                      GLib.VariantType.new("s"))
        action.connect("activate", self.__on_action_activate)
        _install(window, action)

        item = Gio.MenuItem.new(_("New window"), None)
        item.set_action_and_target_value(
            "win.switch_window", GLib.Variant("s", "new_window"))
        self.append_item(item)

        for other in App().windows:
            if other == window:
                continue
            item = Gio.MenuItem.new(other.get_title() or "", None)
            item.set_action_and_target_value(
                "win.switch_window", GLib.Variant("s", str(other)))
            self.append_item(item)

#######################
# PRIVATE             #
#######################
    def __on_action_activate(self, action, variant):
        """
            Move the pages to the chosen window
            @param action as Gio.SimpleAction
            @param variant as GLib.Variant
        """
        target = None
        window_str = variant.get_string()
        if window_str == "new_window":
            target = App().get_new_window()
        else:
            for candidate in App().windows:
                if window_str == str(candidate):
                    target = candidate
                    break
        move_webviews(self.__webviews, self.__window, target)
