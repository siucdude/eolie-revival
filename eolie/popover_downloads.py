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

from gi.repository import Gtk, GLib, Gio, Gdk

from time import time
from gettext import gettext as _

from eolie.define import App
from eolie.utils import get_resource_path
from eolie.logger import Logger
from eolie.utils import remove_widget
from eolie.utils import open_uri


class DownloadRow(Gtk.ListBoxRow):
    """
        A Download row row
    """

    def __init__(self, download, finished):
        """
            Init row
            @param download as WebKit.Download
            @param finished as bool
        """
        Gtk.ListBoxRow.__init__(self)
        self.__download = download
        self.__finished = finished
        self.__download_previous_time = None
        self.__download_bytes = 0
        self.__avg_download_rates = []
        self.__uri = self.__download.get_request().get_uri()
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/RowDownload.ui"))
        self.__preview = builder.get_object("preview")
        self.__progress = builder.get_object("progress")
        self.__label = builder.get_object("label")
        self.__sublabel = builder.get_object("sublabel")
        destination = download.get_destination()
        self.__label.set_label(destination.split("/")[-1])
        self.__button = builder.get_object("button")
        if self.__button:
            self.__button.connect("clicked", self._on_button_clicked)
        if finished:
            f = Gio.File.new_for_path(destination)  # WebKit 6: a path
            if f.query_exists():
                self.__on_finished(download)
            else:
                self.__button.set_icon_name("view-refresh-symbolic")
                self.add_css_class("download-failed")
                self.__progress.set_opacity(0)
        else:
            progress = download.get_estimated_progress()
            self.__progress.set_fraction(progress)
        self.set_child(builder.get_object("row"))
        self.connect("map", self.__on_map)
        self.connect("unmap", self.__on_unmap)

    @property
    def finished(self):
        """
            True if download is finished
        """
        return self.__finished

    @property
    def download(self):
        """
            Get row download
            @return WebKit.Download
        """
        return self.__download

#######################
# PROTECTED           #
#######################
    def _on_button_clicked(self, button):
        """
            Cancel download or restart download
            @param button as Gtk.Button
        """
        if self.__button.get_icon_name() == "window-close-symbolic":
            self.__download.cancel()
            self.add_css_class("download-failed")
        elif self.__button.get_icon_name() == "view-refresh-symbolic":
            webview = self.__download.get_web_view()
            App().download_manager.remove(self.__download)
            if webview is None:
                # WebKit 6: downloads belong to the NetworkSession of the
                # window's current space (Default uses the default session).
                window = App().active_window
                space_id = window.space if window is not None else None
                App().spaces.network_session(space_id).download_uri(self.__uri)
            else:
                webview.download_uri(self.__uri)
            remove_widget(self)

#######################
# PRIVATE             #
#######################
    def __human_bytes_per_sec(self, bytes_per_sec):
        """
            Convert bytes per seconds to human visible string
            @param bytes_per_sec as float
            @return str
        """
        prefix = _("Download speed:")
        if bytes_per_sec < 1024:
            suffix = _("bytes/s")
            string = "%s" % round(bytes_per_sec, 2)
        elif bytes_per_sec / 1024 < 1024:
            suffix = _("KiB/s")
            string = "%s" % round(bytes_per_sec / 1024, 2)
        else:
            suffix = _("MiB/s")
            string = "%s" % round(bytes_per_sec / 1024 / 1024, 2)
        return "%s\n%s %s %s" % (self.__label.get_text(),
                                 prefix,
                                 string,
                                 suffix)

    def __human_seconds(self, seconds):
        """
            Convert time in seconds to human visible string
            @param seconds as int
            @return str
        """
        seconds_str = ""
        minutes_str = ""
        hours_str = ""
        hours = -1
        minutes = -1
        seconds_wanted = True
        # Make seconds string
        if seconds < 60:
            if seconds < 2:
                seconds_str = _("%s second") % seconds
            else:
                seconds_str = _("%s seconds") % seconds
        else:
            _seconds = seconds % 60
            if _seconds < 2:
                seconds_str = _("%s second") % _seconds
            else:
                seconds_str = _("%s seconds") % _seconds

        # Make minutes string
        if seconds > 59:
            minutes = int(seconds / 60)
            if minutes < 2:
                minutes_str = _("%s minute") % minutes
            elif minutes < 60:
                seconds_wanted = False
                minutes_str = _("%s minutes") % minutes
            else:
                seconds_wanted = False
                _minutes = minutes % 60
                if _minutes < 2:
                    minutes_str = _("%s minute") % _minutes
                else:
                    minutes_str = _("%s minutes") % _minutes

        # Make hour string
        if minutes > 59:
            hours = int(minutes / 60)
            if hours < 2:
                hours_str = _("%s hours") % hours
            else:
                hours_str = _("%s hour") % hours
        string = _("Remaining time:") + " "
        if hours_str:
            string += hours_str + ", "
        if minutes_str:
            string += minutes_str
        if seconds_wanted and minutes_str:
            string += ", "
        if seconds_wanted and seconds_str:
            string += seconds_str
        return string

    def __on_map(self, widget):
        """
            Connect signals
            @param widget as Gtk.Widget
        """
        self.__download_previous_time = None
        self.__download.connect("finished", self.__on_finished)
        self.__download.connect("received-data", self.__on_received_data)
        self.__download.connect("failed", self.__on_failed)
        response = self.__download.get_response()
        if response is None:
            return
        destination = self.__download.get_destination()
        try:
            f = destination  # WebKit 6: already a path
            (mime, uncertain) = Gio.content_type_guess(f, None)
            if uncertain:
                self.__preview.set_from_icon_name("text-x-generic")
            else:
                icon = Gio.content_type_get_icon(mime)
                self.__preview.set_from_gicon(icon)
        except:
            self.__preview.set_from_icon_name("text-x-generic")

    def __on_unmap(self, widget):
        """
            Disconnect signals
            @param widget as Gtk.Widget
        """
        self.__download.disconnect_by_func(self.__on_finished)
        self.__download.disconnect_by_func(self.__on_received_data)
        self.__download.disconnect_by_func(self.__on_failed)

    def __on_received_data(self, download, length):
        """
            @param download as WebKit.Download
            @param length as int
        """
        try:
            response = download.get_response()
            incoming = response.get_content_length() -\
                download.get_received_data_length()
            new_time = time()
            self.__download_bytes += length
            if self.__download_previous_time is not None:
                delta = new_time - self.__download_previous_time
                # Update every 1 seconds
                if delta > 1:
                    bytes_per_second = 1 * self.__download_bytes /\
                        delta
                    self.__avg_download_rates.append(bytes_per_second)
                    self.set_tooltip_text(self.__human_bytes_per_sec(
                        bytes_per_second))
                    # Calculate average for last 10 rates
                    avg = 0
                    for rate in self.__avg_download_rates:
                        avg += rate
                    if len(self.__avg_download_rates) > 10:
                        self.__avg_download_rates.pop(0)
                    avg /= len(self.__avg_download_rates)
                    if incoming > 0:
                        seconds = incoming / avg
                        self.__sublabel.set_label(
                            self.__human_seconds(int(seconds)))
                    self.__download_bytes = 0
                    self.__download_previous_time = new_time
            else:
                self.__download_previous_time = new_time
            self.__progress.set_fraction(download.get_estimated_progress())
        except Exception as e:
            Logger.error("DownloadRow::__on_received_data(): %s", e)

    def __on_finished(self, download):
        """
            @param download as WebKit.Download
        """
        self.__sublabel.set_label("")
        self.set_tooltip_text(self.__label.get_text())
        self.__finished = True
        self.__progress.set_opacity(0)
        parent = self.get_parent()
        if parent is not None:
            parent.invalidate_sort()
        if self.__button.get_icon_name() == "view-refresh-symbolic":
            return True
        else:
            self.__button.hide()

    def __on_failed(self, download, error):
        """
            @param download as WebKit.Download
            @param error as GLib.Error
        """
        self.__button.set_icon_name("view-refresh-symbolic")
        self.add_css_class("download-failed")


class DownloadsPopover(Gtk.Popover):
    """
        Show current downloads
    """

    def __init__(self, window):
        """
            Init popover
            @param window as Window
        """
        Gtk.Popover.__init__(self)
        self.__window = window
        window.register(self)
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/PopoverDownloads.ui"))
        self.__listbox = builder.get_object("downloads_box")
        self.__listbox.connect("row-activated", self.__on_row_activated)
        self.__listbox.set_placeholder(builder.get_object("placeholder"))
        self.__scrolled = builder.get_object("scrolled")
        self.__clear_button = builder.get_object("clear_button")
        if self.__clear_button:
            self.__clear_button.connect("clicked", self._on_clear_clicked)
        builder.get_object("open_button").connect("clicked",
                                                  self._on_open_clicked)

        self.set_child(builder.get_object("widget"))
        self.connect("map", self.__on_map)
        self.connect("unmap", self.__on_unmap)
        self.__populate()

#######################
# PROTECTED           #
#######################
    def _on_open_clicked(self, button):
        """
            Open download folder
            @param button as Gtk.button
        """
        directory_uri = App().settings.get_value("download-uri").get_string()
        if not directory_uri:
            directory = GLib.get_user_special_dir(
                GLib.UserDirectory.DIRECTORY_DOWNLOAD)
            directory_uri = GLib.filename_to_uri(directory, None)
        open_uri(self.__window, directory_uri)
        self.hide()

    def _on_clear_clicked(self, button):
        """
            Clear finished downloads
            @param button as Gtk.button
        """
        self.popdown()
        if len(App().download_manager.get()) == 0:
            self.__window.toolbar.end.download_button.hide()
        for download in App().download_manager.get_finished():
            App().download_manager.remove(download)

#######################
# PRIVATE             #
#######################
    def __populate(self):
        """
            Populate listbox
        """
        clear = False
        for download in reversed(App().download_manager.get()):
            if download.get_destination() is None:
                continue
            child = DownloadRow(download, False)
            child.connect("destroy",
                          lambda x: self.__calculate_height())
            child.show()
            self.__listbox.append(child)
        for download in reversed(App().download_manager.get_finished()):
            if download.get_destination() is None:
                continue
            child = DownloadRow(download, True)
            child.connect("destroy",
                          lambda x: self.__calculate_height())
            clear = True
            child.show()
            self.__listbox.append(child)
        # GTK4: no size-allocate; measure once the rows are laid out
        GLib.idle_add(lambda: self.__calculate_height() and False)
        self.__clear_button.set_sensitive(clear)

    def __calculate_height(self):
        """
            Update popover height request
        """
        height = 0
        # GTK4: iterate listbox by index
        i = 0
        row = self.__listbox.get_row_at_index(i)
        while row is not None:
            if row.is_visible():
                height += row.get_height()
            i += 1
            row = self.__listbox.get_row_at_index(i)
        max_height = int(self.get_ancestor(Gtk.Window).get_height() * 0.6)
        if height > max_height:
            height = max_height
        self.__scrolled.set_size_request(400, height)

    def __on_row_activated(self, listbox, row):
        """
            Launch row if download finished
            @param listbox as Gtk.ListBox
            @param row as Row
        """
        try:
            if row.finished:
                open_uri(self.__window, row.download.get_destination())
                self.hide()
        except Exception as e:
            Logger.error("DownloadsPopover::__on_row_activated(): %s", e)

    def __on_map(self, widget):
        """
            Setup widget
            @param widget as Gtk.Widget
        """
        App().download_manager.connect("download-start",
                                       self.__on_download_start)
        App().download_manager.connect("download-finish",
                                       self.__on_download_finish)
        self.set_size_request(400, -1)

    def __on_unmap(self, widget):
        """
            Clean up widget
            @param widget as Gtk.Widget
        """
        # GTK4: destroy all listbox rows by index
        row = self.__listbox.get_row_at_index(0)
        while row is not None:
            self.__listbox.remove(row)
            row = self.__listbox.get_row_at_index(0)
        App().download_manager.disconnect_by_func(self.__on_download_start)
        App().download_manager.disconnect_by_func(self.__on_download_finish)

    def __on_download_start(self, download_manager, download_name):
        """
            Add download
            @param download manager as Download Manager
            @param download_name as str
        """
        for download in App().download_manager.get():
            if download.get_destination() is None:
                continue
            if str(download) == download_name:
                child = DownloadRow(download, False)
                # GTK4 has no size-allocate signal: measure once laid out
                child.connect("destroy",
                              lambda x: self.__calculate_height())
                self.__listbox.append(child)
                GLib.idle_add(lambda: self.__calculate_height() and False)
                break

    def __on_download_finish(self, download_manager):
        """
            Update clear button
            @param download manager as Download Manager
        """
        self.__clear_button.set_sensitive(True)
