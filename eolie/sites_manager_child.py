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

import gi
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, GLib, GObject, WebKit, Graphene, Pango

from gettext import gettext as _

from eolie.widget_label_indicator import LabelIndicator
from eolie.utils import (get_resource_path, resize_favicon, texture_to_surface,
                         emit_signal, get_round_surface, get_char_surface, get_safe_netloc,
                         image_set_from_surface)
from eolie.define import App
from eolie.logger import Logger


class EolieSiteName(Gtk.Label):
    """
        Site name that ellipsizes without widening the row. The ellipsis
        alone is wider than the 50px rail once the icon and the count are
        in the same line, and the pane would grow and save that width.
    """
    __gtype_name__ = "EolieSiteName"

    def do_measure(self, orientation, for_size):
        """
            @param orientation as Gtk.Orientation
            @param for_size as int
            @return (int, int, int, int)
        """
        minimum, natural, minimum_baseline, natural_baseline = \
            Gtk.Label.do_measure(self, orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (0, natural, -1, -1)
        return (minimum, natural, minimum_baseline, natural_baseline)


class SitesManagerChild(Gtk.ListBoxRow):
    """
        Child showing snapshot, title and favicon
    """
    __gsignals__ = {
        # Another row was dropped on this one: (row, above this one)
        "moved": (GObject.SignalFlags.RUN_FIRST, None,
                  (GObject.TYPE_PYOBJECT, bool)),
    }
    # Row being dragged in this process (the drag data is only its netloc,
    # which an ephemeral row can share with a normal one)
    _dragged = None
    # True once a DropTarget accepted this drag. A later cancel must not
    # also tear the row out. The reorder exercise ends a successful drop
    # with drag-end(None, False), so delete_data alone cannot mean tear-off.
    _drop_accepted = False
    # True while the pointer is over the row being dragged. Releasing
    # there is not a tear-off: the row was put back.
    _over_origin = False

    def __init__(self, netloc, window, is_ephemeral):
        """
            Init child
            @param netloc as str
            @param window as Window
            @param is_ephemeral as bool
        """
        Gtk.ListBoxRow.__init__(self)
        self.__window = window
        self.__netloc = netloc
        self.__minimal = None
        self.__current_child = None
        self.__is_ephemeral = is_ephemeral
        self.__webviews = []
        self.__connected_ids = []
        self.__scroll_timeout_id = None
        self.add_css_class("sidebar-item")
        self.add_css_class("site-row")
        self.set_property("has-tooltip", True)
        self.connect("query-tooltip", self.__on_query_tooltip)
        builder = Gtk.Builder()
        builder.add_from_file(get_resource_path("/org/gnome/Eolie/SitesManagerChild.ui"))
        widget = builder.get_object("widget")
        self.__netloc_label = builder.get_object("netloc_label")
        self.__indicator_label = LabelIndicator(True)
        self.__indicator_label.set_hexpand(False)
        self.__indicator_label.set_halign(Gtk.Align.END)
        self.__indicator_label.set_valign(Gtk.Align.CENTER)
        self.__indicator_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.__indicator_label.show()
        builder.get_object("grid").attach(self.__indicator_label, 2, 0, 1, 1)
        self.__image = builder.get_object("image")
        self.__allow_close = False
        self.__audio_button = Gtk.Button.new_from_icon_name(
            "audio-speakers-symbolic")
        self.__audio_button.add_css_class("flat")
        self.__audio_button.add_css_class("audio-toggle")
        self.__audio_button.set_valign(Gtk.Align.CENTER)
        # A grid column for these buttons raises the row's minimum past
        # the 50px rail. The paned would grow and save that width.
        self.__audio_button.set_size_request(16, 16)
        self.__audio_button.set_visible(False)
        self.__audio_button.set_tooltip_text(_("Mute tab"))
        self.__audio_button.connect("clicked", self.__on_audio_clicked)
        self.__close_button = Gtk.Button.new_from_icon_name(
            "window-close-symbolic")
        self.__close_button.add_css_class("flat")
        self.__close_button.add_css_class("site-close")
        self.__close_button.set_valign(Gtk.Align.CENTER)
        self.__close_button.set_size_request(16, 16)
        self.__close_button.set_visible(False)
        self.__close_button.set_tooltip_text(_("Close site"))
        self.__close_button.connect("clicked", self.__on_close_clicked)
        end = Gtk.Box(spacing=2)
        end.set_halign(Gtk.Align.END)
        end.set_valign(Gtk.Align.CENTER)
        end.set_margin_end(4)
        end.append(self.__audio_button)
        end.append(self.__close_button)
        mark = Gtk.Box()
        mark.add_css_class("site-mark")
        mark.set_can_target(False)
        mark.set_halign(Gtk.Align.START)
        mark.set_valign(Gtk.Align.CENTER)
        mark.set_size_request(4, 20)
        overlay = Gtk.Overlay()
        overlay.set_child(widget)
        overlay.add_overlay(end)
        overlay.add_overlay(mark)
        self.set_child(overlay)
        self.set_size_request(-1, 40)
        motion = Gtk.EventControllerMotion.new()
        motion.connect("enter", self.__on_pointer_enter)
        motion.connect("leave", self.__on_pointer_leave)
        self.add_controller(motion)
        # Add GestureClick controller (GTK4: button-press-event removed)
        click = Gtk.GestureClick.new()
        click.set_button(0)  # Listen to all buttons
        click.connect("pressed", self.__on_gesture_pressed)
        widget.add_controller(click)
        # Drag rows to reorder them (GTK3 drag_source_set/drag_dest_set)
        drag_source = Gtk.DragSource.new()
        drag_source.set_actions(Gdk.DragAction.MOVE)
        drag_source.connect("prepare", self.__on_drag_prepare)
        drag_source.connect("drag-begin", self.__on_drag_begin)
        drag_source.connect("drag-cancel", self.__on_drag_cancel)
        drag_source.connect("drag-end", self.__on_drag_end)
        self.add_controller(drag_source)
        drop_target = Gtk.DropTarget.new(GObject.TYPE_STRING,
                                         Gdk.DragAction.MOVE)
        drop_target.connect("motion", self.__on_drop_motion)
        drop_target.connect("leave", self.__on_drop_leave)
        drop_target.connect("drop", self.__on_drop)
        self.add_controller(drop_target)
        # Horizontal margin is part of the measured width. The 50px rail
        # has no room for it once the icon and the count share the row.
        self.set_margin_start(0)
        self.set_margin_end(0)
        self.set_margin_top(2)
        self.set_margin_bottom(2)

    def add_webview(self, webview):
        """
            Add webview
            @param webview as WebView
            @param uri as str
        """
        if webview not in self.__webviews:
            self.__webviews.append(webview)
            webview.connect("load-changed", self.on_webview_load_changed)
            webview.connect("is-playing-audio",
                            self.__on_webview_is_playing_audio)
            webview.connect("notify::favicon",
                            self.__on_webview_favicon_changed)
            self.__indicator_label.add()
            self.__indicator_label.mark(webview)
            self.__sync_audio_button()
            self.__netloc_label.set_text(get_safe_netloc(webview.uri))
            favicon_path = App().art.get_favicon_path(webview.uri)
            if favicon_path is not None:
                self.__image.set_from_file(favicon_path)

    def remove_webview(self, webview):
        """
            Remove webview and destroy self if no more webview
            @param webview as WebView
        """
        if webview in self.__webviews:
            self.__webviews.remove(webview)
            webview.disconnect_by_func(self.__on_webview_favicon_changed)
            webview.disconnect_by_func(self.on_webview_load_changed)
            webview.disconnect_by_func(self.__on_webview_is_playing_audio)
            self.__indicator_label.remove()
            self.__indicator_label.mark(webview)
            if self.__webviews:
                self.__set_favicon(self.__webviews[0])
            self.__sync_audio_button()

    def show_label(self, show):
        """
            Show the site name. The close button may appear only then.
            @param show as bool
        """
        self.__allow_close = show
        self.__netloc_label.set_visible(show)
        if not show:
            self.__close_button.set_visible(False)

    def update_favicon(self):
        """
            Update favicon for current webview
        """
        if self.__window.container.webview in self.__webviews:
            self.__set_favicon(self.__window.container.webview)

    def reset(self, netloc):
        """
            Reset widget to new netloc
            @param netloc as str
        """
        if netloc != self.__netloc:
            self.__netloc = netloc

    def on_webview_load_changed(self, webview, event):
        """
            Update widget content
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if event in [WebKit.LoadEvent.STARTED,
                     WebKit.LoadEvent.COMMITTED]:
            self.__image.set_from_icon_name(
                "emblem-synchronizing-symbolic")
            self.__image.add_css_class("image-rotate")
        elif event == WebKit.LoadEvent.FINISHED:
            self.__set_favicon(webview)
        self.__sync_audio_button()

    @property
    def indicator_label(self):
        """
            Get indicator
            @return IndicatorLabel
        """
        return self.__indicator_label

    @property
    def empty(self):
        """
            True if no webview associated
            @return bool
        """
        return len(self.__webviews) == 0

    @property
    def webviews(self):
        """
            Get webviews
            @return [webview]
        """
        return self.__webviews

    @property
    def is_ephemeral(self):
        """
            True if ephemeral
            @return bool
        """
        return self.__is_ephemeral

    @property
    def netloc(self):
        """
            Get netloc
            @return str
        """
        return self.__netloc

    @property
    def audio_button(self):
        """
            Speaker for the pages in this row
            @return Gtk.Button
        """
        return self.__audio_button

    @property
    def close_button(self):
        """
            Closes every page of this row
            @return Gtk.Button
        """
        return self.__close_button

#######################
# PROTECTED           #
#######################
    def _on_button_press_event(self, eventbox, button):
        """
            Hide popover or close webview
            @param eventbox as Gtk.Widget
            @param button as int
        """
        try:
            if button == 2:
                for webview in list(self.__webviews):
                    self.__window.container.try_close_webview(webview)
            elif button == 3:
                from eolie.menu_sites import SitesMenu
                popover = Gtk.PopoverMenu.new_from_model(
                    SitesMenu(self.__webviews, self.__window))
                popover.set_parent(self)
                popover.set_position(Gtk.PositionType.RIGHT)
                self.__window.register(popover)
                popover.popup()
        except Exception as e:
            Logger.error("SitesManagerChild::_on_button_press_event: %s", e)

#######################
# PRIVATE             #
#######################
    def __on_gesture_pressed(self, gesture, n_press, x, y):
        """
            Route gesture to button press handler
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
        """
        if self.__audio_hit(gesture.get_widget(), x, y):
            return
        button = gesture.get_current_button()
        widget = gesture.get_widget()
        self._on_button_press_event(widget, button)

    def __on_pointer_enter(self, controller, x, y):
        """
            Show the close button while the pointer is on this row
            @param controller as Gtk.EventControllerMotion
            @param x as float
            @param y as float
        """
        if self.__allow_close:
            self.__close_button.set_visible(True)

    def __on_pointer_leave(self, controller):
        """
            Hide the close button
            @param controller as Gtk.EventControllerMotion
        """
        self.__close_button.set_visible(False)

    def __on_close_clicked(self, button):
        """
            Close every page of this row, asking when typed text would be lost
            @param button as Gtk.Button
        """
        for webview in list(self.__webviews):
            self.__window.container.try_close_webview(webview)

    def __audio_hit(self, widget, x, y):
        """
            True when the press landed on the speaker or the close button
            @param widget as Gtk.Widget
            @param x as float
            @param y as float
            @return bool
        """
        for button in (self.__audio_button, self.__close_button):
            if not button.get_visible() or button.get_width() <= 0:
                continue
            ok, point = widget.compute_point(
                button, Graphene.Point().init(x, y))
            if not ok:
                continue
            if (0 <= point.x < button.get_width() and
                    0 <= point.y < button.get_height()):
                return True
        return False

    def __sync_audio_button(self):
        """
            Show or hide the speaker for this row
        """
        from eolie.webview import sync_audio_button
        sync_audio_button(self.__audio_button, self.__webviews)

    def __on_audio_clicked(self, button):
        """
            Mute or unmute the audible pages in this row
            @param button as Gtk.Button
        """
        from eolie.webview import toggle_tab_mute
        toggle_tab_mute(self.__webviews)

    def __set_favicon(self, webview):
        """
            Set webview favicon. Sound uses the speaker button, not this image.
            @param webview as WebView
        """
        self.__image.remove_css_class("image-rotate")
        artwork = App().art.get_icon_theme_artwork(webview.uri,
                                                   webview.is_ephemeral)
        if artwork is not None:
            self.__image.set_from_icon_name(
                artwork)
        else:
            texture = webview.get_favicon()
            if texture is not None:
                # WebKit 6 returns a Gdk.Texture
                surface = get_round_surface(texture_to_surface(texture),
                                            webview.get_scale_factor(),
                                            texture.get_width() / 4)
                image_set_from_surface(self.__image, resize_favicon(surface))
            else:
                surface = get_char_surface(get_safe_netloc(webview.uri)[0])
                image_set_from_surface(self.__image, surface)

    def __on_webview_is_playing_audio(self, webview, playing):
        """
            Show the speaker without replacing the favicon
            @param webview as WebView
            @param playing as bool
        """
        webview.note_audible(bool(playing))
        self.__sync_audio_button()

    def __on_webview_favicon_changed(self, webview, *ignore):
        """
            Set favicon
            @param webview as WebView
        """
        if self.__image.get_icon_name() == "emblem-synchronizing-symbolic":
            return
        if webview.get_favicon() is not None:
            self.__set_favicon(webview)

    def __on_query_tooltip(self, widget, x, y, keyboard, tooltip):
        """
            Show tooltip if needed
            @param widget as Gtk.Widget
            @param x as int
            @param y as int
            @param keyboard as bool
            @param tooltip as Gtk.Tooltip
        """
        text = "<b>%s</b>" % GLib.markup_escape_text(self.__netloc)
        for webview in self.__webviews:
            title = webview.get_title()
            if title is not None:
                text += "\n%s" % GLib.markup_escape_text(title)
        tooltip.set_markup(text)
        return True

    def __on_drag_prepare(self, source, x, y):
        """
            Offer the netloc as drag data
            @param source as Gtk.DragSource
            @param x as float
            @param y as float
            @return Gdk.ContentProvider
        """
        SitesManagerChild._dragged = self
        SitesManagerChild._drop_accepted = False
        SitesManagerChild._over_origin = False
        return Gdk.ContentProvider.new_for_value(self.__netloc)

    def __on_drag_begin(self, source, drag):
        """
            Use the favicon as drag icon
            @param source as Gtk.DragSource
            @param drag as Gdk.Drag
        """
        source.set_icon(Gtk.WidgetPaintable.new(self.__image), 0, 0)

    def __on_drag_cancel(self, source, drag, reason):
        """
            No drop target tears this row out into a new window.
            Escape cancels the drag and leaves the pages here.
            drag may be None when a test emits the signal.
            @param source as Gtk.DragSource
            @param drag as Gdk.Drag
            @param reason as Gdk.DragCancelReason
            @return bool
        """
        if (int(reason) == int(Gdk.DragCancelReason.NO_TARGET) and
                not SitesManagerChild._drop_accepted and
                SitesManagerChild._dragged is self):
            if not SitesManagerChild._over_origin:
                self.__tear_off()
            return True
        return False

    def __tear_off(self):
        """
            Open this row's pages in a new window
        """
        from eolie.menu_move_to import move_webviews
        webviews = list(self.__webviews)
        if not webviews:
            return
        # A following drag-end must not move them again.
        SitesManagerChild._drop_accepted = True
        window = self.__window
        window.defer_destroy = True
        try:
            move_webviews(webviews, window, App().get_new_window())
        finally:
            window.defer_destroy = False

    def __on_drag_end(self, source, drag, delete_data):
        """
            Forget dragged row. drag is None when the exercise emits this.
            @param source as Gtk.DragSource
            @param drag as Gdk.Drag
            @param delete_data as bool
        """
        SitesManagerChild._dragged = None
        SitesManagerChild._drop_accepted = False
        SitesManagerChild._over_origin = False

    def __drop_above(self, y):
        """
            True if a drop at y goes above this row
            @param y as float
            @return bool
        """
        return y <= self.get_height() / 2

    def __on_drop_motion(self, target, x, y):
        """
            Show where the row will land
            @param target as Gtk.DropTarget
            @param x as float
            @param y as float
            @return Gdk.DragAction
        """
        dragged = SitesManagerChild._dragged
        if dragged is None or dragged is self:
            self.__on_drop_leave(target)
            if dragged is self:
                SitesManagerChild._over_origin = True
            return 0
        SitesManagerChild._over_origin = False
        # (CSS names are inverted: "drag-up" draws the line at the bottom)
        if self.__drop_above(y):
            self.remove_css_class("drag-up")
            self.add_css_class("drag-down")
        else:
            self.add_css_class("drag-up")
            self.remove_css_class("drag-down")
        return Gdk.DragAction.MOVE

    def __on_drop_leave(self, target):
        """
            Remove style
            @param target as Gtk.DropTarget
        """
        self.remove_css_class("drag-up")
        self.remove_css_class("drag-down")

    def __on_drop(self, target, value, x, y):
        """
            Move the dragged row next to this one
            @param target as Gtk.DropTarget
            @param value as str (netloc)
            @param x as float
            @param y as float
            @return bool
        """
        self.__on_drop_leave(target)
        dragged = SitesManagerChild._dragged
        if dragged is None or dragged is self:
            return False
        SitesManagerChild._drop_accepted = True
        self.emit("moved", dragged, self.__drop_above(y))
        return True
