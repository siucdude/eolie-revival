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

from gi.repository import Gtk, GLib, WebKit

from gettext import gettext as _

from eolie.define import App
from eolie.utils import get_resource_path
from eolie.widget_download_button import DownloadButton


class ToolbarEnd(Gtk.Box):
    """
        Toolbar end
    """

    def __init__(self, window, fullscreen):
        """
            Init toolbar
            @param window as Window
            @param fullscreen as bool
        """
        Gtk.Box.__init__(self)
        self.__window = window
        self.__image_change_state_id = None
        self.__sidebar_id = None
        self.set_hexpand(True)
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/ToolbarEnd.ui"))
        self.__home_button = builder.get_object("home_button")
        self.__menu_button = builder.get_object("menu_button")
        self.__tls_button = builder.get_object("tls_button")
        fullscreen_button = builder.get_object("fullscreen_button")
        if fullscreen:
            fullscreen_button.show()
            fullscreen_button.connect("clicked", self._on_fullscreen_button_clicked)
        self.__tls_button.connect("clicked", self._on_tls_button_clicked)
        self.__menu_button.connect("toggled", self._on_menu_button_toggled)
        self.__home_button.connect("clicked", self._on_home_button_clicked)
        self.append(builder.get_object("end"))
        # Hidden until a download, and only while the sidebar is not
        # showing. The sidebar has its own button.
        self.__downloads = DownloadButton(window)
        self.__download_button = self.__downloads.button
        self.__download_button.set_visible(False)
        self.append(self.__downloads)
        manager = App().download_manager
        self.__download_ids = (
            manager.connect("download-start", self.__sync_header),
            manager.connect("download-finish", self.__sync_header),
        )
        self.connect("map", self.__on_map)

    def show_tls_button(self, show):
        """
            Show TLS button allowing user to discard a certificate
            @param show as bool
        """
        if show:
            self.__tls_button.show()
        else:
            self.__tls_button.hide()

    def release(self):
        """
            Drop download handlers before this toolbar is discarded
        """
        if self.__sidebar_id is not None:
            self.__window.container.sites_manager.disconnect(self.__sidebar_id)
            self.__sidebar_id = None
        manager = App().download_manager
        for ident in self.__download_ids:
            manager.disconnect(ident)
        self.__download_ids = ()
        self.__downloads.release()

    def save_page(self):
        """
            Show a dialog allowing user to save current page
        """
        filechooser = Gtk.FileDialog.new()
        filechooser.set_title(_("Save page"))
        title = self.__window.container.webview.get_title() or _("Page")
        # MHTML: the page and its resources in one file
        filechooser.set_initial_name(
            "".join(c for c in title if c not in '/\\:*?"<>|')[:100] +
            ".mht")
        filechooser.save(self.__window, None, self.__on_save_chosen)

    @property
    def home_button(self):
        """
            Get home button
            @return Gtk.ToogleButton
        """
        return self.__home_button

    @property
    def menu_button(self):
        """
            Get download button
            @return Gtk.ToogleButton
        """
        return self.__menu_button

    @property
    def download_button(self):
        """
            Get download button
            @return Gtk.ToogleButton
        """
        return self.__download_button

#######################
# PROTECTED           #
#######################
    def _on_tls_button_clicked(self, button):
        """
            Accept no bad certificate for this site any more
            @param button as Gtk.Button
        """
        button.hide()
        uri = self.__window.container.webview.uri
        App().websettings.forget_tls(uri)
        self.__window.container.close_webview(self.__window.container.webview)

    def _on_fullscreen_button_clicked(self, button):
        """
            Leave fullscreen mode
            @param button as Gtk.Button
        """
        self.__window.unfullscreen()

    def _on_home_button_clicked(self, button):
        """
            Go to home page
            @param button as Gtk.Button
        """
        # load_uri on the view skips Container.load_uri, so it would
        # navigate under settings and leave the bar saying "Settings".
        if self.__window.container.in_settings:
            return
        self.__window.close_popovers()
        self.__window.container.webview.load_uri(App().start_page)

    def _on_menu_button_toggled(self, button):
        """
            Show settings menu
            @param button as Gtk.ToogleButton
        """
        self.__window.close_popovers()
        uri = self.__window.container.webview.uri
        if not button.get_active() or not uri:
            return
        from eolie.menu_toolbar import ToolbarMenu
        popover = ToolbarMenu(uri, self.__window)
        popover.set_parent(button)
        self.__window.register(popover)
        popover.connect("closed", self.__on_popover_closed, button)
        popover.popup()

#######################
# PRIVATE             #
#######################
    def __on_map(self, _widget):
        """
            The sites column does not exist when the toolbar is built
        """
        if self.__sidebar_id is not None:
            return
        sidebar = self.__window.container.sites_manager
        self.__sidebar_id = sidebar.connect("notify::visible",
                                            self.__sync_header)
        self.__sync_header()

    def __sync_header(self, *_args):
        """
            The header button shows during a download only while the
            sidebar is hidden, and stays until the list is cleared.
        """
        container = self.__window.container
        sidebar_visible = (container is not None and
                           container.sites_manager.get_visible())
        manager = App().download_manager
        show = (not sidebar_visible and
                self.__home_button.get_visible() and
                bool(manager.get() or manager.get_finished()))
        if show:
            self.__download_button.show()
        else:
            self.__download_button.hide()

    def __on_save_chosen(self, dialog, result):
        """
            Tell WebKit to save current page
            @param dialog as Gtk.FileDialog
            @param result as Gio.AsyncResult
        """
        try:
            f = dialog.save_finish(result)
        except GLib.Error:
            return   # dismissed
        if f is not None:
            self.__window.container.webview.save_to_file(
                f, WebKit.SaveMode.MHTML, None, None)

    def __on_popover_closed(self, popover, button):
        """
            Unlock focus
            @param popover as Gtk.Popover
            @param button as Gtk.Button
        """
        button.remove_css_class("selected")
        button.set_active(False)
        if self.__image_change_state_id is not None:
            self.__images_action.disconnect(self.__image_change_state_id)
            self.__image_change_state_id = None
