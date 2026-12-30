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

from gettext import gettext as _

from gi.repository import Adw, Gio, GLib, Gtk

from eolie.define import App
from eolie.user_script import with_header
from eolie.user_script_install import (MAX_FILE, Downloader, install,
                                       sites_text, tell)
from eolie.utils import ask_confirmation

NEW_SCRIPT = """// ==UserScript==
// @name        %s
// @namespace   eolie
// @match       https://example.org/*
// @grant       none
// ==/UserScript==

"""

NEW_STYLE = """/* ==UserStyle==
@name        %s
@namespace   eolie
==/UserStyle== */

@-moz-document domain("example.org") {
}
"""


class UserScriptPage(Adw.NavigationPage):
    """
        One script: its switches and its text
    """

    def __init__(self, stored):
        """
            Init page
            @param stored as StoredScript
        """
        Adw.NavigationPage.__init__(self)
        self.__id = stored.id
        self.set_title(stored.script.name or _("Unnamed script"))
        header = Adw.HeaderBar.new()
        remove = Gtk.Button.new_with_mnemonic(_("_Remove"))
        remove.add_css_class("destructive-action")
        remove.connect("clicked", self.__on_remove_clicked)
        header.pack_end(remove)
        group = Adw.PreferencesGroup.new()
        self.__sites = Adw.ActionRow.new()
        self.__sites.set_title(_("Sites"))
        self.__sites.set_use_markup(False)
        self.__sites.set_subtitle_lines(3)
        group.add(self.__sites)
        private = Adw.SwitchRow.new()
        private.set_title(_("Run in private pages"))
        private.set_active(stored.private)
        private.connect("notify::active", lambda row, _pspec:
                        App().user_scripts.set_private(self.__id,
                                                       row.get_active()))
        group.add(private)
        self.__buffer = Gtk.TextBuffer.new()
        self.__buffer.set_text(stored.script.text)
        self.__buffer.set_modified(False)
        view = Gtk.TextView.new_with_buffer(self.__buffer)
        view.set_monospace(True)
        view.set_top_margin(10)
        view.set_bottom_margin(10)
        view.set_left_margin(10)
        view.set_right_margin(10)
        view.set_accepts_tab(False)
        view.update_property([Gtk.AccessibleProperty.LABEL], [_("Text")])
        scrolled = Gtk.ScrolledWindow.new()
        scrolled.set_child(view)
        scrolled.set_vexpand(True)
        scrolled.add_css_class("card")
        scrolled.set_overflow(Gtk.Overflow.HIDDEN)
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.append(group)
        box.append(scrolled)
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(header)
        toolbar.set_content(box)
        self.set_child(toolbar)
        self.__show_sites()
        # Saved on the way out, however the page is left
        self.connect("unmap", self.__on_unmap)

    def save(self):
        """
            Save the text
        """
        stored = App().user_scripts.get(self.__id)
        if stored is None or not self.__buffer.get_modified():
            return
        self.__buffer.set_modified(False)
        text = self.__buffer.get_text(self.__buffer.get_start_iter(),
                                      self.__buffer.get_end_iter(), True)
        App().user_scripts.set_text(self.__id, text)
        missing = App().user_scripts.get(self.__id).missing_files
        if missing:
            script_id = self.__id

            def on_files(files, _failed):
                # The list says so if one is still missing
                if App().user_scripts.get(script_id) is not None:
                    App().user_scripts.set_text(script_id, text, files)
            Downloader(missing, on_files)

#######################
# PRIVATE             #
#######################
    def __show_sites(self):
        """
            Show the sites
        """
        script = App().user_scripts.get(self.__id).script
        self.__sites.set_subtitle(_("Every site") if script.every_site else
                                  ", ".join(script.sites()) or _("No sites"))

    def __on_unmap(self, page):
        """
            Save the text
            @param page as Adw.NavigationPage
        """
        self.save()

    def __on_remove_clicked(self, button):
        """
            Ask, then remove the script
            @param button as Gtk.Button
        """
        def remove():
            App().user_scripts.remove(self.__id)
            self.activate_action("navigation.pop", None)
        ask_confirmation(self, _("Remove “%s”?") % self.get_title(),
                         _("_Remove"), remove,
                         body=_("What it saved is removed too."))


class UserScriptsPage(Adw.NavigationPage):
    """
        The list of user scripts
    """

    def __init__(self, dialog):
        """
            Init page
            @param dialog as SettingsView
        """
        Adw.NavigationPage.__init__(self)
        self.set_title(_("User scripts"))
        self.__dialog = dialog
        self.__rows = []
        self.__switching = False
        header = Adw.HeaderBar.new()
        menu = Gio.Menu.new()
        actions = Gio.SimpleActionGroup.new()
        for (name, label, callback) in (
                ("file", _("From a _file…"), self.__on_file),
                ("script", _("New _script"), self.__on_new_script),
                ("style", _("New s_tyle"), self.__on_new_style)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            actions.add_action(action)
            menu.append(label, "scripts." + name)
        self.insert_action_group("scripts", actions)
        self.__add_button = Gtk.MenuButton.new()
        self.__add_button.set_icon_name("list-add-symbolic")
        self.__add_button.set_tooltip_text(_("Add…"))
        self.__add_button.set_menu_model(menu)
        header.pack_end(self.__add_button)
        self.__group = Adw.PreferencesGroup.new()
        self.__group.set_description(
            _("A script can read and change every page of its sites. Add only "
              "those you trust. Changes show when a page is next loaded."))
        page = Adw.PreferencesPage.new()
        page.add(self.__group)
        self.__empty = Adw.StatusPage.new()
        self.__empty.set_icon_name("application-x-addon-symbolic")
        self.__empty.set_title(_("No user scripts"))
        self.__empty.set_description(
            _("They change how a site looks or works. Click a link to a "
              "script on the web, or add one from a file."))
        self.__stack = Gtk.Stack.new()
        self.__stack.add_named(page, "list")
        self.__stack.add_named(self.__empty, "empty")
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.__stack)
        self.set_child(toolbar)
        self.__changed_id = None
        self.connect("map", self.__on_map)
        self.connect("unmap", self.__on_unmap)

    def add_file(self, f):
        """
            Add the script of a file
            @param f as Gio.File
        """
        try:
            size = f.query_info("standard::size", Gio.FileQueryInfoFlags.NONE,
                                None).get_size()
            if size > MAX_FILE:
                raise ValueError("too large")
            text = f.load_contents(None)[1].decode("utf-8")
        except (GLib.Error, ValueError):
            tell(self.__dialog, _("This script cannot be added"),
                 _("The file is not a text file, or is too large."))
            return
        name = f.get_basename()
        is_style = name.lower().endswith(".css")
        install(self.__dialog, with_header(text, name, is_style), is_style)

#######################
# PRIVATE             #
#######################
    def __populate(self, *ignore):
        """
            Show the scripts
        """
        for row in self.__rows:
            self.__group.remove(row)
        self.__rows = []
        for stored in App().user_scripts.scripts:
            row = Adw.ActionRow.new()
            row.set_use_markup(False)
            row.set_title(stored.script.name or _("Unnamed script"))
            row.set_title_lines(1)
            row.set_subtitle_lines(1)
            if stored.missing_files:
                row.set_subtitle(_("Does not run: a file it needs is missing"))
            elif stored.script.is_style:
                row.set_subtitle(_("%s, style") % sites_text(stored.script))
            else:
                row.set_subtitle(sites_text(stored.script))
            switch = Gtk.Switch.new()
            switch.set_valign(Gtk.Align.CENTER)
            switch.set_active(stored.enabled)
            switch.update_property([Gtk.AccessibleProperty.LABEL],
                                   [_("Run this script")])
            switch.connect("notify::active", self.__on_switch, stored.id)
            row.add_suffix(switch)
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.set_activatable(True)
            row.connect("activated", self.__on_row_activated, stored.id)
            self.__group.add(row)
            self.__rows.append(row)
        self.__stack.set_visible_child_name("list" if self.__rows else "empty")

    def __open(self, stored):
        """
            Open the page of a script
            @param stored as StoredScript
        """
        self.__dialog.push_subpage(UserScriptPage(stored))

    def __new_name(self, name):
        """
            A name no script has
            @param name as str
            @return str
        """
        names = [stored.script.name for stored in App().user_scripts.scripts]
        number = 1
        wanted = name
        while wanted in names:
            number += 1
            wanted = "%s %d" % (name, number)
        return wanted

    def __on_map(self, page):
        """
            Follow the list
            @param page as Adw.NavigationPage
        """
        if self.__changed_id is None:
            self.__changed_id = App().user_scripts.connect(
                "changed", self.__on_changed)
        self.__populate()

    def __on_unmap(self, page):
        """
            Stop following the list
            @param page as Adw.NavigationPage
        """
        if self.__changed_id is not None:
            App().user_scripts.disconnect(self.__changed_id)
            self.__changed_id = None

    def __on_changed(self, scripts):
        """
            Show the list again
            @param scripts as UserScripts
        """
        # A switch that was used here shows its state already, and keeps the
        # keyboard
        if not self.__switching:
            self.__populate()

    def __on_switch(self, switch, _pspec, script_id):
        """
            Switch a script on or off
            @param switch as Gtk.Switch
            @param script_id as str
        """
        self.__switching = True
        App().user_scripts.set_enabled(script_id, switch.get_active())
        self.__switching = False

    def __on_row_activated(self, row, script_id):
        """
            Open the page of a script
            @param row as Adw.ActionRow
            @param script_id as str
        """
        stored = App().user_scripts.get(script_id)
        if stored is not None:
            self.__open(stored)

    def __on_file(self, *ignore):
        """
            Choose a file
        """
        dialog = Gtk.FileDialog.new()
        dialog.set_title(_("Select a user script"))
        files = Gtk.FileFilter.new()
        files.set_name(_("User scripts and styles"))
        files.add_pattern("*.js")
        files.add_pattern("*.css")
        dialog.set_default_filter(files)
        parent = self.__dialog.get_root() if self.__dialog is not None else None
        if not isinstance(parent, Gtk.Window):
            parent = App().active_window
        dialog.open(parent, None, self.__on_file_chosen)

    def __on_file_chosen(self, dialog, result):
        """
            Add the chosen file
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            f = dialog.open_finish(result)
        except GLib.Error:
            # Cancelled
            return
        self.add_file(f)

    def __on_new_script(self, *ignore):
        """
            Start a script
        """
        self.__open(App().user_scripts.add(
            NEW_SCRIPT % self.__new_name(_("My script"))))

    def __on_new_style(self, *ignore):
        """
            Start a style
        """
        self.__open(App().user_scripts.add(
            NEW_STYLE % self.__new_name(_("My style")), True))
