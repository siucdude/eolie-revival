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

"""
Saved 2FA keys on the Passwords page, and the dialog that adds one.

Nothing here logs a setup key, an otpauth address, or a code.
"""

from gettext import gettext as _
from gettext import ngettext
from time import time
from urllib.parse import urlparse

import gi
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, GLib, Gtk, WebKit

from eolie.define import App
from eolie.helper_totp import TotpHelper, TotpItem
from eolie.qr_code import read_qr_code
from eolie.totp import TotpError, get_code, parse_key, seconds_left
from eolie.utils import get_baseuri


_NOTE = _("Keep the recovery codes of the site in a safe place. "
          "Eolie can't bring back a lost key.")
_NO_QR = _("No QR code found on the page. Scroll until all of it is visible.")
# Poll often enough that a replaced clock is noticed within a second,
# and never wait past the moment the code is due to change.
_POLL_MS = 400


def _grouped(code):
    """
        One space in the middle. Six digits are "123 456".
        @param code as str
        @return str
    """
    half = len(code) // 2
    return "%s %s" % (code[:half], code[half:])


def _allowed_origin(uri):
    """
        Origin that may keep a setup key, or None.
        https is allowed. http only for localhost and 127.0.0.1,
        with or without a port. The result comes from get_baseuri.
        @param uri as str
        @return str or None
    """
    text = (uri or "").strip()
    if not text:
        return None
    try:
        parsed = urlparse(text)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("https", "http"):
        return None
    if not parsed.hostname or not parsed.netloc:
        return None
    if parsed.username or parsed.password:
        return None
    if scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1"):
        return None
    netloc = urlparse(get_baseuri(text)).netloc
    if not netloc:
        return None
    return "%s://%s" % (scheme, netloc)


def _host(widget):
    """
        Window that can present a dialog for this widget
        @param widget as Gtk.Widget
        @return Gtk.Widget or None
    """
    root = widget.get_root() if widget is not None else None
    if isinstance(root, Gtk.Window):
        return root
    app = App()
    if app is not None and app.active_window is not None:
        return app.active_window
    return root


def _page_uri():
    """
        Visible page, when it is https. Anything else is empty:
        the person can still type http://localhost.
        @return str
    """
    app = App()
    window = app.active_window if app is not None else None
    if window is None:
        return ""
    container = getattr(window, "container", None)
    page = None if container is None else container.webview
    uri = "" if page is None else (page.uri or "")
    if urlparse(uri).scheme.lower() != "https":
        return ""
    return uri


def _visible_page():
    """
        The page on screen, or None
        @return WebKit.WebView or None
    """
    app = App()
    window = app.active_window if app is not None else None
    if window is None:
        return None
    container = getattr(window, "container", None)
    if container is None:
        return None
    return container.webview


class _Ticker:
    """
        Refresh while a widget is mapped, and stop on unmap
    """

    def __init__(self, widget, refresh):
        """
            @param widget as Gtk.Widget
            @param refresh as function
        """
        self.__widget = widget
        self.__refresh = refresh
        self.__timer = 0
        widget.connect("map", self.__on_map)
        widget.connect("unmap", self.__on_unmap)

    def __on_map(self, widget):
        """
            Start after the widget is on screen
            @param widget as Gtk.Widget
        """
        self.__refresh()
        self.__arm()

    def __on_unmap(self, widget):
        """
            Drop the source. A timeout that keeps returning true would
            otherwise keep painting after the list is gone.
            @param widget as Gtk.Widget
        """
        timer = self.__timer
        self.__timer = 0
        if timer:
            GLib.source_remove(timer)

    def __arm(self):
        """
            One shot. The callback arms the next only while mapped.
        """
        if self.__timer or not self.__widget.get_mapped():
            return
        self.__timer = GLib.timeout_add(_POLL_MS, self.__on_tick)

    def __on_tick(self):
        """
            Paint, then arm the next tick
            @return bool
        """
        self.__timer = 0
        if not self.__widget.get_mapped():
            return False
        self.__refresh()
        self.__arm()
        return False


class TotpList(Adw.PreferencesGroup):
    """
        Saved setup keys: the site, the login, and the current code
    """

    def __init__(self, helper=None):
        """
            Init the list. With no helper, use the real keyring.
            @param helper as TotpHelper or None
        """
        Adw.PreferencesGroup.__init__(self)
        self.set_title(_("2FA codes"))
        self.set_description(_NOTE)
        self.set_hexpand(True)
        self.set_margin_top(12)
        self.set_margin_bottom(12)
        self.set_margin_start(12)
        self.set_margin_end(12)
        self.__helper = helper if helper is not None else TotpHelper()
        self.__rows = {}
        add = Gtk.Button.new_with_label(_("Add 2FA key…"))
        add.set_valign(Gtk.Align.CENTER)
        add.connect("clicked", self.__on_add)
        self.set_header_suffix(add)
        self.__ticker = _Ticker(self, self.__refresh)
        self.__helper.get_all(self.__on_items)

#######################
# PRIVATE             #
#######################
    def __on_items(self, items, *args):
        """
            Show what the helper returned
            @param items as [TotpItem]
            @param args
        """
        for item in items or []:
            self.__upsert(item)

    def __on_saved(self, item):
        """
            A key was stored. Show it, or replace the row it updates.
            @param item as TotpItem
        """
        self.__upsert(item)

    def __upsert(self, item):
        """
            Insert or replace one row
            @param item as TotpItem
        """
        ident = (item.hostname, item.login)
        row = self.__rows.get(ident)
        if row is None:
            row = self.__row(item)
            self.__rows[ident] = row
            self.add(row)
        else:
            row.totp_item = item
        self.__paint(row)

    def __row(self, item):
        """
            One site, its login, the code, copy and delete
            @param item as TotpItem
            @return Adw.ActionRow
        """
        row = Adw.ActionRow.new()
        row.set_use_markup(False)
        row.set_title(item.hostname)
        row.set_title_lines(1)
        row.set_subtitle(item.login)
        row.set_subtitle_lines(1)
        row.totp_item = item
        code = Gtk.Label()
        code.add_css_class("monospace")
        code.add_css_class("numeric")
        code.add_css_class("title-4")
        code.set_valign(Gtk.Align.CENTER)
        code.set_selectable(False)
        row.totp_code = code
        copy = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        copy.add_css_class("flat")
        copy.set_valign(Gtk.Align.CENTER)
        copy.set_tooltip_text(_("Copy"))
        copy.connect("clicked", self.__on_copy, row)
        delete = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        delete.add_css_class("flat")
        delete.set_valign(Gtk.Align.CENTER)
        delete.set_tooltip_text(_("Delete"))
        delete.connect("clicked", self.__on_delete, row)
        row.add_suffix(code)
        row.add_suffix(copy)
        row.add_suffix(delete)
        return row

    def __paint(self, row):
        """
            Current code for one row, grouped
            @param row as Adw.ActionRow
        """
        now = time()
        try:
            code = get_code(row.totp_item.key, now)
            left = seconds_left(row.totp_item.key, now)
        except TotpError:
            row.totp_code.set_text("")
            row.totp_code.set_tooltip_text("")
            return
        row.totp_code.set_text(_grouped(code))
        row.totp_code.set_tooltip_text(
            ngettext("%d second left", "%d seconds left", left) % left)

    def __refresh(self):
        """
            Paint every row from the clock
        """
        for row in list(self.__rows.values()):
            self.__paint(row)

    def __on_add(self, button):
        """
            Ask for a setup key for the visible https page, if there is one
            @param button as Gtk.Button
        """
        dialog = TotpAddDialog(self.__helper, _page_uri(), self.__on_saved)
        host = _host(self)
        if host is not None:
            dialog.present(host)

    def __on_copy(self, button, row):
        """
            Copy the code with the spaces removed
            @param button as Gtk.Button
            @param row as Adw.ActionRow
        """
        now = time()
        try:
            code = get_code(row.totp_item.key, now)
        except TotpError:
            return
        display = button.get_display()
        if display is None:
            return
        display.get_clipboard().set(code)

    def __on_delete(self, button, row):
        """
            Ask, then remove this key
            @param button as Gtk.Button
            @param row as Adw.ActionRow
        """
        item = row.totp_item
        who = item.login or item.hostname
        alert = Adw.AlertDialog.new(
            _("Delete the 2FA key for %s?") % who,
            _("You may not be able to sign in there without it."))
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("delete", _("_Delete"))
        alert.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")

        def on_response(alert, response):
            if response != "delete":
                return
            self.__helper.clear(
                item.hostname, item.login,
                lambda ok: self.__on_cleared(ok, item))

        alert.connect("response", on_response)
        host = _host(self)
        if host is not None:
            alert.present(host)

    def __on_cleared(self, ok, item):
        """
            Drop the row only when the keyring removed the key
            @param ok as bool
            @param item as TotpItem
        """
        if not ok:
            return
        row = self.__rows.pop((item.hostname, item.login), None)
        if row is not None:
            self.remove(row)


class TotpAddDialog(Adw.Dialog):
    """
        Save a setup key for a site and a user name
    """

    def __init__(self, helper, uri, on_saved):
        """
            @param helper as TotpHelper
            @param uri as str
            @param on_saved as function, on_saved(item as TotpItem)
        """
        Adw.Dialog.__init__(self)
        self.__helper = helper
        self.__on_saved = on_saved
        self.__parsed = None
        self.__busy = False
        self.set_title(_("Add 2FA key"))
        self.set_content_width(440)
        self.set_content_height(540)
        self.__qr_busy = False
        self.set_presentation_mode(Adw.DialogPresentationMode.FLOATING)

        header = Adw.HeaderBar.new()
        header.set_show_start_title_buttons(False)
        header.set_show_end_title_buttons(False)
        cancel = Gtk.Button.new_with_label(_("Cancel"))
        cancel.connect("clicked", self.__on_cancel)
        header.pack_start(cancel)
        self.__save = Gtk.Button.new_with_label(_("Save"))
        self.__save.add_css_class("suggested-action")
        self.__save.set_sensitive(False)
        self.__save.connect("clicked", self.__on_save)
        header.pack_end(self.__save)

        self.__site = Adw.EntryRow.new()
        self.__site.set_title(_("Site"))
        self.__user = Adw.EntryRow.new()
        self.__user.set_title(_("User name"))
        self.__key = Adw.PasswordEntryRow.new()
        self.__key.set_title(_("Setup key"))
        self.__read = Gtk.Button.new_with_label(
            _("Read the QR code on the page"))
        self.__read.set_margin_top(12)
        self.__read.set_margin_bottom(6)
        self.__read.set_margin_start(12)
        self.__read.set_margin_end(12)
        self.__read.connect("clicked", self.__on_read_qr)
        self.__qr = Gtk.Label()
        self.__qr.set_wrap(True)
        self.__qr.set_xalign(0)
        self.__qr.add_css_class("error")
        self.__qr.set_margin_start(12)
        self.__qr.set_margin_end(12)
        self.__qr.set_margin_bottom(6)
        self.__qr.set_visible(False)

        self.__code = Gtk.Label()
        self.__code.add_css_class("monospace")
        self.__code.add_css_class("numeric")
        self.__code.add_css_class("title-1")
        self.__code.set_halign(Gtk.Align.CENTER)
        self.__code.set_margin_top(12)
        self.__code.set_margin_bottom(6)
        self.__code.set_visible(False)

        self.__error = Gtk.Label(
            label=_("The keyring did not save the key."))
        self.__error.add_css_class("error")
        self.__error.set_wrap(True)
        self.__error.set_xalign(0)
        self.__error.set_margin_top(6)
        self.__error.set_margin_start(12)
        self.__error.set_margin_end(12)
        self.__error.set_margin_bottom(12)
        self.__error.set_visible(False)

        group = Adw.PreferencesGroup.new()
        group.set_description(_NOTE)
        group.add(self.__site)
        group.add(self.__user)
        group.add(self.__key)
        group.add(self.__read)
        group.add(self.__qr)
        group.add(self.__code)
        group.add(self.__error)
        page = Adw.PreferencesPage.new()
        page.add(group)
        view = Adw.ToolbarView.new()
        view.add_top_bar(header)
        view.set_content(page)
        self.set_child(view)

        self.__site.connect("changed", self.__on_site_or_user)
        self.__user.connect("changed", self.__on_site_or_user)
        self.__key.connect("changed", self.__on_key_changed)
        self.__ticker = _Ticker(self, self.__show_code)
        origin = _allowed_origin(uri)
        if origin:
            self.__site.set_text(origin)

#######################
# PRIVATE             #
#######################
    def __on_site_or_user(self, entry):
        """
            Save follows the site. Editing clears a stale keyring error.
            @param entry as Adw.EntryRow
        """
        self.__error.set_visible(False)
        self.__update_save()

    def __on_key_changed(self, entry):
        """
            A valid key shows its code. An otpauth address fills an empty
            user name and does not replace one the person already typed.
            @param entry as Adw.PasswordEntryRow
        """
        self.__error.set_visible(False)
        self.__qr.set_visible(False)
        self.__parsed = None
        self.__key.remove_css_class("error")
        text = entry.get_text()
        try:
            parsed = parse_key(text)
        except TotpError as err:
            if text.strip():
                self.__key.add_css_class("error")
                # TotpError text is a fixed sentence, never the rejected key.
                self.__key.set_tooltip_text(str(err))
            else:
                self.__key.set_tooltip_text("")
            self.__show_code()
            self.__update_save()
            return
        self.__key.set_tooltip_text("")
        self.__parsed = parsed
        if parsed.account and not self.__user.get_text().strip():
            self.__user.set_text(parsed.account)
        self.__show_code()
        self.__update_save()

    def __show_code(self):
        """
            The current code for the key in the field, or nothing
        """
        if self.__parsed is None:
            self.__code.set_text("")
            self.__code.set_tooltip_text("")
            self.__code.set_visible(False)
            return
        now = time()
        try:
            code = get_code(self.__parsed, now)
            left = seconds_left(self.__parsed, now)
        except TotpError:
            self.__code.set_text("")
            self.__code.set_visible(False)
            return
        self.__code.set_text(_grouped(code))
        self.__code.set_visible(True)
        self.__code.set_tooltip_text(
            ngettext("%d second left", "%d seconds left", left) % left)

    def __update_save(self):
        """
            Save stays off until both the site and the key are valid
        """
        self.__save.set_sensitive(
            not self.__busy and _allowed_origin(self.__site.get_text())
            is not None and self.__parsed is not None)

    def __on_save(self, button):
        """
            Store, after asking when this site and user name already have a key
            @param button as Gtk.Button
        """
        if self.__busy or self.__parsed is None:
            return
        origin = _allowed_origin(self.__site.get_text())
        if origin is None:
            return
        item = TotpItem(origin, self.__user.get_text().strip(), self.__parsed)
        self.__busy = True
        self.__update_save()
        self.__helper.get_all(self.__on_checked, item)

    def __on_checked(self, items, item):
        """
            Ask before overwriting the same site and user name.
            None means the search failed: do not store.
            @param items as [TotpItem] or None
            @param item as TotpItem
        """
        if not self.get_mapped():
            self.__busy = False
            return
        # None is a failed read. [] means nothing stored. Do not store
        # over a key the keyring could not show.
        if items is None:
            self.__busy = False
            self.__error.set_visible(True)
            self.__update_save()
            return
        for found in items:
            if found.hostname == item.hostname and found.login == item.login:
                self.__ask_replace(item)
                return
        self.__store(item)

    def __ask_replace(self, item):
        """
            Cancel leaves the old key and leaves this dialog open
            @param item as TotpItem
        """
        who = item.login or item.hostname
        alert = Adw.AlertDialog.new(
            _("Replace the 2FA key for %s?") % who,
            _("The key already saved for this user name will be overwritten."))
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("replace", _("_Replace"))
        alert.set_response_appearance(
            "replace", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")

        def on_response(alert, response):
            if response != "replace":
                self.__busy = False
                self.__update_save()
                return
            self.__store(item)

        alert.connect("response", on_response)
        host = _host(self)
        if host is not None:
            alert.present(host)

    def __store(self, item):
        """
            Ask the helper to save. The dialog stays open if it cannot.
            @param item as TotpItem
        """
        self.__helper.store(item, lambda ok: self.__on_stored(ok, item))

    def __on_stored(self, ok, item):
        """
            Close only when the key was saved
            @param ok as bool
            @param item as TotpItem
        """
        self.__busy = False
        if not ok:
            self.__error.set_visible(True)
            self.__update_save()
            return
        if self.__on_saved is not None:
            self.__on_saved(item)
        self.close()

    def __on_cancel(self, button):
        """
            Close without saving
            @param button as Gtk.Button
        """
        self.close()

    def __on_read_qr(self, button):
        """
            Picture the visible page and read a QR code from that picture.
            The page is not told.
            @param button as Gtk.Button
        """
        if self.__qr_busy:
            return
        page = _visible_page()
        if page is None:
            self.__show_qr(_NO_QR)
            return
        self.__qr_busy = True
        self.__read.set_sensitive(False)
        self.__qr.set_visible(False)
        page.get_snapshot(WebKit.SnapshotRegion.VISIBLE,
                          WebKit.SnapshotOptions.NONE,
                          None,
                          self.__on_snapshot)

    def __on_snapshot(self, page, result):
        """
            Hand the picture to the reader. A failed picture is no code.
            @param page as WebKit.WebView
            @param result as Gio.AsyncResult
        """
        texture = None
        try:
            texture = page.get_snapshot_finish(result)
        except Exception:
            texture = None
        if texture is None or texture.get_width() < 1 or \
                texture.get_height() < 1:
            self.__on_qr_text("")
            return
        read_qr_code(texture, self.__on_qr_text)

    def __on_qr_text(self, text):
        """
            A setup address fills the key. Anything else is shown and
            is not opened.
            @param text as str
        """
        self.__qr_busy = False
        self.__read.set_sensitive(True)
        if not self.get_mapped():
            return
        if not text:
            self.__show_qr(_NO_QR)
            return
        try:
            parse_key(text)
        except TotpError as err:
            # The sentence is fixed. The address is not kept or opened.
            self.__show_qr(str(err))
            return
        self.__qr.set_visible(False)
        self.__key.set_text(text)

    def __show_qr(self, text):
        """
            A fixed sentence about the picture
            @param text as str
        """
        self.__qr.set_text(text)
        self.__qr.set_visible(True)
