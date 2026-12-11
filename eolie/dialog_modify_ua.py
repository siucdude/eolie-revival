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

from gi.repository import Gtk, Adw

from gettext import gettext as _
from urllib.parse import urlparse

from eolie.define import App
from eolie.utils import get_safe_netloc

# (name, user agent). "" keeps WebKitGTK's own string and does not append
# an application token: sites treat "Eolie/…" as an unknown browser.
# Spoofed strings use the frozen formats those browsers send (Dec 2026):
# Firefox 161, Chrome 159 (reduced UA, Chrome/MAJOR.0.0.0), Safari 27.
PRESETS = [
    ("Eolie", ""),
    ("Firefox", "Mozilla/5.0 (X11; Linux x86_64; rv:161.0) "
                "Gecko/20100101 Firefox/161.0"),
    ("Chrome", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"),
    ("Safari (macOS)", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                       "Version/27.0 Safari/605.1.15"),
]


class ModifyUADialog:
    """
        Modify user agent for uri
        (GTK3: Gtk.Dialog with a TreeView, both deprecated in GTK4)
    """

    def __init__(self, uri, window):
        """
            Init widget
            @param uri as str
            @param window as Gtk.Window
        """
        self.__uri = uri
        self.__window = window
        self.__checks = []
        self.__dialog = Adw.Dialog.new()
        self.__dialog.set_title(_("User agent"))
        self.__dialog.set_content_width(520)

        headerbar = Adw.HeaderBar.new()
        headerbar.set_show_start_title_buttons(False)
        headerbar.set_show_end_title_buttons(False)
        cancel = Gtk.Button.new_with_mnemonic(_("_Cancel"))
        cancel.connect("clicked", lambda b: self.__dialog.close())
        headerbar.pack_start(cancel)
        save = Gtk.Button.new_with_mnemonic(_("_Save"))
        save.add_css_class("suggested-action")
        save.connect("clicked", self.__on_save_clicked)
        headerbar.pack_end(save)

        group = Adw.PreferencesGroup.new()
        group.set_description(
            _("How %s sees this browser") % (urlparse(uri).hostname or uri))
        first = None
        for (name, user_agent) in PRESETS:
            check = Gtk.CheckButton.new()
            check.set_group(first)
            first = first or check
            check.user_agent = user_agent
            check.connect("toggled", self.__on_check_toggled)
            row = Adw.ActionRow.new()
            row.set_title(name)
            row.set_subtitle(user_agent or _("WebKitGTK default"))
            row.set_subtitle_lines(1)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            group.add(row)
            self.__checks.append(check)
        self.__entry = Adw.EntryRow.new()
        self.__entry.set_title(_("Custom user agent"))
        self.__entry_changed_id = self.__entry.connect(
            "changed", self.__on_entry_changed)
        custom = Adw.PreferencesGroup.new()
        custom.add(self.__entry)

        page = Adw.PreferencesPage.new()
        page.add(group)
        page.add(custom)
        view = Adw.ToolbarView.new()
        view.add_top_bar(headerbar)
        view.set_content(page)
        self.__dialog.set_child(view)

        user_agent = App().websettings.get("user_agent", self.__uri) or ""
        self.__set_entry(user_agent)
        self.__select_matching(user_agent)

    def show(self):
        """
            Show dialog
        """
        self.__dialog.present(self.__window)

#######################
# PRIVATE             #
#######################
    def __set_entry(self, text):
        """
            Set entry text without matching presets again
            @param text as str
        """
        self.__entry.handler_block(self.__entry_changed_id)
        self.__entry.set_text(text)
        self.__entry.handler_unblock(self.__entry_changed_id)

    def __select_matching(self, user_agent):
        """
            Check the preset with this user agent, if any
            @param user_agent as str
        """
        for check in self.__checks:
            if check.user_agent == user_agent:
                check.set_active(True)
                return
        for check in self.__checks:
            check.set_active(False)

    def __on_check_toggled(self, check):
        """
            Show the chosen preset in the entry
            @param check as Gtk.CheckButton
        """
        if check.get_active():
            self.__set_entry(check.user_agent)

    def __on_entry_changed(self, entry):
        """
            Check the matching preset, if any
            @param entry as Adw.EntryRow
        """
        self.__select_matching(entry.get_text())

    def __on_save_clicked(self, button):
        """
            Save user agent for site, apply it on next load
            @param button as Gtk.Button
        """
        App().websettings.set("user_agent", self.__uri,
                              self.__entry.get_text())
        self.__dialog.close()
        # Applied on URI changes only: apply to open pages of this site now
        netloc = get_safe_netloc(self.__uri)
        for window in App().windows:
            for webview in window.container.webviews:
                if webview.uri and get_safe_netloc(webview.uri) == netloc:
                    webview._set_user_agent(webview.uri)
        current = self.__window.container.webview
        if current.uri and get_safe_netloc(current.uri) == netloc:
            current.reload()
