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

from eolie.define import App, MARGIN_SMALL


class UriEntryIcons(Gtk.Box):
    """
        Entry for main URI bar
    """

    def __init__(self, entry, window):
        """
            Init toolbar
            @param entry as Gtk.Entry
            @param window as Window
        """
        Gtk.Box.__init__(self)
        self.set_margin_end(2)
        self.set_margin_start(2)
        self.__entry = entry
        self.__window = window

        separator = Gtk.Separator.new(Gtk.Orientation.VERTICAL)
        separator.set_visible(False)
        separator.set_size_request(-1, 32)
        separator.set_margin_top(MARGIN_SMALL)
        separator.set_margin_bottom(MARGIN_SMALL)

        self.__reload_stop_button = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic")
        self.__reload_stop_button.show()
        self.__reload_stop_button.add_css_class(
            "no-border-button")
        self.__reload_stop_button.connect("clicked",
                                          self.__on_reload_button_clicked)

        self.__bookmark_button = Gtk.Button.new_from_icon_name(
            "non-starred-symbolic")
        self.__bookmark_button.show()
        self.__bookmark_button.add_css_class(
            "no-border-button")
        self.__bookmark_button.connect("clicked",
                                       self.__on_bookmark_button_clicked)

        self.__spinner = Gtk.Spinner.new()
        self.__spinner.show()
        # Magic value to be aligned with buttons
        self.__spinner.set_margin_end(7)

        self.__readability_button = Gtk.Button.new_from_icon_name(
            "view-dual-symbolic")
        self.__readability_button.show()
        self.__readability_button.add_css_class(
            "no-border-button")
        self.__readability_button.connect("clicked",
                                          self.__on_readability_button_clicked)

        self.__geolocation_button = Gtk.Button.new_from_icon_name(
            "mark-location-symbolic")
        self.__geolocation_button.add_css_class(
            "no-border-button")
        self.__geolocation_button.set_tooltip_text(_("Deny geolocation"))
        self.__geolocation_button.connect("clicked",
                                          self.__on_geolocation_button_clicked)

        self.append(self.__spinner)
        self.append(self.__geolocation_button)
        self.append(self.__readability_button)
        self.append(self.__bookmark_button)
        self.append(separator)
        self.append(self.__reload_stop_button)

    def set_readable_button_state(self, reading):
        """
            Mark readable button
            @param reading as bool
        """
        # In GTK4, style the button itself (get_image() is removed)
        if reading:
            self.__readability_button.add_css_class("selected")
        else:
            self.__readability_button.remove_css_class("selected")

    def set_loading(self, loading):
        """
            Mark current webview as loading
            @param loading as bool
        """
        if loading:
            self.__spinner.start()
            self.__spinner.show()
            self.__reload_stop_button.set_icon_name("process-stop-symbolic")
        else:
            self.__spinner.stop()
            self.__spinner.hide()
            self.__reload_stop_button.set_icon_name("view-refresh-symbolic")

    def set_bookmarked(self, bookmarked):
        """
            Set current webview as bookmarked
            @param bookmarked as bool
        """
        if bookmarked:
            self.__bookmark_button.set_icon_name("starred-symbolic")
        else:
            self.__bookmark_button.set_icon_name("non-starred-symbolic")

    def set_page_actions_visible(self, visible):
        """
            Star, reader, and reload. Settings hides them. The star and
            reload come back with the page; the reader follows readability.
            @param visible as bool
        """
        self.__bookmark_button.set_visible(visible)
        self.__reload_stop_button.set_visible(visible)
        if not visible:
            self.__readability_button.set_visible(False)
            self.__spinner.hide()

    def restore_page_controls(self, webview):
        """
            After settings: stored readability, and Reload if the load
            already finished. Does not load the page again.
            show_readable_button(True) clears the reading-mode mark.
            @param webview as WebView or None
        """
        self.__bookmark_button.set_visible(True)
        self.__reload_stop_button.set_visible(True)
        if webview is None:
            self.set_loading(False)
            self.show_readable_button(False)
            return
        self.set_loading(webview.is_loading())
        readable = bool(webview.readability_status)
        self.show_readable_button(readable)
        if readable:
            self.set_readable_button_state(
                self.__window.container.reading)

    def show_readable_button(self, show):
        """
            Show readable button
            @param show as bool
        """
        if show:
            self.__readability_button.show()
            self.set_readable_button_state(False)
        else:
            self.__readability_button.hide()

    def show_geolocation(self, show):
        """
            Show geolocation button
            @param show as bool
        """
        if show:
            self.__geolocation_button.show()
        else:
            self.__geolocation_button.hide()

    def show_clear_button(self):
        """
            Show clear button
        """
        webview = self.__window.container.webview
        if webview is not None and webview.uri != "about:blank":
            self.__bookmark_button.set_icon_name("edit-clear-symbolic")
            self.__entry.set_icon_from_icon_name(
                Gtk.EntryIconPosition.SECONDARY, "edit-clear-symbolic")
            self.__entry.set_icon_tooltip_text(
                Gtk.EntryIconPosition.SECONDARY, _("Clear"))

#######################
# PRIVATE             #
#######################
    def __on_readability_button_clicked(self, button):
        """
            Switch reading mode
            @param button as Gtk.Button
        """
        reading = self.__window.container.toggle_reading()
        self.set_readable_button_state(reading)

    def __on_geolocation_button_clicked(self, button):
        """
            Disable geolocation for current
            @param button as Gtk.Button
        """
        uri = self.__window.container.webview.uri
        App().websettings.set("geolocation", uri, False)

    def __on_reload_button_clicked(self, button):
        """
            Reload current view/Stop loading
            @param button as Gtk.Button
        """
        if self.__window.container.in_settings:
            return
        icon_name = self.__reload_stop_button.get_icon_name()
        if icon_name == 'view-refresh-symbolic':
            self.__window.container.webview.reload_bypass_cache()
        else:
            self.__window.container.webview.stop_loading()

    def __on_bookmark_button_clicked(self, button):
        """
            Add/Remove page to/from bookmarks
            @param button as Gtk.Button
        """
        def on_popover_closed(popover, webview):
            bookmark_id = App().bookmarks.get_id(webview.uri)
            if bookmark_id is None:
                self.__bookmark_button.set_icon_name("non-starred-symbolic")
            else:
                self.__bookmark_button.set_icon_name("starred-symbolic")

        webview = self.__window.container.webview
        icon_name = self.__bookmark_button.get_icon_name()
        if icon_name == "edit-clear-symbolic":
            self.__entry.delete_text(0, -1)
            webview.clear_text_entry()
            self.__entry.grab_focus()
        else:
            bookmark_id = App().bookmarks.get_id(webview.uri)
            if bookmark_id is None:
                self.__bookmark_button.set_icon_name("starred-symbolic")
                bookmark_id = App().bookmarks.add(webview.title,
                                                  webview.uri, None, [])
            from eolie.widget_bookmark_edit import BookmarkEditWidget
            widget = BookmarkEditWidget(bookmark_id, False)
            widget.show()
            popover = Gtk.Popover.new()
            popover.set_parent(button)
            popover.connect("closed", on_popover_closed, webview)
            popover.set_child(widget)
            popover.popup()
