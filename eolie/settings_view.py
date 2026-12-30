# Copyright (c) 2014-2020 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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

from gi.repository import Gtk, GLib, Gio, Pango, Adw

from gettext import gettext as _

from eolie.utils import get_resource_path, get_current_monitor_model
from eolie.helper_passwords import PasswordsHelper
from eolie.logger import Logger
from eolie.download_manager import download_dir_uri
from eolie.define import App
from eolie.telemetry import HELP_TEXT


class SettingsView(Adw.Bin):
    """
        Settings shown in the place of the page
    """

    __BOOLEAN = ["night-mode", "show-bookmarks-bar", "use-system-fonts",
                 "remember-session", "confirm-quit",
                 "open-finished-downloads", "developer-extras", "do-not-track", "autoplay-videos",
                 "phishing-protection",
                 "remember-passwords", "enable-suggestions", "telemetry"]

    __RANGE = ["min-font-size", "max-popular-items"]
    # (GSettings key, WebKit.Settings property)
    __FONTS = [("font-sans-serif", "sans-serif-font-family"),
               ("font-serif", "serif-font-family"),
               ("font-monospace", "monospace-font-family")]
    __COMBO = ["start-page", "cookie-storage", "history-storage"]
    __ENTRY = ["start-page-custom"]
    __LOCKED_ON = {"use-system-fonts": ["sans-serif_row",
                                        "serif_row",
                                        "monospace_row"]}
    __LOCKED_OFF = {}

    def __init__(self, window):
        """
            Init settings
            @param window as Window
        """
        Adw.Bin.__init__(self)
        self.__window = window
        self.__category = ""
        self.__key = ""
        self.__locked = []
        self.__passwords_helper = PasswordsHelper()
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path(
            "/org/gnome/Eolie/SettingsView.ui"))
        builder.get_object("telemetry_group").set_description(_(HELP_TEXT))
        self.__phishing_row = builder.get_object("phishing-protection_row")
        self.__describe_phishing_list()
        self.__start_page_custom_entry = builder.get_object(
            "start-page-custom_entry")
        for dic in [self.__LOCKED_ON, self.__LOCKED_OFF]:
            for key in dic.keys():
                for locked in dic[key]:
                    widget = builder.get_object(locked)
                    widget.set_name(key)
                    self.__locked.append(widget)
        self.__set_default_zoom_level(builder.get_object("default_zoom_level"))
        self.__download_chooser_button = builder.get_object("download_chooser")
        self.__show_chosen_file(self.__download_chooser_button,
                                download_dir_uri(), "folder-symbolic")
        # Connect action button signals manually (GTK4: builder.connect_signals removed)
        if self.__download_chooser_button:
            self.__download_chooser_button.connect("clicked",
                                                   self._on_download_chooser_clicked)
        # Ids as in SettingsView.ui (the GTK3 file connected these there;
        # a lookup with guessed ids left four of them doing nothing)
        for btn_id, handler in (
                ("search_engines_button", self._on_configure_engines_clicked),
                ("notifications_button",
                 self._on_configure_notifications_clicked),
                ("user_scripts_button", self._on_user_scripts_clicked),
                ("open-downloads_button3", self._on_manage_passwords_clicked),
                ("open-downloads_button4",
                 self._on_clear_personnal_data_clicked)):
            builder.get_object(btn_id).connect("clicked", handler)
        # GTK4: FontDialogButton (family level) replaces GTK3 FontButton
        for key, webkit_key in self.__FONTS:
            button = builder.get_object("%s_button" % key)
            family = App().settings.get_value(key).get_string()
            button.set_font_desc(Pango.FontDescription.from_string(family))
            button.connect("notify::font-desc", self.__on_font_desc_changed,
                           key, webkit_key)
        for setting in self.__BOOLEAN:
            button = builder.get_object("%s_boolean" % setting)
            value = App().settings.get_value(setting).get_boolean()
            # GTK4: set "active" (the knob), "state" alone only lights the
            # track with the knob off. Before the signal: looking at the
            # settings must not save them, a new default would never apply
            button.set_active(value)
            self.__lock_for_boolean(setting, value)
            button.connect("state-set", self._on_boolean_state_set)
        for setting in self.__ENTRY:
            entry = builder.get_object("%s_entry" % setting)
            entry.connect("changed", self._on_entry_changed)
            value = App().settings.get_value(setting).get_string()
            entry.set_text(value)
        for setting in self.__RANGE:
            widget = builder.get_object("%s_range" % setting)
            widget.connect("value-changed", self._on_range_changed)
            value = App().settings.get_value(setting).get_int32()
            widget.set_value(value)
        for setting in self.__COMBO:
            # GTK3 ComboBoxText -> DropDown; item index = enum value
            widget = builder.get_object("%s_combo" % setting)
            widget.set_selected(App().settings.get_enum(setting))
            widget.connect("notify::selected", self._on_combo_changed)
        self.__start_page_custom_entry.set_visible(
            App().settings.get_enum("start-page") == 4)
        # The two pages stay as they are. Task 5 places the nine categories.
        self.__pages = builder.get_object("settings_pages")
        switcher = Adw.ViewSwitcher()
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        switcher.set_stack(self.__pages)
        switcher.set_halign(Gtk.Align.CENTER)
        body = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        body.append(switcher)
        body.append(self.__pages)
        self.__pages.set_vexpand(True)
        root = Adw.NavigationPage.new(body, _("Settings"))
        self.__nav = Adw.NavigationView()
        self.__nav.add(root)
        self.__nav.set_pop_on_escape(False)
        self.__nav.set_vexpand(True)
        self.__search = Gtk.SearchEntry()
        self.__search.set_placeholder_text(_("Search"))
        self.__search.set_hexpand(True)
        self.__search.set_margin_top(6)
        self.__search.set_margin_bottom(6)
        self.__search.set_margin_start(12)
        self.__search.set_margin_end(12)
        outer = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        outer.append(self.__search)
        outer.append(self.__nav)
        self.set_child(outer)
        self.set_hexpand(True)
        self.set_vexpand(True)

    def show_category(self, name, key=""):
        """
            Show one category. Task 5 moves the rows; privacy and passwords
            stay on the Privacy page until then.
            @param name as str
            @param key as str
        """
        names = ("general", "appearance", "start", "tabs", "search",
                 "privacy", "passwords", "websites", "about")
        self.__category = name if name in names else ""
        self.__key = key or ""
        page = "privacy" if name in ("privacy", "passwords") else "general"
        self.__pages.set_visible_child_name(page)

    def push_subpage(self, page):
        """
            Show a page over the categories
            @param page as Adw.NavigationPage
        """
        self.__nav.push(page)

    def pop_subpage(self):
        """
            Go back one page. False on the categories page.
            @return bool
        """
        return bool(self.__nav.pop())

    def release(self):
        """
            Drop the widgets. Their signal handlers keep this view alive,
            so closing has to let go of them or every open stays in memory.
        """
        self.set_child(None)
        self.__pages = None
        self.__nav = None
        self.__search = None
        self.__locked = []
        self.__phishing_row = None
        self.__start_page_custom_entry = None
        self.__download_chooser_button = None
        self.__passwords_helper = None
        self.__window = None

    @property
    def search_entry(self):
        """
            The settings search. Matching results is task 6.
            @return Gtk.SearchEntry
        """
        return self.__search

#######################
# PROTECTED           #
#######################
    def _on_boolean_state_set(self, widget, state):
        """
            Save setting
            @param widget as Gtk.Switch
            @param state as bool
        """
        setting = widget.get_name()
        App().settings.set_value(setting,
                                 GLib.Variant("b", state))
        self.__lock_for_boolean(setting, state)

    def _on_range_changed(self, widget):
        """
            Save value
            @param widget as Gtk.Range
        """
        setting = widget.get_name()
        value = widget.get_value()
        App().settings.set_value(setting, GLib.Variant("i", value))

    def _on_entry_changed(self, widget):
        """
            Save value
            @param widget as Gtk.Entry
        """
        setting = widget.get_name()
        value = widget.get_text()
        App().settings.set_value(setting, GLib.Variant("s", value))

    def _on_combo_changed(self, widget, pspec=None):
        """
            Save value
            @param widget as Gtk.DropDown
            @param pspec as GObject.ParamSpec
        """
        setting = widget.get_name()
        value = widget.get_selected()
        App().settings.set_enum(setting, value)
        if setting == "start-page":
            if value == 4:
                self.__start_page_custom_entry.show()
            else:
                self.__start_page_custom_entry.hide()

    def _on_download_chooser_clicked(self, button):
        """
            Open folder chooser dialog for download directory
            @param button as Gtk.Button
        """
        dialog = Gtk.FileDialog.new()
        dialog.set_title(_("Select download folder"))
        dir_uri = App().settings.get_value("download-uri").get_string()
        if dir_uri:
            dialog.set_initial_folder(Gio.File.new_for_uri(dir_uri))
        parent = self.get_root()
        if not isinstance(parent, Gtk.Window):
            parent = self.__window
        dialog.select_folder(parent, None,
                             self.__on_file_chosen, "download-uri",
                             self.__download_chooser_button)

    def _on_configure_engines_clicked(self, button):
        """
            Show Web engines configurator
            @param button as Gtk.Button
        """
        from eolie.dialog_search_engine import SearchEngineDialog
        self.__push_subpage(SearchEngineDialog(), _("Search engines"))

    def _on_user_scripts_clicked(self, button):
        """
            Show user scripts
            @param button as Gtk.Button
        """
        from eolie.dialog_user_scripts import UserScriptsPage
        self.push_subpage(UserScriptsPage(self))

    def _on_configure_notifications_clicked(self, button):
        """
            Show Web engines configurator
            @param button as Gtk.Button
        """
        from eolie.dialog_notifications import NotificationsDialog
        self.__push_subpage(NotificationsDialog(), _("Notifications"))

    def _on_clear_personnal_data_clicked(self, button):
        """
            Show clear personnal data dialog
            @param button as Gtk.button
        """
        from eolie.dialog_clear_data import ClearDataDialog
        self.__push_subpage(ClearDataDialog(), _("Clear personal data"))

    def _on_manage_passwords_clicked(self, button):
        """
            Launch searhorse
            @param button as Gtk.Button
        """
        from eolie.dialog_credentials import CredentialsDialog
        self.__push_subpage(CredentialsDialog(), _("Passwords"))

#######################
# PRIVATE             #
#######################
    def __describe_phishing_list(self):
        """
            Say how old the list is: an old one protects less
        """
        made = App().phishing.made
        if made is None:
            text = _("The list has not been downloaded yet")
        else:
            date = GLib.DateTime.new_from_unix_local(
                int(made.timestamp())).format("%x")
            if App().phishing.stale:
                text = _("The list of %s is out of date:"
                         " new fake sites are missing") % date
            else:
                text = _("List of %s, checked on this computer") % date
        self.__phishing_row.set_subtitle(text)
        if App().phishing.stale:
            self.__phishing_row.add_css_class("warning")

    def __lock_for_boolean(self, setting, state):
        """
            Lock the rows that follow a switch
            @param setting as str
            @param state as bool
        """
        if setting in self.__LOCKED_ON.keys():
            self.__lock_for_setting(setting, not state)
        elif setting in self.__LOCKED_OFF.keys():
            self.__lock_for_setting(setting, state)

    def __lock_for_setting(self, setting, sensitive):
        """
            Lock widgets for setting
            @param setting as str
            @param sensitive as bool
        """
        for locked in self.__locked:
            if locked.get_name() == setting:
                locked.set_sensitive(sensitive)

    def __set_default_zoom_level(self, widget):
        """
            Set default zoom level
            @param widget as Gtk.SpinButton
        """
        monitor_model = get_current_monitor_model(self.__window)
        zoom_levels = App().settings.get_value("default-zoom-level")
        wanted_zoom_level = 1.0
        try:
            for zoom_level in zoom_levels:
                zoom_splited = zoom_level.split('@')
                if zoom_splited[0] == monitor_model:
                    wanted_zoom_level = float(zoom_splited[1])
        except (IndexError, ValueError):
            pass   # malformed "model@zoom" entry: keep 100%
        percent_zoom = int(wanted_zoom_level * 100)
        widget.set_value(percent_zoom)
        widget.set_text("{} %".format(percent_zoom))
        widget.connect("value-changed", self.__on_default_zoom_changed)

    def __on_default_zoom_changed(self, button):
        """
            Save size
            @param button as Gtk.SpinButton
        """
        button.set_text("{} %".format(int(button.get_value())))
        monitor_model = get_current_monitor_model(self.__window)
        try:
            # Add current value less monitor model
            zoom_levels = []
            for zoom_level in App().settings.get_value("default-zoom-level"):
                zoom_splited = zoom_level.split('@')
                if zoom_splited[0] == monitor_model:
                    continue
                else:
                    zoom_levels.append("%s@%s" % (zoom_splited[0],
                                                  zoom_splited[1]))
            # Add new zoom value for monitor model
            zoom_levels.append("%s@%s" % (monitor_model,
                                          button.get_value() / 100))
            App().settings.set_value("default-zoom-level",
                                     GLib.Variant("as", zoom_levels))
            for window in App().windows:
                window.update_zoom_level(True)
        except Exception as e:
            Logger.error("SettingsView::__on_default_zoom_changed(): %s", e)

    def __on_file_chosen(self, dialog, result, key, button):
        """
            Save chosen file/folder URI in settings
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
            @param key as str (GSettings key)
            @param button as Gtk.Button showing the path
        """
        try:
            if key == "download-uri":
                f = dialog.select_folder_finish(result)
            else:
                f = dialog.open_finish(result)
        except GLib.Error:
            return   # dismissed
        if f is None:
            return
        uri = f.get_uri()
        App().settings.set_value(key, GLib.Variant("s", uri))
        self.__show_chosen_file(button, uri, "folder-symbolic")

    def __show_chosen_file(self, button, uri, icon_name):
        """
            Show a chosen file/folder: its name on the button, the full path
            as the row's subtitle. A button labelled with the whole path
            cannot shrink, and a long one (cloud-synced folders) squeezed the
            row title to one letter per line
            @param button as Gtk.Button
            @param uri as str
            @param icon_name as str
        """
        try:
            path = GLib.filename_from_uri(uri)[0]
        except GLib.Error:
            path = uri
        content = Adw.ButtonContent.new()
        content.set_icon_name(icon_name)
        content.set_label(GLib.path_get_basename(path) or path)
        if hasattr(content.props, "can_shrink"):   # libadwaita 1.4+
            content.set_can_shrink(True)
        button.set_child(content)
        button.set_tooltip_text(path)
        row = button.get_ancestor(Adw.ActionRow)
        if row is not None:
            row.set_subtitle(GLib.markup_escape_text(path, -1))  # markup
            # One line, ellipsized, instead of wrapping a long path
            row.set_subtitle_lines(1)

    def __push_subpage(self, widget, title):
        """
            Show widget as a page of the settings window
            @param widget as Gtk.Widget emitting "destroy-me" (its back button)
            @param title as str
        """
        page = Adw.NavigationPage.new(widget, title)
        widget.connect("destroy-me", lambda w: self.pop_subpage())
        self.push_subpage(page)

    def __on_font_desc_changed(self, button, pspec, key, webkit_key):
        """
            Save the chosen font family and apply it to all pages
            @param button as Gtk.FontDialogButton
            @param pspec as GObject.ParamSpec
            @param key as str (GSettings key)
            @param webkit_key as str (WebKit.Settings property)
        """
        desc = button.get_font_desc()
        family = desc.get_family() if desc is not None else None
        if not family:
            return
        App().settings.set_value(key, GLib.Variant("s", family))
        App().set_setting(webkit_key, family)
