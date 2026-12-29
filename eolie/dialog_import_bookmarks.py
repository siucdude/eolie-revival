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

from gi.repository import Gtk, GLib, Gio, Adw

from gettext import gettext as _
import configparser
import glob
import os

from eolie.define import App
from eolie.logger import Logger

# Chromium-family browsers: (name, config dir relative to home)
CHROMIUM_BROWSERS = [
    ("Brave", ".config/BraveSoftware/Brave-Browser"),
    ("Google Chrome", ".config/google-chrome"),
    ("Chromium", ".config/chromium"),
    ("Chromium (Snap)", "snap/chromium/common/chromium"),
    ("Vivaldi", ".config/vivaldi"),
    ("Microsoft Edge", ".config/microsoft-edge"),
]

# Firefox installs: (suffix, profiles.ini relative to home)
FIREFOX_INSTALLS = [
    ("", ".mozilla/firefox/profiles.ini"),
    (" (Snap)", "snap/firefox/common/.mozilla/firefox/profiles.ini"),
    (" (Flatpak)", ".var/app/org.mozilla.firefox/.mozilla/firefox/"
                   "profiles.ini"),
]


def bookmark_sources(home=None):
    """
        Browsers with bookmarks on this computer
        @param home as str (tests)
        @return [(label, function, arg)]
    """
    home = home or GLib.get_home_dir()
    sources = []
    for (suffix, ini) in FIREFOX_INSTALLS:
        ini = os.path.join(home, ini)
        if not os.path.exists(ini):
            continue
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(ini)
        except configparser.Error as e:
            Logger.warning("bookmark_sources(%s): %s", ini, e)
            continue
        for section in parser.sections():
            if not section.startswith("Profile") or \
                    "Path" not in parser[section]:
                continue
            path = parser[section]["Path"]
            if parser[section].get("IsRelative", "1") == "1":
                path = os.path.join(os.path.dirname(ini), path)
            if os.path.exists(os.path.join(path, "places.sqlite")):
                name = parser[section].get("Name", section)
                sources.append(("Firefox%s: %s" % (suffix, name),
                                App().bookmarks.import_firefox, path))
    for (name, config) in CHROMIUM_BROWSERS:
        profiles = sorted(glob.glob(os.path.join(home, config, "*",
                                                 "Bookmarks")))
        for path in profiles:
            profile = os.path.basename(os.path.dirname(path))
            label = name if profile == "Default" else \
                "%s: %s" % (name, profile)
            sources.append((label, App().bookmarks.import_chromium, path))
    return sources


class ImportBookmarksDialog:
    """
        Import bookmarks dialog
        (GTK3: Gtk.Dialog, deprecated in GTK4)
    """

    def __init__(self, window):
        """
            Init widget
            @param window as Gtk.Window
        """
        self.__window = window
        self.__checks = []
        self.__dialog = Adw.Dialog.new()
        self.__dialog.set_title(_("Import bookmarks"))
        self.__dialog.set_content_width(420)

        headerbar = Adw.HeaderBar.new()
        headerbar.set_show_start_title_buttons(False)
        headerbar.set_show_end_title_buttons(False)
        cancel = Gtk.Button.new_with_mnemonic(_("_Cancel"))
        cancel.connect("clicked", lambda b: self.__dialog.close())
        headerbar.pack_start(cancel)
        self.__import_button = Gtk.Button.new_with_mnemonic(_("_Import"))
        self.__import_button.add_css_class("suggested-action")
        self.__import_button.connect("clicked", self.__on_import_clicked)
        headerbar.pack_end(self.__import_button)

        group = Adw.PreferencesGroup.new()
        group.set_title(_("Import bookmarks from"))
        sources = bookmark_sources()
        if not sources and os.path.exists("/.flatpak-info"):
            group.set_description(_(
                "The Flatpak can't read other browsers. Export your "
                "bookmarks there to an HTML file, and choose it here."))
        try:
            from bs4 import BeautifulSoup
            BeautifulSoup
            sources.append((_("HTML file…"), self.__choose_html, None))
        except Exception as e:
            Logger.info("No HTML bookmarks import: %s", e)
        sources.append((_("XBEL file…"), self.__choose_xbel, None))
        first = None
        for (label, function, arg) in sources:
            check = Gtk.CheckButton.new()
            check.set_group(first)
            check.set_active(first is None)
            first = first or check
            check.source = (function, arg)
            row = Adw.ActionRow.new()
            row.set_title(label)
            if arg is not None:
                row.set_subtitle(arg.replace(GLib.get_home_dir(), "~"))
                row.set_subtitle_lines(1)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            group.add(row)
            self.__checks.append(check)
        if not sources:
            group.set_description(_("No other browser found"))
            self.__import_button.set_sensitive(False)

        page = Adw.PreferencesPage.new()
        page.add(group)
        view = Adw.ToolbarView.new()
        view.add_top_bar(headerbar)
        view.set_content(page)
        self.__dialog.set_child(view)

    def show(self):
        """
            Show dialog
        """
        self.__dialog.present(self.__window)

    def connect_closed(self, callback):
        """
            Run callback when the dialog closes
            @param callback as function
        """
        self.__dialog.connect("closed", callback)

    def import_xbel_file(self, path):
        """
            Import an XBEL file, and say so when it can't be read
            @param path as str
            @return Adw.AlertDialog or None: the message shown
        """
        if App().bookmarks.import_xbel(path):
            return None
        alert = Adw.AlertDialog.new(
            _("Could not import bookmarks"),
            _("This is not an XBEL bookmark file, or it is encrypted. "
              "Your bookmarks were not changed."))
        alert.add_response("close", _("_Close"))
        alert.set_close_response("close")
        alert.present(self.__window)
        return alert

#######################
# PRIVATE             #
#######################
    def __on_import_clicked(self, button):
        """
            Import from the chosen source
            @param button as Gtk.Button
        """
        for check in self.__checks:
            if check.get_active():
                (function, arg) = check.source
                if arg is None:
                    function()
                else:
                    function(arg)
                break
        self.__dialog.close()
        self.__window.close_popovers()

    def __choose_html(self):
        """
            Ask for an HTML bookmarks file
        """
        filechooser = Gtk.FileDialog.new()
        filechooser.set_title(_("Import HTML bookmarks"))
        filechooser.set_accept_label(_("Import"))
        html = Gtk.FileFilter.new()
        html.set_name(_("HTML bookmarks"))
        html.add_mime_type("text/html")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(html)
        filechooser.set_filters(filters)
        filechooser.open(self.__window, None, self.__on_file_chosen)

    def __on_file_chosen(self, dialog, result):
        """
            Import file
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            f = dialog.open_finish(result)
        except GLib.Error:
            return   # dismissed
        path = f.get_path() if f is not None else None
        if path is not None:
            App().bookmarks.import_html(path)

    def __choose_xbel(self):
        """
            Ask for a floccus XBEL file
        """
        filechooser = Gtk.FileDialog.new()
        filechooser.set_title(_("Import XBEL bookmarks"))
        filechooser.set_accept_label(_("Import"))
        xbel = Gtk.FileFilter.new()
        xbel.set_name(_("XBEL bookmarks"))
        xbel.add_pattern("*.xbel")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(xbel)
        filechooser.set_filters(filters)
        filechooser.open(self.__window, None, self.__on_xbel_chosen)

    def __on_xbel_chosen(self, dialog, result):
        """
            Import the XBEL file. HTML import stays on its own callback.
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            f = dialog.open_finish(result)
        except GLib.Error:
            return   # dismissed
        path = f.get_path() if f is not None else None
        if path is not None:
            self.import_xbel_file(path)
