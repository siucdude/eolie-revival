#!/usr/bin/env python3
# WebKitGTK 6.0 / GTK 4: gtk-xft-dpi of 0 or -1 makes the zoom level NaN.
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import GLib, Gtk, WebKit

Gtk.init()
settings = Gtk.Settings.get_default()
view = WebKit.WebView()
window = Gtk.Window(child=view)
window.present()


def wait(ms):
    done = []
    GLib.timeout_add(ms, lambda: done.append(1) and False)
    while not done:
        GLib.MainContext.default().iteration(True)


def snapshot():
    out = []

    def ready(view, result):
        try:
            texture = view.get_snapshot_finish(result)
            out.append("%dx%d" % (texture.get_width(), texture.get_height()))
        except GLib.Error as error:
            out.append(error.message)
    view.get_snapshot(WebKit.SnapshotRegion.FULL_DOCUMENT,
                      WebKit.SnapshotOptions.NONE, None, ready)
    while not out:
        GLib.MainContext.default().iteration(True)
    return out[0]


def report(label):
    print("%-34s zoom %-5s full-document snapshot %s" % (
        label, view.get_zoom_level(), snapshot()))


print("WebKitGTK %d.%d.%d, GTK %d.%d.%d" % (
    WebKit.get_major_version(), WebKit.get_minor_version(),
    WebKit.get_micro_version(), Gtk.get_major_version(),
    Gtk.get_minor_version(), Gtk.get_micro_version()))
view.load_html("<body style='height: 2000px'>x</body>", None)
wait(1500)
report("start")
for dpi in (0, -1):
    settings.set_property("gtk-xft-dpi", dpi)
    wait(300)
    report("gtk-xft-dpi = %d" % dpi)
    view.set_zoom_level(1.0)
    wait(300)
    report("  after set_zoom_level(1.0)")
    settings.set_property("gtk-xft-dpi", 96 * 1024)
    wait(300)
    report("gtk-xft-dpi = 98304 again")
    view.set_zoom_level(1.0)
    wait(300)
    report("  after set_zoom_level(1.0)")
