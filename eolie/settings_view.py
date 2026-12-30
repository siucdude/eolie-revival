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

from gi.repository import Gtk, GLib, Gio, Gdk, Pango, Adw

from gettext import gettext as _

from eolie.utils import (get_resource_path, get_current_monitor_model,
                        open_uri)
from eolie.helper_passwords import PasswordsHelper
from eolie.logger import Logger
from eolie.download_manager import download_dir_uri
from eolie.define import App, REVIVAL_URL
from eolie.telemetry import HELP_TEXT
from eolie.settings_search import SettingEntry, find_settings
import eolie.update_check as update_check


# Words a person types that the row does not already say. Keyed by the
# control's GSettings name or its id in the UI file, not by the translated
# title, so a new translation still matches. Translated when the rows are read.
_EXTRA_WORDS = {
    "night-mode": ("dark", "theme"),
    "start-page": ("homepage", "new tab"),
    "default-zoom-level": ("bigger", "text size"),
    "history-storage": ("history", "delete"),
    "clear-personal-data": ("history", "delete"),
    "cookie-storage": ("cookies",),
    "user_scripts_button": ("extensions",),
    "remember-passwords": ("2FA", "authenticator"),
    "download_chooser": ("download folder",),
}

# How long the opened row stays marked.
_MARK_MS = 1600


def _setting_keys():
    """
        GSettings keys, or an empty set when no app is running
        @return set of str
    """
    app = App()
    if app is None:
        return set()
    settings = getattr(app, "settings", None)
    if settings is None:
        return set()
    return set(settings.props.settings_schema.list_keys())


def _widget_name(widget):
    """
        The name set on widget, ignoring GTK's type name and the shared
        placeholder on buttons that only open another page
        @param widget as Gtk.Widget
        @return str
    """
    name = widget.get_name() or ""
    if not name or name == widget.__gtype__.name or name == "open-downloads":
        return ""
    return name


def _buildable_id(widget):
    """
        @param widget as Gtk.Widget
        @return str
    """
    bid = widget.get_buildable_id() or ""
    if not bid or bid.startswith("___object"):
        return ""
    return bid


def _descendants(widget):
    """
        @param widget as Gtk.Widget
        @return iterator of Gtk.Widget
    """
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _descendants(child)
        child = child.get_next_sibling()


def _row_tokens(row):
    """
        Names and ids on the row and the controls it holds
        @param row as Adw.ActionRow
        @return [str]
    """
    tokens = []

    def add(widget):
        name = _widget_name(widget)
        if name and name not in tokens:
            tokens.append(name)
        bid = _buildable_id(widget)
        if bid and bid not in tokens:
            tokens.append(bid)
    add(row)
    for widget in _descendants(row):
        add(widget)
    return tokens


def _row_key(row, tokens, schema):
    """
        @param row as Adw.ActionRow
        @param tokens as [str]
        @param schema as set of str
        @return str
    """
    for token in tokens:
        if token in schema:
            return token
    for widget in _descendants(row):
        if not isinstance(widget, (Gtk.Switch, Gtk.DropDown, Gtk.SpinButton,
                                   Gtk.Entry, Gtk.FontDialogButton)):
            continue
        name = _widget_name(widget)
        if name:
            return name
    return _widget_name(row)


def _row_words(tokens):
    """
        @param tokens as [str]
        @return str
    """
    words = []
    for token in tokens:
        for msgid in _EXTRA_WORDS.get(token, ()):
            text = _(msgid)
            if text and text not in words:
                words.append(text)
    return " ".join(words)


def _search_subtitle(subtitle):
    """
        The download folder's subtitle is the path on disk. A path is
        not the name of a setting, and it can contain a user name.
        @param subtitle as str
        @return str
    """
    if not subtitle:
        return ""
    if "/" in subtitle or subtitle.startswith("file:"):
        return ""
    return subtitle


def _preference_pages(root):
    """
        Preferences pages under root. Does not use get_group or get_row:
        those are newer than libadwaita 1.5.
        @param root as Gtk.Widget
        @return [Adw.PreferencesPage]
    """
    if isinstance(root, Adw.PreferencesPage):
        return [root]
    pages = []

    def walk(widget):
        child = widget.get_first_child()
        while child is not None:
            if isinstance(child, Adw.PreferencesPage):
                pages.append(child)
            else:
                walk(child)
            child = child.get_next_sibling()
    walk(root)
    return pages


def _page_id(page):
    """
        @param page as Adw.PreferencesPage
        @return str
    """
    parent = page.get_parent()
    if isinstance(parent, Gtk.Stack):
        return parent.get_page(page).get_name() or ""
    return ""


def _action_rows(page):
    """
        @param page as Gtk.Widget
        @return [Adw.ActionRow]
    """
    rows = []

    def walk(widget):
        child = widget.get_first_child()
        while child is not None:
            if isinstance(child, Adw.ActionRow):
                rows.append(child)
            else:
                walk(child)
            child = child.get_next_sibling()
    walk(page)
    return rows


def collect_setting_entries(root, skip=()):
    """
        One entry per row of the pages that are already built. A row
        added later is found the next time this is called. Space rows
        and anything else in skip are contents, not settings.
        @param root as Gtk.Widget
        @param skip as iterable of Gtk.Widget
        @return [(SettingEntry, Adw.ActionRow, str)]
    """
    skipped = set(skip)
    schema = _setting_keys()
    found = []
    for page in _preference_pages(root):
        category = page.get_title() or ""
        category_id = _page_id(page)
        for row in _action_rows(page):
            if row in skipped:
                continue
            title = row.get_title() or ""
            if not title:
                continue
            group = row.get_ancestor(Adw.PreferencesGroup)
            group_title = group.get_title() if group is not None else ""
            tokens = _row_tokens(row)
            entry = SettingEntry(
                title, _search_subtitle(row.get_subtitle() or ""),
                category, group_title or "", _row_words(tokens),
                _row_key(row, tokens, schema))
            found.append((entry, row, category_id))
    return found


class SettingsView(Adw.Bin):
    """
        Settings shown in the place of the page
    """

    __BOOLEAN = ["night-mode", "show-bookmarks-bar", "show-sidebar",
                 "use-system-fonts",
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
        self.__applying = False
        self.__selecting = False
        self.__switches = {}
        self.__setting_ids = []
        self.__spaces_id = 0
        self.__space_rows = []
        self.__rows = []
        self.__categories = ()
        self.__site_names = None
        self.__zoom = None
        self.__split = None
        self.__list = None
        self.__content_page = None
        self.__spaces_group = None
        self.__passwords_helper = PasswordsHelper()
        self.__released = False
        self.__marked = None
        self.__mark_serial = 0
        self.__results = None
        self.__result_stack = None
        self.__body = None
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
        # On the navigation row the clear button had no name of its own,
        # so a search could not list it.
        self.__separate_clear_data(
            builder.get_object("open-downloads_button4"))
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
            self.__switches[setting] = button
        self.__site_names = builder.get_object("show-site-names_boolean")
        # Width over 60 shows names. The saved width, not the 0 used while
        # the column is hidden. Before the signal: opening must not save.
        self.__site_names.set_active(
            App().settings.get_int("sidebar-position") > 60)
        self.__site_names.connect("state-set", self.__on_site_names_state_set)
        for setting in self.__BOOLEAN:
            self.__setting_ids.append(App().settings.connect(
                "changed::%s" % setting, self.__on_boolean_changed))
        self.__setting_ids.append(App().settings.connect(
            "changed::default-zoom-level", self.__on_zoom_setting_changed))
        self.__setting_ids.append(App().settings.connect(
            "changed::sidebar-position", self.__on_sidebar_width_changed))
        self.__spaces_group = builder.get_object("spaces_group")
        self.__fill_spaces()
        self.__spaces_id = App().spaces.connect(
            "changed", self.__on_spaces_changed)
        self.__build_about(builder.get_object("about_page"))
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
        self.__pages = builder.get_object("settings_pages")
        self.__build_shell()

    def show_category(self, name, key=""):
        """
            Show one category. The choice is not saved.
            @param name as str
            @param key as str
        """
        names = [cid for cid, title in self.__categories]
        if name not in names:
            name = "general"
        self.__category = name
        self.__key = key or ""
        title = dict(self.__categories)[name]
        self.__pages.set_visible_child_name(name)
        self.__content_page.set_title(title)
        self.__selecting = True
        try:
            for row in self.__rows:
                if row.get_name() == name:
                    self.__list.select_row(row)
                    break
        finally:
            self.__selecting = False
        # Narrow: the list is its own page. A click, including the row
        # that is already selected, comes back to this category.
        if self.__split.get_collapsed():
            self.__split.set_show_content(True)

    def push_subpage(self, page):
        """
            Show a page over the categories
            @param page as Adw.NavigationPage
        """
        self.__nav.push(page)

    def pop_subpage(self):
        """
            Go back one page. False on the categories page, and while
            search results cover the navigation view. A hidden sub-page
            must not take the Escape that clears the search.
            @return bool
        """
        if self.__nav is None:
            return False
        if self.__body is not None and \
                self.__body.get_visible_child_name() != "browse":
            return False
        return bool(self.__nav.pop())

    def release(self):
        """
            Drop the widgets. Their signal handlers keep this view alive,
            so closing has to let go of them or every open stays in memory.
        """
        for handler_id in self.__setting_ids:
            App().settings.disconnect(handler_id)
        self.__setting_ids = []
        if self.__spaces_id:
            App().spaces.disconnect(self.__spaces_id)
            self.__spaces_id = 0
        self.__released = True
        self.__mark_serial += 1
        if self.__marked is not None:
            self.__marked.remove_css_class("setting-found")
            self.__marked = None
        self.set_child(None)
        self.__pages = None
        self.__nav = None
        self.__search = None
        self.__locked = []
        self.__switches = {}
        self.__rows = []
        self.__space_rows = []
        self.__site_names = None
        self.__zoom = None
        self.__split = None
        self.__list = None
        self.__content_page = None
        self.__spaces_group = None
        self.__phishing_row = None
        self.__start_page_custom_entry = None
        self.__download_chooser_button = None
        self.__passwords_helper = None
        self.__window = None
        self.__results = None
        self.__result_stack = None
        self.__body = None

    @property
    def search_entry(self):
        """
            The settings search
            @return Gtk.SearchEntry
        """
        return self.__search

#######################
# PROTECTED           #
#######################
    def _on_boolean_state_set(self, widget, state):
        """
            Save setting. A change that arrived from GSettings must not
            be written back, or two open windows save it twice.
            @param widget as Gtk.Switch
            @param state as bool
            @return bool
        """
        if self.__applying:
            return False
        setting = widget.get_name()
        if setting not in self.__switches:
            return False
        if App().settings.get_boolean(setting) == state:
            self.__lock_for_boolean(setting, state)
            return False
        self.__applying = True
        try:
            App().settings.set_value(setting, GLib.Variant("b", state))
            self.__lock_for_boolean(setting, state)
        finally:
            self.__applying = False
        return False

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
    def __separate_clear_data(self, button):
        """
            Give Clear personal data its own row. The button used to sit
            on Navigation data, with no title a search could read.
            @param button as Gtk.Button
        """
        if button is None:
            return
        group = button.get_ancestor(Adw.PreferencesGroup)
        parent = button.get_parent()
        if parent is not None:
            parent.remove(button)
        row = Adw.ActionRow()
        row.set_title(_("Clear personal data"))
        row.set_name("clear-personal-data")
        row.add_suffix(button)
        # The title activates the same button the gear icon uses.
        row.set_activatable_widget(button)
        if group is not None:
            group.add(row)

    def __on_search_changed(self, entry):
        """
            Show matches. The field keeps the keyboard, so typing continues
            while the list changes.
            @param entry as Gtk.SearchEntry
        """
        if self.__released or self.__body is None:
            return
        self.__show_matches(entry.get_text())

    def __on_search_key(self, controller, keyval, keycode, state):
        """
            Arrow down and Enter open the selected result. Other keys
            stay with the field.
            @param controller as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
            @return bool
        """
        if state & (Gdk.ModifierType.CONTROL_MASK |
                    Gdk.ModifierType.ALT_MASK |
                    Gdk.ModifierType.SUPER_MASK):
            return False
        if keyval == Gdk.KEY_Down:
            self.__move_result(1)
            return True
        if keyval == Gdk.KEY_Up:
            self.__move_result(-1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            row = None if self.__results is None else \
                self.__results.get_selected_row()
            if row is not None:
                self.__open_result(row)
                return True
        return False

    def __move_result(self, delta):
        """
            @param delta as int
        """
        if self.__results is None or not self.__results.get_mapped():
            return
        rows = []
        index = 0
        row = self.__results.get_row_at_index(0)
        while row is not None:
            rows.append(row)
            index += 1
            row = self.__results.get_row_at_index(index)
        if not rows:
            return
        current = self.__results.get_selected_row()
        if current in rows:
            nxt = rows.index(current) + delta
            nxt = max(0, min(nxt, len(rows) - 1))
        else:
            nxt = 0 if delta > 0 else len(rows) - 1
        self.__results.select_row(rows[nxt])

    def __on_result_activated(self, box, row):
        """
            @param box as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        self.__open_result(row)

    def __pop_to_categories(self):
        """
            Drop every sub-page. Search results sit in front of the
            navigation view, so the pop happens before that view is shown.
        """
        nav = self.__nav
        if nav is None:
            return
        animate = nav.get_animate_transitions()
        nav.set_animate_transitions(False)
        try:
            while not self.__released and self.__nav is nav:
                page = nav.get_visible_page()
                if page is None or nav.get_previous_page(page) is None:
                    break
                if not nav.pop():
                    break
        finally:
            if not self.__released and self.__nav is nav:
                nav.set_animate_transitions(animate)

    def __open_result(self, row):
        """
            Open the result's category. Deferred so removing the result
            list does not happen inside its own click. A sub-page that
            was open under the results is popped first, or the row stays
            underneath it.
            @param row as Gtk.ListBoxRow
        """
        source = getattr(row, "setting_row", None)
        category = getattr(row, "setting_category", "")
        if source is None or not category:
            return

        def go():
            if self.__released or self.__search is None:
                return False
            self.__pop_to_categories()
            self.__search.set_text("")
            self.show_category(category)
            self.__mark_row(source)
            return False
        GLib.idle_add(go)

    def __show_matches(self, text):
        """
            @param text as str
        """
        self.__clear_results()
        if not text or not text.strip():
            self.__body.set_visible_child_name("browse")
            return
        located = collect_setting_entries(
            self.__pages, self.__space_rows)
        by_id = {}
        entries = []
        for entry, source, category_id in located:
            entries.append(entry)
            by_id[id(entry)] = (source, category_id)
        found = find_settings(entries, text)
        self.__body.set_visible_child_name("results")
        if not found:
            self.__result_stack.set_visible_child_name("empty")
            return
        self.__result_stack.set_visible_child_name("list")
        for entry in found:
            source, category_id = by_id[id(entry)]
            self.__add_result(entry, source, category_id)

    def __clear_results(self):
        """
            Drop the previous matches
        """
        if self.__results is None:
            return
        row = self.__results.get_row_at_index(0)
        while row is not None:
            self.__results.remove(row)
            row = self.__results.get_row_at_index(0)

    def __add_result(self, entry, source, category_id):
        """
            @param entry as SettingEntry
            @param source as Adw.ActionRow
            @param category_id as str
        """
        row = Gtk.ListBoxRow()
        row.set_activatable(True)
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 2)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(12)
        box.set_margin_end(12)
        title = Gtk.Label.new(entry.title)
        title.set_xalign(0)
        title.add_css_class("heading")
        box.append(title)
        meta = entry.category
        if entry.group and entry.group != entry.category:
            meta = "%s · %s" % (entry.category, entry.group)
        if meta:
            label = Gtk.Label.new(meta)
            label.set_xalign(0)
            label.add_css_class("dim-label")
            box.append(label)
        row.set_child(box)
        row.setting_row = source
        row.setting_category = category_id
        self.__results.append(row)

    def __mark_row(self, source):
        """
            Scroll the row into view and mark it for a moment
            @param source as Adw.ActionRow
        """
        if self.__marked is not None and self.__marked is not source:
            self.__marked.remove_css_class("setting-found")
        source.add_css_class("setting-found")
        self.__marked = source
        self.__mark_serial += 1
        serial = self.__mark_serial
        self.__scroll_tries = 0
        GLib.timeout_add(_MARK_MS, self.__clear_mark, serial)
        GLib.idle_add(self.__scroll_marked, source, serial)

    def __clear_mark(self, serial):
        """
            @param serial as int
            @return bool
        """
        if self.__released or serial != self.__mark_serial:
            return False
        row = self.__marked
        self.__marked = None
        if row is not None:
            row.remove_css_class("setting-found")
        return False

    def __scroll_marked(self, source, serial):
        """
            The page has no size until it is shown. A few idles, then stop.
            @param source as Gtk.Widget
            @param serial as int
            @return bool
        """
        if self.__released or serial != self.__mark_serial:
            return False
        if not source.get_mapped() or source.get_height() <= 0:
            self.__scroll_tries += 1
            return self.__scroll_tries < 8
        viewport = source.get_ancestor(Gtk.Viewport)
        if viewport is not None:
            viewport.scroll_to(source)
        return False

    def __categories_for_list(self):
        """
            Category id and the name shown in the list and the header
            @return [(str, str)]
        """
        return (
            ("general", _("General")),
            ("appearance", _("Appearance")),
            ("start", _("Start page")),
            ("tabs", _("Tabs & Sidebar")),
            ("search", _("Search")),
            ("privacy", _("Privacy")),
            ("passwords", _("Passwords")),
            ("websites", _("Websites")),
            ("about", _("About")))

    def __build_shell(self):
        """
            Category list beside the pages. Below 600 px the list is its
            own page and the header grows a back button.
        """
        self.__categories = self.__categories_for_list()
        self.__list = Gtk.ListBox()
        self.__list.add_css_class("navigation-sidebar")
        self.__list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for cid, title in self.__categories:
            row = Gtk.ListBoxRow()
            row.set_name(cid)
            label = Gtk.Label.new(title)
            label.set_xalign(0)
            label.set_margin_top(10)
            label.set_margin_bottom(10)
            label.set_margin_start(12)
            label.set_margin_end(12)
            row.set_child(label)
            self.__list.append(row)
            self.__rows.append(row)
        self.__list.connect("row-selected", self.__on_category_selected)
        self.__list.connect("row-activated", self.__on_category_activated)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(self.__list)
        scrolled.set_vexpand(True)
        side_header = self.__header()
        side_view = Adw.ToolbarView()
        side_view.add_top_bar(side_header)
        side_view.set_content(scrolled)
        side_page = Adw.NavigationPage.new(side_view, _("Settings"))
        self.__pages.set_vexpand(True)
        content_view = Adw.ToolbarView()
        content_view.add_top_bar(self.__header())
        content_view.set_content(self.__pages)
        self.__content_page = Adw.NavigationPage.new(
            content_view, _("General"))
        self.__split = Adw.NavigationSplitView()
        self.__split.set_sidebar(side_page)
        self.__split.set_content(self.__content_page)
        self.__split.set_show_content(True)
        self.__split.set_hexpand(True)
        self.__split.set_vexpand(True)
        breakpoint_bin = Adw.BreakpointBin()
        # Without a request the bin warns, and it still has to shrink
        # below 600 px so the list can take the whole page.
        breakpoint_bin.set_size_request(360, 200)
        breakpoint_bin.set_hexpand(True)
        breakpoint_bin.set_vexpand(True)
        breakpoint_bin.set_child(self.__split)
        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 600px"))
        breakpoint.add_setter(self.__split, "collapsed", True)
        breakpoint_bin.add_breakpoint(breakpoint)
        root = Adw.NavigationPage.new(breakpoint_bin, _("Settings"))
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
        self.__search.connect("changed", self.__on_search_changed)
        keys = Gtk.EventControllerKey.new()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.__on_search_key)
        self.__search.add_controller(keys)
        self.__results = Gtk.ListBox()
        self.__results.add_css_class("settings-results")
        self.__results.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.__results.connect("row-activated", self.__on_result_activated)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(self.__results)
        scrolled.set_vexpand(True)
        empty = Gtk.Label(label=_("Nothing found"))
        empty.add_css_class("dim-label")
        empty.set_margin_top(24)
        empty.set_vexpand(True)
        empty.set_valign(Gtk.Align.START)
        self.__result_stack = Gtk.Stack()
        self.__result_stack.add_named(scrolled, "list")
        self.__result_stack.add_named(empty, "empty")
        self.__result_stack.set_vexpand(True)
        self.__body = Gtk.Stack()
        self.__body.add_named(self.__nav, "browse")
        self.__body.add_named(self.__result_stack, "results")
        self.__body.set_vexpand(True)
        outer = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        outer.append(self.__search)
        outer.append(self.__body)
        self.set_child(outer)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.show_category("general")

    def __header(self):
        """
            A header with no window buttons. The split view puts Back here
            when the list and the page cannot sit side by side.
            @return Adw.HeaderBar
        """
        header = Adw.HeaderBar()
        header.set_show_start_title_buttons(False)
        header.set_show_end_title_buttons(False)
        return header

    def __on_category_selected(self, box, row):
        """
            @param box as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        if self.__selecting or row is None:
            return
        self.show_category(row.get_name())

    def __on_category_activated(self, box, row):
        """
            A click on the row that is already selected. row-selected
            does not fire again, and the narrow list still has to open it.
            @param box as Gtk.ListBox
            @param row as Gtk.ListBoxRow
        """
        if row is None:
            return
        self.show_category(row.get_name())

    def __on_boolean_changed(self, settings, key):
        """
            The menu, F9 or the other window saved a switch
            @param settings as Gio.Settings
            @param key as str
        """
        if self.__applying:
            return
        button = self.__switches.get(key)
        if button is None:
            return
        value = settings.get_boolean(key)
        if button.get_active() == value:
            self.__lock_for_boolean(key, value)
            return
        self.__applying = True
        try:
            button.set_active(value)
            self.__lock_for_boolean(key, value)
        finally:
            self.__applying = False

    def __on_site_names_state_set(self, widget, state):
        """
            Show names or only icons
            @param widget as Gtk.Switch
            @param state as bool
            @return bool
        """
        if self.__applying or self.__window is None:
            return False
        wide = App().settings.get_int("sidebar-position") > 60
        if wide == bool(state):
            return False
        self.__applying = True
        try:
            self.__window.container.set_sidebar_wide(bool(state))
        finally:
            self.__applying = False
        return False

    def __on_sidebar_width_changed(self, settings, key):
        """
            The saved width changed. The switch follows that, not the 0
            a hidden column uses on screen.
            @param settings as Gio.Settings
            @param key as str
        """
        if self.__applying or self.__site_names is None:
            return
        wide = settings.get_int("sidebar-position") > 60
        if self.__site_names.get_active() == wide:
            return
        self.__applying = True
        try:
            self.__site_names.set_active(wide)
        finally:
            self.__applying = False

    def __on_zoom_setting_changed(self, settings, key):
        """
            The other window saved a default zoom
            @param settings as Gio.Settings
            @param key as str
        """
        if self.__applying or self.__zoom is None or self.__window is None:
            return
        percent = self.__zoom_percent()
        if int(self.__zoom.get_value()) == percent:
            return
        self.__applying = True
        try:
            self.__zoom.set_value(percent)
            self.__zoom.set_text("{} %".format(percent))
        finally:
            self.__applying = False

    def __fill_spaces(self):
        """
            One row per space, then New space…
        """
        for row in self.__space_rows:
            self.__spaces_group.remove(row)
        self.__space_rows = []
        for space in App().spaces.spaces:
            row = Adw.ActionRow()
            row.set_title(space.name)
            row.set_activatable(True)
            row.connect("activated", self.__on_space_activated, space.id)
            self.__spaces_group.add(row)
            self.__space_rows.append(row)
        new = Adw.ActionRow()
        new.set_title(_("New space…"))
        new.set_activatable(True)
        new.connect("activated", self.__on_space_activated, None)
        self.__spaces_group.add(new)
        self.__space_rows.append(new)

    def __on_spaces_changed(self, manager):
        """
            @param manager as SpacesManager
        """
        if self.__spaces_group is None:
            return
        self.__fill_spaces()

    def __on_space_activated(self, row, space_id):
        """
            Edit that space, or start a new one
            @param row as Adw.ActionRow
            @param space_id as str or None
        """
        if self.__window is None:
            return
        from eolie.dialog_space import SpaceDialog
        space = None
        if space_id is not None:
            space = App().spaces.get(space_id)
            if space is None:
                return
        SpaceDialog(self.__window, space).present()

    def __build_about(self, page):
        """
            Version, release notes, a problem report, and a newer release
            when one is known
            @param page as Adw.PreferencesPage
        """
        group = Adw.PreferencesGroup()
        group.set_title(_("About"))
        version = Adw.ActionRow()
        version.set_title(_("Version"))
        version.set_subtitle(App().version or "")
        group.add(version)
        self.__about_link(group, _("Release notes"),
                          REVIVAL_URL + "/releases")
        self.__about_link(group, _("Report a problem"),
                          REVIVAL_URL + "/issues")
        notice = update_check.notice()
        if notice is not None:
            title, url = notice
            self.__about_link(group, title, url)
        page.add(group)

    def __about_link(self, group, title, url):
        """
            @param group as Adw.PreferencesGroup
            @param title as str
            @param url as str
        """
        row = Adw.ActionRow()
        row.set_title(title)
        row.set_activatable(True)
        row.connect("activated", self.__on_about_link, url)
        group.add(row)

    def __on_about_link(self, row, url):
        """
            @param row as Adw.ActionRow
            @param url as str
        """
        open_uri(self.__window, url)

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
        self.__zoom = widget
        percent_zoom = self.__zoom_percent()
        widget.set_value(percent_zoom)
        widget.set_text("{} %".format(percent_zoom))
        widget.connect("value-changed", self.__on_default_zoom_changed)

    def __zoom_percent(self):
        """
            Saved zoom for this screen, as a percent
            @return int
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
        return int(wanted_zoom_level * 100)

    def __on_default_zoom_changed(self, button):
        """
            Save size
            @param button as Gtk.SpinButton
        """
        if self.__applying:
            return
        self.__applying = True
        try:
            button.set_text("{} %".format(int(button.get_value())))
            monitor_model = get_current_monitor_model(self.__window)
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
        finally:
            self.__applying = False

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
