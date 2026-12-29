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

from gi.repository import GObject, GLib, Gio, Gtk

from time import time
import os

from eolie.define import App
from eolie.utils import get_resource_path, emit_signal
from eolie.utils import open_uri


def lost_in_flatpak(path, info="/.flatpak-info"):
    """
        The Flatpak sees the download folder and what the file window gave it,
        not the rest of the home folder. Writing there works, but in a
        temporary place on the same file system as /: the files are gone when
        Eolie closes.
        @param path as str
        @param info as str
        @return bool
    """
    if not os.path.exists(info):
        return False
    try:
        return os.stat(path).st_dev == os.stat("/").st_dev
    except OSError:
        return True


def default_download_dir():
    """
        The desktop's download folder, or ~/Downloads when the desktop has
        none set (GLib then returns None). A Flatpak without access to it
        keeps downloads with its own data, not in a place that is lost
        @return str
    """
    directory = GLib.get_user_special_dir(
        GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    home = GLib.get_home_dir()
    if lost_in_flatpak(directory or home):
        directory = GLib.build_filenamev([GLib.get_user_data_dir(),
                                          "Downloads"])
        GLib.mkdir_with_parents(directory, 0o755)
    elif directory is None:
        directory = GLib.build_filenamev([home, "Downloads"])
        GLib.mkdir_with_parents(directory, 0o755)
    return directory


def download_dir_uri():
    """
        Where downloads go: the folder chosen in Settings, or the default one
        when none is chosen or the Flatpak can't reach it
        @return str
    """
    uri = App().settings.get_value("download-uri").get_string()
    if uri:
        try:
            if not lost_in_flatpak(GLib.filename_from_uri(uri)[0]):
                return uri
        except GLib.Error:
            pass
    return GLib.filename_to_uri(default_download_dir(), None)


class DownloadManager(GObject.GObject):
    """
        Downloads Manager
    """
    __gsignals__ = {
        "download-start": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "download-finish": (GObject.SignalFlags.RUN_FIRST, None, ())
    }

    def __init__(self):
        """
            Init download manager
        """
        GObject.GObject.__init__(self)
        self.__downloads = []
        self.__finished = []

    def add(self, download, filename=None):
        """
            Add a download
            @param download as WebKit.Download
            @param filename as str/None
        """
        if download not in self.__downloads:
            self.__downloads.append(download)
            download.connect('finished', self.__on_finished)
            download.connect('failed', self.__on_failed)
            download.connect('decide-destination',
                             self.__on_decide_destination, filename)

    def remove(self, download):
        """
            Remove download
            @param download as WebKit.Download
        """
        if download in self.__downloads:
            self.__downloads.remove(download)
        if download in self.__finished:
            self.__finished.remove(download)

    def get(self):
        """
            Get running downloads
            @return [WebKit.Download]
        """
        return self.__downloads

    def get_finished(self):
        """
            Get finished download
            @return [WebKit.Download]
        """
        return self.__finished

    def cancel(self):
        """
            Cancel all downloads
        """
        for download in self.__downloads:
            download.cancel()

    @property
    def active(self):
        """
            Is download active
            @return bool
        """
        for download in self.__downloads:
            if download.get_estimated_progress() != 1.0:
                return True

#######################
# PRIVATE             #
#######################
    def __on_decide_destination(self, download, filename, wanted_filename):
        """
            Modify destination if needed
            @param download as WebKit.Download
            @param filename as str
            @param wanted_filename as str
        """
        filename = filename.replace("/", "_")
        extension = filename.split(".")[-1]
        if wanted_filename:
            # FIXME We should find a way to pass good extension,
            # fallback to avi
            if extension == filename:
                extension = "avi"
            filename = wanted_filename + "." + extension
        directory_uri = download_dir_uri()
        destination_uri = "%s/%s" % (directory_uri,
                                     GLib.uri_escape_string(filename,
                                                            None,
                                                            False))
        not_ok = True
        i = 1
        try:
            while not_ok:
                f = Gio.File.new_for_uri(destination_uri)
                if f.query_exists():
                    extension_less = filename.replace(".%s" % extension, "")
                    new_filename = "%s_%s.%s" % (extension_less, i, extension)
                    destination_uri = "%s/%s" % (directory_uri,
                                                 GLib.uri_escape_string(
                                                     new_filename,
                                                     None,
                                                     False))
                else:
                    not_ok = False
                i += 1
        except:
            # Fallback to be sure
            destination_uri = "%s/@@%s" % (directory_uri,
                                           GLib.uri_escape_string(
                                               filename,
                                               None,
                                               False))

        # WebKit 6: set_destination() takes an absolute path, not a URI
        download.set_destination(GLib.filename_from_uri(destination_uri)[0])
        emit_signal(self, "download-start", str(download))
        # Notify user about download
        window = App().active_window
        if window is not None:
            window.toolbar.end.show_download(download)

    def __on_finished(self, download):
        """
            @param download as WebKit.Download
        """
        self.remove(download)
        self.__finished.append(download)
        emit_signal(self, "download-finish")
        if App().settings.get_value("open-finished-downloads"):
            # WebKit 6: get_destination() is a path
            f = Gio.File.new_for_path(download.get_destination())
            if f.query_exists():
                open_uri(App().active_window, f.get_uri())

    def __on_failed(self, download, error):
        """
            @param download as WebKit.Download
            @param error as GLib.Error
        """
        self.remove(download)
        self.__finished.append(download)
