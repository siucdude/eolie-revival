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

from gi.repository import Gtk, Pango

from gettext import gettext as _

from eolie import update_check
from eolie.define import App, LoadingType


class UpdateNotice(Gtk.Box):
    """
        Top of the sidebar: a newer Eolie is available. A click opens its
        release notes. Nothing is downloaded or installed.
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.Box.__init__(self)
        self.__window = window
        self.__uri = None
        self.__compact = True
        self.add_css_class("update-notice")
        self.__label = Gtk.Label()
        self.__label.set_xalign(0)
        self.__label.set_hexpand(True)
        self.__label.set_wrap(True)
        self.__label.set_lines(2)
        self.__label.set_ellipsize(Pango.EllipsizeMode.END)
        icon = Gtk.Image.new_from_icon_name("software-update-available-symbolic")
        content = Gtk.Box(spacing=6)
        content.set_halign(Gtk.Align.FILL)
        content.append(icon)
        content.append(self.__label)
        self.__icon = icon
        self.__button = Gtk.Button()
        self.__button.set_child(content)
        self.__button.add_css_class("flat")
        self.__button.set_hexpand(True)
        self.__button.connect("clicked", self.__on_clicked)
        self.__close_button = Gtk.Button.new_from_icon_name(
            "window-close-symbolic")
        self.__close_button.add_css_class("flat")
        self.__close_button.set_valign(Gtk.Align.CENTER)
        self.__close_button.set_tooltip_text(_("Hide until the next version"))
        self.__close_button.connect("clicked", self.__on_close_clicked)
        self.append(self.__button)
        self.append(self.__close_button)
        self.__signals = [
            App().settings.connect("changed::" + key, self.__on_changed)
            for key in update_check.NOTICE_KEYS]
        self.connect("destroy", self.__on_destroy)
        self.set_compact(True)
        self.update()

    def set_compact(self, compact):
        """
            Icon only, for the narrow sidebar
            @param compact as bool
        """
        self.__compact = compact
        self.__label.set_visible(not compact)
        self.__close_button.set_visible(not compact)
        self.__icon.set_hexpand(compact)

    def update(self):
        """
            Show or hide for the release that is known
        """
        found = update_check.sidebar_notice()
        self.set_visible(found is not None)
        if found is None:
            self.__uri = None
            return
        title, self.__uri = found
        self.__label.set_text(title)
        self.__button.set_tooltip_text(
            _("%s. Click to read what is new") % title)

    @property
    def button(self):
        """
            Opens the release notes
            @return Gtk.Button
        """
        return self.__button

    @property
    def close_button(self):
        """
            Hides the notice until the next version
            @return Gtk.Button
        """
        return self.__close_button

    def __on_clicked(self, button):
        """
            Open the release notes in a new page
            @param button as Gtk.Button
        """
        if self.__uri is None:
            return
        self.__window.container.add_webview_for_uri(self.__uri,
                                                    LoadingType.FOREGROUND)
        # The narrow column has no room for the close button
        if self.__compact:
            update_check.close_sidebar_notice()

    def __on_close_clicked(self, button):
        """
            Hide until the next version
            @param button as Gtk.Button
        """
        update_check.close_sidebar_notice()

    def __on_changed(self, settings, key):
        """
            Another release is known, or the notice was closed
        """
        self.update()

    def __on_destroy(self, widget):
        """
            A closed window must not follow the settings
        """
        for signal in self.__signals:
            App().settings.disconnect(signal)
        self.__signals = []
