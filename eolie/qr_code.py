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
Read a QR code from a picture of a page.

The picture is decoded in a throwaway view. The page itself is never
told, and nothing here logs the text that was found.
"""

import base64

import gi
gi.require_version("WebKit", "6.0")
from gi.repository import GLib, WebKit

from eolie.logger import Logger
from eolie.utils import get_resource_path


# Stop waiting. The callback still runs once, with nothing found.
_TIMEOUT_MS = 10000
# jsQR's browser build. ";0" keeps the result small: the script's value
# would otherwise be the function it just defined.
_LIBRARY = "/org/gnome/Eolie/jsqr/jsQR.js"
_BODY = """
const image = new Image();
image.src = "data:image/png;base64," + png;
await image.decode();
const canvas = document.createElement("canvas");
canvas.width = image.width;
canvas.height = image.height;
const context = canvas.getContext("2d");
context.drawImage(image, 0, 0);
const data = context.getImageData(0, 0, canvas.width, canvas.height);
const found = jsQR(data.data, data.width, data.height);
return found ? found.data : "";
"""
# WebKit drops a script when Python drops the view. Held until the one
# callback, then released.
_VIEWS = set()


def _library_script():
    """
        The reader, then a small result so the function value is not kept
        @return str
    """
    with open(get_resource_path(_LIBRARY), "r", encoding="utf-8") as handle:
        return handle.read() + "\n;0"


def _png_base64(texture):
    """
        PNG bytes of a picture, as text a script can take
        @param texture as Gdk.Texture
        @return str
    """
    blob = texture.save_to_png_bytes()
    if blob is None:
        return ""
    raw = blob.get_data()
    if not raw:
        return ""
    return base64.b64encode(raw).decode("ascii")


def _text(value):
    """
        A script's string, or nothing
        @param value as JavaScriptCore.Value or None
        @return str
    """
    if value is None or value.is_null() or value.is_undefined():
        return ""
    text = value.to_string()
    if not isinstance(text, str):
        return ""
    return text


def read_qr_code(texture, callback):
    """
        Read one QR code. callback(text) runs once. text is "" when
        there is no code, the read failed, or 10 seconds passed.
        @param texture as Gdk.Texture
        @param callback as function
    """
    if callback is None:
        return
    if texture is None:
        callback("")
        return
    session = WebKit.NetworkSession.new_ephemeral()
    # The default session is the browser's own store. Never read with it.
    if session is WebKit.NetworkSession.get_default() or \
            not session.is_ephemeral():
        callback("")
        return
    view = WebKit.WebView(web_context=WebKit.WebContext(),
                          network_session=session)
    state = {"done": False, "timer": 0, "load_id": 0, "view": view}
    _VIEWS.add(view)

    def finish(text):
        """
            One answer, then drop the view
            @param text as str
            @return bool
        """
        if state["done"]:
            return False
        state["done"] = True
        timer = state["timer"]
        state["timer"] = 0
        if timer:
            GLib.source_remove(timer)
        load_id = state["load_id"]
        state["load_id"] = 0
        if load_id and view.handler_is_connected(load_id):
            view.disconnect(load_id)
        if not isinstance(text, str):
            text = ""
        try:
            callback(text)
        finally:
            state["view"] = None
            _VIEWS.discard(view)
        return False

    def on_timeout():
        """
            Nothing came back
            @return bool
        """
        state["timer"] = 0
        Logger.warning("read_qr_code: stopped after 10 seconds")
        finish("")
        return False

    def on_decoded(webview, result):
        """
            The script's text, or nothing when it failed
            @param webview as WebKit.WebView
            @param result as Gio.AsyncResult
        """
        if state["done"]:
            return
        text = ""
        try:
            text = _text(webview.call_async_javascript_function_finish(
                result))
        except Exception:
            Logger.warning("read_qr_code: the picture could not be read")
            text = ""
        finish(text)

    def on_library(webview, result):
        """
            The reader is loaded. Hand it the picture.
            @param webview as WebKit.WebView
            @param result as Gio.AsyncResult
        """
        if state["done"]:
            return
        try:
            webview.evaluate_javascript_finish(result)
            png = _png_base64(texture)
        except Exception:
            Logger.warning("read_qr_code: the reader did not start")
            finish("")
            return
        if not png:
            finish("")
            return
        try:
            arguments = GLib.Variant("a{sv}",
                                     {"png": GLib.Variant("s", png)})
            webview.call_async_javascript_function(
                _BODY, -1, arguments, None, None, None, on_decoded)
        except Exception:
            Logger.warning("read_qr_code: the picture could not be read")
            finish("")

    def on_load(webview, event):
        """
            Run the reader once the empty document is in
            @param webview as WebKit.WebView
            @param event as WebKit.LoadEvent
        """
        if state["done"] or event != WebKit.LoadEvent.FINISHED:
            return
        try:
            script = _library_script()
        except Exception:
            Logger.warning("read_qr_code: the reader is missing")
            finish("")
            return
        webview.evaluate_javascript(
            script, -1, None, None, None, on_library)

    state["timer"] = GLib.timeout_add(_TIMEOUT_MS, on_timeout)
    state["load_id"] = view.connect("load-changed", on_load)
    try:
        view.load_html("<!doctype html>", None)
    except Exception:
        Logger.warning("read_qr_code: the reader did not open")
        finish("")
