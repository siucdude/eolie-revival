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
import gi
gi.require_version("Soup", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, GdkPixbuf, Soup

import os
from math import pi
import unicodedata
import string
import cairo
from threading import current_thread
from urllib.parse import urlparse
from random import choice
from base64 import b64encode

from eolie.logger import Logger
from eolie.define import ArtSize, LoadingType


def image_set_from_surface(image, surface):
    """
        Set Gtk.Image from a cairo.Surface (GTK4 compat)
        GTK4 removed Gtk.Image.set_from_surface
        @param image as Gtk.Image
        @param surface as cairo.Surface or None
    """
    if surface is None:
        image.clear()
        return
    pixbuf = Gdk.pixbuf_get_from_surface(
        surface, 0, 0,
        surface.get_width(), surface.get_height())
    if pixbuf is not None:
        texture = Gdk.Texture.new_for_pixbuf(pixbuf)
        image.set_from_paintable(texture)
    else:
        image.clear()


def get_char_surface(char):
    """
        Draw a char with a random color
        @param char as str
        @return cairo surface
    """
    colors = [[0.102, 0.737, 0.612],                 # Turquoise
              [0.204, 0.596, 0.859],                 # Peterriver
              [0.608, 0.349, 0.714],                 # Amethyst
              [0.204, 0.286, 0.369],                 # Wetasphalt
              [0.086, 0.627, 0.522],                 # Greensea
              [0.153, 0.682, 0.376],                 # Nephritis
              [0.161, 0.502, 0.725],                 # Belizehole
              [0.557, 0.267, 0.678],                 # Wisteria
              [0.173, 0.243, 0.314],                 # Midnightblue
              [0.827, 0.329, 0.0],                   # Pumpkin
              [0.753, 0.224, 0.169],                 # Pomegranate
              [0.498, 0.549, 0.553]                  # Asbestos
              ]
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                                 ArtSize.FAVICON,
                                 ArtSize.FAVICON)
    context = cairo.Context(surface)
    try:
        index = string.ascii_lowercase.index(char)
    except:
        index = 0
    colors_count = len(colors)
    while int(index) >= colors_count:
        index /= 2
    color = colors[int(index)]
    context.set_source_rgb(color[0], color[1], color[2])
    context.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                             cairo.FONT_WEIGHT_BOLD)
    context.set_font_size(ArtSize.FAVICON)
    (xbearing, ybearing,
     width, height,
     xadvance, yadvance) = context.text_extents(char)
    context.move_to(ArtSize.FAVICON / 2 - (xadvance + xbearing) / 2,
                    ArtSize.FAVICON / 2 - ybearing - height / 2)
    context.show_text(char)
    context.stroke()
    return surface


def get_baseuri(uri):
    """
        Get Base URI
        @param uri as str
        @return str
    """
    parsed = urlparse(uri)
    return "%s://%s" % (parsed.scheme, parsed.netloc)


def get_safe_netloc(uri):
    """
        The site of an address, with its port: example.com for
        www.example.com, but one.co.uk for shop.one.co.uk. What is saved for
        a site must not be for all that share an ending.
        @param uri as str
        @return str, the scheme when there is no site
    """
    try:
        parsed = urlparse(uri)
        (host, port) = (parsed.hostname, parsed.port)
    except ValueError:
        return "%s://" % uri.partition(":")[0]
    if not host:
        return "%s://" % parsed.scheme
    try:
        host = Soup.tld_get_base_domain(host)
    except GLib.Error:
        # An IP address, a name on the local network, or an ending itself
        if ":" in host:
            host = "[%s]" % host
    return host if port is None else "%s:%s" % (host, port)


def wanted_loading_type(index):
    """
        Return window type based on current index
    """
    if index == 0:
        return LoadingType.FOREGROUND
    elif index == 1:
        return LoadingType.BACKGROUND
    else:
        return LoadingType.OFFLOAD


def emit_signal(obj, signal, *args):
    """
        Emit signal
        @param obj as GObject.Object
        @param signal as str
        @thread safe
    """
    if current_thread().getName() == "MainThread":
        obj.emit(signal, *args)
    else:
        GLib.idle_add(obj.emit, signal, *args)


def font_family(value):
    """
        Family part of a font description ("Cantarell 11" -> "Cantarell")
        @param value as str
        @return str
    """
    family = Pango.FontDescription.from_string(value or "").get_family()
    return family or value


def get_round_surface(image, scale_factor, radius):
    """
        Get rounded surface
        @param image as cairo.Surface
        @return surface as cairo.Surface
        @param scale_factor as int (unused, kept for callers)
        @param radius as int
        @warning not thread safe!
    """
    width = image.get_width()
    height = image.get_height()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)
    degrees = pi / 180
    ctx.arc(width - radius, radius, radius, -90 * degrees, 0 * degrees)
    ctx.arc(width - radius, height - radius,
            radius, 0 * degrees, 90 * degrees)
    ctx.arc(radius, height - radius, radius, 90 * degrees, 180 * degrees)
    ctx.arc(radius, radius, radius, 180 * degrees, 270 * degrees)
    ctx.close_path()
    ctx.set_line_width(10)
    ctx.set_source_surface(image, 0, 0)
    ctx.clip()
    ctx.paint()
    return surface


def is_unity():
    """
        Return True if desktop is Gnome
    """
    return GLib.getenv("XDG_CURRENT_DESKTOP") == "ubuntu:GNOME"


def on_query_tooltip(label, x, y, keyboard, tooltip):
    """
        Show label tooltip if needed
        @param label as Gtk.Label
        @param x as int
        @param y as int
        @param keyboard as bool
        @param tooltip as Gtk.Tooltip
    """
    layout = label.get_layout()
    if layout.is_ellipsized():
        tooltip.set_markup(label.get_label())
        return True


def texture_to_surface(texture):
    """
        Convert a Gdk.Texture (what WebKit 6 returns for favicons and
        snapshots) to a cairo.ImageSurface
        @param texture as Gdk.Texture
        @return cairo.ImageSurface
    """
    from io import BytesIO
    png = texture.save_to_png_bytes().get_data()
    return cairo.ImageSurface.create_from_png(BytesIO(png))


def resize_favicon(favicon):
    """
        Resize surface to match favicon size
        @param favicon as cairo.surface
        @return cairo.surface
    """
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                                 ArtSize.FAVICON,
                                 ArtSize.FAVICON)
    factor = ArtSize.FAVICON / favicon.get_width()
    context = cairo.Context(surface)
    context.scale(factor, factor)
    context.set_source_surface(favicon, 0, 0)
    context.paint()
    return surface


# TODO Use Lollypop menu builder
def update_popover_internals(widget):
    """
        Little hack to force Gtk.ModelButton to show image
        @param widget as Gtk.Widget
    """
    if isinstance(widget, Gtk.Image):
        widget.show()
    elif isinstance(widget, Gtk.Label):
        widget.set_ellipsize(Pango.EllipsizeMode.END)
        widget.set_max_width_chars(40)
        widget.set_tooltip_text(widget.get_text())
    elif hasattr(widget, "get_first_child"):
        GLib.idle_add(widget_forall, widget, update_popover_internals)


def get_snapshot(webview, result, callback, *args):
    """
        Set snapshot on main image
        @param webview as WebKit.WebView
        @param result as Gio.AsyncResult
        @return cairo.Surface
    """
    ART_RATIO = 1.5  # ArtSize.START_WIDTH / ArtSize.START_HEIGHT
    try:
        snapshot = webview.get_snapshot_finish(result)
    except GLib.Error as e:
        # The page went away first (stopped, closed, reloaded): no picture
        Logger.warning("get_snapshot(): %s", e)
        callback(None, *args)
        return
    try:
        # WebKit6 returns Gdk.Texture; convert to cairo.Surface via pixbuf
        width = snapshot.get_width()
        height = snapshot.get_height()
        # Convert texture to GdkPixbuf via PNG bytes
        png_bytes = snapshot.save_to_png_bytes()
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(png_bytes.get_data())
        loader.close()
        pixbuf = loader.get_pixbuf()
        # Convert pixbuf to cairo surface
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                                     ArtSize.START_WIDTH,
                                     ArtSize.START_HEIGHT)
        context = cairo.Context(surface)
        # Scale to fit
        ratio = width / height
        if ratio > ART_RATIO:
            factor = ArtSize.START_HEIGHT / height
        else:
            factor = ArtSize.START_WIDTH / width
        context.scale(factor, factor)
        Gdk.cairo_set_source_pixbuf(context, pixbuf, 0, 0)
        context.paint()
        callback(surface, *args)
    except Exception as e:
        Logger.error("get_snapshot(): %s", e)
        callback(None, *args)


def get_random_string(size):
    """
        Get a rand string at size
        @param size as int
        return str
    """
    s = ''.join(choice(string.printable) for c in range(size))
    return b64encode(s.encode("utf-8"))[:size].decode("utf-8")


def get_current_monitor_model(window):
    """
        Return monitor model as string
        @param window as Gtk.Window
        @return str
    """
    display = Gdk.Display.get_default()
    monitor = display.get_monitors().get_item(0)
    width_mm = monitor.get_width_mm()
    height_mm = monitor.get_height_mm()
    geometry = monitor.get_geometry()
    return "%sx%s/%sx%s" % (width_mm, height_mm,
                            geometry.width, geometry.height)


def noaccents(string):
    """
        Return string without accents
        @param string as str
        @return str
    """
    nfkd_form = unicodedata.normalize('NFKD', string)
    return u"".join([c for c in nfkd_form if not unicodedata.combining(c)])


def get_ftp_cmd():
    """
        Try to guess best ftp app
        @return app cmd as str
    """
    for app in ["filezilla", "nautilus", "thunar", "nemo", "true"]:
        cmd = GLib.find_program_in_path(app)
        if cmd is not None:
            return cmd


# Where UI files, CSS, HTML and JS live. Defaults to the source tree's data/
# (run_local.py); an installed launcher passes its own pkgdatadir to
# Application, which calls set_data_dir().
_DATA_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data"))


def set_data_dir(data_dir):
    """
        Set the directory get_resource_path() reads from
        @param data_dir as str
    """
    global _DATA_DIR
    _DATA_DIR = os.path.abspath(data_dir)


def get_resource_path(resource_path):
    """
        Get local path for resource_path (GResource is not used)
        @param resource_path as str ("/org/gnome/Eolie/...")
        @return str
    """
    path = resource_path.replace("/org/gnome/Eolie/", "")
    return os.path.join(_DATA_DIR, path)


def retry_flatpak_spawn(environ):
    """
        Put Eolie's flatpak-spawn wrapper first in PATH. WebKit starts page
        processes with the first flatpak-spawn it finds, and WebKit 2.54
        aborts the browser when that fails: the wrapper tries again.
        @param environ as mapping (os.environ inside a Flatpak)
    """
    directory = get_resource_path("flatpak")
    if not os.access(os.path.join(directory, "flatpak-spawn"), os.X_OK):
        Logger.warning("No flatpak-spawn wrapper in %s", directory)
        return
    environ["PATH"] = "%s:%s" % (directory,
                                 environ.get("PATH", "/app/bin:/usr/bin"))


def open_uri(window, uri):
    """
        Open uri (or an absolute file path) with the desktop's default
        handler. GTK4 replacement for GTK3 Gtk.show_uri_on_window().
        A local file uses Gtk.FileLauncher. Gtk.UriLauncher sends the URI to
        the OpenURI portal, and that portal refuses the file scheme, so a
        download and its folder never opened.
        @param window as Gtk.Window/None
        @param uri as str
    """
    if uri.startswith("/"):
        local = Gio.File.new_for_path(uri)
    elif uri.startswith("file:"):
        local = Gio.File.new_for_uri(uri)
    else:
        local = None

    def on_launched(launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error as e:
            Logger.warning("open_uri(%s): %s", uri, e.message)

    if local is not None:
        Gtk.FileLauncher.new(local).launch(window, None, on_launched)
    else:
        Gtk.UriLauncher.new(uri).launch(window, None, on_launched)


def remove_widget(widget):
    """
        GTK4 replacement for GTK3 widget.destroy() on a non-window widget.
        Removes widget through its parent's API so containers (ListBox,
        FlowBox, Box, Stack, Overlay) drop it from their internal child lists.
        A bare unparent() only detaches it: ListBox/FlowBox keep returning the
        stale row from get_row_at_index()/get_child_at_index().
        Not for popovers: use popover.unparent() for those.
        Returns False so it can be passed to GLib.idle_add()/timeout_add().
        @param widget as Gtk.Widget
        @return False
    """
    from gi.repository import Adw
    parent = widget.get_parent()
    if parent is None:
        return False
    if isinstance(parent, Gtk.Overlay):
        if parent.get_child() == widget:
            parent.set_child(None)
        else:
            parent.remove_overlay(widget)
    elif isinstance(parent, (Gtk.ListBox, Gtk.FlowBox, Gtk.Box, Gtk.Grid,
                             Gtk.Stack, Adw.ViewStack)):
        parent.remove(widget)
    else:
        widget.unparent()
    return False


def widget_forall(widget, callback):
    """GTK4 replacement for Gtk.Widget.forall() which was removed.
    Recursively applies callback to all children of widget.
    @param widget as Gtk.Widget
    @param callback as function
    """
    child = widget.get_first_child()
    while child is not None:
        callback(child)
        widget_forall(child, callback)
        child = child.get_next_sibling()


def debug_info():
    """
        Versions and environment for bug reports (About > Troubleshooting)
        @return str
    """
    import platform
    from gi.repository import Adw, WebKit
    from eolie.define import App, PROFILE
    distro = ""
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    distro = line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    lines = [
        "Eolie %s" % App().version,
        "Profile: %s" % PROFILE,
        "OS: %s" % (distro or platform.platform()),
        "Session: %s" % (GLib.getenv("XDG_SESSION_TYPE") or "unknown"),
        "Desktop: %s" % (GLib.getenv("XDG_CURRENT_DESKTOP") or "unknown"),
        "GTK %d.%d.%d" % (Gtk.get_major_version(), Gtk.get_minor_version(),
                          Gtk.get_micro_version()),
        "libadwaita %d.%d.%d" % (Adw.get_major_version(),
                                 Adw.get_minor_version(),
                                 Adw.get_micro_version()),
        "WebKitGTK %d.%d.%d" % (WebKit.get_major_version(),
                                WebKit.get_minor_version(),
                                WebKit.get_micro_version()),
        "Python %s" % platform.python_version(),
        "PyGObject %s" % ".".join(str(v) for v in gi.version_info),
    ]
    return "\n".join(lines) + "\n"


def ask_confirmation(window, heading, confirm_label, callback, *args):
    """
        Ask before doing something that loses data (GTK3 used a Gtk.Dialog
        from QuitDialog.ui); callback(*args) runs only if the user agrees
        @param window as Gtk.Window
        @param heading as str
        @param confirm_label as str
        @param callback as function
    """
    from gi.repository import Adw
    from gettext import gettext as _
    dialog = Adw.AlertDialog.new(heading, None)
    dialog.add_response("cancel", _("_Cancel"))
    dialog.add_response("confirm", confirm_label)
    dialog.set_response_appearance("confirm",
                                   Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.connect("response",
                   lambda d, response: callback(*args)
                   if response == "confirm" else None)
    dialog.present(window)
    return dialog
