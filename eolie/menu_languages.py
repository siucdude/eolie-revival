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

from gi.repository import Gtk, GLib

import json
import os
import re

# GtkSpell (GTK3-only) used to list languages. WebKit's own spell checker
# (Enchant) reads Hunspell dictionaries, so list those files directly.
DICTIONARY_DIRS = [os.path.join(GLib.get_user_config_dir(), "enchant",
                                "hunspell"),
                   "/usr/share/hunspell", "/usr/share/myspell",
                   "/usr/share/myspell/dicts"]
ISO_CODES_DIR = "/usr/share/iso-codes/json"


def get_dictionary_codes():
    """
        Installed spell-check dictionaries, e.g. ["en_GB", "pl_PL"]
        @return [str]
    """
    codes = set()
    for directory in DICTIONARY_DIRS:
        if os.path.isdir(directory):
            for name in os.listdir(directory):
                code = name[:-4]
                # skip variants like de_AT_frami and hyphenation files
                if name.endswith(".dic") and \
                        re.fullmatch(r"[a-z]{2,3}(_[A-Z]{2})?", code):
                    codes.add(code)
    return sorted(codes)


def _load_iso(name, key, code_field):
    try:
        with open(os.path.join(ISO_CODES_DIR, name)) as f:
            return {item[code_field]: item["name"]
                    for item in json.load(f)[key] if code_field in item}
    except (OSError, ValueError, KeyError):
        return {}


_LANGUAGES = None
_COUNTRIES = None


def get_language_name(code):
    """
        Human name for a dictionary code: "pl_PL" -> "Polish (Poland)"
        @param code as str
        @return str
    """
    global _LANGUAGES, _COUNTRIES
    if _LANGUAGES is None:
        _LANGUAGES = _load_iso("iso_639-3.json", "639-3", "alpha_2")
        _LANGUAGES.update(_load_iso("iso_639-3.json", "639-3", "alpha_3"))
        _COUNTRIES = _load_iso("iso_3166-1.json", "3166-1", "alpha_2")
    lang, _sep, country = code.partition("_")
    name = _LANGUAGES.get(lang, lang)
    if country:
        name = "%s (%s)" % (name, _COUNTRIES.get(country, country))
    return name

from eolie.helper_gestures import GesturesHelper
from eolie.define import App
from eolie.utils import get_resource_path


class LanguageRow(Gtk.ListBoxRow, GesturesHelper):
    """
        Language row (Allowing to select a language for uri)
    """

    def __init__(self, uri, name, code):
        """
            Init row
            @param uri as str
            @param name as str
            @param code as str
        """
        Gtk.ListBoxRow.__init__(self)
        self.__uri = uri
        self.__code = code
        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        grid.show()
        label = Gtk.Label.new(name)
        label.set_hexpand(True)
        label.set_property("halign", Gtk.Align.START)
        label.show()
        self.__check = Gtk.CheckButton()
        self.__check.show()
        grid.append(self.__check)
        grid.append(label)
        self.set_child(grid)
        GesturesHelper.__init__(self, self)
        user_code = ""
        codes = App().websettings.get_languages(uri)
        if not codes:
            codes = []
            locales = GLib.get_language_names()
            if locales:
                user_code = locales[0].split(".")[0]
                codes = [user_code]
        self.__check.set_active(codes is not None and code in codes)
        self.__check.connect("toggled", self.__on_check_toggled)

#######################
# PROTECTED           #
#######################
    def _on_primary_press_gesture(self, x, y, event):
        """
            Toggle check button
            @param x as int
            @param y as int
            @param event as Gdk.Event
        """
        toggled = not self.__check.get_active()
        self.__check.set_active(toggled)

#######################
# PRIVATE             #
#######################
    def __on_check_toggled(self, check):
        """
            Save state
            @param check as Gtk.CheckButton
        """
        active = check.get_active()
        if active:
            App().websettings.add_language(self.__code, self.__uri)
        else:
            App().websettings.remove_language(self.__code, self.__uri)
        App().active_window.container.webview.update_spell_checking(
            self.__uri)


class LanguagesMenu(Gtk.Box):
    """
        Widget showing languages and allowing user to enable/disable
        spell check
    """

    def __init__(self, uri):
        """
            Init widget
            @param uri as str
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.__uri = uri
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/LanguagesMenu.ui"))
        self.__switch = builder.get_object("switch")
        self.__listbox = builder.get_object("listbox")
        languages_widget = builder.get_object("languages")
        self.append(languages_widget)
        # Connect signals manually (GTK4: builder.connect_signals removed)
        # map signal was on grid with object="listbox"
        languages_widget.connect("map", lambda w: self._on_map(self.__listbox))
        # state-set was on switch with object="listbox"
        if self.__switch:
            self.__switch.connect("state-set",
                                  lambda sw, state: self._on_state_set(
                                      self.__listbox, state))

#######################
# PROTECTED           #
#######################
    def _on_map(self, listbox):
        """
            Populate languages
            @param listbox as Gtk.ListBox
        """
        enable_spell_checking = App().settings.get_value("enable-spell-check")
        self.__switch.set_active(enable_spell_checking)
        if listbox.get_first_child() is None:
            for language in get_dictionary_codes():
                row = LanguageRow(self.__uri, get_language_name(language),
                                  language)
                row.show()
                listbox.append(row)

    def _on_state_set(self, listbox, state):
        """
            Save spell checking state
            @param listbox as Gtk.ListBox
            @param state as bool
        """
        App().settings.set_value("enable-spell-check",
                                 GLib.Variant("b", state))
        listbox.set_sensitive(state)
        for window in App().windows:
            for webview in window.container.webviews:
                context = webview.get_context()
                context.set_spell_checking_enabled(state)
