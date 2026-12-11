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

from gi.repository import Gtk, WebKit
from eolie.utils import get_resource_path

from gettext import gettext as _


class JavaScriptPopover(Gtk.Popover):
    """
        Show JavaScript message (non-blocking, GTK4/WebKit6)
    """

    def __init__(self, dialog, window):
        """
            Init popover
            @param dialog as WebKit.ScriptDialog
            @param window as window
        """
        Gtk.Popover.__init__(self)
        # Opens without a click (page/download event): must not grab focus
        # (GTK3 upstream: set_modal(False)); Window.close_popovers() hides it
        self.set_autohide(False)
        window.register(self)
        self.__dialog = dialog
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/PopoverJavaScript.ui"))
        widget = builder.get_object("widget")
        label = builder.get_object("label")
        image = builder.get_object("image")
        self.__entry = builder.get_object("entry")
        ok_button = builder.get_object("ok_button")
        cancel_button = builder.get_object("cancel_button")
        if ok_button:
            ok_button.connect("clicked", self._on_ok_button_clicked)
        if cancel_button:
            cancel_button.connect("clicked", self._on_cancel_button_clicked)
        dialog_type = dialog.get_dialog_type()
        # Set icon
        if dialog_type == WebKit.ScriptDialogType.ALERT:
            image.set_from_icon_name("dialog-warning-symbolic")
        elif dialog_type in [WebKit.ScriptDialogType.CONFIRM,
                             WebKit.ScriptDialogType.PROMPT,
                             WebKit.ScriptDialogType.BEFORE_UNLOAD_CONFIRM]:
            image.set_from_icon_name("dialog-question-symbolic")
            ok_button.show()
            cancel_button.show()
        if dialog_type == WebKit.ScriptDialogType.PROMPT:
            self.__entry.set_text(dialog.prompt_get_default_text())
            self.__entry.show()
        if dialog_type == WebKit.ScriptDialogType.BEFORE_UNLOAD_CONFIRM:
            ok_button.set_label(_("Continue"))
            cancel_button.set_label(_("Cancel"))
        label.set_text(dialog.get_message())
        self.set_child(widget)
        # Answered asynchronously (GTK3 ran a nested main loop): tell WebKit
        # when done, or the page's JavaScript waits forever
        self.connect("closed", self.__on_closed)

    def popup(self):
        """
            Show popover (non-blocking)
        """
        Gtk.Popover.popup(self)

#######################
# PROTECTED           #
#######################
    def _on_ok_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        if self.__entry.is_visible():
            self.__dialog.prompt_set_text(self.__entry.get_text())
        else:
            self.__dialog.confirm_set_confirmed(True)
        self.hide()

    def _on_cancel_button_clicked(self, button):
        """
            Pass ok to js
            @param button as Gtk.Button
        """
        if not self.__entry.is_visible():
            self.__dialog.confirm_set_confirmed(False)
        self.hide()

#######################
# PRIVATE             #
#######################
    def __on_closed(self, popover):
        """
            Answer given (or dismissed): release the page
            @param popover as Gtk.Popover
        """
        if self.__dialog is not None:
            self.__dialog.close()
            self.__dialog = None
