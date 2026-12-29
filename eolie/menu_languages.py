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

# GtkSpell (GTK3-only) used to list languages. WebKit's spell checker is
# Enchant, and Enchant 2 reads Hunspell pairs (*.dic and *.aff) from
# ~/.config/enchant/hunspell and from <system data dir>/hunspell.
# The Flatpak runtime's data dir has none. Eolie ships en_US and, inside
# Flatpak, also sees the host's dictionaries under /run/host (host-os).
_CODE = re.compile(r"[a-z]{2,3}(_[A-Z]{2})?")
_HOST_SHARE = "/run/host/usr/share"
ISO_CODES_DIR = "/usr/share/iso-codes/json"


def bundled_dictionary_dir():
    """
        Hunspell files shipped with Eolie
        @return str
    """
    from eolie.utils import get_resource_path
    return get_resource_path("/org/gnome/Eolie/hunspell")


def enchant_dictionary_directories():
    """
        Directories Enchant 2 searches
        @return [str]
    """
    dirs = [os.path.join(GLib.get_user_config_dir(), "enchant", "hunspell")]
    for base in GLib.get_system_data_dirs():
        dirs.append(os.path.join(base, "hunspell"))
    return dirs


def dictionary_directories():
    """
        Directories the language menu lists
        @return [str]
    """
    dirs = enchant_dictionary_directories()
    dirs.append(bundled_dictionary_dir())
    bases = list(GLib.get_system_data_dirs()) + [_HOST_SHARE]
    dirs.append(os.path.join(_HOST_SHARE, "hunspell"))
    for base in bases:
        dirs.append(os.path.join(base, "myspell"))
        dirs.append(os.path.join(base, "myspell", "dicts"))
    return dirs


def dictionary_source_directories():
    """
        Directories holding dictionaries Enchant does not search. The
        host's go first: distributions ship newer lists than ours.
        @return [str]
    """
    dirs = [os.path.join(_HOST_SHARE, "hunspell")]
    for base in list(GLib.get_system_data_dirs()) + [_HOST_SHARE]:
        dirs.append(os.path.join(base, "myspell"))
        dirs.append(os.path.join(base, "myspell", "dicts"))
    dirs.append(bundled_dictionary_dir())
    return dirs


def _codes_in(directory):
    """
        Dictionary codes in directory. Variants such as de_AT_frami and
        hyphenation files are skipped.
        @param directory as str
        @return [str]
    """
    if not os.path.isdir(directory):
        return []
    codes = []
    for name in os.listdir(directory):
        code = name[:-4]
        if name.endswith(".dic") and _CODE.fullmatch(code):
            codes.append(code)
    return codes


def get_dictionary_codes(directories=None):
    """
        Installed spell-check dictionaries, e.g. ["en_GB", "pl_PL"]
        @param directories as [str] or None for the menu's directories
        @return [str]
    """
    if directories is None:
        directories = dictionary_directories()
    codes = set()
    for directory in directories:
        codes.update(_codes_in(directory))
    return sorted(codes)


def default_spell_languages():
    """
        Spell-check language when the site has not chosen one.
        The process locale when that dictionary is installed. Otherwise
        a dictionary for the same language, then en_US (the one Eolie
        ships), then whatever is installed. A locale such as C is not a
        Hunspell code, and WebKit then reports no language.
        @return [str] or None
    """
    installed = get_dictionary_codes()
    locales = GLib.get_language_names()
    code = locales[0].split(".")[0] if locales else ""
    if code and code in installed:
        return [code]
    lang = code.split("_")[0] if code else ""
    if lang and lang not in ("C", "POSIX"):
        matches = [item for item in installed
                   if item == lang or item.startswith(lang + "_")]
        if "en_US" in matches:
            return ["en_US"]
        if matches:
            return [matches[0]]
    if "en_US" in installed:
        return ["en_US"]
    if installed:
        return [installed[0]]
    return None


def _inside(path, directory):
    """
        @param path as str
        @param directory as str
        @return bool
    """
    path = os.path.realpath(path)
    directory = os.path.realpath(directory)
    return path == directory or path.startswith(directory + os.sep)


def _is_our_link(path, source_dirs):
    """
        True for a symlink into source_dirs, and for a dead one: an install
        that moved or was removed left it.
        @param path as str
        @param source_dirs as [str]
        @return bool
    """
    if not os.path.islink(path):
        return False
    return not os.path.exists(path) or any(
        _inside(path, source) for source in source_dirs
        if os.path.isdir(source))


def _drop_our_links(user_dir, code, source_dirs):
    """
        Remove symlinks this module made for code
        @param user_dir as str
        @param code as str
        @param source_dirs as [str]
    """
    for ext in (".dic", ".aff"):
        dest = os.path.join(user_dir, code + ext)
        if _is_our_link(dest, source_dirs):
            os.remove(dest)


def _link_file(src, dest, source_dirs):
    """
        Point dest at src. A regular file, or a working symlink to
        somewhere else, is left alone.
        @param src as str
        @param dest as str
        @param source_dirs as [str]
        @return bool
    """
    if os.path.lexists(dest):
        if os.path.islink(dest) and \
                os.path.realpath(dest) == os.path.realpath(src):
            return True
        if _is_our_link(dest, source_dirs):
            os.remove(dest)
        else:
            return False
    os.symlink(src, dest)
    return True


def publish_bundled_dictionaries(user_dir=None, system_dirs=None,
                                 source_dirs=None):
    """
        Symlink dictionaries Enchant would not see into its user hunspell
        directory. A dictionary Enchant already searches wins. A symlink
        made here is removed once that code is visible to Enchant.
        @param user_dir as str or None
        @param system_dirs as [str] or None
        @param source_dirs as [str] or None
    """
    if user_dir is None:
        user_dir = os.path.join(GLib.get_user_config_dir(), "enchant",
                                "hunspell")
    if system_dirs is None:
        system_dirs = [
            directory for directory in enchant_dictionary_directories()
            if os.path.abspath(directory) != os.path.abspath(user_dir)]
    if source_dirs is None:
        source_dirs = dictionary_source_directories()
    visible = set()
    for directory in system_dirs:
        visible.update(_codes_in(directory))
    linked = set()
    for directory in source_dirs:
        if not os.path.isdir(directory):
            continue
        for code in _codes_in(directory):
            if code in visible:
                _drop_our_links(user_dir, code, source_dirs)
                continue
            if code in linked:
                continue
            dic_src = os.path.join(directory, code + ".dic")
            aff_src = os.path.join(directory, code + ".aff")
            if not (os.path.isfile(dic_src) and os.path.isfile(aff_src)):
                continue
            os.makedirs(user_dir, exist_ok=True)
            dic_ok = _link_file(
                dic_src, os.path.join(user_dir, code + ".dic"), source_dirs)
            aff_ok = _link_file(
                aff_src, os.path.join(user_dir, code + ".aff"), source_dirs)
            if dic_ok and aff_ok:
                linked.add(code)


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
        codes = App().websettings.get_languages(uri)
        # None: no saved choice, so the row matches the language WebKit
        # is given. An empty saved list stays empty.
        if codes is None:
            codes = default_spell_languages() or []
        self.__check.set_active(code in codes)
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
