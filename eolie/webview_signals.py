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

from gi.repository import Gtk, Gdk, Gio, GLib, WebKit, GObject

from gettext import gettext as _
from urllib.parse import urlparse
from time import time

from eolie.define import App, LoadingState
from eolie.utils import get_resource_path, emit_signal
from eolie.webview_signals_menu import WebViewMenuSignals
from eolie.webview_signals_js import WebViewJsSignals


class WebViewSignals(WebViewMenuSignals, WebViewJsSignals):
    """
        Handle webview signals
    """

    gsignals = {
        "is-playing-audio": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "readability-content": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "readability-status": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "title-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "uri-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "snapshot-changed": (GObject.SignalFlags.RUN_FIRST, None,
                             (GObject.TYPE_PYOBJECT,)),
    }

    for signal in gsignals:
        args = gsignals[signal]
        GObject.signal_new(signal, WebKit.WebView,
                           args[0], args[1], args[2])

    def __init__(self):
        """
            Init handler
            @param webview as WebView
        """
        WebViewMenuSignals.__init__(self)
        WebViewJsSignals.__init__(self)
        self.reset_last_click_event()
        self.__cancellable = Gio.Cancellable()
        self.__uri = ""
        self.__title = ""
        self.connect("notify::title", self.__on_title_changed)
        self.connect("notify::uri", self.__on_uri_changed)
        self.connect("run-file-chooser", self.__on_run_file_chooser)
        # GTK4 scroll controller
        scroll_ctrl = Gtk.EventControllerScroll.new(
            Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll_ctrl.connect("scroll", self.__on_scroll_event)
        self.add_controller(scroll_ctrl)
        # GTK4 click gesture
        click_gesture = Gtk.GestureClick.new()
        click_gesture.set_button(0)
        click_gesture.connect("pressed", self.__on_button_press_event)
        self.add_controller(click_gesture)

    def reset_last_click_event(self):
        """
            Reset last click event
        """
        self._last_click_event_x = 0
        self._last_click_event_y = 0
        self._last_click_time = 0

    def set_title(self, title):
        """
            Set title
            @param title as str
        """
        if title:
            self.__title = title
            emit_signal(self, "title-changed", title)

    def set_uri(self, uri):
        """
            Set delayed uri
            @param uri as str
        """
        self.__uri = uri.rstrip("/")
        emit_signal(self, "uri-changed", uri)

    @property
    def uri(self):
        """
            Get webview uri
            @return str
        """
        return self.__uri

    @property
    def title(self):
        """
            Get webview title
            @return str
        """
        return self.__title

#######################
# PRIVATE             #
#######################
    def __on_button_press_event(self, gesture, n_press, x, y):
        """
            Hide Titlebar popover
            @param gesture as Gtk.GestureClick
            @param n_press as int
            @param x as float
            @param y as float
        """
        self._last_click_event_x = x
        self._last_click_event_y = y
        self._last_click_time = time()
        button = gesture.get_current_button()
        if button == 8:
            self.go_back()
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            return True
        elif button == 9:
            self.go_forward()
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            return True
        elif self.get_ancestor(Gtk.Popover) is None:
            return self.window.close_popovers()

    def __on_run_file_chooser(self, webview, request):
        """
            Run own file chooser (remembers the last folder per site)
            @param webview as WebView
            @param request as WebKit.FileChooserRequest
        """
        multiple = request.get_select_multiple()

        def on_done(dialog, result):
            try:
                if multiple:
                    model = dialog.open_multiple_finish(result)
                    files = [model.get_item(i)
                             for i in range(model.get_n_items())]
                else:
                    files = [dialog.open_finish(result)]
            except GLib.Error:     # dismissed
                request.cancel()
                return
            paths = [f.get_path() for f in files if f.get_path()]
            if not paths:
                request.cancel()
                return
            request.select_files(paths)
            parent = files[0].get_parent()
            if parent is not None:
                App().websettings.set("chooser_uri", webview.uri,
                                      parent.get_uri())

        # GTK4: Gtk.FileDialog replaces FileChooserNative (GTK3 API:
        # get_filenames/get_current_folder_uri no longer exist)
        dialog = Gtk.FileDialog.new()
        dialog.set_title(_("Select files to upload"))
        dialog.set_accept_label(_("Open"))
        mime_filter = request.get_mime_types_filter()
        if mime_filter is not None and request.get_mime_types():
            dialog.set_default_filter(mime_filter)
        chooser_uri = App().websettings.get("chooser_uri", webview.uri)
        if chooser_uri is not None:
            dialog.set_initial_folder(Gio.File.new_for_uri(chooser_uri))
        if multiple:
            dialog.open_multiple(self.window, None, on_done)
        else:
            dialog.open(self.window, None, on_done)
        return True

    def __on_scroll_event(self, ctrl, dx, dy):
        """
            Adapt scroll speed to device
            @param ctrl as Gtk.EventControllerScroll
            @param dx as float
            @param dy as float
        """
        state = ctrl.get_current_event_state()
        device = ctrl.get_current_event_device()
        source = device.get_source() if device is not None else None
        if state & Gdk.ModifierType.CONTROL_MASK:
            if source == Gdk.InputSource.MOUSE:
                if dy < 0.5:
                    self.zoom_in()
                elif dy > 0.5:
                    self.zoom_out()
            else:
                if dy > 0.5:
                    self.zoom_in()
                elif dy < -0.5:
                    self.zoom_out()
            return True

    def __on_uri_changed(self, webview, param):
        """
            Handle JS updates
            @param webview as WebKit.WebView
            @param param as GObject.ParamSpec
        """
        uri = webview.get_property(param.name).rstrip("/")
        if not uri.startswith("javascript:"):
            self.__uri = uri
            emit_signal(self, "uri-changed", uri)
            self._set_user_agent(uri)

    def __on_title_changed(self, webview, param):
        """
            We launch Readability.js at page loading finished.
            @param webview as WebKit.WebView
            @param param as GObject.ParamSpec
        """
        title = webview.get_property(param.name)
        if title:
            parsed = urlparse(webview.uri)
            is_http = parsed.scheme in ["http", "https"]
            if is_http:
                self.__title = "%s: %s" % (parsed.netloc, title)
                emit_signal(self, "title-changed", self.__title)
            else:
                self.__title = title
                emit_signal(self, "title-changed", None)
            if self.loading_state in [LoadingState.ERROR,
                                      LoadingState.STOPPED] or\
                    webview.is_ephemeral or\
                    not is_http:
                return
            mtime = round(time(), 2)
            history_id = App().history.add(self.__title, self.__uri, mtime)
            App().history.set_page_state(self.__uri, mtime)
            if App().sync_worker is not None:
                App().sync_worker.push_history(history_id)
