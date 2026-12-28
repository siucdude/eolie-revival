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

from gi.repository import Gtk, Gio, GLib

from gettext import gettext as _
from urllib.parse import urlparse

from eolie.menu_languages import LanguagesMenu
from eolie.menu_scripts import ScriptsMenu
from eolie.menu_user_scripts import UserScriptsMenu
from eolie.define import App
from eolie.utils import get_resource_path, get_safe_netloc


class ToolbarMenu(Gtk.PopoverMenu):
    """
        Gtk.PopoverMenu showing main menu
    """

    def __init__(self, uri, window):
        """
            Init self
            @param uri as str
            @param window as Window
        """
        # GTK4: a menu model with custom widgets. GTK3 used GtkModelButton
        # rows with "menu-name" submenus: the type is private in GTK4 and
        # its submenus need the PopoverMenu's own stack, so the Scripts and
        # Spell checking submenus could not be opened.
        Gtk.PopoverMenu.__init__(self)
        self.__uri = uri
        self.__window = window
        builder = Gtk.Builder()
        builder.add_from_file(
            get_resource_path("/org/gnome/Eolie/ToolbarMenu.ui"))
        fullscreen_button = builder.get_object("fullscreen_button")
        if self.__window.is_fullscreen:
            fullscreen_button.set_active(True)
            fullscreen_button.set_tooltip_text(_("Leave fullscreen"))
        else:
            fullscreen_button.set_tooltip_text(_("Enter fullscreen"))
        builder.get_object("save_button").connect(
            "clicked", self._on_save_button_clicked)
        builder.get_object("print_button").connect(
            "clicked", self._on_print_button_clicked)
        fullscreen_button.connect("toggled",
                                  self._on_fullscreen_button_toggled)
        builder.get_object("unzoom_button").connect(
            "clicked", self._on_unzoom_button_clicked)
        builder.get_object("default_zoom_button").connect(
            "clicked", self._on_default_zoom_button_clicked)
        builder.get_object("zoom_button").connect(
            "clicked", self._on_zoom_button_clicked)
        webview = self.__window.container.webview
        builder.get_object("default_zoom_button").set_label(
            "{} %".format(webview.get_zoom_percent()))
        netloc = get_safe_netloc(uri)
        parsed = urlparse(uri)

        menu = Gio.Menu.new()
        section = Gio.Menu.new()
        section.append_item(self.__custom_item("actions"))
        section.append_item(self.__custom_item("zoom"))
        menu.append_section(None, section)
        customs = {"actions": builder.get_object("actions_box"),
                   "zoom": builder.get_object("zoom_box")}

        # Spell checking
        languages = Gio.Menu.new()
        languages.append_item(self.__custom_item("languages"))
        section = Gio.Menu.new()
        section.append_submenu(_("Spell checking"), languages)
        customs["languages"] = LanguagesMenu(uri)

        if parsed.scheme in ["http", "https"]:
            # Content blocker exceptions for this site
            filtering = Gio.Menu.new()
            labels = {"block-ads": _("Show ads"),
                      "block-popups": _("Show popups"),
                      "block-images": _("Show images"),
                      "block-medias": _("Show multimedia")}
            for blocker in ["block-ads", "block-popups",
                            "block-images", "block-medias"]:
                if not App().settings.get_value(blocker):
                    continue
                content_blocker = App().get_content_blocker(blocker)
                exception = content_blocker.exceptions.is_domain_exception(
                    netloc)
                action = Gio.SimpleAction.new_stateful(
                    "%s-exception" % blocker,
                    None,
                    GLib.Variant.new_boolean(exception))
                action.connect("change-state",
                               self.__on_exception_change_state,
                               netloc,
                               blocker)
                window.add_action(action)
                filtering.append(labels[blocker],
                                 "win.%s-exception" % blocker)
            menu.append_section(None, section)
            if filtering.get_n_items():
                menu.append_section(_("Filtering"), filtering)
            section = Gio.Menu.new()
            # Scripts
            if App().settings.get_value("block-scripts"):
                scripts = Gio.Menu.new()
                scripts.append_item(self.__custom_item("scripts"))
                section.append_submenu(_("Scripts"), scripts)
                customs["scripts"] = ScriptsMenu(uri, self.__window)
            # User scripts
            user_scripts = UserScriptsMenu.scripts_for(webview)
            if user_scripts:
                on_page = Gio.Menu.new()
                on_page.append_item(self.__custom_item("user_scripts"))
                section.append_submenu(_("Scripts on this page"), on_page)
                customs["user_scripts"] = UserScriptsMenu(user_scripts,
                                                          webview)
            # Audio policy
            netloc_audio = App().websettings.get("audio", uri)
            action = Gio.SimpleAction.new_stateful(
                    "audio-policy",
                    None,
                    GLib.Variant.new_boolean(netloc_audio))
            action.connect("change-state",
                           self.__on_audio_policy_change_state,
                           uri)
            window.add_action(action)
            section.append(_("Allow audio"), "win.audio-policy")
            # Night mode
            night_mode = App().settings.get_value("night-mode")
            netloc_night_mode = App().websettings.get("night_mode", uri)
            enabled = night_mode and netloc_night_mode in [1, None]
            action = Gio.SimpleAction.new_stateful(
                    "night-mode",
                    None,
                    GLib.Variant.new_boolean(enabled))
            action.connect("change-state",
                           self.__on_night_mode_change_state,
                           uri)
            window.add_action(action)
            section.append(_("Night mode"), "win.night-mode")
            menu.append_section(netloc, section)
        else:
            menu.append_section(None, section)

        self.set_menu_model(menu)
        for name, widget in customs.items():
            self.add_child(widget, name)

    @staticmethod
    def __custom_item(name):
        """
            Menu item showing the custom widget added as name
            @param name as str
            @return Gio.MenuItem
        """
        item = Gio.MenuItem.new(None, None)
        item.set_attribute_value("custom", GLib.Variant.new_string(name))
        return item

#######################
# PROTECTED           #
#######################
    def _on_print_button_clicked(self, button):
        """
            Print current page
            @param button as Gtk.button
        """
        button.get_ancestor(Gtk.Popover).hide()
        action = self.__window.lookup_action("shortcut")
        action.activate(GLib.Variant("s", "print"))

    def _on_save_button_clicked(self, button):
        """
            Save current page
            @param button as Gtk.Button
        """
        button.get_ancestor(Gtk.Popover).hide()
        action = self.__window.lookup_action("shortcut")
        action.activate(GLib.Variant("s", "save"))

    def _on_zoom_button_clicked(self, button):
        """
            Zoom current page
            @param button as Gtk.Button
        """
        webview = self.__window.container.webview
        current = webview.zoom_in()
        button.set_label("{} %".format(current))

    def _on_unzoom_button_clicked(self, button):
        """
            Unzoom current page
            @param button as Gtk.Button
        """
        webview = self.__window.container.webview
        current = webview.zoom_out()
        button.set_label("{} %".format(current))

    def _on_fullscreen_button_toggled(self, button):
        """
            Restore default zoom level
            @param button as Gtk.ToggleButton
        """
        button.get_ancestor(Gtk.Popover).hide()
        if button.get_active():
            if not self.__window.is_fullscreen:
                self.__window.fullscreen()
        else:
            if self.__window.is_fullscreen:
                self.__window.unfullscreen()

    def _on_default_zoom_button_clicked(self, button):
        """
            Restore default zoom level
            @param button as Gtk.Button
        """
        webview = self.__window.container.webview
        current = webview.zoom_default()
        button.set_label("{} %".format(current))

#######################
# PRIVATE             #
#######################
    def __on_exception_change_state(self, action, param, domain, blocker):
        """
            Set option value
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
            @param domain as str
            @param blocker as str
        """
        action.set_state(param)
        content_blocker = App().get_content_blocker(blocker)
        if content_blocker.exceptions.is_domain_exception(domain):
            content_blocker.exceptions.remove_domain_exception(domain)
        else:
            content_blocker.exceptions.add_domain_exception(domain)
        content_blocker.exceptions.save()
        content_blocker.update()
        self.__window.container.webview.reload()

    def __on_night_mode_change_state(self, action, param, uri):
        """
            Set night mode value
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
            @param uri as str
        """
        action.set_state(param)
        App().websettings.set("night_mode", uri, param.get_boolean())
        self.__window.container.webview.night_mode()

    def __on_audio_policy_change_state(self, action, param, uri):
        """
            Set audio policy for URI
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
            @param uri as str
        """
        action.set_state(param)
        value = param.get_boolean()
        App().websettings.set("audio", uri, value)
        from eolie.webview import apply_site_audio
        apply_site_audio(uri)
