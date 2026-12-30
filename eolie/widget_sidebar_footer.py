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

from gi.repository import Gtk, GLib

from gettext import gettext as _

from eolie.define import App
from eolie.popover_history import HistoryPopover
from eolie.utils import update_popover_internals, widget_forall
from eolie.widget_download_button import DownloadButton


def _icon_button(icon, tooltip):
    """
        A flat icon button that can sit in the 50 px rail
        @param icon as str
        @param tooltip as str
        @return Gtk.Button
    """
    button = Gtk.Button.new_from_icon_name(icon)
    button.add_css_class("flat")
    button.set_tooltip_text(tooltip)
    button.set_valign(Gtk.Align.CENTER)
    button.set_halign(Gtk.Align.CENTER)
    image = button.get_child()
    if image is not None:
        image.set_pixel_size(16)
    return button


class SidebarFooter(Gtk.Box):
    """
        History, downloads, closed pages and settings under the sites
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.Box.__init__(self, spacing=0)
        self.__window = window
        self.add_css_class("sidebar-footer")
        self.set_vexpand(False)
        self.set_hexpand(True)
        self.__history_button = _icon_button(
            "document-open-recent-symbolic", _("History"))
        self.__history_button.connect("clicked", self.__on_history_clicked)
        self.__history_popover = HistoryPopover(window)
        # Long-lived, like the address-bar popover. monitor=True would
        # unparent it a second after the first close, and the next open
        # realizes a popover with no parent.
        window.register(self.__history_popover, False)
        self.__downloads = DownloadButton(window)
        self.__downloads.button.set_visible(True)
        self.__downloads.set_halign(Gtk.Align.CENTER)
        self.__downloads.set_valign(Gtk.Align.CENTER)
        self.__closed_button = _icon_button(
            "edit-undo-symbolic", _("Closed pages"))
        self.__closed_button.connect("clicked", self.__on_closed_clicked)
        self.__gap = Gtk.Box()
        self.__gap.set_hexpand(True)
        self.__settings_button = _icon_button(
            "preferences-system-symbolic", _("Preferences"))
        self.__settings_button.connect("clicked", self.__on_settings_clicked)
        self.append(self.__history_button)
        self.append(self.__downloads)
        self.append(self.__closed_button)
        self.append(self.__gap)
        self.append(self.__settings_button)
        self.set_compact(True)

    def do_measure(self, orientation, for_size):
        """
            Icon buttons report a theme minimum wider than the 50 px
            rail, and the pane cannot shrink, so it would stay open.
            @param orientation as Gtk.Orientation
            @param for_size as int
            @return (int, int, int, int)
        """
        minimum, natural, minimum_baseline, natural_baseline = \
            Gtk.Box.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (0, natural, -1, -1)
        return (minimum, natural, minimum_baseline, natural_baseline)

    def set_compact(self, compact):
        """
            A column in the 50 px rail, a row when the sidebar is wide
            @param compact as bool
        """
        compact = bool(compact)
        self.set_orientation(Gtk.Orientation.VERTICAL if compact
                             else Gtk.Orientation.HORIZONTAL)
        # The gap pushes Settings to the end of a row. In a column it
        # would take the height the site list needs.
        self.__gap.set_visible(not compact)

    @property
    def history_button(self):
        """
            @return Gtk.Button
        """
        return self.__history_button

    @property
    def download_button(self):
        """
            @return Gtk.ToggleButton
        """
        return self.__downloads.button

    @property
    def closed_button(self):
        """
            @return Gtk.Button
        """
        return self.__closed_button

    @property
    def settings_button(self):
        """
            @return Gtk.Button
        """
        return self.__settings_button

#######################
# PRIVATE             #
#######################
    def __on_history_clicked(self, _button):
        """
            Newest pages
        """
        self.__window.close_popovers()
        # Parent while the button is on screen. Parenting at init, before
        # the window has a surface, leaves a popover that cannot present.
        if self.__history_popover.get_parent() is not _button:
            if self.__history_popover.get_parent() is not None:
                self.__history_popover.unparent()
            self.__history_popover.set_parent(_button)
        self.__history_popover.popup()

    def __on_closed_clicked(self, button):
        """
            Pages closed in this session
            @param button as Gtk.Button
        """
        self.__window.close_popovers()
        popover = Gtk.PopoverMenu.new_from_model(App().pages_menu)
        popover.set_visible(False)
        popover.set_parent(button)
        self.__window.register(popover)
        widget_forall(popover, update_popover_internals)
        popover.popup()

    def __on_settings_clicked(self, _button):
        """
            The same action as the settings shortcut
        """
        self.__window.lookup_action("shortcut").activate(
            GLib.Variant("s", "settings"))
