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


class Stack(Gtk.Overlay):
    """
        Compatible with Gtk.Stack API
        Used to get snapshot from WebKit by unmapping webview only when needed
    """

    def __init__(self):
        """
            Init overlay
        """
        Gtk.Overlay.__init__(self)
        self.__visible_child = None
        self.__children = []

    def add_named(self, webview, name):
        """
            Add widget with name (GTK4 Stack API compat)
            @param webview as WebView
            @param name as str or None
        """
        self.add(webview)

    def get_children(self):
        """
            Get children (GTK3 compat wrapper)
            @return [WebView]
        """
        return list(self.__children)

    def remove(self, webview):
        """
            Remove webview from stack
            @param webview as WebView
        """
        if webview in self.__children:
            self.__children.remove(webview)
        if self.__visible_child == webview:
            self.__visible_child = None
        # GTK4: overlay children are removed with remove_overlay()
        if webview.get_parent() == self:
            self.remove_overlay(webview)

    def add(self, webview):
        """
            Add widget to stack
            @param webview as WebView
        """
        webview.connect("snapshot-changed", self.__on_webview_snapshot_changed)
        webview.connect("destroy", self.__on_webview_destroy)
        self.__children.append(webview)
        self.add_overlay(webview)
        # GTK4: reorder_overlay removed; hide newly added overlays
        if self.__visible_child is not None:
            webview.hide()
        else:
            self.__visible_child = webview

    def set_visible_child(self, webview):
        """
            Set visible child
            @param webview as WebView
        """
        previous = self.__visible_child
        if previous is not None and previous != webview and \
                previous.is_snapshot_valid:
            previous.hide()
        webview.show()
        self.__visible_child = webview
        # A page without a picture yet stays drawn until it has one, which
        # may be never. Newer pages lie on top, so it covered this one.
        if webview.get_next_sibling() is not None:
            webview.insert_before(self, None)
        # It must not go on getting the keys either
        if previous is not None and previous != webview and \
                previous.get_visible():
            root = self.get_root()
            focus = None if root is None else root.get_focus()
            if focus is not None and (focus == previous or
                                      focus.is_ancestor(previous)):
                webview.grab_focus()

    def get_visible_child(self):
        """
            Get visible child
            @return Gtk.Widget
        """
        return self.__visible_child

#######################
# PRIVATE             #
#######################
    def __on_webview_destroy(self, webview):
        """
            Reset visible child
            @param webview as WebView
        """
        if self.__visible_child == webview:
            self.__visible_child = None
        if webview in self.__children:
            self.__children.remove(webview)

    def __on_webview_snapshot_changed(self, webview, surface):
        """
            We can now hide this view if not visible one
            @param webview as WebView
            @param surface as cairo.Surface
        """
        if webview != self.__visible_child:
            webview.hide()
