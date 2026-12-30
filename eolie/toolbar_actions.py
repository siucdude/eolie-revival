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

from gettext import gettext as _

from eolie import update_check
from eolie.define import App, LoadingType
from eolie.utils import get_resource_path, update_popover_internals
from eolie.utils import widget_forall
from eolie.helper_gestures import GesturesHelper


class ToolbarActions(Gtk.Box):
    """
        Actions toolbar
    """

    def __init__(self, window, fullscreen):
        """
            Init toolbar
            @param window as Window
            @param fullscreen as bool
        """
        Gtk.Box.__init__(self)
        self.__window = window
        self.__timeout_id = None
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/ToolbarActions.ui"))

        self.append(builder.get_object("actions"))
        self.set_hexpand(True)
        # A window with a column, at the left of the header. It stays
        # when the column is hidden, so the page can take that width
        # and the control is still there to bring the column back.
        self.__sidebar_button = Gtk.Button.new_from_icon_name(
            "sidebar-show-symbolic")
        self.__sidebar_button.add_css_class("flat")
        self.__sidebar_button.set_valign(Gtk.Align.CENTER)
        self.__sidebar_button.set_size_request(42, -1)
        self.__sidebar_button.set_margin_end(6)
        self.__sidebar_button.connect("clicked", self.__on_sidebar_clicked)
        self.prepend(self.__sidebar_button)
        self.__sync_sidebar_button()
        self.__sidebar_setting = App().settings.connect(
            "changed::show-sidebar", self.__on_show_sidebar_changed)
        self.__update_signals = [
            App().settings.connect("changed::" + key,
                                   self.__on_show_sidebar_changed)
            for key in update_check.NOTICE_KEYS]
        self.__backward_button = builder.get_object("back_button")
        self.__forward_button = builder.get_object("forward_button")
        self.__pages_button = None  # removed in GTK4 migration
        self.__view_button = builder.get_object("view_button")
        self.__close_button = builder.get_object("close_button")
        self.__count = builder.get_object("count")
        self.__application_button = builder.get_object("application_button")
        new_button = builder.get_object("new_button")
        if new_button is not None:
            new_button.connect("clicked", self._on_new_button_clicked)
        if self.__view_button is not None:
            self.__view_button.connect("toggled", self._on_view_button_toggled)
        if self.__close_button is not None:
            self.__close_button.connect("clicked", self._on_close_button_clicked)
        if self.__application_button is not None:
            self.__application_button.connect("toggled",
                                              self._on_application_button_toggled)

        # A Gtk.Button already owns a capture-phase click gesture and emits
        # "clicked". The helper's release handler never runs for that click
        # (the button claims the sequence first), so Back/Forward did nothing.
        self.__backward_button.connect("clicked", self._on_back_button_clicked)
        self.__forward_button.connect("clicked", self._on_forward_button_clicked)
        self.__gesture1 = GesturesHelper(
            self.__backward_button,
            secondary_press_callback=self.__on_back_secondary_press,
            primary_long_callback=self.__on_back_primary_long)
        self.__gesture2 = GesturesHelper(
            self.__forward_button,
            secondary_press_callback=self.__on_forward_secondary_press,
            primary_long_callback=self.__on_forward_primary_long)

    def set_actions(self, webview):
        """
            Set available actions based on view
            @param webview as WebView
        """
        self.__backward_button.set_sensitive(webview.can_go_back())
        self.__forward_button.set_sensitive(webview.can_go_forward())

    def backward(self):
        """
            Click next
        """
        # Settings cover the page. The button must not move it.
        if self.__window.container.in_settings:
            return
        webview = self.__window.container.webview
        webview.go_back()

    def forward(self):
        """
            Click previous
        """
        if self.__window.container.in_settings:
            return
        webview = self.__window.container.webview
        webview.go_forward()

    @property
    def count_label(self):
        """
            Get count label
            @return Gtk.Label
        """
        return self.__count

    @property
    def sidebar_button(self):
        """
            Hide or show the sites column
            @return Gtk.Button
        """
        return self.__sidebar_button

    @property
    def view_button(self):
        """
            Get view pages button
            @return Gtk.MenuButton
        """
        return self.__view_button

#######################
# PROTECTED           #
#######################
    def _on_new_button_clicked(self, button):
        """
            Add a new web view
            @param button as Gtk.Button
        """
        self.__window.container.add_webview_for_uri(App().start_page,
                                                    LoadingType.FOREGROUND)
        self.__window.close_popovers()
        self.__window.toolbar.title.start_search()

    def _on_application_button_toggled(self, button):
        """
            Show pages popover
            @param button as Gtk.ToggleButton
        """
        self.__window.close_popovers()
        if not button.get_active():
            return
        from eolie.menu_application import ApplicationMenu
        menu = ApplicationMenu(self.__window)
        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_parent(button)
        self.__window.register(popover)
        popover.connect("closed", lambda x: button.set_active(False))
        popover.popup()

    def _on_view_button_toggled(self, button):
        """
            Show current views
            @param button as Gtk.ToggleButton
        """
        active = button.get_active()
        self.__window.container.set_expose(active)
        self.__window.close_popovers()

    def _on_back_button_clicked(self, button):
        """
            Go back
            @param button as Gtk.Button
        """
        self.backward()

    def _on_forward_button_clicked(self, button):
        """
            Go forward
            @param button as Gtk.Button
        """
        self.forward()

    def _on_close_button_clicked(self, button):
        """
            Close current page
            @param button as button
        """
        self.__window.container.try_close_webview(
            self.__window.container.webview)

#######################
# PRIVATE             #
#######################
    def release(self):
        """
            Drop the sidebar setting handler. A fullscreen toolbar is
            thrown away on the way out, and the handler would keep it.
        """
        if self.__sidebar_setting is not None:
            App().settings.disconnect(self.__sidebar_setting)
            self.__sidebar_setting = None
        for signal in self.__update_signals:
            App().settings.disconnect(signal)
        self.__update_signals = []

    def __sync_sidebar_button(self):
        """
            Tooltip follows whether the column is on screen. The notice of
            a newer Eolie is in that column: a dot stands for it when hidden
        """
        if App().settings.get_boolean("show-sidebar"):
            self.__sidebar_button.remove_css_class("update-dot")
            self.__sidebar_button.set_tooltip_text(_("Hide sidebar"))
            return
        found = update_check.sidebar_notice()
        if found is None:
            self.__sidebar_button.remove_css_class("update-dot")
            self.__sidebar_button.set_tooltip_text(_("Show sidebar"))
        else:
            self.__sidebar_button.add_css_class("update-dot")
            self.__sidebar_button.set_tooltip_text(
                _("Show sidebar") + "\n" + found[0])

    def __on_show_sidebar_changed(self, settings, key):
        """
            @param settings as Gio.Settings
            @param key as str
        """
        self.__sync_sidebar_button()

    def __on_sidebar_clicked(self, button):
        """
            Hide or show the sites column
            @param button as Gtk.Button
        """
        shown = App().settings.get_boolean("show-sidebar")
        App().settings.set_boolean("show-sidebar", not shown)

    def __show_menu(self, button):
        """
            Show back history
            @param button as Gtk.Button
        """
        current = self.__window.container.webview
        if button == self.__backward_button:
            history_list = current.get_back_forward_list().get_back_list()
        else:
            history_list = current.get_back_forward_list().get_forward_list()
        if history_list:
            from eolie.menu_history import HistoryMenu
            model = HistoryMenu(history_list, self.__window)
            popover = Gtk.PopoverMenu.new_from_model(model)
            popover.set_parent(button)
            self.__window.register(popover)
            GLib.idle_add(widget_forall, popover, update_popover_internals)
            popover.connect("closed",
                            self.__on_navigation_popover_closed,
                            model)
            popover.popup()

    def __on_navigation_popover_closed(self, popover, model):
        """
            Clear menu actions
            @param popover
            @param model as HistoryMenu/None
        """
        # Let model activate actions, idle needed to action activate
        GLib.idle_add(model.clean)

    def __on_back_secondary_press(self, x, y, event=None):
        """
            Show backward menu
            @param x as int
            @param y as int
            @param event as Gdk.Event
        """
        self.__show_menu(self.__backward_button)

    def __on_back_primary_long(self, x, y):
        """
            Show backward menu
            @param x as int
            @param y as int
        """
        self.__show_menu(self.__backward_button)

    def __on_forward_secondary_press(self, x, y, event=None):
        """
            Show forward menu
            @param x as int
            @param y as int
            @param event as Gdk.Event
        """
        self.__show_menu(self.__forward_button)

    def __on_forward_primary_long(self, x, y):
        """
            Show forward menu
            @param x as int
            @param y as int
        """
        self.__show_menu(self.__forward_button)
