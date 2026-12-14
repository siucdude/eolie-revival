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

from gi.repository import Gtk, Adw, GLib

from gettext import gettext as _

from eolie.define import App
from eolie.spaces import PALETTE


class SpaceDialog:
    """
        Create or edit a space: name, colour, optional emoji
    """

    def __init__(self, window, space=None, on_created=None):
        """
            @param window as Window
            @param space as Space or None (None creates one)
            @param on_created as function or None
        """
        self.__window = window
        self.__space = space
        # Replaces the usual "switch this window to the new space". The
        # site menu uses it to move the right-clicked pages instead.
        self.__on_created = on_created
        self.__emoji = space.emoji if space is not None else ""
        self.__color = space.color if space is not None else PALETTE[0]
        self.__dialog = Adw.Dialog.new()
        self.__dialog.set_title(
            _("Edit space") if space is not None else _("New space"))
        self.__dialog.set_presentation_mode(
            Adw.DialogPresentationMode.FLOATING)
        self.__dialog.set_content_width(420)
        self.__dialog.set_content_height(320)

        headerbar = Adw.HeaderBar.new()
        headerbar.set_show_start_title_buttons(False)
        headerbar.set_show_end_title_buttons(False)
        cancel = Gtk.Button.new_with_label(_("Cancel"))
        cancel.connect("clicked", lambda button: self.__dismiss())
        headerbar.pack_start(cancel)
        self.__save = Gtk.Button.new_with_label(_("Save"))
        self.__save.add_css_class("suggested-action")
        self.__save.connect("clicked", self.__on_save)
        headerbar.pack_end(self.__save)

        self.__entry = Adw.EntryRow.new()
        self.__entry.set_title(_("Name"))
        if space is not None:
            self.__entry.set_text(space.name)
        self.__entry.connect("changed", self.__on_name_changed)

        colors = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        colors.add_css_class("linked")
        colors.set_halign(Gtk.Align.CENTER)
        colors.set_margin_top(12)
        colors.set_margin_bottom(12)
        first = None
        for index, color in enumerate(PALETTE):
            button = Gtk.ToggleButton()
            button.color = color
            button.add_css_class("space-swatch")
            button.add_css_class("space-c%d" % index)
            button.set_size_request(32, 32)
            # The swatch colour is the button background, so the theme's
            # checked style never shows. A check is the selected mark.
            mark = Gtk.Image.new_from_icon_name("object-select-symbolic")
            mark.set_pixel_size(16)
            mark.set_visible(False)
            button.set_child(mark)
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", self.__on_color_toggled)
            if color == self.__color:
                button.set_active(True)
            colors.append(button)

        self.__emoji_button = Gtk.Button.new_with_label(
            self.__emoji or _("Emoji"))
        self.__chooser = Gtk.EmojiChooser()
        self.__chooser.connect("emoji-picked", self.__on_emoji_picked)
        self.__emoji_button.connect("clicked", self.__on_emoji_clicked)
        none = Gtk.Button.new_with_label(_("None"))
        none.connect("clicked", self.__on_emoji_cleared)
        emoji_row = Gtk.Box(spacing=6)
        emoji_row.set_halign(Gtk.Align.CENTER)
        emoji_row.append(self.__emoji_button)
        emoji_row.append(none)

        name_group = Adw.PreferencesGroup.new()
        name_group.set_title(_("Name"))
        name_group.add(self.__entry)
        color_group = Adw.PreferencesGroup.new()
        color_group.set_title(_("Colour"))
        color_group.add(colors)
        emoji_group = Adw.PreferencesGroup.new()
        emoji_group.set_title(_("Emoji"))
        emoji_group.add(emoji_row)
        page = Adw.PreferencesPage.new()
        page.add(name_group)
        page.add(color_group)
        page.add(emoji_group)

        view = Adw.ToolbarView.new()
        view.add_top_bar(headerbar)
        view.set_content(page)
        self.__dialog.set_child(view)
        self.__on_name_changed(self.__entry)

    @property
    def widget(self):
        """
            @return Adw.Dialog
        """
        return self.__dialog

    def present(self):
        """
            Show the dialog
        """
        self.__dialog.present(self.__window)

    def __on_name_changed(self, entry):
        """
            Save stays off while the name is empty
        """
        self.__save.set_sensitive(bool(entry.get_text().strip()))

    def __on_color_toggled(self, button):
        """
            @param button as Gtk.ToggleButton
        """
        mark = button.get_child()
        if mark is not None:
            mark.set_visible(button.get_active())
        if button.get_active():
            self.__color = button.color

    def __on_emoji_clicked(self, button):
        """
            Open the emoji chooser. It is parented only while open: a
            chooser left parented keeps the dialog mapped after close().
        """
        if self.__chooser.get_parent() is None:
            self.__chooser.set_parent(button)
        self.__chooser.popup()

    def __dismiss(self):
        """
            Close, dropping the emoji chooser first.

            Adw.Dialog only finishes opening on the second frame tick. close()
            before that leaves the dialog mapped over the whole window, where
            it eats every click. Retry until it is actually gone.
        """
        if self.__chooser.get_parent() is not None:
            self.__chooser.unparent()

        def finish(tries_left):
            if not self.__dialog.get_mapped() or tries_left <= 0:
                return False
            self.__dialog.force_close()
            GLib.timeout_add(50, finish, tries_left - 1)
            return False

        self.__dialog.force_close()
        GLib.timeout_add(50, finish, 8)

    def __on_emoji_picked(self, chooser, emoji):
        """
            @param chooser as Gtk.EmojiChooser
            @param emoji as str
        """
        self.__emoji = emoji
        self.__emoji_button.set_label(emoji)
        chooser.popdown()

    def __on_emoji_cleared(self, button):
        """
            Drop the emoji
        """
        self.__emoji = ""
        self.__emoji_button.set_label(_("Emoji"))

    def __on_save(self, button):
        """
            Create or update the space
        """
        name = self.__entry.get_text().strip()
        if not name:
            return
        if self.__space is None:
            space = App().spaces.add(name, self.__color, self.__emoji)
            if self.__on_created is not None:
                self.__on_created(space)
            else:
                self.__window.set_space(space.id)
        else:
            App().spaces.update(
                self.__space.id, name, self.__color, self.__emoji)
        self.__dismiss()


def confirm_delete_space(window, space):
    """
        Ask, then delete the space
        @param window as Window
        @param space as Space
    """
    count = 0
    for open_window in App().windows:
        for page in open_window.container.webviews:
            if page.space == space.id:
                count += 1
    dialog = Adw.AlertDialog.new(
        _("Delete “%s”?") % space.name,
        _("Its %d pages will close and its logins will be deleted.") % count)
    dialog.add_response("cancel", _("Cancel"))
    dialog.add_response("delete", _("Delete"))
    dialog.set_response_appearance(
        "delete", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def on_response(alert, response):
        if response == "delete":
            App().spaces.remove(space.id)

    dialog.connect("response", on_response)
    dialog.present(window)
