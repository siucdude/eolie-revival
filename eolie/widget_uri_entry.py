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

from gi.repository import Gtk, Gdk, GLib, Pango, Gio, GObject

from gettext import gettext as _
from urllib.parse import urlparse

from eolie.addresses import is_empty_new_tab, split_addresses, strip_tracking
from eolie.define import App, LoadingType
from eolie.utils import get_resource_path, emit_signal
from eolie.helper_task import TaskHelper
from eolie.popover_uri import UriPopover
from eolie.widget_smooth_progressbar import SmoothProgressBar
from eolie.widget_uri_entry_icons import UriEntryIcons
from eolie.helper_gestures import GesturesHelper


class UriEntry(Gtk.Overlay):
    """
        URI Entry for toolbar
    """

    def __init__(self, window):
        """
            Init toolbar
            @param window as Window
        """
        Gtk.Overlay.__init__(self)
        self.add_css_class("input")
        self.__cancellable = Gio.Cancellable.new()
        self.__window = window
        self.__task_helper = TaskHelper()
        self.__input_warning_shown = False
        self.__showing_settings = False
        self.__entry_changed_id = None
        self.__secure_content = True
        self.__layout_id = None
        self.__color = None
        self.__current_value = ""
        self.__clipboard_text = None
        self.__entry = Gtk.Entry.new()
        self.__entry.show()
        self.__entry.add_css_class("uribar")
        self.__entry.add_css_class("covered")
        # Placeholder is restored when the row uncovers the entry. While
        # covered, the entry stays mapped and its prompt would show
        # through the URI.
        self.__entry.set_placeholder_text("")
        self.__signal_id = self.__entry.connect("changed",
                                                self.__on_entry_changed)
        self.__entry.connect("icon-release", self.__on_entry_icon_release)
        # Set up "Paste and load" action for the entry context menu (GTK4)
        self.__paste_load_action = Gio.SimpleAction.new("paste-and-load", None)
        self.__paste_load_action.connect("activate",
                                         self.__on_paste_and_load_activate)
        self.__entry_actions = Gio.SimpleActionGroup.new()
        self.__entry_actions.add_action(self.__paste_load_action)
        copy_action = Gio.SimpleAction.new("copy-address", None)
        copy_action.connect("activate", self.__on_copy_address)
        self.__entry_actions.add_action(copy_action)
        paste_action = Gio.SimpleAction.new("paste", None)
        paste_action.connect("activate", self.__on_paste_activate)
        self.__entry_actions.add_action(paste_action)
        self.__entry.insert_action_group("entry", self.__entry_actions)
        # The entry's own Copy keeps every parameter. Ours drops tracking.
        self.__entry.action_set_enabled("clipboard.copy", False)
        self.__entry.action_set_enabled("clipboard.paste", False)
        self.__update_extra_menu()
        self.__entry_gesture = GesturesHelper(
            self.__entry,
            primary_press_callback=self.__on_entry_press)
        # Capture: see keys before the entry's Gtk.Text, which takes Enter
        # for itself (GTK3's key-press-event ran first too)
        self.__entry_controller = Gtk.EventControllerKey.new()
        self.__entry_controller.set_propagation_phase(
            Gtk.PropagationPhase.CAPTURE)
        self.__entry_controller.connect("key-pressed",
                                        self.__on_entry_key_pressed)
        self.__entry.add_controller(self.__entry_controller)
        self.__entry_focus_controller = Gtk.EventControllerFocus.new()
        self.__entry_focus_controller.connect("enter", self.__on_entry_focus_in)
        self.__entry_focus_controller.connect("leave", self.__on_entry_focus_out)
        self.__entry.add_controller(self.__entry_focus_controller)

        self.__icons = UriEntryIcons(self.__entry, window)
        self.__icons.show()

        # Idle bar, the way GNOME Web does it: a row of the lock, the URI
        # as a label, and the end buttons. The Gtk.Entry
        # stays underneath and is uncovered only while it is focused, so
        # it keeps libadwaita's own focus ring and popovers can stay
        # parented to a mapped entry.
        self.__location_label = Gtk.Label.new()
        self.__location_label.set_halign(Gtk.Align.START)
        self.__location_label.set_hexpand(True)
        self.__location_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.__location_label.set_xalign(0)
        self.__location_label.set_text(_("Search or enter address"))
        self.__location_button = Gtk.Button()
        self.__location_button.set_child(self.__location_label)
        self.__location_button.set_hexpand(True)
        self.__location_button.add_css_class("location-url")
        self.__location_button.add_css_class("flat")
        self.__location_button.set_focus_on_click(False)
        self.__location_button.connect("clicked", self.__on_location_clicked)
        self.__lock_button = Gtk.Button.new_from_icon_name(
            "system-search-symbolic")
        self.__lock_button.add_css_class("entry-icon")
        self.__lock_button.add_css_class("flat")
        self.__lock_button.set_focus_on_click(False)
        self.__lock_button.connect("clicked", self.__on_lock_clicked)
        self.__display = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.__display.add_css_class("location-row")
        self.__display.set_hexpand(True)
        self.__display.append(self.__lock_button)
        self.__display.append(self.__location_button)
        self.__display.append(self.__icons)

        self.__progress = SmoothProgressBar()

        self.set_child(self.__entry)
        self.connect("get-child-position", self.__on_get_child_position)
        self.add_overlay(self.__display)
        self.add_overlay(self.__progress)

        # Inline completion: text the entry holds after we completed it.
        # Not Gtk.EntryCompletion: deprecated in GTK4, and its hidden
        # TreeView keeps a tick callback alive, repainting the window at
        # 60 fps forever (~10-15% CPU while idle).
        self.__completed_text = None

        self.__popover = UriPopover(window)
        self.__popover.set_parent(self.__entry)
        self.__popover.connect("closed", self.__on_popover_closed)

        # Some on the fly css styling
        self.__css_color = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.__css_color,
            Gtk.STYLE_PROVIDER_PRIORITY_USER)

    def set_text_entry(self, text):
        """
            Set uri in Gtk.Entry
            @param text as str
        """
        if self.__entry.get_text() == text:
            return
        if self.__signal_id is not None:
            self.__entry.disconnect(self.__signal_id)
        # Do not show this in titlebar
        parsed = urlparse(text)
        if parsed.scheme in ["populars", "about"]:
            text = ""
        # Should not be needed but set_text("") do not clear text
        self.__entry.delete_text(0, -1)
        self.__entry.set_text(text)
        self.__entry.set_position(-1)
        # Programmatic text (the "changed" handler is disconnected here):
        # completion compares typed text against this, so keep it in step
        self.__current_value = text
        self.__completed_text = None
        self.__signal_id = self.__entry.connect("changed",
                                                self.__on_entry_changed)

    def set_uri(self, uri):
        """
            Set toolbar URI
            @param uri as str
        """
        if self.__showing_settings:
            return
        self.set_tooltip_text(uri)
        self.__input_warning_shown = False
        self.__secure_content = True
        self.__update_secure_content_indicator()
        bookmark_id = App().bookmarks.get_id(uri)
        self.__icons.set_bookmarked(bookmark_id is not None)
        self.__show_location_text(uri)

    def set_title(self, title):
        """
            Set the window title. The idle bar shows the URI.
            @param title as str
        """
        if self.__showing_settings or not title:
            return
        self.__window.set_title(title)
        if not self.editing:
            self.set_text_entry("")

    def set_insecure_content(self):
        """
            Mark uri as insecure
        """
        self.__secure_content = False
        self.__set_primary_icon(
            "channel-insecure-symbolic",
            _("This page contains insecure content"))

    def focus(self, child=None):
        """
            Focus the address bar. child opens the popover on that page.
            @param child as str or None
        """
        self.__hide_location_row()
        root = self.get_root()
        if root is not None:
            root.set_focus(self.__entry)
        # The showing page is None between removing one and showing the
        # next. A click on the address bar is queued, so it lands there
        # (Bugsink EOLIE-3).
        webview = self.__window.container.webview
        uri = webview.uri if webview is not None else None
        parsed = urlparse(uri or "")
        if parsed.scheme in ["http", "https", "file"]:
            self.set_text_entry(uri)
            self.__entry.select_region(0, -1)
        if child:
            self.__popover.popup(child)

    def show_settings_label(self, show):
        """
            Address bar while settings take the page: "Settings", and no
            lock, star or reader icon. Restores the page's address after.
            @param show as bool
        """
        if show:
            self.__showing_settings = True
            self.__show_location_row()
            self.__location_label.set_text(_("Settings"))
            self.__location_button.set_tooltip_text("")
            self.__lock_button.set_visible(False)
            self.__icons.set_page_actions_visible(False)
            self.__window.set_title(_("Settings"))
            return
        self.__showing_settings = False
        self.__lock_button.set_visible(True)
        webview = self.__window.container.webview
        self.__icons.restore_page_controls(webview)
        if webview is None:
            self.set_default_placeholder()
            return
        # History can change while the buttons ignore it.
        self.__window.toolbar.actions.set_actions(webview)
        self.set_uri(webview.uri or "")
        self.set_title(webview.title or webview.uri or "")

    def set_default_placeholder(self):
        """
            Show search placeholder
        """
        if self.__showing_settings:
            return
        if self.__location_label.get_text() == _("Search or enter address") \
                and self.__lock_button.get_icon_name() == \
                "system-search-symbolic":
            return
        self.set_text_entry("")
        self.__location_label.set_text(_("Search or enter address"))
        self.__location_button.set_tooltip_text("")
        self.__set_primary_icon("system-search-symbolic", "")

    def update_style(self):
        """
            Update color based on parent values
            Used for dark headerbar (Ubuntu like)
        """
        # Getting color for headerbar as not possible in pure CSS
        # GTK4: StyleContext.get_color(state) is gone; Widget.get_color()
        # (GTK 4.10+) returns the parent's current foreground color
        color = self.get_parent().get_color().to_string()
        if color == self.__color:
            return   # reloading CSS restyles, relayouts, and calls us again
        self.__color = color
        css = ".uribar { color: %s; caret-color: %s; }" % (color, color)
        self.__css_color.load_from_data(css.encode("utf-8"))

    @property
    def widget(self):
        """
            Get main entry widget
            @return Gtk.entry
        """
        return self.__entry

    @property
    def placeholder(self):
        """
            URI label shown on the idle row
            @return Gtk.Label
        """
        return self.__location_label

    @property
    def editing(self):
        """
            True while the entry is uncovered
            @return bool
        """
        return not self.__display.get_visible()

    @property
    def lock_button(self):
        """
            Site lock on the idle row
            @return Gtk.Button
        """
        return self.__lock_button

    @property
    def location_button(self):
        """
            URI button on the idle row
            @return Gtk.Button
        """
        return self.__location_button

    @property
    def popover(self):
        """
            Get main URI popover
            @return UriPopover
        """
        return self.__popover

    @property
    def icons(self):
        """
            Get entry icons
            @return UriEntryIcons
        """
        return self.__icons

    @property
    def progress(self):
        """
            Get progress bar
            @return Gtk.ProgressBar
        """
        return self.__progress

#######################
# PRIVATE             #
#######################
    def __focus_out(self):
        """
            Focus out widget
        """
        webview = self.__window.container.webview
        self.set_text_entry("")
        uri = webview.uri if webview is not None else None
        if uri is not None:
            bookmark_id = App().bookmarks.get_id(uri)
            self.__icons.set_bookmarked(bookmark_id is not None)
        self.__entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.SECONDARY, None)
        self.__update_secure_content_indicator()
        self.__show_location_row()

    def __show_location_text(self, uri):
        """
            Idle row label. Internal pages stay on the search prompt.
            @param uri as str
        """
        parsed = urlparse(uri or "")
        if not uri or parsed.scheme in ["populars", "about"]:
            text = _("Search or enter address")
        else:
            text = uri
        self.__location_label.set_text(text)
        self.__location_button.set_tooltip_text(uri or "")

    def __show_location_row(self):
        """
            Cover the entry. It stays mapped so a popover can parent to it.
            The row is a light wash, so the entry must draw no prompt or icon.
        """
        if self.__popover.is_visible():
            return
        self.__entry.add_css_class("covered")
        self.__entry.set_placeholder_text("")
        self.__entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.PRIMARY, None)
        self.__display.set_visible(True)

    def __hide_location_row(self):
        """
            Uncover the entry for typing
        """
        self.__display.set_visible(False)
        self.__entry.remove_css_class("covered")
        self.__entry.set_placeholder_text(_("Search or enter address"))
        self.__entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.PRIMARY, self.__lock_button.get_icon_name())
        self.__entry.set_icon_tooltip_text(
            Gtk.EntryIconPosition.PRIMARY,
            self.__lock_button.get_tooltip_text() or "")

    def __set_primary_icon(self, name, tooltip):
        """
            Lock on the row. The entry icon follows only while uncovered,
            or it shows through the URI.
            @param name as str
            @param tooltip as str
        """
        self.__lock_button.set_icon_name(name)
        self.__lock_button.set_tooltip_text(tooltip or "")
        if self.__entry.has_css_class("covered"):
            return
        self.__entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.PRIMARY, name)
        self.__entry.set_icon_tooltip_text(
            Gtk.EntryIconPosition.PRIMARY, tooltip or "")

    def offer_credentials(self):
        """
            Ask to save the login of the current page
        """
        self.__update_secure_content_indicator()
        # The lock button is covered while the entry is used
        self.__open_security_popover(
            self.__lock_button if self.__lock_button.get_mapped()
            else self.__entry)

    def __open_security_popover(self, parent):
        """
            TLS details, or the save-password prompt
            @param parent as Gtk.Widget
        """
        # The lock button keeps the icon while the entry is covered.
        if self.__lock_button.get_icon_name() == \
                "dialog-password-symbolic":
            from eolie.popover_credentials import CredentialsPopover
            popover = CredentialsPopover(self.__window)
        else:
            from eolie.popover_tls import TLSPopover
            popover = TLSPopover(self.__window)
        popover.set_parent(parent)
        if parent is self.__entry:
            popover.set_pointing_to(
                self.__entry.get_icon_area(Gtk.EntryIconPosition.PRIMARY))
        popover.popup()

    def __update_secure_content_indicator(self):
        """
            Update PRIMARY icon, Gtk.Entry should be set
        """
        webview = self.__window.container.webview
        if webview is None:
            self.__set_primary_icon("system-search-symbolic", "")
            return
        if webview.credentials_offered:
            self.__set_primary_icon(
                "dialog-password-symbolic",
                _("Save password for: %s") % webview.credentials_uri)
        else:
            uri = webview.uri
            parsed = urlparse(uri)
            if (parsed.scheme == "https" and self.__secure_content) or\
                    parsed.scheme == "file":
                self.__set_primary_icon("channel-secure-symbolic", "")
            elif parsed.scheme in ["http", "https"]:
                self.set_insecure_content()
            else:
                self.__set_primary_icon("system-search-symbolic", "")

    def __populate_completion(self, value):
        """
            @param value as str
            @thread safe
        """
        def populate(match, value):
            self.__completed_text = None
            if match is None or self.__current_value != value or \
                    self.__entry.get_text() != value or \
                    self.__entry.get_position() != len(value) or \
                    not match.lower().startswith(value.lower()) or \
                    len(match) <= len(value):
                return
            # Append the rest of the match after the cursor and select it,
            # so typing on replaces it
            self.__completed_text = value + match[len(value):]
            self.__entry.insert_text(match[len(value):], len(value))
            self.__entry.select_region(len(value), -1)

        def look_for_match(value):
            parsed = urlparse(value)
            # Look for a match in bookmarks
            match = App().bookmarks.get_match(value)
            if match is None:
                # Look for a match in history
                match = App().history.get_match(value)
            if match is not None:
                match = match.split("://")[-1].split("www.")[-1]
                # We want result to match value slashes
                slash_count = parsed.path.count("/")
                split = match.split("/")[:-slash_count - 1]
                if split:
                    match = "/".join(split)
            GLib.idle_add(populate, match, value)

        self.__task_helper.run(look_for_match, value)

    def __on_popover_closed(self, popover):
        """
            Clean titlebar
            @param popover as Gtk.popover
        """
        webview = self.__window.container.webview
        if webview is not None:
            webview.grab_focus()
        else:
            root = self.get_root()
            if root is not None:
                root.set_focus(None)
        self.__focus_out()
        if webview is None:
            self.set_default_placeholder()
        value = self.__entry.get_text().lstrip().rstrip()
        if value and webview is not None:
            webview.add_text_entry(value)
        self.__entry.delete_selection()

    def __update_layout(self):
        """
            Header-bar foreground for the entry text
        """
        self.__layout_id = None
        if self.get_parent() is not None:
            self.update_style()
        return False

    def __on_entry_changed(self, entry):
        """
            Delayed entry changed
            @param entry as Gtk.Entry
        """
        value = entry.get_text()
        # Our own completion insert: not user input
        if value == self.__completed_text:
            return
        do_completion = len(value) > len(self.__current_value)
        self.__current_value = value
        self.__cancellable.cancel()
        self.__cancellable = Gio.Cancellable.new()
        if value:
            if not self.__popover.is_visible():
                self.__popover.popup("bookmarks")
        else:
            webview = self.__window.container.webview
            if webview is not None:
                webview.clear_text_entry()
        if self.__entry_changed_id is not None:
            GLib.source_remove(self.__entry_changed_id)
        self.__entry_changed_id = GLib.timeout_add(
            100,
            self.__on_entry_changed_timeout,
            entry,
            do_completion)

    def __on_entry_changed_timeout(self, entry, do_completion):
        """
            Update popover search if needed
            @param entry as Gtk.Entry
            @param do_completion as bool
        """
        self.__entry_changed_id = None
        webview = self.__window.container.webview
        if webview is not None:
            webview.add_text_entry(self.__current_value)
        if do_completion:
            self.__populate_completion(self.__current_value)
        parsed = urlparse(self.__current_value)
        is_uri = parsed.scheme in ["about, http", "file", "https", "populars"]
        if is_uri:
            self.__popover.set_search_text(parsed.netloc + parsed.path)
        else:
            self.__popover.set_search_text(self.__current_value)
        self.__set_primary_icon("system-search-symbolic", "")

    def __on_entry_focus_in(self, controller):
        """
            Uncover the entry and select the current address
            @param controller as Gtk.EventControllerFocus
        """
        self.__hide_location_row()
        if self.__popover.is_visible():
            return
        webview = self.__window.container.webview
        self.__icons.show_clear_button()
        if webview is None:
            return
        uri = webview.uri
        parsed = urlparse(uri)
        value = webview.get_current_text_entry()
        if value:
            self.set_text_entry(value)
        elif parsed.scheme in ["http", "https", "file"]:
            self.set_text_entry(uri)
        else:
            self.set_default_placeholder()
        # Asynchronously read clipboard to update "Paste and load" menu item
        clipboard = Gdk.Display.get_default().get_clipboard()
        clipboard.read_text_async(None, self.__on_clipboard_ready)

    def __on_entry_focus_out(self, controller):
        """
            Show title
            @param controller as Gtk.EventControllerFocus
        """
        if self.__popover.is_visible():
            return
        self.__focus_out()

    def __on_clipboard_ready(self, clipboard, result):
        """
            Update "Paste and load" extra menu based on clipboard text
            @param clipboard as Gdk.Clipboard
            @param result as Gio.AsyncResult
        """
        try:
            text = clipboard.read_text_finish(result)
        except Exception:
            text = None
        self.__clipboard_text = text
        self.__update_extra_menu()

    def __update_extra_menu(self):
        """
            Copy, Paste, and Paste and load. Copy drops tracking parameters.
        """
        menu = Gio.Menu.new()
        menu.append(_("Copy"), "entry.copy-address")
        menu.append(_("Paste"), "entry.paste")
        if self.__clipboard_text:
            menu.append(_("Paste and load"), "entry.paste-and-load")
        self.__entry.set_extra_menu(menu)

    def __set_clipboard_text(self, text):
        """
            Put text on the clipboard
            @param text as str
        """
        value = GObject.Value()
        value.init(GObject.TYPE_STRING)
        value.set_string(text or "")
        self.__entry.get_clipboard().set(value)

    def __copy_selection(self):
        """
            Copy the selection. The whole address loses its tracking parameters.
            @return bool
        """
        text = self.__entry.get_text()
        bounds = self.__entry.get_selection_bounds()
        if not text or not bounds:
            return False
        selected = text[bounds[0]:bounds[1]]
        if bounds[0] == 0 and bounds[1] == len(text):
            selected = strip_tracking(selected)
        self.__set_clipboard_text(selected)
        return True

    def __on_copy_address(self, action, param):
        """
            Copy from the address bar menu
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        self.__copy_selection()

    def __paste_from_clipboard(self):
        """
            Read the clipboard. Several addresses open in their own tabs.
        """
        clipboard = self.__entry.get_clipboard()
        clipboard.read_text_async(None, self.__on_paste_text)

    def __on_paste_activate(self, action, param):
        """
            Paste from the address bar menu
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        self.__paste_from_clipboard()

    def __on_paste_text(self, clipboard, result):
        """
            Insert one address, or open each address in its own tab
            @param clipboard as Gdk.Clipboard
            @param result as Gio.AsyncResult
        """
        try:
            text = clipboard.read_text_finish(result)
        except Exception:
            text = None
        if not text:
            return
        self.__clipboard_text = text
        self.__update_extra_menu()
        addresses = split_addresses(text)
        if addresses:
            self.__open_addresses(addresses)
            return
        self.__insert_pasted(text)

    def __insert_pasted(self, text):
        """
            Replace the selection with one line of pasted text
            @param text as str
        """
        flat = " ".join(text.split())
        if not flat:
            return
        bounds = self.__entry.get_selection_bounds()
        if bounds:
            self.__entry.delete_text(bounds[0], bounds[1])
            position = bounds[0]
        else:
            position = self.__entry.get_position()
        self.__entry.insert_text(flat, position)
        self.__entry.set_position(position + len(flat))

    def __open_addresses(self, addresses):
        """
            Open each address in its own tab. An empty new tab is the first.
            @param addresses as [str]
        """
        container = self.__window.container
        webview = container.webview
        if webview is not None:
            webview.clear_text_entry()
        if self.__entry_changed_id is not None:
            GLib.source_remove(self.__entry_changed_id)
            self.__entry_changed_id = None
        use_current = is_empty_new_tab(webview)
        if use_current:
            container.load_uri(addresses[0])
            rest = addresses[1:]
        else:
            rest = list(addresses)
        for index, uri in enumerate(rest):
            if index == 0 and not use_current:
                loading = LoadingType.FOREGROUND
            else:
                loading = LoadingType.BACKGROUND
            container.add_webview_for_uri(uri, loading)
        container.set_expose(False)
        self.set_text_entry("")
        if self.__popover.is_visible():
            self.__popover.popdown()
        shown = container.webview
        if shown is not None:
            shown.grab_focus()

    def __is_copy_key(self, keyval, state):
        """
            Ctrl+C or Ctrl+Insert
            @param keyval as int
            @param state as Gdk.ModifierType
            @return bool
        """
        if not state & Gdk.ModifierType.CONTROL_MASK:
            return False
        return keyval in (Gdk.KEY_c, Gdk.KEY_C, Gdk.KEY_Insert)

    def __is_paste_key(self, keyval, state):
        """
            Ctrl+V or Shift+Insert
            @param keyval as int
            @param state as Gdk.ModifierType
            @return bool
        """
        control = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if control and keyval in (Gdk.KEY_v, Gdk.KEY_V):
            return True
        return shift and not control and keyval == Gdk.KEY_Insert

    def __on_paste_and_load_activate(self, action, param):
        """
            Load URI from clipboard text. Several addresses open as tabs.
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        text = self.__clipboard_text
        if not text:
            return
        addresses = split_addresses(text)
        if addresses:
            self.__open_addresses(addresses)
            return
        self.__window.container.load_uri(text)
        self.__window.container.set_expose(False)

    def __on_lock_clicked(self, button):
        """
            Site lock. Same popover as the entry's primary icon.
            @param button as Gtk.Button
        """
        self.__open_security_popover(button)

    def __on_location_clicked(self, button):
        """
            A click on the URI starts editing. Idle, so the click handler
            is done before the row that owns this button is hidden.
            @param button as Gtk.Button
        """
        GLib.idle_add(self.__begin_edit)

    def __begin_edit(self):
        """
            Uncover the entry and open suggestions, as a click on the URI
        """
        self.focus()
        if not self.__popover.get_visible():
            self.__popover.popup("bookmarks")
        return False

    def __on_entry_icon_release(self, entry, position):
        """
            Primary icon: site security. Secondary icon: clear the text.
            @param entry as Gtk.Entry
            @param position as Gtk.EntryIconPosition
        """
        if position == Gtk.EntryIconPosition.SECONDARY:
            self.__entry.delete_text(0, -1)
            webview = self.__window.container.webview
            if webview is not None:
                webview.clear_text_entry()
            return
        self.__open_security_popover(self.__entry)

    def __on_entry_press(self, x, y, event):
        """
            Show popover if hidden
            @param x as int
            @param y as int
            @param event as Gdk.EventButton
        """
        # 30 for primary icon
        if x > 30 and not self.__popover.get_visible():
            self.__on_entry_focus_in(self.__entry_focus_controller)
            self.__popover.popup("bookmarks")

    def __on_entry_key_pressed(self, controller, keyval, keycode, state):
        """
            Forward to popover history listbox if needed
            @param controller as Gtk.EventControllerKey.
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
        """
        webview = self.__window.container.webview
        uri = self.__entry.get_text().lstrip().rstrip()
        if webview is None:
            if keyval == Gdk.KEY_Escape:
                self.set_text_entry("")
                GLib.idle_add(self.__window.close_popovers)
                root = self.get_root()
                if root is not None:
                    root.set_focus(None)
                return True
            return False

        if self.__is_paste_key(keyval, state):
            self.__paste_from_clipboard()
            return True
        if self.__is_copy_key(keyval, state):
            if self.__copy_selection():
                return True
            return False

        # Walk history if Ctrl + [zZ]
        if state & Gdk.ModifierType.CONTROL_MASK:
            value = None
            if keyval == Gdk.KEY_z:
                value = webview.get_prev_text_entry(uri)
            elif keyval == Gdk.KEY_Z:
                value = webview.get_next_text_entry()
            elif keyval == Gdk.KEY_Return:
                bounds = self.__entry.get_selection_bounds()
                if bounds:
                    current = self.__entry.get_text()[:bounds[0]]
                else:
                    current = self.__entry.get_text()
                value = current + ".com"
            if value is not None:
                self.set_text_entry(value)
                emit_signal(self.__entry, "changed")
                return True
            return False

        # Several addresses, before the suggestions list takes Enter.
        if keyval in [Gdk.KEY_Return, Gdk.KEY_KP_Enter]:
            addresses = split_addresses(uri)
            if addresses:
                self.__open_addresses(addresses)
                return True

        # Forward event to popover, if not used, handle input
        forwarded = self.__popover.forward_event(keyval, state)
        if forwarded:
            return True
        else:
            # Close popover and save current entry
            if keyval == Gdk.KEY_Escape:
                had_text = bool(self.__entry.get_text().strip())
                self.set_text_entry("")
                webview.clear_text_entry()
                if self.__popover.is_visible():
                    self.__popover.popdown()
                GLib.idle_add(self.__window.close_popovers)
                # A typed address is cleared first. The next Escape, on an
                # empty new tab, closes that tab.
                if not had_text and self.__window.close_empty_new_tab():
                    return True
                if not self.__popover.is_visible():
                    GLib.idle_add(lambda: webview.grab_focus() and False)
                return True
            # Close popover, save current entry and load text content
            elif keyval in [Gdk.KEY_Return, Gdk.KEY_KP_Enter]:
                webview.clear_text_entry()
                GLib.idle_add(self.__window.close_popovers)
                parsed = urlparse(uri)
                # Search a missing scheme
                if uri.find(".") != -1 and\
                        uri.find(" ") == -1 and\
                        parsed.scheme not in ["http", "https"]:
                    # Add missing www.
                    if not uri.startswith("www."):
                        db_uri = App().history.get_match("www." + uri)
                        if db_uri is not None:
                            uri = "www." + uri
                    # Add missing scheme
                    db_uri = App().history.get_match(uri, True)
                    if db_uri is None:
                        uri = "http://" + uri
                    else:
                        uri = "https://" + uri
                self.__window.container.load_uri(uri)
                self.__window.container.set_expose(False)
                if self.__entry_changed_id is not None:
                    GLib.source_remove(self.__entry_changed_id)
                    self.__entry_changed_id = None
                webview.grab_focus()
                return True

    def __on_get_child_position(self, overlay, widget, allocation):
        """
            Overlay allocation is happening: lay out the overlays afterwards
            (GTK3 used "size-allocate"; GtkOverlay allocates through its
            layout manager, so do_size_allocate is never called)
            @param overlay as Gtk.Overlay
            @param widget as Gtk.Widget
            @param allocation as Gdk.Rectangle (out, left unset)
            @return False: keep the default position
        """
        if self.__layout_id is None:
            # Margins change the layout: never during an allocation
            self.__layout_id = GLib.idle_add(self.__update_layout)
        return False
