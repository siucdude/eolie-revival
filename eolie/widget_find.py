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

from gi.repository import Gtk, Gdk, Gio, GLib, WebKit

from gettext import gettext as _

from eolie.define import App
from eolie.logger import Logger


class FindWidget(Gtk.SearchBar):
    """
        Show a find in webpage widget
    """

    def __init__(self, window):
        """
            Init widget
            @param window as Window
        """
        Gtk.SearchBar.__init__(self)
        self.__find_controller = None
        self.__action = None
        self.__window = window
        self.__count = 0
        self.__current = 0
        self.__search_entry = Gtk.SearchEntry.new()
        self.__search_entry.set_size_request(300, -1)
        self.__search_entry.connect("search-changed", self.__on_search_changed)
        self.__search_entry.connect("map", self.__on_map)
        # Capture: Gtk.Text takes Enter for itself
        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self.__on_key_press)
        self.__search_entry.add_controller(key_ctrl)
        self.__search_entry.connect("unmap", self.__on_unmap)
        self.__search_entry.show()
        backward_button = Gtk.Button.new_from_icon_name("go-up-symbolic")
        backward_button.set_tooltip_text(_("Search previous occurrence"))
        backward_button.connect("clicked",
                                lambda x:
                                self.__on_shortcut_action(
                                    None,
                                    GLib.Variant("s", "prev")))
        backward_button.show()
        forward_button = Gtk.Button.new_from_icon_name("go-down-symbolic")
        forward_button.set_tooltip_text(_("Search next occurrence"))
        forward_button.connect("clicked",
                               lambda x:
                               self.__on_shortcut_action(
                                   None,
                                   GLib.Variant("s", "next")))
        forward_button.show()

        self.__label = Gtk.Label.new()
        self.__label.set_property("halign", Gtk.Align.START)
        self.__label.show()

        linked = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        linked.append(self.__search_entry)
        linked.append(backward_button)
        linked.append(forward_button)
        linked.show()
        linked.add_css_class('linked')
        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        grid.set_spacing(5)
        grid.append(linked)
        grid.append(self.__label)
        grid.show()
        self.connect_entry(self.__search_entry)
        self.set_child(grid)

    def search(self):
        """
            Search for current clipboard
        """
        webview = self.__window.container.webview
        webview.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/Selection.js", None,
                self.__on_get_selection)

#######################
# PRIVATE             #
#######################
    def __on_counted_matches(self, find_controller, count):
        """
            Update count label
            @param find_controller as WebKit.FindController
            @param count as str
        """
        self.__count = count
        self.__label.set_text("%s matches" % self.__count)

    def __on_key_press(self, ctrl, keyval, keycode, state):
        """
            If Esc, hide widget, why GTK doesn't do that?
            Otherwise, we get an ugly frame
            @param ctrl as Gtk.EventControllerKey
            @param keyval as int
            @param keycode as int
            @param state as Gdk.ModifierType
        """
        if keyval == Gdk.KEY_Escape:
            self.__search_entry.set_text("")
            self.set_search_mode(False)
        elif keyval == Gdk.KEY_Return:
            self.__bind_controller()
            self.__find_controller.search_next()
            self.__current += 1

    def __on_map(self, entry):
        """
            Set shortcuts
            @param entry as Gtk.Entry
        """
        self.__label.set_width_chars(len(_("1000 of 1000 matches")))
        self.__action = Gio.SimpleAction.new("find_shortcut",
                                             GLib.VariantType.new('s'))
        self.__action.connect("activate", self.__on_shortcut_action)
        App().add_action(self.__action)
        App().set_accels_for_action("app.find_shortcut::next", ["F3"])
        App().set_accels_for_action("app.find_shortcut::prev", ["<Shift>F3"])
        self.__bind_controller()

    def __bind_controller(self):
        """
            Use the find controller of the page shown now: text can change
            before the entry maps, and the user can switch pages while the
            bar is open
        """
        controller = self.__window.container.webview.get_find_controller()
        if controller is self.__find_controller:
            return
        if self.__find_controller is not None:
            self.__find_controller.search_finish()
            self.__find_controller.disconnect_by_func(
                self.__on_counted_matches)
        self.__find_controller = controller
        controller.connect("counted-matches", self.__on_counted_matches)

    def __on_unmap(self, entry):
        """
            Unset shortcuts
            @param entry as Gtk.Entry
        """
        self.__label.set_width_chars(-1)
        App().remove_action("find_shortcut")
        if self.__find_controller is not None:
            self.__find_controller.search_finish()
            self.__find_controller.disconnect_by_func(
                self.__on_counted_matches)
            self.__find_controller = None

    def __on_shortcut_action(self, action, param):
        """
            Global shortcuts handler
            @param action as Gio.SimpleAction/None
            @param param as GLib.Variant
        """
        if self.__count == 0:
            return
        self.__bind_controller()
        string = param.get_string()
        if string == "next":
            self.__current += 1
            if self.__current > self.__count:
                self.__current = 1
            self.__find_controller.search_next()
        elif string == "prev":
            self.__current -= 1
            if self.__current < 1:
                self.__current = self.__count
            self.__find_controller.search_previous()
        self.__label.set_text("%s of %s matches" % (self.__current,
                                                    self.__count))

    def __on_search_changed(self, entry):
        """
            Update highlight
            @param entry as Gtk.Entry
        """
        text = entry.get_text()
        self.__label.set_text("")
        if len(text) < 2:
            return
        self.__current = 0
        self.__bind_controller()
        # FIXME Can't understand what is max count :/
        self.__find_controller.count_matches(
            text,
            WebKit.FindOptions.CASE_INSENSITIVE,
            100)
        self.__find_controller.search(
            text,
            WebKit.FindOptions.CASE_INSENSITIVE,
            100)

    def __on_get_selection(self, source, result):
        """
            Start search with selection
            @param source as GObject.Object
            @param result as Gio.AsyncResult
        """
        selection = None
        try:
            data = source.run_javascript_from_gresource_finish(result)
            selection = data.get_js_value().to_string()
        except Exception as e:
            Logger.warning("FindWidget::__on_get_selection(): %s", e)
        if selection is None:
            selection = ""
        self.__search_entry.set_text(selection)
        self.__search_entry.grab_focus()
