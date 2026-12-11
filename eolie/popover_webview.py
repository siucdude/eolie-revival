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

from gi.repository import Gtk, WebKit
from eolie.utils import get_resource_path


class WebViewPopover(Gtk.Popover):
    """
        Show a popover with a webview stack
    """

    def __init__(self, window):
        """
            Init popover
            @param window as Window
        """
        Gtk.Popover.__init__(self)
        # Opens without a click (page/download event): must not grab focus
        # (GTK3 upstream: set_modal(False)); Window.close_popovers() hides it
        self.set_autohide(False)
        window.register(self, False)
        self.__window = window
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path('/org/gnome/Eolie/PopoverWebView.ui'))
        self.__stack = builder.get_object("stack")
        self.__title = builder.get_object("title")
        self.__prev_button = builder.get_object("prev_button")
        self.__next_button = builder.get_object("next_button")
        self.__spinner = builder.get_object("spinner")
        self.__combobox = builder.get_object("combobox")
        self.__label = builder.get_object("label")
        self.__webviews = []  # Track webviews (GTK4: no get_children())
        self.set_child(builder.get_object("widget"))
        if self.__combobox:
            self.__combobox.connect("changed", self._on_combobox_changed)
        self.connect("closed", self.__on_closed)

    def add_webview(self, webview):
        """
            Add view to popover
            @param webview as WebView
        """
        position = len(self.__webviews)
        self.__webviews.append(webview)
        self.__stack.add_named(webview, str(webview))
        self.__stack.set_visible_child(webview)
        webview.connect("close", self.__on_webview_close)
        webview.connect("title-changed", self.__on_webview_title_changed)
        webview.connect("load-changed", self.__on_webview_load_changed)
        title = webview.title or webview.uri or ""
        self.__combobox.append(str(webview), title)

        width = int(min(800, self.__window.get_width() * 0.8))
        height = int(min(800, self.__window.get_height() * 0.6))
        self.set_size_request(width, height)

        if position == 0:
            self.__label.set_text(title)
            self.__label.show()
            self.__combobox.set_active_id(str(webview))
            self.__combobox.hide()
        else:
            self.__label.hide()
            self.__combobox.show()

#######################
# PROTECTED           #
#######################
    def _on_combobox_changed(self, combobox):
        """
            Update visible webview
            @param combobox as Gtk.ComboBoxText
        """
        active_id = combobox.get_active_id()
        for child in self.__webviews:
            if str(child) == active_id:
                self.__stack.set_visible_child(child)
                break

#######################
# PRIVATE             #
#######################
    def __get_prev_child(self):
        """
            Get previous child
            @return webview
        """
        current = self.__stack.get_visible_child()
        child = None
        for webview in self.__webviews:
            if webview == current:
                break
            child = webview
        return child

    def __get_next_child(self):
        """
            Get next child
            @return webview
        """
        current = self.__stack.get_visible_child()
        at_current = False
        child = None
        for webview in self.__webviews:
            if at_current:
                child = webview
                break
            if webview == current:
                at_current = True
        return child

    def __on_webview_title_changed(self, webview, title):
        """
            Update title if webview is current
            @param webview as WebView
            @param title as str
        """
        # Search previous entry
        position = 0
        for child in self.__webviews:
            if webview == child:
                break
            position += 1
        self.__combobox.remove(position)
        self.__combobox.insert(position, str(webview), title)
        self.__label.set_text(title)
        visible = self.__stack.get_visible_child()
        if visible == webview:
            self.__combobox.set_active_id(str(visible))

    def __on_webview_load_changed(self, webview, event):
        """
            Update spinner
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.STARTED:
            self.__spinner.start()
        elif event == event == WebKit.LoadEvent.FINISHED:
            self.__spinner.stop()

    def __on_webview_close(self, webview):
        """
            Remove view from stack, destroy it if wanted
            @param webview as WebView
            @param destroy as bool
        """
        webview.disconnect_by_func(self.__on_webview_title_changed)
        webview.disconnect_by_func(self.__on_webview_load_changed)
        if webview in self.__webviews:
            self.__webviews.remove(webview)
            self.__stack.remove(webview)
        if not self.__webviews:
            self.hide()
        webview.stop_loading()

    def __on_closed(self, popover):
        """
            Clean up popover
            Remove children
            @param popover as Gtk.Popover
        """
        for webview in list(self.__webviews):
            webview.stop_loading()
            self.__stack.remove(webview)
        self.__webviews.clear()
