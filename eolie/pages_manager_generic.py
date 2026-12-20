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

from gi.repository import Gtk, Pango, WebKit

from eolie.widget_label_indicator import LabelIndicator
from eolie.define import ArtSize, MARGIN_SMALL, MARGIN
from eolie.utils import get_resource_path, on_query_tooltip, image_set_from_surface
from eolie.helper_signals import SignalsHelper, signals
from eolie.helper_gestures import GesturesHelper
from eolie.utils import remove_widget



class PagesManagerGenericChild(SignalsHelper, GesturesHelper):
    """
        Widget showing a webpage snapshot and title
    """

    @signals
    def __init__(self, webview, window):
        """
            Init child
            @param webview as WebView
            @param window as Window
        """
        GesturesHelper.__init__(self, self)

        self.__webview = webview
        self.__window = window

        self.add_css_class("sidebar-item")

        close_button = Gtk.Button.new_from_icon_name(
            "window-close-symbolic")
        close_button.show()
        # GTK4: set_relief removed, use CSS class instead
        close_button.add_css_class("flat")
        close_button.add_css_class("no-border-button")
        close_button.set_property("valign", Gtk.Align.CENTER)
        close_button.set_property("halign", Gtk.Align.END)
        close_button.connect("clicked", self.__on_close_button_clicked)

        self.__indicator_label = LabelIndicator(False)
        self.__indicator_label.show()
        self.__indicator_label.mark(webview)
        self.__indicator_label.set_hexpand(True)
        self.__indicator_label.set_margin_end(4)
        self.__indicator_label.set_property("halign", Gtk.Align.CENTER)
        self.__indicator_label.set_property("valign", Gtk.Align.CENTER)
        self.__indicator_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.__indicator_label.set_property("has-tooltip", True)
        self.__indicator_label.connect("query-tooltip", on_query_tooltip)
        if webview.title:
            self.__indicator_label.set_text(webview.title)

        self.__indicator_image = Gtk.Image.new()
        self.__indicator_image.set_property("halign", Gtk.Align.CENTER)
        self.__indicator_image.set_property("valign", Gtk.Align.CENTER)
        self.__indicator_image.add_css_class(
            "sidebar-item-image-overlay")

        # GTK4: new_from_surface removed; use helper
        self.__background_image = Gtk.Image.new()
        self.__background_image.show()
        image_set_from_surface(self.__background_image, webview.surface)
        self.__background_image.add_css_class(
            "sidebar-item-image")

        grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=MARGIN_SMALL)
        grid.show()
        grid.add_css_class("sidebar-item-title")
        grid.set_vexpand(True)
        grid.set_property("valign", Gtk.Align.END)
        grid.set_margin_start(MARGIN_SMALL)

        grid.set_margin_end(MARGIN_SMALL)

        grid.set_margin_top(MARGIN_SMALL)

        grid.set_margin_bottom(MARGIN_SMALL)
        self.__audio_button = Gtk.Button.new_from_icon_name(
            "audio-speakers-symbolic")
        self.__audio_button.add_css_class("flat")
        self.__audio_button.add_css_class("audio-toggle")
        self.__audio_button.set_valign(Gtk.Align.CENTER)
        self.__audio_button.set_visible(False)
        self.__audio_button.connect("clicked", self.__on_audio_clicked)
        grid.append(self.__indicator_label)
        grid.append(self.__audio_button)
        grid.append(close_button)

        overlay = Gtk.Overlay.new()
        overlay.show()
        overlay.set_child(self.__background_image)
        overlay.add_overlay(grid)
        overlay.add_overlay(self.__indicator_image)

        self.set_property("halign", Gtk.Align.START)
        self.set_margin_start(MARGIN)

        self.set_margin_end(MARGIN)

        self.set_margin_top(MARGIN)

        self.set_margin_bottom(MARGIN)
        # padding + border
        self.set_size_request(ArtSize.START_WIDTH + 8,
                              ArtSize.START_HEIGHT + 8)
        self.set_child(overlay)

        return [
            (webview, "snapshot-changed", "_on_webview_snapshot_changed"),
            (webview, "is-playing-audio", "_on_webview_is_playing_audio"),
            (webview, "title-changed", "_on_webview_title_changed"),
            (webview, "load-changed", "_on_webview_load_changed"),
            (webview, "destroy", "_on_webview_destroyed")
        ]

    @property
    def indicator_label(self):
        """
            Get indicator
            @return IndicatorLabel
        """
        return self.__indicator_label

    @property
    def webview(self):
        """
            Get linked webview
            @return WebView
        """
        return self.__webview

    @property
    def audio_button(self):
        """
            Speaker for this page
            @return Gtk.Button
        """
        return self.__audio_button

#######################
# PROTECTED           #
#######################
    def _on_secondary_press_gesture(self, x, y):
        """
            Show row menu
            @param x as int
            @param y as int
        """
        self.__window.container.try_close_webview(self.__webview)

    def _on_tertiary_press_gesture(self, x, y, event):
        """
            Show the move-to-window menu
            @param x as int
            @param y as int
            @param event as Gdk.Event
        """
        from eolie.menu_move_to import MoveToMenu
        popover = Gtk.PopoverMenu.new_from_model(
            MoveToMenu([self.__webview], self.__window))
        popover.set_parent(self)
        popover.set_position(Gtk.PositionType.BOTTOM)
        self.__window.register(popover)
        popover.popup()

    def _on_webview_is_playing_audio(self, webview, playing):
        """
            Show the speaker. The overlay image stays the load spinner.
            @param webview as WebView
            @param playing as bool
        """
        webview.note_audible(bool(playing))
        self.__sync_audio_button()

    def _on_webview_title_changed(self, webview, title):
        """
            Update title
            @param webview as WebView
            @param title as str
        """
        if title:
            self.__indicator_label.set_text(title)

    def _on_webview_load_changed(self, webview, event):
        """
            Update widget content
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event != WebKit.LoadEvent.FINISHED:
            image_set_from_surface(self.__background_image, None)
            image_set_from_surface(self.__indicator_image, None)
            self.__indicator_image.set_from_icon_name(
                "emblem-synchronizing-symbolic")
            self.__indicator_image.add_css_class(
                "image-rotate")
            self.__indicator_image.show()
        else:
            image_set_from_surface(self.__indicator_image, None)
            self.__indicator_image.remove_css_class(
                "image-rotate")
            self.__indicator_image.hide()
        self.__sync_audio_button()

    def _on_webview_snapshot_changed(self, webview, surface):
        """
            Update preview with surface
            @param webview as WebView
            @param surface as cairo.surface
        """
        if webview.is_ephemeral:
            self.__background_image.set_from_icon_name(
                "user-not-tracked-symbolic")
        else:
            image_set_from_surface(self.__background_image, surface)

    def _on_webview_destroyed(self, webview):
        """
            Destroy self
            @param webview as WebView
        """
        remove_widget(self)

#######################
# PRIVATE             #
#######################
    def __sync_audio_button(self):
        """
            Show or hide the speaker for this page
        """
        from eolie.webview import sync_audio_button
        sync_audio_button(self.__audio_button, [self.__webview])

    def __on_audio_clicked(self, button):
        """
            Mute or unmute this page
            @param button as Gtk.Button
        """
        from eolie.webview import toggle_tab_mute
        toggle_tab_mute([self.__webview])

    def __on_close_button_clicked(self, button):
        """
            Destroy self
            @param button as Gtk.Button
        """
        self.__window.container.try_close_webview(self.__webview)
