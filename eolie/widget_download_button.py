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

from gi.repository import Adw, Gtk, GLib, Pango

from gettext import gettext as _

from eolie.define import App
from eolie.popover_downloads import DownloadsPopover


class ProgressBar(Gtk.ProgressBar):
    """
        Simple progress bar with width contraint
    """

    def __init__(self):
        Gtk.ProgressBar.__init__(self)
        self.set_property("valign", Gtk.Align.END)
        self.add_css_class("progressbar-button")

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (24, 24, -1, -1)
        return Gtk.ProgressBar.do_measure(self, orientation, for_size)


class DownloadButton(Gtk.Overlay):
    """
        Download icon, its progress, and the downloads popover
    """

    def __init__(self, window):
        """
            @param window as Window
        """
        Gtk.Overlay.__init__(self)
        self.__window = window
        self.__progress_download = None
        self.__progress_id = None
        self.__hide_id = None
        self.__button = Gtk.ToggleButton()
        self.__button.set_icon_name("folder-download-symbolic")
        self.__button.set_tooltip_text(_("Downloads"))
        self.__button.add_css_class("flat")
        self.__button.add_css_class("download-button")
        image = self.__button.get_child()
        if image is not None:
            image.set_pixel_size(16)
        self.__button.connect("toggled", self._on_download_button_toggled)
        self.__button.connect("notify::visible", self.__on_button_visible)
        self.__progress = ProgressBar()
        self.__progress.set_can_target(False)
        self.__progress.hide()
        self.set_child(self.__button)
        self.add_overlay(self.__progress)
        self.__on_button_visible(self.__button, None)
        manager = App().download_manager
        self.__signal_ids = (
            manager.connect("progress", self.__on_progress),
            manager.connect("download-finish", self.__on_download_finish),
        )
        manager.watch(self)

    def release(self):
        """
            Drop handlers before the toolbar is discarded
        """
        self.__drop_progress_watch()
        if self.__hide_id is not None:
            GLib.source_remove(self.__hide_id)
            self.__hide_id = None
        manager = App().download_manager
        manager.unwatch(self)
        for ident in self.__signal_ids:
            manager.disconnect(ident)
        self.__signal_ids = ()

    def show_download(self, download):
        """
            Notify user about download
            @param download as WebKit.Download
        """
        header = Gtk.Label.new()
        header.set_markup("<b>" + _("Downloading:") + "</b>")
        header.set_ellipsize(Pango.EllipsizeMode.END)
        header.show()
        destination = download.get_destination()
        try:
            uri = Gtk.Label.new(destination.split("/")[-1])
        except Exception:
            uri = Gtk.Label.new(download.get_destination())
        uri.set_max_width_chars(30)
        uri.set_ellipsize(Pango.EllipsizeMode.END)
        uri.show()
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        grid.set_margin_start(5)
        grid.set_margin_end(5)
        grid.set_margin_top(5)
        grid.set_margin_bottom(5)
        grid.show()
        grid.append(header)
        grid.append(uri)
        popover = Gtk.Popover.new()
        # Download notice: opens by itself, must not grab focus.
        # Hidden until parented: a visible popover presents before
        # its popup surface exists.
        popover.set_autohide(False)
        popover.set_visible(False)
        popover.add_css_class("dark")
        popover.set_child(grid)
        popover.set_parent(self.__button)
        popover.popup()
        self.__watch_progress(download)
        if App().download_manager.active:
            self.__progress.show()

        def close_notice():
            popover.popdown()
            popover.unparent()
        GLib.timeout_add(2000, close_notice)

    def hide_idle_progress(self):
        """
            Nothing is downloading. Take the bar down. The button stays.
        """
        self.__drop_progress_watch()
        if self.__hide_id is not None:
            GLib.source_remove(self.__hide_id)
            self.__hide_id = None
        self.__progress.hide()

    def in_sidebar(self):
        """
            This button lives under the sites column
            @return bool
        """
        from eolie.sites_manager import SitesManager
        return self.get_ancestor(SitesManager) is not None

    def header_bar(self):
        """
            The header bar this button is packed into, or None
            @return Adw.HeaderBar
        """
        return self.get_ancestor(Adw.HeaderBar)

    def wants_notice(self):
        """
            The button a new download's notice should point at.
            The sidebar one while the column is open, otherwise the
            header button whose bar is on screen.
            @return bool
        """
        container = self.__window.container
        if container is not None and container.sites_manager.get_visible():
            return self.in_sidebar()
        if self.in_sidebar():
            return False
        bar = self.header_bar()
        if bar is None:
            return False
        return bar.get_visible() and bar.get_mapped()

    @property
    def button(self):
        """
            The toggle people click
            @return Gtk.ToggleButton
        """
        return self.__button

    @property
    def window(self):
        """
            @return Window
        """
        return self.__window

#######################
# PROTECTED           #
#######################
    def _on_download_button_toggled(self, button):
        """
            Show download popover
            @param button as Gtk.Button
        """
        self.__window.close_popovers()
        if not button.get_active():
            return
        popover = DownloadsPopover(self.__window)
        # Already registered, and still visible, inside DownloadsPopover().
        # Hiding it here emits closed, which unparents it a second later
        # while the list is open. Parent and show in this same turn; the
        # button is already on screen.
        popover.set_parent(button)
        popover.connect("closed", self.__on_popover_closed, button)
        self.__window.register(popover)
        popover.popup()

#######################
# PRIVATE             #
#######################
    def __on_button_visible(self, button, _param):
        """
            A hidden toggle must not leave its overlay taking space
        """
        visible = button.get_visible()
        if self.get_visible() != visible:
            self.set_visible(visible)

    def __watch_progress(self, download):
        """
            Move the bar as bytes arrive. The badge stays on the
            manager's one-second tick.
            @param download as WebKit.Download
        """
        self.__drop_progress_watch()
        self.__progress_download = download
        self.__progress_id = download.connect(
            "notify::estimated-progress", self.__on_estimated)
        self.__on_estimated(download, None)

    def __drop_progress_watch(self):
        """
            Stop listening to the download we last pointed at
        """
        if self.__progress_download is None or self.__progress_id is None:
            return
        try:
            self.__progress_download.disconnect(self.__progress_id)
        except TypeError:
            pass
        self.__progress_download = None
        self.__progress_id = None

    def __on_estimated(self, download, _param):
        """
            @param download as WebKit.Download
        """
        if not App().download_manager.active:
            return
        fraction = download.get_estimated_progress()
        if fraction <= 0:
            return
        self.__progress.set_fraction(fraction)
        self.__progress.show()

    def __complete_progress(self):
        """
            A real finish fills the bar, then hides it a second later.
        """
        self.__progress.set_fraction(1.0)
        self.__button.add_css_class("selected")
        if self.__hide_id is not None:
            GLib.source_remove(self.__hide_id)
        self.__hide_id = GLib.timeout_add(1000, self.__hide_progress)

    def __on_progress(self, manager, fraction):
        """
            Average of the running downloads, once per tick
            @param manager as DownloadManager
            @param fraction as float
        """
        if manager.active:
            self.__progress.set_fraction(fraction)
            self.__progress.show()
            return
        self.__complete_progress()

    def __on_download_finish(self, manager):
        """
            A download that never ticked still completes the bar
            @param manager as DownloadManager
        """
        if manager.active:
            return
        self.__drop_progress_watch()
        if self.__progress.get_visible():
            self.__complete_progress()

    def __hide_progress(self):
        """
            Hide progress if the download is over
            @return bool
        """
        self.__hide_id = None
        if not App().download_manager.active:
            self.__progress.hide()
        return False

    def __on_popover_closed(self, popover, button):
        """
            Unlock focus
            @param popover as Gtk.Popover
            @param button as Gtk.Button
        """
        button.remove_css_class("selected")
        button.set_active(False)
