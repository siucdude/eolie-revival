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

from gi.repository import Gtk, Gdk, GLib, Pango, Gio

from gettext import gettext as _
from urllib.parse import urlparse
from time import time

from eolie.define import App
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
        self.__entry_changed_id = None
        self.__secure_content = True
        self.__layout_id = None
        self.__color = None
        self.__current_value = ""
        self.__clipboard_text = None
        self.__entry = Gtk.Entry.new()
        self.__entry.show()
        self.__entry.add_css_class("uribar")
        self.__signal_id = self.__entry.connect("changed",
                                                self.__on_entry_changed)
        self.__entry.connect("icon-release", self.__on_entry_icon_release)
        # Set up "Paste and load" action for the entry context menu (GTK4)
        self.__paste_load_action = Gio.SimpleAction.new("paste-and-load", None)
        self.__paste_load_action.connect("activate",
                                         self.__on_paste_and_load_activate)
        self.__entry_actions = Gio.SimpleActionGroup.new()
        self.__entry_actions.add_action(self.__paste_load_action)
        self.__entry.insert_action_group("entry", self.__entry_actions)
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

        self.__placeholder = Gtk.Label.new()
        self.__placeholder.show()
        self.__placeholder.set_property("halign", Gtk.Align.START)
        self.__placeholder.set_hexpand(True)
        self.__placeholder.set_ellipsize(Pango.EllipsizeMode.END)
        self.__placeholder.add_css_class("placeholder")
        self.__placeholder.set_opacity(0.8)

        # Clicks on the title/placeholder must reach the entry below (GTK3:
        # set_overlay_pass_through, gone in GTK4: can_target). The icons
        # are a separate overlay so they stay clickable.
        self.__placeholder.set_can_target(False)
        self.__placeholder.set_valign(Gtk.Align.CENTER)
        self.__icons.set_halign(Gtk.Align.END)
        self.__icons.set_valign(Gtk.Align.CENTER)

        self.__progress = SmoothProgressBar()

        self.set_child(self.__entry)
        self.connect("get-child-position", self.__on_get_child_position)
        self.add_overlay(self.__placeholder)
        self.add_overlay(self.__icons)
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
        if text:
            self.__placeholder.set_opacity(0)
        else:
            self.__placeholder.set_opacity(0.8)
        self.__signal_id = self.__entry.connect("changed",
                                                self.__on_entry_changed)

    def set_uri(self, uri):
        """
            Set toolbar URI
            @param uri as str
        """
        self.set_tooltip_text(uri)
        self.__input_warning_shown = False
        self.__secure_content = True
        self.__update_secure_content_indicator()
        bookmark_id = App().bookmarks.get_id(uri)
        self.__icons.set_bookmarked(bookmark_id is not None)

    def set_title(self, title):
        """
            Set toolbar title
            @param title as str
        """
        if title is None:
            self.set_default_placeholder()
        else:
            self.__window.set_title(title)
            self.__placeholder.set_text(title)
            self.set_text_entry("")

    def set_insecure_content(self):
        """
            Mark uri as insecure
        """
        self.__secure_content = False
        self.__entry.set_icon_tooltip_text(
            Gtk.EntryIconPosition.PRIMARY,
            _("This page contains insecure content"))
        self.__entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.PRIMARY,
            "channel-insecure-symbolic")

    def focus(self, child=None):
        """
            Focus the address bar. child opens the popover on that page.
            @param child as str or None
        """
        root = self.get_root()
        if root is not None:
            root.set_focus(self.__entry)
        uri = self.__window.container.webview.uri
        parsed = urlparse(uri)
        if parsed.scheme in ["http", "https", "file"]:
            self.set_text_entry(uri)
            self.__entry.select_region(0, -1)
        if child:
            self.__popover.popup(child)

    def set_default_placeholder(self):
        """
            Show search placeholder
        """
        if self.__placeholder.get_text() == _("Search or enter address"):
            return
        self.set_text_entry("")
        self.__placeholder.set_text(_("Search or enter address"))
        self.__entry.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY,
                                             "system-search-symbolic")
        self.__entry.set_icon_tooltip_text(Gtk.EntryIconPosition.PRIMARY,
                                           "")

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
            Get placeholder
            @return Gtk.Label
        """
        return self.__placeholder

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
        uri = webview.uri
        if uri is not None:
            bookmark_id = App().bookmarks.get_id(uri)
            self.__icons.set_bookmarked(bookmark_id is not None)

    def __update_secure_content_indicator(self):
        """
            Update PRIMARY icon, Gtk.Entry should be set
        """
        webview = self.__window.container.webview
        if time() - webview.ctime < 10:
            self.__entry.set_icon_from_icon_name(
                Gtk.EntryIconPosition.PRIMARY, "dialog-password-symbolic")
            self.__entry.set_icon_tooltip_text(
                Gtk.EntryIconPosition.PRIMARY,
                _("Save password for: %s") % webview.credentials_uri)
        else:
            uri = webview.uri
            parsed = urlparse(uri)
            self.__entry.set_icon_tooltip_text(Gtk.EntryIconPosition.PRIMARY,
                                               "")
            if (parsed.scheme == "https" and self.__secure_content) or\
                    parsed.scheme == "file":
                self.__entry.set_icon_from_icon_name(
                    Gtk.EntryIconPosition.PRIMARY,
                    "channel-secure-symbolic")
            elif parsed.scheme in ["http", "https"]:
                self.set_insecure_content()
            else:
                self.__entry.set_icon_from_icon_name(
                    Gtk.EntryIconPosition.PRIMARY,
                    "system-search-symbolic")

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
        webview.grab_focus()
        self.__focus_out()
        value = self.__entry.get_text().lstrip().rstrip()
        if value:
            webview.add_text_entry(value)
        self.__entry.delete_selection()

    def __update_layout(self):
        """
            Placeholder starts where the entry's text starts; the text stops
            where the icons at the end start
        """
        self.__layout_id = None
        if self.get_parent() is not None:
            self.update_style()
        text = self.__entry.get_first_child()
        while text is not None and not isinstance(text, Gtk.Text):
            text = text.get_next_sibling()
        if text is None or not self.__icons.get_mapped():
            return False
        ok, bounds = text.compute_bounds(self.__entry)
        ok2, icons = self.__icons.compute_bounds(self.__entry)
        if not (ok and ok2):
            return False
        width = self.__entry.get_width()
        if self.get_direction() == Gtk.TextDirection.RTL:
            text_start = width - bounds.get_x() - bounds.get_width()
            icons_width = icons.get_x() + icons.get_width()
        else:
            text_start = bounds.get_x()
            icons_width = width - icons.get_x()
        # Space between the text's own end (without our margin) and the
        # entry's end edge, already used by the entry's padding
        own_end = width - text_start - bounds.get_width() - \
            text.get_margin_end()
        margin_end = max(0, int(icons_width - own_end))
        if text.get_margin_end() != margin_end:
            text.set_margin_end(margin_end)
        # The placeholder is our overlay child: its margins are in our
        # coordinates, and the entry does not start at our x 0
        ok3, own_text = text.compute_bounds(self)
        ok4, own_icons = self.__icons.compute_bounds(self)
        if not (ok3 and ok4):
            return False
        own_width = self.get_width()
        if self.get_direction() == Gtk.TextDirection.RTL:
            start = own_width - own_text.get_x() - own_text.get_width()
            end = own_icons.get_x() + own_icons.get_width()
        else:
            start = own_text.get_x()
            end = own_width - own_icons.get_x()
        if self.__placeholder.get_margin_start() != int(start):
            self.__placeholder.set_margin_start(int(start))
        if self.__placeholder.get_margin_end() != int(end):
            self.__placeholder.set_margin_end(int(end))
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
            self.__placeholder.set_opacity(0)
            if not self.__popover.is_visible():
                self.__popover.popup("bookmarks")
        else:
            webview = self.__window.container.webview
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
        self.__window.container.webview.add_text_entry(self.__current_value)
        if do_completion:
            self.__populate_completion(self.__current_value)
        parsed = urlparse(self.__current_value)
        is_uri = parsed.scheme in ["about, http", "file", "https", "populars"]
        if is_uri:
            self.__popover.set_search_text(parsed.netloc + parsed.path)
        else:
            self.__popover.set_search_text(self.__current_value)
        self.__entry.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY,
                                             "system-search-symbolic")
        self.__entry.set_icon_tooltip_text(Gtk.EntryIconPosition.PRIMARY, "")

    def __on_entry_focus_in(self, controller):
        """
            Block entry on uri
            @param controller as Gtk.EventControllerFocus
        """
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
            self.__placeholder.set_opacity(0)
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
        if text:
            menu = Gio.Menu.new()
            menu.append(_("Paste and load"), "entry.paste-and-load")
            self.__entry.set_extra_menu(menu)
        else:
            self.__entry.set_extra_menu(None)

    def __on_paste_and_load_activate(self, action, param):
        """
            Load URI from clipboard text
            @param action as Gio.SimpleAction
            @param param as GLib.Variant
        """
        if self.__clipboard_text:
            self.__window.container.webview.load_uri(self.__clipboard_text)

    def __on_entry_icon_release(self, entry, position):
        """
            Show popover related to icon
            @param entry as Gtk.Entry
            @param position as Gtk.EntryIconPosition
        """
        if self.__entry.get_icon_name(Gtk.EntryIconPosition.PRIMARY) ==\
                "dialog-password-symbolic":
            self.__update_secure_content_indicator()
            from eolie.popover_credentials import CredentialsPopover
            credentials_popover = CredentialsPopover(self.__window)
            credentials_popover.set_parent(self.__entry)
            credentials_popover.set_pointing_to(
                self.__entry.get_icon_area(Gtk.EntryIconPosition.PRIMARY))
            credentials_popover.popup()
        else:
            from eolie.popover_tls import TLSPopover
            tls_popover = TLSPopover(self.__window)
            tls_popover.set_parent(self.__entry)
            tls_popover.set_pointing_to(
                self.__entry.get_icon_area(Gtk.EntryIconPosition.PRIMARY))
            tls_popover.popup()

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

        # Forward event to popover, if not used, handle input
        forwarded = self.__popover.forward_event(keyval, state)
        if forwarded:
            return True
        else:
            # Close popover and save current entry
            if keyval == Gdk.KEY_Escape:
                self.set_text_entry("")
                webview.clear_text_entry()
                GLib.idle_add(self.__window.close_popovers)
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
