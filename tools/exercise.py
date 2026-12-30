#!/usr/bin/env python3
"""
Drive the real Eolie app through its features and report what breaks.

    python3 tools/exercise.py            # all scenarios
    python3 tools/exercise.py favicon    # only scenarios whose name contains "favicon"
    python3 tools/exercise.py =tabs      # only the scenario named "tabs"
    python3 tools/exercise.py --headless # inside a private headless mutter:
                                         # real keyboard scenarios run too,
                                         # and nothing shows on your screen

Isolation: runs with a throwaway XDG home (profile, cookies, history, downloads)
and in-memory GSettings, under its own application id. It never touches
~/.local/share/eolie or your real settings. Pages come from a local HTTP
server, so no internet is needed.

Exit code is 0 only if every scenario passes AND no Python exception or
Eolie ERROR log line was seen. GTK/WebKit warnings print to stderr: read them.
"""

import faulthandler
import json
import os
from urllib.parse import urlparse
import sys
import re
import shutil
import subprocess
import tempfile

# --headless: rerun inside a private session bus + headless mutter. Its
# RemoteDesktop interface sends real key presses (see keys()), which travel
# through GTK like a user's: emitting "key-pressed" on a controller skips
# the widgets that see the key first (Gtk.Text handles Enter itself).
if "--headless" in sys.argv:
    args = [a for a in sys.argv[1:] if a != "--headless"]
    os.environ["EXERCISE_HEADLESS"] = "1"
    os.execvp("dbus-run-session", [
        "dbus-run-session", "--", "mutter", "--headless", "--wayland",
        "--no-x11", "--virtual-monitor", "1280x800", "--",
        sys.executable, os.path.abspath(__file__)] + args)

# Hang guard: on timeout, dump every thread's Python stack and exit.
faulthandler.dump_traceback_later(
    int(os.environ.get("EXERCISE_TIMEOUT", "180")), exit=True)

# --- isolation: must happen before GLib reads XDG dirs -----------------------
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eolie-exercise-")
for var in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
    os.environ[var] = os.path.join(TMP, var.lower())
    os.makedirs(os.environ[var])
os.environ["GSETTINGS_BACKEND"] = "memory"
DOWNLOAD_DIR = os.path.join(TMP, "downloads")
os.makedirs(DOWNLOAD_DIR)

sys.path.insert(0, ROOT)
import run_local  # noqa: E402  (sets schema/data env, compiles schemas)

import http.server  # noqa: E402
import logging  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402

import gi  # noqa: E402
gi.require_version("WebKit", "6.0")
from gi.repository import GLib, Gio, WebKit  # noqa: E402
import collections  # noqa: E402

# Count idle/timeout callback runs per function: a callback that returns a
# truthy value is re-run forever by GLib (busy loop). Patched before eolie
# imports GLib.idle_add.
CALLBACK_RUNS = collections.Counter()


def _counting(orig):
    def add(*args, **kwargs):
        args = list(args)
        idx = next(i for i, a in enumerate(args) if callable(a))
        func = args[idx]
        name = getattr(func, "__qualname__", None) or repr(func)

        def counted(*a):
            CALLBACK_RUNS[name] += 1
            return func(*a)
        args[idx] = counted
        return orig(*args, **kwargs)
    return add


GLib.idle_add = _counting(GLib.idle_add)
GLib.timeout_add = _counting(GLib.timeout_add)

# Never open real apps from tests: record what would have been launched.
# Local files must go through FileLauncher. UriLauncher uses the OpenURI
# portal, which refuses the file scheme, so a download never opened.
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Adw, GObject, Graphene  # noqa: E402
LAUNCHED = []
FILE_LAUNCHED = []
Gtk.UriLauncher.launch = lambda self, parent, cancellable, callback, *a: \
    LAUNCHED.append(self.get_uri())
Gtk.FileLauncher.launch = lambda self, parent, cancellable, callback, *a: \
    FILE_LAUNCHED.append(self.get_file().get_uri()
                         if self.get_file() is not None else None)

from eolie.application import Application  # noqa: E402
from eolie.define import App, EOLIE_DATA_PATH, LoadingType  # noqa: E402

# --- local test site ---------------------------------------------------------
SITE = os.path.join(TMP, "site")
os.makedirs(SITE)
ICON = os.path.join(SITE, "icon.png")


def build_site():
    import cairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 32)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(0.9, 0.2, 0.2)
    ctx.paint()
    surface.write_to_png(ICON)
    page = ("<html><head><title>%s</title>"
            "<link rel='icon' type='image/png' href='/icon.png'></head>"
            "<body><h1>%s</h1><p>Eolie exercise page.</p></body></html>")
    for name in ("index", "page2", "page3"):
        with open(os.path.join(SITE, name + ".html"), "w") as f:
            f.write(page % (name, name))
    with open(os.path.join(SITE, "file.bin"), "wb") as f:
        f.write(os.urandom(64 * 1024))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)

    def end_headers(self):
        if self.path.endswith(".bin"):
            self.send_header("Content-Disposition",
                             "attachment; filename=file.bin")
        if self.path.startswith("/strict"):
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'")
        self.send_header("Set-Cookie", "exercise=1; Path=/; Max-Age=3600")
        super().end_headers()

    def log_message(self, *args):
        pass

    def do_GET(self):
        # A normal file finishes before a scenario can see download
        # progress. This one keeps sending so the bar stays up.
        if self.path.split("?", 1)[0] != "/slow.bin":
            return super().do_GET()
        length = 2 * 1024 * 1024
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Disposition",
                         "attachment; filename=slow.bin")
        self.send_header("Cache-Control", "no-store")
        http.server.SimpleHTTPRequestHandler.end_headers(self)
        chunk = b"x" * 8192
        sent = 0
        while sent < length:
            try:
                self.wfile.write(chunk)
                self.wfile.flush()
            except Exception:
                return
            sent += len(chunk)
            time.sleep(0.03)


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # The browser hung up (cancelled download, closed page): not a bug
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


build_site()
# A fixed port makes pictures of the address bar comparable
PORT = int(os.environ.get("EXERCISE_PORT", "0"))
SERVER = Server(("127.0.0.1", PORT), Handler)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % SERVER.server_address[1]

# --- failure capture ---------------------------------------------------------
PROBLEMS = []


def excepthook(etype, evalue, etb):
    text = "".join(traceback.format_exception(etype, evalue, etb))
    PROBLEMS.append("EXCEPTION " + text.strip().splitlines()[-1])
    sys.stderr.write(text)


sys.excepthook = excepthook


class ErrorCollector(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.ERROR:
            PROBLEMS.append("LOG " + record.getMessage())


logging.getLogger("org.gnome.Eolie").addHandler(ErrorCollector())


# --- helpers -----------------------------------------------------------------
def wait_for(predicate, timeout=10.0):
    """Spin the main loop until predicate() is truthy or timeout."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = predicate()
        except Exception:
            value = None
        if value:
            return value
        # Bounded: a source that is always ready (busy idle loop) must not
        # starve the timeout check.
        for _ in range(200):
            if not ctx.pending():
                break
            ctx.iteration(False)
        time.sleep(0.01)
    return None


def window():
    return App().active_window


def current():
    return window().container.webview


def webviews():
    return list(window().container.webviews)


def load(uri):
    # Wait for this load's FINISHED (and Eolie's idle focus grab after it):
    # with the same URI already shown, "not loading" was true before the
    # load even started, and the late focus grab hit the next steps.
    # Only a FINISHED after this load's COMMITTED counts: a previous load
    # that failed (example.invalid) reports FINISHED once cancelled, while
    # the page's URI is still the old one, which can be this one. (STARTED
    # can carry an empty URI in a new tab; COMMITTED has the page's.)
    events = []
    webview = current()
    handler = webview.connect(
        "load-changed",
        lambda w, event: events.append((event, w.get_uri())))

    def finished():
        starts = [i for i, (event, at) in enumerate(events)
                  if event == WebKit.LoadEvent.COMMITTED and at == uri]
        return starts and any(event == WebKit.LoadEvent.FINISHED
                              for event, at in events[starts[0] + 1:]) and \
            current().get_uri() == uri
    window().container.load_uri(uri)
    ok = wait_for(finished, 15)
    webview.disconnect(handler)
    wait_for(lambda: False, 0.1)
    return ok


class Fail(Exception):
    pass


class Skip(Exception):
    pass


_REMOTE = []


def keys(*items):
    """
        Press keys for real, as a keyboard does (needs --headless)
        @param items as str (characters to type), int (keyval) or
               tuple of keyvals (held together, e.g. (Control_L, Return))
    """
    if not _REMOTE:
        if not os.environ.get("EXERCISE_HEADLESS"):
            raise Skip("real keyboard: run with --headless")
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        path = bus.call_sync(
            "org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop",
            "org.gnome.Mutter.RemoteDesktop", "CreateSession", None,
            GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, 5000,
            None).unpack()[0]
        _REMOTE.extend([bus, path])
        _remote("Start")
        # the first key of a fresh session is dropped (keymap setup)
        _remote("NotifyKeyboardKeysym", GLib.Variant("(ub)",
                                                     (Gdk.KEY_Shift_L, True)))
        _remote("NotifyKeyboardKeysym", GLib.Variant("(ub)",
                                                     (Gdk.KEY_Shift_L, False)))
        wait_for(lambda: False, 0.2)
    for item in items:
        if isinstance(item, str):
            groups = [(Gdk.unicode_to_keyval(ord(c)),) for c in item]
        elif isinstance(item, int):
            groups = [(item,)]
        else:
            groups = [tuple(item)]
        for group in groups:
            for keyval in group:
                _remote("NotifyKeyboardKeysym",
                        GLib.Variant("(ub)", (keyval, True)))
            for keyval in reversed(group):
                _remote("NotifyKeyboardKeysym",
                        GLib.Variant("(ub)", (keyval, False)))
            wait_for(lambda: False, 0.03)
    wait_for(lambda: False, 0.2)


def _remote(method, args=None):
    bus, path = _REMOTE
    bus.call_sync("org.gnome.Mutter.RemoteDesktop", path,
                  "org.gnome.Mutter.RemoteDesktop.Session", method, args,
                  None, Gio.DBusCallFlags.NONE, 5000, None)


# button -> evdev code: left, middle, right
_POINTER = []
_POINTER_BUTTONS = {1: 272, 2: 274, 3: 273}


def _dbus(dest, path, iface, method, args, reply):
    bus = _POINTER[0]
    return bus.call_sync(dest, path, iface, method, args, reply,
                         Gio.DBusCallFlags.NONE, 5000, None)


def _pointer(method, args=None):
    _dbus("org.gnome.Mutter.RemoteDesktop", _POINTER[1],
          "org.gnome.Mutter.RemoteDesktop.Session", method, args, None)


def _pointer_session():
    """RemoteDesktop plus a ScreenCast stream, so pointer events land."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    rd_path = bus.call_sync(
        "org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop",
        "org.gnome.Mutter.RemoteDesktop", "CreateSession", None,
        GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, 5000,
        None).unpack()[0]
    _POINTER.extend([bus, rd_path, None])
    session_id = _dbus(
        "org.gnome.Mutter.RemoteDesktop", rd_path,
        "org.freedesktop.DBus.Properties", "Get",
        GLib.Variant("(ss)", ("org.gnome.Mutter.RemoteDesktop.Session",
                              "SessionId")),
        GLib.VariantType("(v)")).unpack()[0]
    if isinstance(session_id, GLib.Variant):
        session_id = session_id.unpack()
    sc_path = _dbus(
        "org.gnome.Mutter.ScreenCast", "/org/gnome/Mutter/ScreenCast",
        "org.gnome.Mutter.ScreenCast", "CreateSession",
        GLib.Variant("(a{sv})",
                     ({"remote-desktop-session-id":
                       GLib.Variant("s", session_id)},)),
        GLib.VariantType("(o)")).unpack()[0]
    stream = _dbus(
        "org.gnome.Mutter.ScreenCast", sc_path,
        "org.gnome.Mutter.ScreenCast.Session", "RecordMonitor",
        GLib.Variant("(sa{sv})", ("Meta-0", {})),
        GLib.VariantType("(o)")).unpack()[0]
    _POINTER[2] = stream
    _dbus("org.gnome.Mutter.RemoteDesktop", rd_path,
          "org.gnome.Mutter.RemoteDesktop.Session", "Start", None, None)
    window().maximize()
    wait_for(lambda: False, 1)
    # The first event of a new session is dropped.
    _pointer("NotifyPointerMotionAbsolute",
             GLib.Variant("(sdd)", (stream, 1279.0, 799.0)))
    _pointer("NotifyPointerButton", GLib.Variant("(ib)", (272, True)))
    _pointer("NotifyPointerButton", GLib.Variant("(ib)", (272, False)))
    wait_for(lambda: False, 1)


def click(widget, button=1):
    """
        Click the centre of a main-window widget with a real pointer
        @param widget as Gtk.Widget
        @param button as int (1 left, 2 middle, 3 right)
    """
    if not os.environ.get("EXERCISE_HEADLESS"):
        raise Skip("real pointer: run with --headless")
    if not _POINTER:
        _pointer_session()
    ok, rect = widget.compute_bounds(widget.get_root())
    check(ok, "widget has no bounds")
    x = rect.get_x() + rect.get_width() / 2
    y = rect.get_y() + rect.get_height() / 2
    stream = _POINTER[2]
    code = _POINTER_BUTTONS[button]
    _pointer("NotifyPointerMotionAbsolute",
             GLib.Variant("(sdd)", (stream, float(x), float(y))))
    _pointer("NotifyPointerButton", GLib.Variant("(ib)", (code, True)))
    _pointer("NotifyPointerButton", GLib.Variant("(ib)", (code, False)))
    wait_for(lambda: False, 0.5)


def check(cond, msg):
    if not cond:
        raise Fail(msg)


def key_controller(widget):
    """The key controller on widget, or None."""
    controllers = widget.observe_controllers()
    for index in range(controllers.get_n_items()):
        controller = controllers.get_item(index)
        if isinstance(controller, Gtk.EventControllerKey):
            return controller
    return None


def read_clipboard():
    """Clipboard text, or '' when it is empty or not text."""
    box = {}
    clipboard = Gdk.Display.get_default().get_clipboard()

    def done(source, result):
        try:
            box["text"] = source.read_text_finish(result) or ""
        except Exception:
            box["text"] = ""
    clipboard.read_text_async(None, done)
    wait_for(lambda: "text" in box, 3)
    return box.get("text", "")


def set_clipboard(text):
    """Replace the clipboard and wait until it reads back."""
    value = GObject.Value()
    value.init(GObject.TYPE_STRING)
    value.set_string(text)
    Gdk.Display.get_default().get_clipboard().set(value)
    return wait_for(lambda: read_clipboard() == text, 3)


def press_key(widget, keyval, state=0):
    controller = key_controller(widget)
    check(controller is not None, "%s has no key controller" %
          type(widget).__name__)
    controller.emit("key-pressed", keyval, 0, state)


def tab_is_empty(webview=None):
    """A new tab still showing the start page, and nothing else."""
    webview = webview or current()
    uri = (webview.uri or "").rstrip("/")
    start = (App().start_page or "").rstrip("/")
    scheme = urlparse(uri).scheme if uri else ""
    return (not uri) or scheme in ("populars", "about") or uri == start


# --- scenarios ---------------------------------------------------------------
def shot(widget, name):
    """Save widget as PNG in $EXERCISE_SHOTS (for looking at layout)"""
    folder = os.environ.get("EXERCISE_SHOTS")
    if not folder or not widget.get_mapped():
        return None
    width, height = widget.get_width(), widget.get_height()
    paintable = Gtk.WidgetPaintable.new(widget)

    def draw():
        # Nothing to take until the widget's next frame is drawn
        widget.queue_draw()
        snapshot = Gtk.Snapshot.new()
        paintable.snapshot(snapshot, width, height)
        return snapshot.to_node()
    node = wait_for(draw, 2)
    if node is None:
        return None
    texture = widget.get_native().get_renderer().render_texture(node, None)
    path = os.path.join(folder, name + ".png")
    texture.save_to_png(path)
    return path


def s_link_label():
    # The address shown while the mouse is over a link. GTK4 widgets start
    # visible and fill their parent: empty, it covered the page's top 18 px
    # until the mouse first moved over the page.
    from eolie.widget_uri_label import UriLabelWidget
    label = UriLabelWidget()
    check(not label.get_visible(), "an empty link label is showing")
    label.set_text("https://link-label.example/")
    label.show()
    check(label.get_visible() and label.get_valign() == Gtk.Align.END,
          "the link label is not at the bottom")


def s_bookmark_library_line():
    # The line above the tags: only with tags, and a line, not a grey box
    from eolie.dialog_bookmarks import BookmarksDialog

    def lines(dialog):
        return [w for w in walk_widgets(dialog.sidebar)
                if isinstance(w, Gtk.Separator)]

    added = App().bookmarks.add("Line", "https://line.example/", None, [])
    tag = None
    try:
        dialog = BookmarksDialog(window())
        check(bool(lines(dialog)) == bool(App().bookmarks.get_all_tags()),
              "a line without tags, or tags without a line")
        tag = App().bookmarks.add_tag("LineTag")
        dialog.reload()
        found = lines(dialog)
        check(len(found) == 1, "%s lines above the tags" % len(found))
        check(found[0].get_valign() == Gtk.Align.CENTER,
              "the line fills its row, a grey box")
    finally:
        App().bookmarks.remove(added)
        if tag is not None:
            App().bookmarks.del_tag("LineTag")


def s_uribar_layout():
    # Idle, the address is a row: lock, the URI, then the end buttons.
    # A long URI ellipsizes in its own button and must not run under the
    # icons. The Gtk.Entry is uncovered only while it is focused, and
    # focusing it (Ctrl+L) does not open the suggestions popover.
    long = BASE + "/index.html?" + "q=" * 80
    load(long)
    uri_entry = window().toolbar.title.entry

    def entry_paint():
        # The Gtk.Entry stays mapped under the row. Its placeholder and
        # lock must not paint there, or they show through the URI.
        entry = uri_entry.widget
        return (entry.get_placeholder_text() or "",
                entry.get_icon_name(Gtk.EntryIconPosition.PRIMARY) or "")

    check(not uri_entry.editing, "the entry is showing before it is focused")
    label = uri_entry.placeholder
    check(label.get_text() == long, "idle bar shows %r" % label.get_text())
    paint = entry_paint()
    check(paint == ("", ""),
          "idle entry paints %r under the address" % (paint,))
    button = uri_entry.location_button
    icons = uri_entry._UriEntry__icons
    lock = uri_entry.lock_button
    check(wait_for(lambda: button.get_width() > 20 and icons.get_width() > 1,
                   3), "address row has no size")
    shot(window().toolbar.headerbar, "uribar")
    ok, label_end = label.compute_point(uri_entry, Graphene.Point().init(
        label.get_width(), 0))
    ok2, icons_start = icons.compute_point(uri_entry, Graphene.Point().init(
        0, 0))
    check(ok and ok2, "could not map the URI label and the icons")
    check(label_end.x <= icons_start.x + 1,
          "URI label (ends at %d) runs under the icons (start at %d)"
          % (label_end.x, icons_start.x))
    ok, lock_end = lock.compute_point(uri_entry, Graphene.Point().init(
        lock.get_width(), 0))
    ok2, label_at = label.compute_point(uri_entry, Graphene.Point().init(0, 0))
    check(ok and ok2 and label_at.x >= lock_end.x - 1,
          "URI label starts at %d, lock ends at %d" % (label_at.x, lock_end.x))
    uri_entry.focus()
    entry = uri_entry.widget
    check(not uri_entry.popover.get_visible(), "focus opened the popover")
    check(uri_entry.editing and entry.get_text() == long,
          "editing shows %r" % entry.get_text())
    from gettext import gettext as _
    prompt, icon = entry_paint()
    check(prompt == _("Search or enter address"),
          "focused entry placeholder is %r" % prompt)
    check(icon == lock.get_icon_name(),
          "focused entry icon %r, lock is %r" % (icon, lock.get_icon_name()))
    controller = [c for c in [entry.observe_controllers().get_item(i)
                              for i in range(entry.observe_controllers()
                                             .get_n_items())]
                  if isinstance(c, Gtk.EventControllerKey)][0]
    controller.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(wait_for(lambda: not uri_entry.editing, 3),
          "Escape left the entry up")
    check(label.get_text() == long, "URI label lost the address")
    paint = entry_paint()
    check(paint == ("", ""),
          "after Escape the entry paints %r under the address" % (paint,))


def close_dialog(dialog):
    """Close an Adw.Dialog and wait until it is gone: it gives keyboard
    focus back when its close animation ends, which must not land in the
    next scenario"""
    done = []
    dialog.connect("closed", lambda d: done.append(1))
    # libadwaita 1.5 ignores a close in the moment the dialog opens. Left
    # open, it keeps the keyboard from every later scenario.
    wait_for(lambda: False, 0.3)
    dialog.close()
    check(wait_for(lambda: done, 3), "a dialog did not close")
    wait_for(lambda: False, 0.1)


def s_startup():
    check(wait_for(lambda: window() and current(), 20), "no window/webview")


def s_spaces_store():
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from gi.repository import WebKit
    spaces = App().spaces
    check([s.id for s in spaces.spaces] == [DEFAULT_SPACE],
          "fresh profile is not Default only")
    check(spaces.network_session(DEFAULT_SPACE) is
          WebKit.NetworkSession.get_default(),
          "Default does not use the existing login store")
    work = spaces.add("Work", PALETTE[1], "💼")
    session = spaces.network_session(work.id)
    check(session is not WebKit.NetworkSession.get_default() and
          session is spaces.network_session(work.id),
          "Work session not its own / not cached")
    data = json.load(open(os.path.join(EOLIE_DATA_PATH, "spaces.json")))
    check([s["name"] for s in data["spaces"]] == ["Default", "Work"],
          "spaces.json: %s" % data)
    check(spaces.cycle(DEFAULT_SPACE, 1) == work.id and
          spaces.cycle(DEFAULT_SPACE, -1) == work.id,
          "cycle does not wrap")
    folder = os.path.join(EOLIE_DATA_PATH, "spaces", work.id)
    check(os.path.isdir(folder), "Work data folder not created")
    spaces.remove(work.id)
    check(not os.path.exists(folder) and spaces.get(work.id) is None,
          "Work not removed")
    # Corrupt file: start with Default, keep the bad file aside
    path = os.path.join(EOLIE_DATA_PATH, "spaces.json")
    open(path, "w").write("{not json")
    from eolie.spaces import SpacesManager
    fresh = SpacesManager()
    check([s.id for s in fresh.spaces] == [DEFAULT_SPACE] and
          os.path.exists(path + ".bak"),
          "corrupt spaces.json not handled")


def s_spaces_logins():
    # A cookie set in Work is not sent in Default, and the reverse
    from eolie.spaces import DEFAULT_SPACE
    work = App().spaces.add("Work", "#2ec27e")
    try:
        load(BASE + "/index.html")
        _js("document.cookie = 'who=default; path=/'")
        page = window().container.add_webview_for_uri(
            BASE + "/page2.html", LoadingType.FOREGROUND, space=work.id)
        check(page.space == work.id, "page not in Work")
        wait_for(lambda: page.get_uri() and not page.is_loading(), 10)
        cookies = []
        page.evaluate_javascript(
            "document.cookie", -1, None, None, None,
            lambda w, r: cookies.append(
                w.evaluate_javascript_finish(r).to_string()))
        wait_for(lambda: cookies, 3)
        check("who=default" not in cookies[0],
              "Default's cookie leaked into Work: %s" % cookies[0])
        page.new_page(BASE + "/page3.html", LoadingType.BACKGROUND)
        check(page.children and page.children[-1].space == work.id,
              "child page left Work")
    finally:
        for w in list(webviews()):
            if getattr(w, "space", DEFAULT_SPACE) == work.id:
                window().container.close_webview(w)
        App().spaces.remove(work.id)


def s_spaces_old_session():
    # A session saved before spaces existed, and a page whose space was
    # deleted, both come back in Default
    import pickle
    from eolie.spaces import DEFAULT_SPACE
    from eolie.window_state import WindowStateStruct
    from eolie.webview_state import WebViewStateStruct
    load(BASE + "/index.html")
    blob = current().get_session_state().serialize().get_data()
    before = set(App().windows)

    def view(uri, space=None):
        state = WebViewStateStruct()
        state.uri = uri
        state.title = uri
        state.session = blob
        if space is None:
            del state.space
        else:
            state.space = space
        return state

    saved = WindowStateStruct()
    saved.webview_states = [view(BASE + "/page2.html"),
                            view(BASE + "/page3.html", "gone")]
    path = os.path.join(EOLIE_DATA_PATH, "session_states.bin")
    with open(path, "wb") as handle:
        pickle.dump([saved], handle)
    try:
        # A saved file is opened only while Restore session is on.
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        App()._Application__restore_state()
        opened = wait_for(lambda: [w for w in App().windows
                                   if w not in before], 5)
        check(opened, "old session did not open a window")

        def pages_of(windows):
            found = []
            for restored in windows:
                found.extend(restored.container.webviews)
            return found

        # Let the restored pages finish, including the snapshot taken on
        # load, before the window is destroyed. A snapshot that completes
        # after destroy is logged as an error and fails the suite.
        check(wait_for(lambda: (pages := pages_of(opened)) and
                       all(not p.is_loading() for p in pages), 10),
              "restored pages did not finish loading")
        wait_for(lambda: False, 0.5)
        pages = pages_of([w for w in App().windows if w not in before])
        check(pages and all(p.space == DEFAULT_SPACE for p in pages),
              "old session not restored into Default: %s" %
              [(getattr(p, "uri", None), getattr(p, "space", None))
               for p in pages])
    finally:
        App().settings.reset("remember-session")
        for restored in list(App().windows):
            if restored not in before:
                restored.destroy()
        wait_for(lambda: all(w in before for w in App().windows), 3)
        if os.path.exists(path):
            os.remove(path)


def s_spaces_restore():
    # A window saved on Work, with an older Default page first in the
    # stack, comes back showing Work: the page, the badge and the menu.
    # A pin opens in the window that is already on that space.
    import pickle
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from eolie.utils import get_safe_netloc
    from eolie.widget_space_badge import SpaceBadge
    from eolie.window_state import WindowStateStruct
    from eolie.webview_state import WebViewStateStruct
    load(BASE + "/index.html")
    blob = current().get_session_state().serialize().get_data()
    first = window()
    before = set(App().windows)
    work = App().spaces.add("Work", PALETTE[1], "💼")
    pin_uri = "https://pins.example/"
    host = get_safe_netloc(pin_uri)
    path = os.path.join(EOLIE_DATA_PATH, "session_states.bin")

    def view(uri, space, atime):
        state = WebViewStateStruct()
        state.uri = uri
        state.title = uri
        state.atime = atime
        state.session = blob
        state.space = space
        return state

    saved = WindowStateStruct()
    saved.space = work.id
    saved.webview_states = [view(BASE + "/index.html", DEFAULT_SPACE, 1),
                            view(BASE + "/page2.html", work.id, 2)]
    second = None
    try:
        with open(path, "wb") as handle:
            pickle.dump([saved], handle)
        # A saved file is opened only while Restore session is on.
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        App()._Application__restore_state()
        opened = wait_for(lambda: [w for w in App().windows
                                   if w not in before], 5)
        check(opened, "saved window did not open")
        restored = opened[0]

        def ready():
            page = restored.container.webview
            return page is not None and page.space == work.id and \
                not page.is_loading()

        check(wait_for(ready, 10),
              "restored window is not showing Work (visible %s, space %s)" %
              (getattr(restored.container.webview, "uri", None),
               getattr(restored.container.webview, "space", None)))
        badges = [w for w in walk_widgets(restored)
                  if isinstance(w, SpaceBadge)]
        check(badges and badges[0]._SpaceBadge__label.get_text() == "💼",
              "restored badge is %r" %
              (badges[0]._SpaceBadge__label.get_text() if badges else None))
        state = restored.lookup_action("space").get_state()
        check(state is not None and state.get_string() == work.id,
              "restored menu state is %s" % state)
        # Pins follow the window that is already on that space.
        second = App().get_new_window()
        second.set_space(work.id)
        App().websettings.set_pinned(pin_uri, work.id, True)
        App().websettings.set_pinned(pin_uri, DEFAULT_SPACE, True)
        App().open_pins(App()._Application__window_for_pin)

        def pinned_in(win, space_id):
            return [p for p in win.container.webviews
                    if p.space == space_id and host in (p.uri or "")]

        def any_pinned(space_id, wins):
            return any(pinned_in(win, space_id) for win in wins)

        work_windows = [w for w in App().windows if w.space == work.id]
        check(wait_for(lambda: any_pinned(work.id, work_windows), 8),
              "Work pin did not open in a Work window")
        check(not pinned_in(first, work.id),
              "Work pin opened in the Default window")
        check(wait_for(lambda: pinned_in(first, DEFAULT_SPACE), 8),
              "Default pin did not open in the Default window")
        check(not any_pinned(DEFAULT_SPACE, work_windows),
              "Default pin opened in a Work window")
    finally:
        App().settings.reset("remember-session")
        App().websettings.set_pinned(pin_uri, work.id, False)
        App().websettings.set_pinned(pin_uri, DEFAULT_SPACE, False)
        for restored in list(App().windows):
            if restored not in before and restored is not second:
                for page in list(restored.container.webviews):
                    wait_for(lambda page=page: not page.is_loading(), 8)
                wait_for(lambda: False, 0.5)
                restored.destroy()
        if second is not None and second in App().windows:
            for page in list(second.container.webviews):
                wait_for(lambda page=page: not page.is_loading(), 8)
            wait_for(lambda: False, 0.5)
            second.destroy()
        wait_for(lambda: False, 0.5)
        for page in list(first.container.webviews):
            if host in (page.uri or ""):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(first.container.webviews):
                    first.container.close_webview(page)
        if App().spaces.get(work.id) is not None:
            App().spaces.remove(work.id)
        if os.path.exists(path):
            os.remove(path)
        first.present()


def s_session_crash():
    # Restore session used to write session_states.bin only from quit().
    # A kill never gets there. With the setting on, a finished load is
    # on disk without quitting.
    import pickle
    path = os.path.join(EOLIE_DATA_PATH, "session_states.bin")
    if os.path.exists(path):
        os.remove(path)
    App().settings.reset("remember-session")

    def saved_uris():
        if not os.path.exists(path):
            return []
        with open(path, "rb") as handle:
            states = pickle.load(handle)
        return [view.uri for state in states
                for view in getattr(state, "webview_states", [])]

    off = BASE + "/page3.html"
    on = BASE + "/page2.html"
    try:
        check(load(off), "page did not load")
        wait_for(lambda: False, 1.5)
        check(off not in saved_uris(),
              "session was written while Restore session is off")
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        check(load(on), "page did not load with Restore session on")
        check(wait_for(lambda: on in saved_uris(), 5),
              "open page was not saved without quitting: %s" % saved_uris())
    finally:
        App().settings.reset("remember-session")
        if os.path.exists(path):
            os.remove(path)


def s_spaces_switch():
    # One window shows one space: the sidebar, the count and Ctrl+Tab
    # stay inside it, and closing its last page does not close the window
    from eolie.spaces import DEFAULT_SPACE
    load(BASE + "/index.html")
    work = App().spaces.add("Work", "#2ec27e")
    try:
        window().set_space(work.id)

        def work_pages():
            pages = list(window().container.space_webviews)
            if pages and all(p.space == work.id for p in pages):
                return pages
            return None

        pages = wait_for(work_pages, 5)
        check(pages is not None and len(pages) == 1,
              "Work did not open one start page")
        # Other spaces stay in the listbox, hidden. What is on screen is Work.
        check(wait_for(lambda: (
            visible := [r for r in sidebar_rows() if r.get_visible()]) and
            all(r.webviews and r.webviews[0].space == work.id
                for r in visible), 5),
              "sidebar is not only Work")
        check(window().toolbar.actions.count_label.get_text() == "1",
              "count is not 1")
        window().container.add_webview_for_uri(BASE + "/page2.html",
                                               LoadingType.FOREGROUND)
        start = [p for p in window().container.space_webviews
                 if not (p.get_uri() or "").endswith("page2.html")]
        check(start, "Work start page missing")
        window().container.close_webview(start[0])
        check(wait_for(lambda: len(window().container.space_webviews) == 1 and
                       (current().get_uri() or "").endswith("page2.html"), 5),
              "Work is not just page2")
        keys((Gdk.KEY_Control_L, Gdk.KEY_Alt_L, Gdk.KEY_Page_Down))
        check(window().space == DEFAULT_SPACE,
              "Ctrl+Alt+Page Down did not leave Work (space %s)" %
              window().space)
        check((current().get_uri() or "").endswith("index.html"),
              "Default did not show index.html (%s)" % current().get_uri())
        for _ in range(4):
            keys((Gdk.KEY_Control_L, Gdk.KEY_Tab))
            check(current().space == DEFAULT_SPACE,
                  "Ctrl+Tab showed a %s page" % current().space)
        # Closing the last page of this space keeps the window here
        window().set_space(work.id)
        only = list(window().container.space_webviews)
        check(len(only) == 1, "Work should have one page before close")
        window().container.close_webview(only[0])
        check(window() in App().windows and window().space == work.id,
              "closing Work's last page left the space")
        check(wait_for(lambda: len(window().container.space_webviews) == 1 and
                       window().container.space_webviews[0].space == work.id,
                       5),
              "Work did not get a new start page")
        # A private page counts in its space only
        window().container.add_webview_for_uri(
            BASE + "/page3.html", LoadingType.FOREGROUND, True)
        check(wait_for(lambda: window().toolbar.actions.count_label.get_text()
                       == "2", 5),
              "private page not counted in Work")
        window().set_space(DEFAULT_SPACE)
        check(all(not p.is_ephemeral for p in window().container.space_webviews),
              "Work's private page is in Default")
        check("2" != window().toolbar.actions.count_label.get_text() or
              len(window().container.space_webviews) != 2,
              "Default count includes Work")
    finally:
        if window() is not None:
            window().set_space(DEFAULT_SPACE)
            for page in list(window().container.webviews):
                if page.space == work.id:
                    window().container.close_webview(page)
        if App().spaces.get(work.id) is not None:
            App().spaces.remove(work.id)


def redraw(win):
    """Show the window again so GTK allocates and paints it.

    GTK 4.22 on this desktop stops framing a window that is already
    showing. A new page stays 0x0, so pick() misses it, until then.
    """
    if win is None:
        return False
    win.set_visible(False)
    hidden = wait_for(lambda: not win.get_mapped(), 2)
    win.present()
    return hidden and wait_for(lambda: win.get_mapped(), 2)


def _page_on_screen(container):
    # The page a person sees: topmost in the middle, whatever the app thinks
    widget = container._stack.pick(container._stack.get_width() / 2,
                                   container._stack.get_height() / 2,
                                   Gtk.PickFlags.DEFAULT)
    pages = container.webviews
    while widget is not None and widget not in pages:
        widget = widget.get_parent()
    return widget


def s_spaces_last_page():
    # A page that has no picture yet for the overview stayed in front after
    # switching space, and pages opened within one second were mixed up
    from eolie.spaces import DEFAULT_SPACE
    from eolie.utils import emit_signal
    container = window().container
    load(BASE + "/index.html")
    home = current()
    work = App().spaces.add("Work", "#2ec27e")
    try:
        window().set_space(work.id)
        for name in ("page2", "page3"):
            last = container.add_webview_for_uri(
                "%s/%s.html" % (BASE, name), LoadingType.FOREGROUND)
        check(redraw(window()), "window did not come back to show the page")
        check(wait_for(lambda: _page_on_screen(container) == last, 5),
              "the new page is not on screen")
        for unused in range(3):
            # As if its picture never comes (a page that keeps loading)
            last._WebViewArtwork__is_snapshot_valid = False
            window().set_space(DEFAULT_SPACE)
            check(current() == home, "Default did not come back to its page")
            check(redraw(window()), "window did not come back to show Default")
            check(wait_for(lambda: _page_on_screen(container) == home, 1),
                  "a Work page still covers Default")
            window().set_space(work.id)
            check(current() == last, "Work did not come back to its last page")
            check(redraw(window()), "window did not come back to show Work")
            check(wait_for(lambda: _page_on_screen(container) == last, 1),
                  "a Default page still covers Work")
        # Its picture arrives late: put away then, not before
        last._WebViewArtwork__is_snapshot_valid = False
        window().set_space(DEFAULT_SPACE)
        check(last.get_visible(), "hidden before it had a picture")
        emit_signal(last, "snapshot-changed", None)
        check(not last.get_visible(), "still drawn after its picture came")
    finally:
        window().set_space(DEFAULT_SPACE)
        for page in list(container.webviews):
            if page.space == work.id:
                container.close_webview(page)
        App().spaces.remove(work.id)


def s_quit_question():
    # Quitting asked once for every page with a text box in use, empty or not.
    # Now once for the window, all its spaces together.
    from eolie.spaces import DEFAULT_SPACE
    with open(os.path.join(SITE, "typed.html"), "w") as f:
        f.write("<title>typed</title><textarea id='t'></textarea>")
    main = window()
    work = App().spaces.add("Work", "#2ec27e")
    opened = []

    def new_window(text, spaces):
        win = App().get_new_window()
        opened.append(win)
        for space in spaces:
            page = win.container.add_webview_for_uri(
                BASE + "/typed.html", LoadingType.FOREGROUND, space=space)
            check(wait_for(lambda: page.get_title() == "typed" and
                           not page.is_loading(), 10), "page not loaded")
            done = []
            page.evaluate_javascript(
                "const t = document.getElementById('t'); t.focus();"
                "t.value = '%s'; 1" % text, -1, None, None, None,
                lambda w, r: done.append(w.evaluate_javascript_finish(r)))
            check(wait_for(lambda: done, 5), "could not type")
        return win

    def alerts(win):
        return [w for w in walk_widgets(win)
                if isinstance(w, Adw.AlertDialog) and w.get_mapped()]

    def gone(win):
        return win not in App().windows
    try:
        win = new_window("", [DEFAULT_SPACE, work.id])
        win.close()
        check(wait_for(lambda: gone(win), 6), "asked about empty text boxes")

        win = new_window("hello", [DEFAULT_SPACE, work.id])
        win.close()
        win.close()
        found = wait_for(lambda: alerts(win), 6)
        check(found, "typed text and no question")
        wait_for(lambda: False, 1)
        check(len(alerts(win)) == 1, "%d questions" % len(alerts(win)))
        body = found[0].get_body()
        check(body.count("typed (") == 2 and "(Work)" in body,
              "the question does not name both pages: %r" % body)
        shot(win, "quit_question")
        _answer(found[0], "cancel")
        check(not gone(win), "Cancel closed the window")

        win.close()
        found = wait_for(lambda: alerts(win), 6)
        check(found, "no question the second time")
        found[0].get_extra_child().set_active(True)
        _answer(found[0], "confirm")
        check(wait_for(lambda: gone(win), 6), "asked again for the next space")
        check(not App().settings.get_boolean("confirm-quit"),
              "Don't ask again was not kept")

        win = new_window("hello", [DEFAULT_SPACE])
        win.close()
        check(wait_for(lambda: gone(win), 6), "asked after Don't ask again")
        check(main in App().windows, "the other window closed too")
    finally:
        App().settings.reset("confirm-quit")
        for win in opened:
            if not gone(win):
                win.destroy()
        App().spaces.remove(work.id)


def _menu_labels(model):
    labels = []
    for i in range(model.get_n_items()):
        value = model.get_item_attribute_value(i, "label")
        if value is not None:
            labels.append(value.get_string())
        for link in ("section", "submenu"):
            child = model.get_item_link(i, link)
            if child is not None:
                labels.extend(_menu_labels(child))
    return labels


def _widget_text(widget):
    return " ".join(child.get_text() for child in walk_widgets(widget)
                    if isinstance(child, Gtk.Label)).strip()


def _hex_rgb(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def _texture_pixels(texture):
    """Each pixel of a texture, as (r, g, b, a)."""
    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = downloader.download_bytes()
    raw = bytes(data.get_data())
    pixels = []
    for y in range(texture.get_height()):
        start = y * stride
        for x in range(texture.get_width()):
            i = start + x * 4
            if i + 3 >= len(raw):
                return None
            pixels.append((raw[i], raw[i + 1], raw[i + 2], raw[i + 3]))
    return pixels


def _paint_watch(widget):
    """Return a function that reads the widget's latest picture.

    Gtk.WidgetPaintable only keeps a picture it copied while it was already
    watching. queue_draw() drops the widget's last picture, and this desktop
    does not paint another frame until the window is shown again, so a
    paintable created after that sees nothing.
    """
    paintable = Gtk.WidgetPaintable.new(widget)

    def pixels():
        width = widget.get_width()
        height = widget.get_height()
        native = widget.get_native()
        if width < 1 or height < 1 or native is None:
            return None
        snapshot = Gtk.Snapshot.new()
        paintable.snapshot(snapshot, width, height)
        node = snapshot.to_node()
        if node is None:
            return None
        texture = native.get_renderer().render_texture(node, None)
        if texture is None or texture.get_width() < 1:
            return None
        return _texture_pixels(texture)

    return pixels


def _near(pixels, rgb, tolerance=40):
    if not pixels:
        return False
    return any(pixel[3] > 180 and
               max(abs(int(pixel[i]) - rgb[i]) for i in range(3)) <= tolerance
               for pixel in pixels)


def _main_color(pixels):
    opaque = [pixel for pixel in pixels or [] if pixel[3] > 180]
    if not opaque:
        return None
    return collections.Counter(opaque).most_common(1)[0][0]


def _space_color_bars(win):
    return [w for w in walk_widgets(win.container.sites_manager)
            if w.has_css_class("space-color-bar")]


def s_space_card():
    # The card shows this space's name, its colour and its own pages.
    # "+" opens a start page here. The header badge stays hidden while
    # the sidebar is on screen, including when fullscreen hides it.
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from eolie.widget_space_badge import SpaceBadge
    from eolie.sites_manager_child import SitesManagerChild
    try:
        from eolie.widget_space_card import SpaceCard
    except ImportError:
        check(False, "no space card")
    first = window()
    manager = first.container.sites_manager
    second = None
    work = None

    def card_of():
        found = [w for w in walk_widgets(manager) if isinstance(w, SpaceCard)]
        check(found, "no space card")
        return found[0]

    def named(card, css):
        found = [w for w in walk_widgets(card) if w.has_css_class(css)]
        check(found, "space card has no %s" % css)
        return found[0]

    def header_badge():
        found = [w for w in walk_widgets(first.toolbar.title)
                 if isinstance(w, SpaceBadge)]
        check(len(found) == 1, "header badges: %d" % len(found))
        return found[0]

    def letter_color(card):
        color = named(card, "space-letter").get_color()
        return color.red, color.green, color.blue, color.alpha

    def is_black(color):
        return (color[0] < 0.15 and color[1] < 0.15 and color[2] < 0.15 and
                color[3] > 0.9)

    def is_white(color):
        return (color[0] > 0.85 and color[1] > 0.85 and color[2] > 0.85 and
                color[3] > 0.9)

    def current_mark():
        for row in walk_widgets(manager):
            if (isinstance(row, SitesManagerChild) and row.get_visible() and
                    row.get_state_flags() & Gtk.StateFlags.VISITED):
                marks = [w for w in walk_widgets(row)
                         if w.has_css_class("site-mark")]
                if marks:
                    return marks[0]
        return None

    try:
        check(first.space == DEFAULT_SPACE, "window is not on Default")

        def allocate_position(position):
            # GTK 4.22 stores the position immediately and applies it on the
            # next allocation. On this desktop the frame clock does not tick
            # again until the window is shown once more, so the column would
            # stay at its old width.
            first.container.set_position(position)
            first.set_visible(False)
            shown = wait_for(lambda: not first.get_mapped(), 2)
            first.present()
            return shown and wait_for(lambda: first.get_mapped(), 2)

        check(allocate_position(220), "window did not come back to allocate")
        check(wait_for(lambda: first.container.get_position() >= 200 and
                       manager.get_width() >= 200, 3),
              "wide sidebar did not open (position %s, width %s, "
              "visible %s, mapped %s, fullscreen %s, window %sx%s)" %
              (first.container.get_position(), manager.get_width(),
               manager.get_visible(), manager.get_mapped(),
               first.is_fullscreen, first.get_width(), first.get_height()))
        card = card_of()
        check(not _space_color_bars(first),
              "the colour bar is still in the sidebar")
        name = named(card, "space-name")
        count = named(card, "space-count")
        square = named(card, "space-square")
        check(wait_for(lambda: name.get_visible() and
                       "Default" in name.get_text() and
                       count.get_visible() and count.get_text().isdigit() and
                       square.get_width() > 0, 3),
              "Default card is name %r visible %s, count %r visible %s" %
              (name.get_text(), name.get_visible(), count.get_text(),
               count.get_visible()))
        own = len(first.container.space_webviews)
        check(int(count.get_text()) == own,
              "count %s is not this space's %s pages" %
              (count.get_text(), own))
        check(manager.has_css_class("space-c0") and
              square.has_css_class("space-c0"),
              "Default is not space-c0 (sidebar %s, square %s)" %
              (manager.get_css_classes(), square.get_css_classes()))
        check(wait_for(lambda: is_black(letter_color(card)), 2),
              "Default's letter is %s, not black" % (letter_color(card),))
        mark = current_mark()
        check(mark is not None, "the current row has no mark")
        blue = _hex_rgb(PALETTE[0])
        # Watch before the window is shown again, or this frame's picture
        # is never copied into the paintable.
        mark_paint = _paint_watch(mark)
        square_paint = _paint_watch(square)
        check(allocate_position(220), "window did not come back to paint")
        painted = wait_for(lambda: _near(mark_paint(), blue), 3)
        check(painted, "Default's mark is %s, not %s" %
              (_main_color(mark_paint()), blue))
        painted = wait_for(lambda: _near(square_paint(), blue), 3)
        check(painted, "Default's square is %s, not %s" %
              (_main_color(square_paint()), blue))

        second = App().get_new_window()
        second.container.add_webview_for_uri(
            App().start_page, LoadingType.FOREGROUND)
        second.container.add_webview_for_uri(
            App().start_page, LoadingType.BACKGROUND)
        check(wait_for(lambda: len(second.container.space_webviews) >= 2, 5),
              "the other window did not open two pages")
        check(int(count.get_text()) == own and
              len(first.container.space_webviews) == own,
              "another window changed this card to %s (this window has %s)" %
              (count.get_text(), len(first.container.space_webviews)))

        before = set(first.container.webviews)
        card.new_page_button.emit("clicked")
        check(wait_for(lambda: len(first.container.space_webviews) == own + 1
                       and count.get_text() == str(own + 1), 5),
              "+ left the count at %s (%s pages)" %
              (count.get_text(), len(first.container.space_webviews)))
        opened = [page for page in first.container.webviews
                  if page not in before]
        check(len(opened) == 1 and opened[0].space == first.space and
              tab_is_empty(opened[0]),
              "+ opened %s" %
              [(page.space, page.uri) for page in opened])

        # c4 is the first colour whose letter is white. c0 to c3 stay black:
        # white on those colours is only 2.2 to 3.8 contrast.
        work = App().spaces.add("Work", PALETTE[4])
        check(not header_badge().get_visible(),
              "badge shows while the sidebar is open")
        first.set_space(work.id)
        check(wait_for(lambda: first.space == work.id and
                       len(first.container.space_webviews) == 1 and
                       count.get_text() == "1" and
                       name.get_visible() and "Work" in name.get_text() and
                       square.has_css_class("space-c4") and
                       manager.has_css_class("space-c4") and
                       not square.has_css_class("space-c0") and
                       not manager.has_css_class("space-c0"), 5),
              "Work card is name %r count %s pages %s classes %s / %s" %
              (name.get_text(), count.get_text(),
               len(first.container.space_webviews),
               square.get_css_classes(), manager.get_css_classes()))
        check(wait_for(lambda: is_white(letter_color(card)), 2),
              "Work's letter is %s, not white" % (letter_color(card),))
        red = _hex_rgb(PALETTE[4])
        mark = wait_for(current_mark, 3)
        check(mark is not None, "Work's current row has no mark")
        mark_paint = _paint_watch(mark)
        square_paint = _paint_watch(square)
        check(allocate_position(220), "window did not come back to paint Work")
        painted = wait_for(lambda: _near(mark_paint(), red), 3)
        check(painted, "Work's mark is %s, not %s" %
              (_main_color(mark_paint()), red))
        painted = wait_for(lambda: _near(square_paint(), red), 3)
        check(painted, "Work's square is %s, not %s" %
              (_main_color(square_paint()), red))

        check(allocate_position(50), "window did not come back to compact")

        def compact():
            button = card.new_page_button
            # Position 50 is stored before the column is allocated that
            # narrow. Reading the square then still sees the wide row.
            if (first.container.get_position() != 50 or
                    manager.get_width() > 70 or name.get_visible() or
                    count.get_visible() or square.get_height() < 1 or
                    button.get_height() < 1 or card.get_width() > 70):
                return None
            ok, square_at = square.compute_point(
                card, Graphene.Point().init(0, 0))
            ok2, button_at = button.compute_point(
                card, Graphene.Point().init(0, 0))
            if not ok or not ok2:
                return None
            if button_at.y + 1 < square_at.y + square.get_height():
                return None
            return square_at, button_at

        placed = wait_for(compact, 3)
        check(placed, "compact card: position %s, sidebar %s, card %sx%s, "
              "name %s, count %s, square %sx%s, plus %sx%s" %
              (first.container.get_position(), manager.get_width(),
               card.get_width(), card.get_height(),
               name.get_visible(), count.get_visible(),
               square.get_width(), square.get_height(),
               card.new_page_button.get_width(),
               card.new_page_button.get_height()))
        square_at, button_at = placed
        button = card.new_page_button
        check(button_at.y + 1 >= square_at.y + square.get_height(),
              "plus (y %s h %s) is not under the square (y %s, h %s); "
              "sidebar %s, card %sx%s" %
              (button_at.y, button.get_height(), square_at.y,
               square.get_height(), manager.get_width(),
               card.get_width(), card.get_height()))
        overlap = (min(square_at.x + square.get_width(),
                       button_at.x + button.get_width()) -
                   max(square_at.x, button_at.x))
        check(overlap > 0, "plus does not sit under the square")
        # The switcher's menu still lists every space. The name on the
        # card itself is the space-name label, and compact hides it.
        check(not name.get_visible() and not count.get_visible(),
              "compact card still shows the name %r" % name.get_text())
        wait_for(lambda: False, 0.3)
        check(first.container.get_position() == 50,
              "the pane grew to %s" % first.container.get_position())

        check(not header_badge().get_visible(),
              "badge shows with the sidebar open and two spaces")
        App().settings.set_boolean("show-sidebar", False)
        check(wait_for(lambda: not manager.get_visible() and
                       header_badge().get_visible(), 3),
              "badge hidden with the sidebar hidden and two spaces")
        App().settings.set_boolean("show-sidebar", True)
        check(wait_for(lambda: manager.get_visible() and
                       not header_badge().get_visible(), 3),
              "badge stayed after the sidebar came back")
        first.fullscreen()
        check(wait_for(lambda: first.is_fullscreen and
                       not manager.get_visible() and
                       header_badge().get_visible(), 5),
              "fullscreen hid the badge (sidebar visible %s, badge %s)" %
              (manager.get_visible(),
               header_badge().get_visible() if first.toolbar is not None
               else None))
        first.unfullscreen()
        check(wait_for(lambda: not first.is_fullscreen and
                       manager.get_visible() and
                       not header_badge().get_visible(), 5),
              "leaving fullscreen left the badge showing")
        pages = list(first.container.webviews) + list(
            second.container.webviews)
        check(wait_for(lambda: all(not page.is_loading() for page in pages),
                       10),
              "pages were still loading")
        wait_for(lambda: False, 0.4)
        App().spaces.remove(work.id)
        work = None
        check(first.space == DEFAULT_SPACE, "deleting Work left the window")
        App().settings.set_boolean("show-sidebar", False)
        check(wait_for(lambda: not manager.get_visible() and
                       not header_badge().get_visible(), 3),
              "badge shows with one space while the sidebar is hidden")
    finally:
        if first is not None and first.is_fullscreen:
            first.unfullscreen()
            wait_for(lambda: not first.is_fullscreen, 3)
        App().settings.reset("show-sidebar")
        App().settings.reset("sidebar-position")
        if second is not None and second in App().windows:
            pending = list(second.container.webviews)
            wait_for(lambda: all(not page.is_loading() for page in pending),
                     8)
            wait_for(lambda: False, 0.4)
            second.destroy()
            wait_for(lambda: second not in App().windows, 3)
        if work is not None and App().spaces.get(work.id) is not None:
            App().spaces.remove(work.id)
        if first is not None:
            first.container.set_position(50)
            first.present()


def s_spaces_ui():
    # Switcher, header-bar badge and the space dialog. The colour bar is
    # gone. The badge stays hidden while the sidebar is on screen.
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from eolie.widget_space_badge import SpaceBadge
    from eolie.widget_space_switcher import SpaceSwitcher
    from eolie.dialog_space import SpaceDialog
    first = window()

    def badge_of(win):
        found = [w for w in walk_widgets(win) if isinstance(w, SpaceBadge)]
        check(found, "no space badge")
        return found[0]

    def switcher_of(win):
        found = [w for w in walk_widgets(win.container.sites_manager)
                 if isinstance(w, SpaceSwitcher)]
        check(found, "no space switcher")
        return found[0]

    check(not badge_of(first).get_visible(),
          "badge is visible with one space")
    check(not _space_color_bars(first),
          "the colour bar is still in the sidebar")
    switcher = switcher_of(first)
    check(switcher.get_always_show_arrow(),
          "space switcher does not look like a menu")
    tip = switcher.get_tooltip_text() or ""
    check("create a space" in tip,
          "space switcher tooltip does not say how to create one (%r)" % tip)
    work = App().spaces.add("Work", PALETTE[1], "💼")
    try:
        check(not badge_of(first).get_visible(),
              "badge shows while the sidebar is open")
        check(not _space_color_bars(first),
              "the colour bar came back with a second space")
        App().settings.set_boolean("show-sidebar", False)
        check(wait_for(lambda: not first.container.sites_manager.get_visible()
                       and badge_of(first).get_visible(), 5),
              "badge hidden with the sidebar hidden and two spaces")
        App().settings.set_boolean("show-sidebar", True)
        check(wait_for(lambda: first.container.sites_manager.get_visible() and
                       not badge_of(first).get_visible(), 5),
              "badge stayed after the sidebar came back")
        # The window is still on Default, so the badge is Default's letter.
        check(badge_of(first)._SpaceBadge__label.get_text() == "D",
              "badge is not the current space (%r)" %
              badge_of(first)._SpaceBadge__label.get_text())
        switcher = switcher_of(first)
        click(switcher)
        labels = _menu_labels(switcher.get_menu_model())
        for item in ("Default", "Work", "New space…", "Edit space…",
                     "Delete space…"):
            check(item in labels, "switcher menu missing %r (%s)" %
                  (item, labels))
        switcher.popdown()
        first.lookup_action("space").activate(GLib.Variant("s", work.id))
        check(first.space == work.id, "win.space did not switch to Work")
        check(badge_of(first)._SpaceBadge__label.get_text() == "💼",
              "badge did not follow Work (%r)" %
              badge_of(first)._SpaceBadge__label.get_text())
        first.toolbar.title.queue_draw()
        first.container.sites_manager.queue_draw()
        wait_for(lambda: False, 0.3)
        shot(first.toolbar.title, "spaces-header")
        shot(first.container.sites_manager, "spaces-sidebar-narrow")
        # The fresh profile's sidebar is the icon column, so names are hidden
        first.container.sites_manager.show_labels(True)
        dialog = SpaceDialog(first, work)
        dialog.present()
        check(wait_for(lambda: dialog.widget.get_mapped(), 3),
              "space dialog did not open")
        # The sheet opens on a later frame. Closing in this same turn leaves
        # it mapped over the window.
        wait_for(lambda: False, 0.2)
        swatches = [w for w in walk_widgets(dialog.widget)
                    if isinstance(w, Gtk.ToggleButton)]
        check(len(swatches) == len(PALETTE),
              "colour swatches: %d" % len(swatches))
        picked = [b for b in swatches if b.get_active()]
        check(len(picked) == 1 and picked[0].color == work.color,
              "edit dialog did not mark the space colour")
        check(picked[0].get_child() is not None and
              picked[0].get_child().get_visible(),
              "selected colour has no mark")
        check(all(b.get_child() is not None and
                  not b.get_child().get_visible()
                  for b in swatches if not b.get_active()),
              "an unselected colour shows a mark")
        other = next(b for b in swatches if b.color == PALETTE[2])
        other.set_active(True)
        check(other.get_active() and other.get_child().get_visible(),
              "choosing a colour did not mark it")
        check(not picked[0].get_active() and
              not picked[0].get_child().get_visible(),
              "the previous colour stayed marked")
        check(dialog._SpaceDialog__color == PALETTE[2],
              "chosen colour was not stored")
        box = swatches[0].get_parent()
        box.queue_draw()
        wait_for(lambda: False, 0.3)
        shot(box, "space-colors")
        dialog._SpaceDialog__entry.set_text("Job")
        dialog._SpaceDialog__save.emit("clicked")
        check(App().spaces.get(work.id).name == "Job", "space was not renamed")
        check(App().spaces.get(work.id).color == PALETTE[2],
              "saved colour is not the one that was marked")
        check(wait_for(lambda: not dialog.widget.get_mapped(), 2),
              "space dialog stayed open after Save")
        check("Job" in switcher._SpaceSwitcher__label.get_text(),
              "switcher label does not contain Job (%r)" %
              switcher._SpaceSwitcher__label.get_text())
        first.container.sites_manager.queue_draw()
        wait_for(lambda: False, 0.3)
        shot(first.container.sites_manager, "spaces-sidebar-wide")
        # Deleting the space another window is showing returns both to Default
        second = App().get_new_window()
        second.set_space(work.id)
        second.container.add_webview_for_uri(
            BASE + "/page2.html", LoadingType.FOREGROUND)
        # Finish the load, including its snapshot, before the space (and
        # then the window) goes away. A snapshot that completes after the
        # view is gone is logged as an error and fails a later scenario.
        check(wait_for(lambda: second.container.webviews and
                       all(not page.is_loading()
                           for page in second.container.webviews), 10),
              "second window pages did not finish loading")
        wait_for(lambda: False, 0.5)
        App().spaces.remove(work.id)
        check(all(w.space == DEFAULT_SPACE for w in App().windows),
              "a window stayed on the deleted space")
        check(all(page.space != work.id
                  for w in App().windows for page in w.container.webviews),
              "a Work page survived deletion")
        check(all(not badge_of(w).get_visible() for w in App().windows),
              "badge stayed visible with one space")
        second.destroy()
        wait_for(lambda: second not in App().windows, 3)
        first.present()
    finally:
        App().settings.reset("show-sidebar")
        if App().spaces.get(work.id) is not None:
            App().spaces.remove(work.id)
        for extra in list(App().windows):
            if extra is not first and extra.get_mapped():
                pages = list(extra.container.webviews)
                wait_for(lambda pages=pages: all(
                    not page.is_loading() for page in pages), 5)
                wait_for(lambda: False, 0.5)
                extra.destroy()
        if first is not None:
            # show_labels(True) above is wider than the fresh 50 px sidebar
            wide = App().settings.get_value("sidebar-position").get_int32() > 60
            first.container.sites_manager.show_labels(wide)
            first.present()


def _popover_text(win):
    texts = []
    for pop in walk_widgets(win):
        if isinstance(pop, Gtk.Popover):
            for label in walk_widgets(pop):
                if isinstance(label, Gtk.Label) and label.get_text():
                    texts.append(label.get_text())
    return " ".join(texts)


def _dismiss_popovers():
    # Only the move toasts. Unparenting every popover drops the address
    # bar's own popover, and the history calendar then realizes nothing.
    from eolie.popover_message import MessagePopover
    pending = []
    for win in App().windows:
        for pop in walk_widgets(win):
            if isinstance(pop, MessagePopover):
                pending.append(pop)
    for pop in pending:
        pop.popdown()
        if pop.get_parent() is not None:
            pop.unparent()


def s_spaces_move_pin():
    # Move a page into another space, pin a site in two spaces, and keep
    # a page's space when it moves to a window that already has pages.
    from threading import Lock
    import sqlite3
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from eolie.menu_sites import SitesMenu
    from eolie.menu_move_to import MoveToMenu
    from eolie.utils import get_safe_netloc
    from eolie.database_upgrade import DatabaseUpgrade
    from eolie.define import Type
    first = window()
    if first.space != DEFAULT_SPACE:
        first.set_space(DEFAULT_SPACE)
    # Only Default exists here. Move to space must still offer New space…,
    # and saving that dialog moves the right-clicked pages into it.
    home = first.container.webview
    check(home is not None, "no page to move into a new space")
    home_uri = home.uri or ""
    only = SitesMenu([home], first)
    check("New space…" in _menu_labels(only),
          "Move to space cannot create a space: %s" % _menu_labels(only))
    action = first.lookup_action("move_space_new")
    check(action is not None, "no move_space_new action")
    new_id = None
    try:
        action.activate(None)
        # The dialog is presented, then this desktop does not map it
        # until the window is shown again.
        check(redraw(first), "window did not come back for the new space")
        entry = wait_for(lambda: [w for w in walk_widgets(first)
                                  if isinstance(w, Adw.EntryRow) and
                                  w.get_mapped()], 3)
        check(entry, "New space dialog did not open from Move to space")
        wait_for(lambda: False, 0.2)
        entry[0].set_text("From menu")
        save = [w for w in walk_widgets(first)
                if isinstance(w, Gtk.Button) and w.get_mapped() and
                (w.get_label() or "") == "Save"]
        check(save, "New space dialog has no Save")
        save[0].emit("clicked")
        made = wait_for(lambda: [s for s in App().spaces.spaces
                                 if s.name == "From menu"], 3)
        check(made, "New space was not created from the site menu")
        new_id = made[0].id
        moved = wait_for(
            lambda: [p for p in first.container.webviews
                     if p.space == new_id and (p.uri or "") == home_uri], 10)
        check(moved, "right-clicked page was not moved into the new space")
        check(first.space == new_id, "window did not follow the new space")
        check(wait_for(lambda: not any(
            isinstance(w, Adw.Dialog) and w.get_mapped()
            for w in walk_widgets(first)), 5),
              "new space dialog stayed open")
    finally:
        pages = [p for p in list(first.container.webviews)
                 if new_id is not None and p.space == new_id]
        wait_for(lambda pages=pages: all(
            not p.is_loading() for p in pages), 10)
        wait_for(lambda: False, 0.5)
        for dialog in [w for w in walk_widgets(first)
                       if isinstance(w, Adw.Dialog) and w.get_mapped()]:
            dialog.force_close()
        for space in list(App().spaces.spaces):
            if space.name == "From menu":
                App().spaces.remove(space.id)
        _dismiss_popovers()
        if first.space != DEFAULT_SPACE:
            first.set_space(DEFAULT_SPACE)
    work = App().spaces.add("Work", PALETTE[1], "💼")
    host = get_safe_netloc(BASE)

    def pages():
        return [p for w in App().windows for p in list(w.container.webviews)]

    def site_pages(space_id=None):
        found = []
        for page in pages():
            if get_safe_netloc(page.uri or "") != host:
                continue
            if space_id is None or page.space == space_id:
                found.append(page)
        return found

    def close_site_pages():
        for page in list(site_pages()):
            win = page.window
            wait_for(lambda page=page: not page.is_loading(), 10)
            if page in list(win.container.webviews):
                win.container.close_webview(page)

    try:
        check(load(BASE + "/index.html"), "index did not load")
        check(load(BASE + "/page2.html"), "page2 did not load")
        page = current()
        before = page.get_back_forward_list().get_length()
        check(before >= 2, "page2 has no back history (%s)" % before)
        row = wait_for(lambda: [r for r in sidebar_rows()
                                if any((w.get_uri() or "").endswith(
                                    "page2.html") for w in r.webviews)], 10)
        check(row, "no sidebar row for page2")
        menu = SitesMenu(row[0].webviews, first)
        action = first.lookup_action("move_space")
        check(action is not None, "no move_space action")
        check("Move to space" in _menu_labels(menu),
              "menu missing Move to space: %s" % _menu_labels(menu))
        action.activate(GLib.Variant("s", work.id))
        moved = wait_for(lambda: [p for p in pages()
                                  if (p.get_uri() or "").endswith("page2.html")
                                  and p.space == work.id], 10)
        check(moved, "page2 was not moved into Work")
        check(not any((p.get_uri() or "").endswith("page2.html") and
                      p.space == DEFAULT_SPACE for p in pages()),
              "page2 still open in Default")
        # After the load, not before: the list was right until the page
        # loaded once more and added itself again
        wait_for(lambda: moved[0].get_title() == "page2" and
                 not moved[0].is_loading(), 10)
        wait_for(lambda: False, 0.5)
        kept = moved[0].get_back_forward_list().get_length() == before
        check(kept, "back/forward length changed (%s -> %s)" % (
            before, moved[0].get_back_forward_list().get_length()))
        check(wait_for(lambda: "logins" in _popover_text(first), 3),
              "no login toast (%r)" % _popover_text(first))

        App().websettings.set_pinned(BASE, DEFAULT_SPACE, True)
        App().websettings.set_pinned(BASE, work.id, True)
        pins = set(App().websettings.get_pins())
        check((host, DEFAULT_SPACE) in pins and (host, work.id) in pins,
              "both pins not stored: %s" % (pins,))
        check(App().websettings.is_pinned(BASE, work.id) and
              not App().websettings.is_pinned(BASE, "missing"),
              "is_pinned does not follow the space")
        close_site_pages()
        check(not site_pages(), "site pages still open before pin restore")
        App().open_pins(lambda space_id: first)
        check(wait_for(lambda: len(site_pages(DEFAULT_SPACE)) == 1 and
                       len(site_pages(work.id)) == 1, 10),
              "pins did not open one page per space (default %d, work %d)" %
              (len(site_pages(DEFAULT_SPACE)), len(site_pages(work.id))))

        second = App().get_new_window()
        if second.space != DEFAULT_SPACE or not second.container.webviews:
            second.set_space(DEFAULT_SPACE)
        check(second.space == DEFAULT_SPACE and second.container.webviews,
              "second window is not showing Default")
        work_page = site_pages(work.id)[0]
        MoveToMenu([work_page], work_page.window)
        work_page.window.lookup_action("switch_window").activate(
            GLib.Variant("s", str(second)))
        check(work_page.space == work.id,
              "move to window changed the page's space")
        check(second.space == DEFAULT_SPACE, "target window left Default")
        check(work_page in list(second.container.webviews),
              "page did not arrive in the target window")
        check(second.container.webview is not work_page and
              second.container.webview.space == DEFAULT_SPACE,
              "Work page was shown in the Default window")
        check(wait_for(lambda: "Moved to this window" in _popover_text(second),
                       3),
              "no out-of-view toast (%r)" % _popover_text(second))

        # An empty window takes the page's space and shows the page.
        blank = App().get_new_window()
        blank.space = DEFAULT_SPACE
        check(not list(blank.container.webviews),
              "new window already had pages")
        first.set_space(work.id)
        fresh = first.container.add_webview_for_uri(
            BASE + "/page3.html", LoadingType.FOREGROUND, space=work.id)
        MoveToMenu([fresh], first)
        first.lookup_action("switch_window").activate(
            GLib.Variant("s", str(blank)))
        check(blank.space == work.id,
              "empty window did not take the page's space")
        check(fresh in list(blank.container.webviews) and
              blank.container.webview is fresh,
              "empty window did not show the moved page")

        path = os.path.join(TMP, "settings-v1.db")
        conn = sqlite3.connect(path)
        conn.execute("""CREATE TABLE settings (
            id INTEGER PRIMARY KEY,
            netloc TEXT NOT NULL,
            chooser_uri TEXT,
            languages TEXT,
            zoom INT,
            accept_tls INT NOT NULL DEFAULT 0,
            night_mode INT,
            pinned INT NOT NULL DEFAULT 0,
            geolocation INT,
            user_agent TEXT,
            audio INT NOT NULL DEFAULT 1)""")
        conn.execute(
            "INSERT INTO settings (netloc, pinned) VALUES ('old.example', 1)")
        conn.execute(
            "INSERT INTO settings (netloc, pinned) VALUES ('plain.example', 0)")
        conn.execute("PRAGMA user_version=1")
        conn.commit()
        conn.close()

        class _PinUpgradeDb:
            def __init__(self, db_path):
                self.__DB_PATH = db_path
                self.thread_lock = Lock()

            def get_cursor(self):
                return sqlite3.connect(self.__DB_PATH, timeout=600.0)

        DatabaseUpgrade(Type.SETTINGS).upgrade(_PinUpgradeDb(path))
        conn = sqlite3.connect(path)
        rows = set(conn.execute("SELECT netloc, space FROM pinned"))
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.close()
        check(version >= 3, "settings db stayed at user_version %s" % version)
        check(rows == {("old.example", "default")},
              "upgrade 3 pins: %s" % (rows,))

        App().websettings.set_pinned("https://pins.example", work.id, True)
        App().spaces.remove(work.id)
        left = App().websettings.get_pins()
        check(all(space != work.id for _, space in left),
              "deleted space kept pins: %s" % (left,))
    finally:
        _dismiss_popovers()
        if hasattr(App().websettings, "set_pinned"):
            App().websettings.set_pinned(BASE, DEFAULT_SPACE, False)
            App().websettings.set_pinned(BASE, work.id, False)
        if App().spaces.get(work.id) is not None:
            for win in App().windows:
                for page in list(win.container.webviews):
                    if page.space == work.id:
                        wait_for(lambda page=page: not page.is_loading(), 8)
            App().spaces.remove(work.id)
        for extra in list(App().windows):
            if extra is first:
                continue
            leftover = list(extra.container.webviews)
            wait_for(lambda leftover=leftover: all(
                not page.is_loading() for page in leftover), 8)
            wait_for(lambda: False, 0.5)
            if extra.get_mapped():
                extra.destroy()
        wait_for(lambda: all(extra is first or extra not in App().windows
                             for extra in list(App().windows)), 3)

        def _drop(page):
            uri = page.uri or ""
            return (get_safe_netloc(uri) == host or
                    "pins.example" in uri or
                    uri.endswith("page2.html") or uri.endswith("page3.html"))

        for page in list(first.container.webviews):
            if _drop(page):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(first.container.webviews):
                    first.container.close_webview(page)
        if first is not None:
            first.present()


def s_load_page():
    check(load(BASE + "/index.html"), "index.html did not finish loading")
    check(wait_for(lambda: current().get_title() == "index", 5),
          "title not 'index' (got %r)" % current().get_title())


def s_favicon():
    load(BASE + "/index.html")
    check(wait_for(lambda: current().get_favicon(), 10),
          "webview.get_favicon() stayed None")


def s_tabs():
    before = len(webviews())
    window().container.add_webview_for_uri(BASE + "/page2.html",
                                           LoadingType.FOREGROUND)
    check(wait_for(lambda: len(webviews()) == before + 1, 10),
          "tab count did not grow (%d -> %d)" % (before, len(webviews())))
    new = wait_for(lambda: [w for w in webviews()
                            if (w.get_uri() or "").endswith("page2.html")], 10)
    check(new, "new tab never loaded page2.html")
    window().container.set_visible_webview(new[0])
    check(wait_for(lambda: current() is new[0], 5), "could not switch tab")
    sidebar = window().container.pages_manager
    sidebar_before = len(sidebar.children)
    window().container.close_webview(new[0])
    check(wait_for(lambda: len(webviews()) == before, 10),
          "tab count did not shrink after close")
    check(wait_for(lambda: len(sidebar.children) == sidebar_before - 1, 5),
          "closed tab still listed in the pages sidebar (%d)" %
          len(sidebar.children))
    check(current() is not None and current() is not new[0],
          "no valid current tab after close")


def s_sites_sidebar():
    # sidebar-position used to default to 0. GTK 4.22 (Pop!_OS 26) treats
    # that as a collapsed pane, so the sites column never appeared.
    App().settings.set_value("sidebar-position", GLib.Variant("i", 0))
    fresh = App().get_new_window()
    sidebar = fresh.container.sites_manager
    wide = wait_for(lambda: sidebar.get_visible() and
                    sidebar.get_width() >= 50 and
                    fresh.container.get_position() >= 50, 5)
    width, position = sidebar.get_width(), fresh.container.get_position()
    fresh.destroy()
    wait_for(lambda: fresh not in App().get_windows(), 3)
    App().get_windows()[0].present()
    App().settings.reset("sidebar-position")
    check(wide, "sites sidebar collapsed (width %s, position %s)" %
          (width, position))
    load(BASE + "/index.html")
    check(wait_for(lambda: window().container.sites_manager.sort, 5),
          "the open page never appeared in the sites sidebar")
    shot(window().container.sites_manager, "sites-sidebar")


def s_hide_sidebar():
    # The sites column took the width, and F9 did nothing until the next
    # start: the shortcut runs after the focused page, and the page eats
    # the key. A second press then puts the column back, so it looks like
    # nothing happened. The header button is the same switch and stays
    # when the column is hidden. The overview and Ctrl+Tab still switch.
    check(load(BASE + "/index.html"), "page did not load")
    other = BASE.replace("127.0.0.1", "localhost") + "/page2.html"
    extra = window().container.add_webview_for_uri(
        other, LoadingType.FOREGROUND)
    check(wait_for(lambda: (current().get_uri() or "").endswith("page2.html")
                   and not current().is_loading(), 10),
          "second page did not load")
    sidebar = window().container.sites_manager
    page = current()
    button = window().toolbar.actions.sidebar_button
    try:
        check(button.get_visible() and
              button.get_icon_name() == "sidebar-show-symbolic" and
              button.get_parent() is window().toolbar.actions and
              button.has_css_class("flat"),
              "sidebar button is not the panel icon at the left of the header")
        # A new page stays 0x0 until the window is shown again.
        check(redraw(window()), "window did not come back to show the page")
        check(wait_for(lambda: sidebar.get_visible() and
                       sidebar.get_width() >= 50 and page.get_width() > 100, 5),
              "sidebar was not open (width %s, page %s)" % (
                  sidebar.get_width(), page.get_width()))
        wide = page.get_width()
        button.emit("clicked")
        check(redraw(window()), "window did not come back after hiding")
        check(wait_for(lambda: not sidebar.get_visible() and
                       sidebar.get_width() == 0 and
                       page.get_width() > wide and
                       window().container.get_position() < 50, 3),
              "the button did not give the page the column "
              "(visible %s, column %s, page %s -> %s, position %s)" % (
                  sidebar.get_visible(), sidebar.get_width(), wide,
                  page.get_width(), window().container.get_position()))
        check(button.get_visible() and
              button.get_tooltip_text() == "Show sidebar",
              "the button left with the column (tooltip %r)" %
              button.get_tooltip_text())
        shot(window(), "window-sidebar-hidden")
        button.emit("clicked")
        check(redraw(window()), "window did not come back after showing")
        check(wait_for(lambda: sidebar.get_visible() and
                       sidebar.get_width() >= 50 and
                       window().container.get_position() >= 50, 3),
              "a second press did not bring the column back "
              "(visible %s, width %s, position %s)" % (
                  sidebar.get_visible(), sidebar.get_width(),
                  window().container.get_position()))
        check(button.get_tooltip_text() == "Hide sidebar",
              "tooltip stayed %r" % button.get_tooltip_text())
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "show_sidebar"))
        check(wait_for(lambda: not sidebar.get_visible() and
                       window().container.get_position() < 50, 3),
              "the shortcut did not hide the column")
        action = App().lookup_action("sidebar")
        if action is None:
            from eolie.menu_application import ApplicationMenu
            ApplicationMenu(window())
            action = App().lookup_action("sidebar")
        check(action is not None and
              action.get_state().get_boolean() is False,
              "the app menu still says the sidebar is shown")
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "show_sidebar"))
        check(wait_for(lambda: sidebar.get_visible() and
                       action.get_state().get_boolean() is True, 3),
              "the shortcut did not show the column again")
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "show_sidebar"))
        check(wait_for(lambda: not sidebar.get_visible(), 3),
              "could not hide before switching tabs")
        keys_ctrl = window()._Window__sidebar_keys
        keys_ctrl.emit("key-pressed", Gdk.KEY_F9, 0, 0)
        keys_ctrl.emit("key-pressed", Gdk.KEY_F9, 0, 0)
        check(not sidebar.get_visible(), "holding F9 brought the column back")
        keys_ctrl.emit("key-released", Gdk.KEY_F9, 0, 0)
        check(wait_for(lambda: sidebar.get_visible(), 3),
              "releasing F9 did not bring the column back")
        window().fullscreen()
        check(wait_for(lambda: window().is_fullscreen and
                       not sidebar.get_visible(), 5),
              "fullscreen showed the sites column")
        # Fullscreen hides the column and leaves the setting on. The
        # press that turns the setting on is the one that used to put
        # the column over the page. Turn it off, then on.
        fs_button = window().toolbar.actions.sidebar_button
        fs_button.emit("clicked")
        check(not App().settings.get_boolean("show-sidebar") and
              not sidebar.get_visible(),
              "fullscreen forgot that the column was on")
        fs_button.emit("clicked")
        check(App().settings.get_boolean("show-sidebar") and
              not sidebar.get_visible(),
              "the header button showed the column over a fullscreen page")
        window().unfullscreen()
        check(wait_for(lambda: not window().is_fullscreen and
                       sidebar.get_visible(), 5),
              "leaving fullscreen did not bring the column back")
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "show_sidebar"))
        check(wait_for(lambda: not sidebar.get_visible(), 3),
              "could not hide again before switching tabs")
        first = current()
        window().lookup_action("shortcut").activate(GLib.Variant("s", "next"))
        check(wait_for(lambda: window().container.in_expose or
                       current() is not first, 3),
              "Ctrl+Tab did nothing while the sidebar was hidden")
        window().toolbar.actions.view_button.set_active(True)
        check(wait_for(lambda: window().container.in_expose, 3),
              "the overview did not open while the sidebar was hidden")
        window().toolbar.actions.view_button.set_active(False)
        check(wait_for(lambda: not window().container.in_expose, 3),
              "the overview stayed open")
    finally:
        if window().is_fullscreen:
            window().unfullscreen()
            wait_for(lambda: not window().is_fullscreen, 3)
        if window().container.in_expose:
            window().container.set_expose(False)
        App().settings.reset("show-sidebar")
        wait_for(lambda: sidebar.get_visible(), 3)
        if extra in list(window().container.webviews):
            window().container.close_webview(extra)


def sidebar_rows():
    """Every SitesManagerChild in the sites sidebar, top to bottom"""
    from eolie.sites_manager_child import SitesManagerChild
    return [w for w in walk_widgets(window().container.sites_manager)
            if isinstance(w, SitesManagerChild)]


def s_sidebar_reorder():
    # Drag a site in the sidebar above another (GTK3 drag_source_set and
    # drag-data-received were never ported; upstream also never handled
    # the "moved" signal). Drives the row's DragSource/DropTarget signals.
    from eolie.sites_manager_child import SitesManagerChild
    other = BASE.replace("127.0.0.1", "localhost") + "/page2.html"
    load(BASE + "/index.html")
    window().container.add_webview_for_uri(other, LoadingType.FOREGROUND)
    check(wait_for(lambda: any(r.netloc.startswith("localhost")
                               for r in sidebar_rows()), 10),
          "second site did not get a sidebar row")
    rows = sidebar_rows()
    first, last = rows[0], rows[-1]

    def controller(row, kind):
        model = row.observe_controllers()
        return [model.get_item(i) for i in range(model.get_n_items())
                if isinstance(model.get_item(i), kind)][0]
    source = controller(last, Gtk.DragSource)
    target = controller(first, Gtk.DropTarget)
    content = source.emit("prepare", 1.0, 1.0)
    check(content is not None and
          content.ref_formats().contain_gtype(GObject.TYPE_STRING) and
          SitesManagerChild._dragged is last,
          "drag does not offer the site as text")
    target.emit("motion", 1.0, 1.0)
    check(first.has_css_class("drag-down"), "no drop indicator shown")
    target.emit("drop", last.netloc, 1.0, 1.0)
    source.emit("drag-end", None, False)
    order = sidebar_rows()
    check(order[0] is last and order[1] is first,
          "dropped row not moved above the target (order %s)" %
          [r.netloc for r in order])
    check(not first.has_css_class("drag-down"), "drop indicator left behind")
    check(window().container.sites_manager.sort[0] == last.netloc,
          "saved sort does not follow the new order")
    window().container.close_webview(current())


def s_tab_mute_tearoff():
    # A speaker on the site row mutes that tab and leaves Allow audio alone.
    # Dragging the row off the sidebar (no drop target) opens its pages in
    # a new window. Escape does not. A drop still only reorders: see
    # s_sidebar_reorder, which ends the drag with delete_data False.
    from eolie.webview import apply_site_audio
    home = window()
    other = BASE.replace("127.0.0.1", "localhost")
    try:
        check(load(BASE + "/index.html"), "index did not load")
        stay = current()
        page2 = home.container.add_webview_for_uri(
            other + "/page2.html", LoadingType.FOREGROUND)
        page3 = home.container.add_webview_for_uri(
            other + "/page3.html", LoadingType.FOREGROUND)
        row = wait_for(lambda: [r for r in sidebar_rows()
                                if r.netloc.startswith("localhost")
                                and len(r.webviews) == 2], 10)
        check(row, "localhost row with 2 pages missing")
        row = row[0]
        check(wait_for(lambda: not page2.is_loading() and
                       not page3.is_loading() and not stay.is_loading(), 10),
              "pages still loading")
        check(not row.audio_button.get_visible(),
              "speaker shown before the page made sound")
        audio_before = App().websettings.get("audio", page2.uri)
        page2.emit("is-playing-audio", True)
        check(row.audio_button.get_visible(), "speaker stayed hidden")
        check(row.audio_button.get_icon_name() == "audio-speakers-symbolic",
              "speaker icon is %s" % row.audio_button.get_icon_name())
        check(row.audio_button.get_tooltip_text() == "Mute tab",
              "tooltip is %r" % row.audio_button.get_tooltip_text())
        icons = [w for w in walk_widgets(row)
                 if isinstance(w, Gtk.Image) and
                 w.has_css_class("sidebar-item-image")]
        check(icons and icons[0].get_icon_name() != "audio-speakers-symbolic",
              "speaker replaced the favicon")
        cards = [child for child in home.container.pages_manager.children
                 if child.webview is page2]
        check(cards and cards[0].audio_button.get_visible(),
              "overview card has no speaker")
        check(not page3.wants_audio_button(),
              "the quiet page shows a speaker")

        row.audio_button.emit("clicked")
        check(page2.get_is_muted() and page2.tab_muted,
              "speaker did not mute the audible tab")
        check(not page3.tab_muted and not page3.get_is_muted(),
              "speaker muted a quiet page in the same row")
        check(not stay.get_is_muted(), "speaker muted the other site")
        check(App().websettings.get("audio", page2.uri) == audio_before,
              "tab mute wrote the site Allow audio switch")
        check(row.audio_button.get_icon_name() ==
              "audio-volume-muted-symbolic",
              "muted icon is %s" % row.audio_button.get_icon_name())
        check(cards[0].audio_button.get_icon_name() ==
              "audio-volume-muted-symbolic",
              "overview card did not follow the mute")
        row.audio_button.emit("clicked")
        check(not page2.get_is_muted() and not page2.tab_muted,
              "second click did not unmute the tab")
        # Nothing is really playing, so unmute reports silence and the
        # speaker hides. A page that is still audible shows it again.
        page2.emit("is-playing-audio", True)

        cards[0].audio_button.emit("clicked")
        check(page2.tab_muted and page2.get_is_muted(),
              "overview speaker did not mute the page")
        cards[0].audio_button.emit("clicked")
        check(not page2.tab_muted and not page2.get_is_muted(),
              "overview speaker did not unmute the page")

        # Allow audio off still mutes every open page of that site,
        # including one that is not on screen, and a tab unmute cannot
        # override it.
        App().websettings.set("audio", page2.uri, 0)
        apply_site_audio(page2.uri)
        check(page2.get_is_muted() and page3.get_is_muted(),
              "site Allow audio left a page unmuted "
              "(page2 %s, page3 %s)" %
              (page2.get_is_muted(), page3.get_is_muted()))
        check(not stay.get_is_muted(),
              "site Allow audio muted a different site")
        page2.set_tab_muted(False)
        check(page2.get_is_muted(),
              "unmuting the tab overrode Allow audio off")
        App().websettings.set("audio", page2.uri, 1)
        apply_site_audio(page2.uri)
        check(not page2.get_is_muted() and not page3.get_is_muted(),
              "turning Allow audio back on left a page muted")

        def controller(kind):
            model = row.observe_controllers()
            return [model.get_item(i) for i in range(model.get_n_items())
                    if isinstance(model.get_item(i), kind)][0]

        source = controller(Gtk.DragSource)
        source.emit("prepare", 1.0, 1.0)
        source.emit("drag-cancel", None, Gdk.DragCancelReason.USER_CANCELLED)
        source.emit("drag-end", None, False)
        check(len(App().windows) == 1, "Escape opened a window")
        drop = controller(Gtk.DropTarget)
        source.emit("prepare", 1.0, 1.0)
        drop.emit("motion", 1.0, 1.0)
        source.emit("drag-cancel", None, Gdk.DragCancelReason.NO_TARGET)
        source.emit("drag-end", None, False)
        check(len(App().windows) == 1,
              "dropping the row on itself opened a window")
        check(page2 in list(home.container.webviews) and
              page3 in list(home.container.webviews),
              "Escape moved the pages")

        source.emit("prepare", 1.0, 1.0)
        source.emit("drag-cancel", None, Gdk.DragCancelReason.NO_TARGET)
        source.emit("drag-end", None, False)
        check(stay in list(home.container.webviews),
              "tear-off took the page that was not dragged")
        check(page2 not in list(home.container.webviews) and
              page3 not in list(home.container.webviews),
              "tear-off left the row's pages behind")
        opened = [win for win in App().windows if win is not home]
        check(len(opened) == 1, "tear-off did not open one window "
              "(%d windows)" % len(App().windows))
        moved = list(opened[0].container.webviews)
        check(page2 in moved and page3 in moved,
              "new window is missing a page from the row")
        check(opened[0].container.webview is page2,
              "empty window did not show the first moved page")
    finally:
        _dismiss_popovers()
        for extra in list(App().windows):
            if extra is home:
                continue
            if extra.get_mapped():
                extra.destroy()
        wait_for(lambda: all(extra is home or extra not in App().windows
                             for extra in list(App().windows)), 3)
        for page in list(home.container.webviews):
            uri = page.get_uri() or ""
            if uri.endswith("page2.html") or uri.endswith("page3.html"):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(home.container.webviews):
                    home.container.close_webview(page)
        App().websettings.set("audio", BASE + "/index.html", 1)
        App().websettings.set("audio", other + "/page2.html", 1)
        home.present()


def s_sidebar_menu():
    # Right-click a sidebar site icon with a real pointer: the menu opens
    # and "Close site" closes every page of that site
    other = BASE.replace("127.0.0.1", "localhost")
    load(BASE + "/index.html")
    window().container.add_webview_for_uri(other + "/page2.html",
                                           LoadingType.FOREGROUND)
    window().container.add_webview_for_uri(other + "/page3.html",
                                           LoadingType.FOREGROUND)
    row = wait_for(lambda: [r for r in sidebar_rows()
                            if r.netloc.startswith("localhost")
                            and len(r.webviews) == 2], 10)
    check(row, "localhost site row with 2 pages missing")
    # The menu copies webview.title. The row exists before the title does.
    check(wait_for(lambda: any("page2" in (page.title or "")
                               for page in row[0].webviews) and
                   any("page3" in (page.title or "")
                       for page in row[0].webviews), 5),
          "page titles did not arrive before the menu opened")
    click(row[0], 3)
    menu = wait_for(lambda: [w for w in walk_widgets(row[0])
                             if isinstance(w, Gtk.PopoverMenu) and
                             w.get_mapped()], 3)
    check(menu, "right-click menu did not open")
    labels = [w.get_property("text") for w in walk_widgets(menu[0])
              if w.__gtype__.name == "GtkModelButton"]
    # HTTP pages store their title as "netloc: title" (webview_signals.py),
    # so the row reads "localhost:port: page2", not "page2".
    for label in ("page2", "page3", "Close site", "Move to space",
                  "Move to window", "Pinned site"):
        check(any(label in text for text in labels),
              "menu item %r missing: %s" % (label, labels))
    window().activate_action("win.close_site", None)
    check(wait_for(lambda: not any(w.get_uri().startswith(other)
                                   for w in webviews()), 5),
          "Close site left pages open")


def _row_icon(row):
    icons = [w for w in walk_widgets(row)
             if isinstance(w, Gtk.Image) and
             w.has_css_class("sidebar-item-image")]
    check(icons, "row has no icon")
    return icons[0]


def _row_name(row):
    labels = [w for w in walk_widgets(row)
              if isinstance(w, Gtk.Label) and w.get_text() == row.netloc]
    check(labels, "row has no name (%r)" % row.netloc)
    return labels[0]


def _row_motion(row):
    model = row.observe_controllers()
    found = [model.get_item(i) for i in range(model.get_n_items())
             if isinstance(model.get_item(i), Gtk.EventControllerMotion)]
    check(found, "row has no motion controller")
    return found[0]


def _row_tooltip(row):
    tip = Gtk.Tooltip()
    got = {}
    tip.set_markup = lambda text: got.__setitem__("markup", text)
    tip.set_text = lambda text: got.__setitem__("text", text)
    row.emit("query-tooltip", 0, 0, False, tip)
    return got.get("markup") or got.get("text") or ""


def _widget_texture(widget):
    """The picture already painted, without queue_draw().

    queue_draw() drops that picture, and this desktop does not paint
    another frame until the window is shown again.
    """
    width, height = widget.get_width(), widget.get_height()
    native = widget.get_native()
    if width < 1 or height < 1 or native is None:
        return None
    paintable = Gtk.WidgetPaintable.new(widget)
    snapshot = Gtk.Snapshot.new()
    paintable.snapshot(snapshot, width, height)
    node = snapshot.to_node()
    if node is None:
        return None
    texture = native.get_renderer().render_texture(node, None)
    if texture is None or texture.get_width() < 1:
        return None
    return texture


def _texture_view(texture):
    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = downloader.download_bytes()
    return bytes(data.get_data()), stride


def _view_pixel(raw, stride, width, height, x, y):
    x = max(0, min(width - 1, int(x)))
    y = max(0, min(height - 1, int(y)))
    i = y * stride + x * 4
    if i + 3 >= len(raw):
        return None
    return tuple(raw[i:i + 4])


def _pixel_far(left, right):
    if not left or not right:
        return False
    return max(abs(int(left[i]) - int(right[i])) for i in range(4)) > 40


def _light_card(pixel):
    return (pixel is not None and pixel[3] > 240 and
            pixel[0] > 240 and pixel[1] > 240 and pixel[2] > 240)


def _dark_ink(pixel):
    return (pixel is not None and pixel[3] > 180 and
            max(pixel[:3]) < 120 and
            max(pixel[:3]) - min(pixel[:3]) < 40)


def _light_ink(pixel):
    return (pixel is not None and pixel[3] > 180 and
            min(pixel[:3]) > 180 and
            max(pixel[:3]) - min(pixel[:3]) < 40)


def _theme_subject(widget):
    """The row whose card and title the picture has to show."""
    found = None
    for child in walk_widgets(widget):
        if not child.get_mapped() or child.get_width() < 8:
            continue
        if child.has_css_class("site-row") or isinstance(child, Adw.ActionRow):
            return child
        if found is None and child.has_css_class("space-card"):
            found = child
    return found


def _theme_sample(widget):
    """Card fill and a title glyph from the current picture.

    The glyph is a low-chroma pixel on a label in the row, so a favicon
    is not mistaken for the title. Returns (fill, glyph, text, texture).
    """
    subject = _theme_subject(widget)
    texture = _widget_texture(widget)
    if subject is None or texture is None:
        return None
    raw, stride = _texture_view(texture)
    width, height = texture.get_width(), texture.get_height()
    # Top-right padding. The title and the icon sit lower and further left,
    # and a switch sits on the right but not in the top few pixels.
    origin = subject.compute_point(
        widget, Graphene.Point().init(max(0, subject.get_width() - 8),
                                      min(4, subject.get_height() - 1)))
    if not origin[0]:
        return None
    fill = _view_pixel(raw, stride, width, height, origin[1].x, origin[1].y)
    glyph = None
    text = ""
    for label in walk_widgets(subject):
        if (not isinstance(label, Gtk.Label) or not label.get_visible() or
                not label.get_mapped() or label.get_width() < 4 or
                not (label.get_text() or "").strip()):
            continue
        top = label.compute_point(widget, Graphene.Point().init(0, 0))
        if not top[0]:
            continue
        x0, y0 = int(top[1].x), int(top[1].y)
        x1 = min(width, x0 + min(label.get_width(), 120))
        y1 = min(height, y0 + label.get_height())
        for y in range(max(0, y0), y1):
            for x in range(max(0, x0), x1):
                pixel = _view_pixel(raw, stride, width, height, x, y)
                if _pixel_far(pixel, fill) and (
                        _dark_ink(pixel) or _light_ink(pixel)):
                    glyph = pixel
                    text = label.get_text()
                    break
            if glyph is not None:
                break
        if glyph is not None:
            break
    return fill, glyph, text, texture


def _theme_ready(sample, theme):
    if sample is None:
        return False
    fill, glyph, _text, _texture = sample
    if theme == "light":
        card_ok = _light_card(fill)
        ink_ok = glyph is None or _dark_ink(glyph)
    else:
        card_ok = not _light_card(fill)
        ink_ok = glyph is None or _light_ink(glyph)
    return card_ok and ink_ok


def _page_colour(theme):
    """Rail colour painted on this desktop, when the picture has no page."""
    if theme == "dark":
        return (46, 46, 50)
    return (235, 235, 237)


def _backdrop(raw, stride, width, height, theme):
    """Opaque page colour already in the picture, else the rail colour."""
    counts = {}
    for y in range(0, height, 3):
        row = y * stride
        for x in range(0, width, 3):
            i = row + x * 4
            if i + 3 >= len(raw):
                continue
            red, green, blue, alpha = raw[i:i + 4]
            if alpha < 250:
                continue
            if max(red, green, blue) - min(red, green, blue) > 24:
                continue
            if min(red, green, blue) > 248 or max(red, green, blue) < 30:
                continue
            key = (red // 4 * 4, green // 4 * 4, blue // 4 * 4)
            counts[key] = counts.get(key, 0) + 1
    if counts:
        colour, count = max(counts.items(), key=lambda item: item[1])
        if count > 40:
            return colour
    return _page_colour(theme)


def _flatten(texture, theme):
    """Composite the picture onto its page.

    A dark card is 8% white, and the page in this picture is clear.
    Saved that way, the card and its white title land on white and the
    words vanish. On the page, the same pixels are a dark card.
    """
    raw, stride = _texture_view(texture)
    width, height = texture.get_width(), texture.get_height()
    background = _backdrop(raw, stride, width, height, theme)
    out = bytearray(raw)
    for y in range(height):
        row = y * stride
        for x in range(width):
            i = row + x * 4
            if i + 3 >= len(out):
                continue
            alpha = out[i + 3]
            if alpha >= 255:
                continue
            cover = alpha / 255.0
            out[i] = int(round(out[i] * cover + background[0] * (1 - cover)))
            out[i + 1] = int(round(
                out[i + 1] * cover + background[1] * (1 - cover)))
            out[i + 2] = int(round(
                out[i + 2] * cover + background[2] * (1 - cover)))
            out[i + 3] = 255
    return Gdk.MemoryTexture.new(
        width, height, Gdk.MemoryFormat.R8G8B8A8,
        GLib.Bytes.new(bytes(out)), stride)


def _saved_pixel(texture, widget):
    subject = _theme_subject(widget)
    if subject is None or texture is None or widget.get_width() < 1:
        return None
    point = subject.compute_point(
        widget, Graphene.Point().init(subject.get_width() / 2,
                                      subject.get_height() / 2))
    if not point[0]:
        return None
    scale = texture.get_width() / widget.get_width()
    raw, stride = _texture_view(texture)
    return _view_pixel(
        raw, stride, texture.get_width(), texture.get_height(),
        point[1].x * scale, point[1].y * scale)


def _shoot_themes(widget, name):
    """Light and dark pictures, when EXERCISE_SHOTS is set.

    EXERCISE_SHOT_LANG adds a suffix so a right-to-left run does not
    replace the left-to-right pictures. The suite leaves this unset, so
    it does not switch the theme.

    The title colour changes before the card is painted again. A picture
    taken on a timer shows the new title on the old white card, which
    hides the words. Wait until the painted card and the painted title
    have both changed. shot() calls queue_draw(), which drops that
    picture, so save this frame directly. Flatten it onto the page:
    the dark card is translucent, and a clear page hides its title.
    """
    if not os.environ.get("EXERCISE_SHOTS") or widget is None:
        return
    lang = os.environ.get("EXERCISE_SHOT_LANG", "")
    suffix = ("-" + lang) if lang else ""
    manager = Adw.StyleManager.get_default()
    before = manager.get_color_scheme()
    try:
        for scheme, theme in ((Adw.ColorScheme.FORCE_LIGHT, "light"),
                              (Adw.ColorScheme.FORCE_DARK, "dark")):
            manager.set_color_scheme(scheme)
            last = [None]
            paced = [0.0]

            def ready(theme=theme):
                now = time.monotonic()
                if now < paced[0]:
                    return None
                paced[0] = now + 0.1
                sample = _theme_sample(widget)
                last[0] = sample
                if _theme_ready(sample, theme):
                    return sample
                return None

            sample = wait_for(ready, 2)
            got = sample or last[0]
            if got is None:
                print("theme %s-%s no picture" % (name, theme), flush=True)
                continue
            fill, glyph, text, texture = got
            framed = _flatten(texture, theme)
            saved = _saved_pixel(framed, widget)
            print("theme %s%s-%s card=%s title=%s text=%r saved=%s" %
                  (name, suffix, theme, fill, glyph, text, saved),
                  flush=True)
            folder = os.environ["EXERCISE_SHOTS"]
            framed.save_to_png(os.path.join(
                folder, "%s%s-%s.png" % (name, suffix, theme)))
    finally:
        manager.set_color_scheme(before)


def _shoot_sidebar(name):
    """Light and dark pictures of the sites column."""
    _shoot_themes(window().container.sites_manager, name)


def s_sidebar_rows():
    # One line per site: icon, name, page count. The close button follows
    # the pointer and closes the row the way a middle click does. At 50 px
    # the name and the button stay away, and the pane does not grow.
    from gi.repository import Pango
    port = SERVER.server_address[1]
    host = BASE.replace("127.0.0.1", "localhost")
    address = "localhost:%d" % port
    with open(os.path.join(SITE, "typing.html"), "w") as handle:
        handle.write("<title>typing</title><textarea id='t'></textarea>")

    def drop_site_pages():
        # A skipped pointer scenario leaves its pages open, and load()
        # would navigate one of them instead of opening a fresh row.
        for page in list(window().container.webviews):
            uri = page.get_uri() or ""
            if (("localhost:%d" % port) in uri or
                    ("127.0.0.1:%d" % port) in uri):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(window().container.webviews):
                    window().container.close_webview(page)

    def forget_site_history():
        # These are real visits. s_phishing_warning checks that the
        # warning itself did not store localhost/page2.html.
        uris = [host + "/page2.html", host + "/page3.html",
                BASE + "/typing.html", BASE + "/index.html?pair=1"]
        uris.extend(host + "/index.html?row=%d" % number
                    for number in range(12))
        for uri in uris:
            history_id = App().history.get_id(uri)
            if history_id is not None:
                App().history.remove(history_id)

    try:
        drop_site_pages()
        check(load(BASE + "/typing.html"), "typing page did not load")
        typing = current()
        window().container.add_webview_for_uri(
            host + "/page2.html", LoadingType.FOREGROUND)
        window().container.add_webview_for_uri(
            host + "/page3.html", LoadingType.FOREGROUND)
        local = wait_for(lambda: [r for r in sidebar_rows()
                                  if r.netloc == address and
                                  len(r.webviews) == 2], 10)
        check(local, "no localhost row with two pages (rows %s)" %
              [(r.netloc, len(r.webviews)) for r in sidebar_rows()])
        local = local[0]
        other = [r for r in sidebar_rows() if typing in r.webviews]
        check(len(other) == 1 and len(other[0].webviews) == 1,
              "the other site is not one page")
        other = other[0]
        # The frame clock on this desktop does not apply a new pane width,
        # and hiding the window to restart it crashes WebKit when a row
        # closes. Size the column directly.
        window().container.set_position(220)
        sidebar = window().container.sites_manager
        sidebar.allocate(220, max(sidebar.get_height(), 400), -1, None)
        check(wait_for(lambda: sidebar.get_width() >= 200 and
                       _row_name(local).get_visible() and
                       _row_name(local).get_height() > 0 and
                       _row_icon(local).get_height() > 0, 3),
              "wide sidebar did not show the name "
              "(width %s, name %s, name_h %s, icon_h %s)" % (
                  sidebar.get_width(), _row_name(local).get_visible(),
                  _row_name(local).get_height(), _row_icon(local).get_height()))
        if os.environ.get("EXERCISE_SHOT_LANG"):
            # The name-after-icon check below is left to right. Take the
            # pictures first, including the 50 px column.
            _shoot_sidebar("sidebar-rows")
            window().container.set_position(50)
            sidebar.allocate(50, max(sidebar.get_height(), 400), -1, None)
            _shoot_sidebar("sidebar-rows-narrow")
            window().container.set_position(220)
            sidebar.allocate(220, max(sidebar.get_height(), 400), -1, None)

        def place(widget):
            ok, point = widget.compute_point(
                local, Graphene.Point().init(0, 0))
            check(ok, "could not place a %s" % type(widget).__name__)
            return point.x, point.y, widget.get_width(), widget.get_height()

        ix, iy, iw, ih = place(_row_icon(local))
        lx, ly, lw, lh = place(_row_name(local))
        overlap = min(iy + ih, ly + lh) - max(iy, ly)
        check(lh > 0 and overlap >= min(ih, lh) * 0.5,
              "icon and name are not on one line (overlap %s, icon %s, "
              "name %s)" % (overlap, ih, lh))
        check(lx >= ix + iw - 1,
              "name starts at %s, icon ends at %s" % (lx, ix + iw))
        check(local.get_height() == 40,
              "row is %s px tall, not 40" % local.get_height())
        check(local.indicator_label.get_text().strip() == "2",
              "two pages show %r" % local.indicator_label.get_text())
        check(other.indicator_label.get_text().strip() == "",
              "one page shows %r" % other.indicator_label.get_text())
        tip = _row_tooltip(local)
        check(address in tip, "tooltip %r lacks %s" % (tip, address))
        name = _row_name(local)
        check(name.get_ellipsize() == Pango.EllipsizeMode.END,
              "the name is not cut with an ellipsis")
        saved = name.get_text()
        name.set_text("a-very-long-site-name-" + ("x" * 60))
        check(wait_for(lambda: name.get_layout() is not None and
                       name.get_layout().is_ellipsized(), 2),
              "a long name was not cut")
        name.set_text(saved)
        _shoot_sidebar("sidebar-rows")

        def card_color(row):
            color = row.get_color()
            return (round(color.red, 3), round(color.green, 3),
                    round(color.blue, 3), round(color.alpha, 3))

        def far_from(left, right):
            return max(abs(left[i] - right[i]) for i in range(4)) > 0.2

        scheme = Adw.StyleManager.get_default()
        scheme_before = scheme.get_color_scheme()
        try:
            scheme.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
            light = wait_for(lambda: card_color(local)
                             if card_color(local)[0] < 0.2 else None, 2)
            check(light, "the light card colour did not settle (%s)" %
                  (card_color(local),))
            scheme.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            dark = wait_for(lambda: card_color(local)
                            if far_from(card_color(local), light) else None, 2)
            check(dark, "dark left the card on the light colour %s" %
                  (light,))
            scheme.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
            back = wait_for(lambda: card_color(local)
                            if not far_from(card_color(local), light)
                            else None, 2)
            check(back, "light did not restore the card colour (now %s, "
                  "was %s)" % (card_color(local), light))
        finally:
            scheme.set_color_scheme(scheme_before)

        button = getattr(local, "close_button", None)
        check(isinstance(button, Gtk.Button), "row has no close button")
        check(not button.get_visible(),
              "close button is showing before the pointer")
        motion = _row_motion(local)
        motion.emit("enter", 1.0, 1.0)
        check(wait_for(button.get_visible, 2),
              "enter did not show the close button")
        motion.emit("leave")
        check(wait_for(lambda: not button.get_visible(), 2),
              "leave did not hide the close button")
        motion.emit("enter", 1.0, 1.0)
        check(wait_for(button.get_visible, 2),
              "enter did not show the close button again")
        pages = list(local.webviews)
        button.emit("clicked")
        opened = [w for w in walk_widgets(window())
                  if isinstance(w, Gtk.Popover) and w.get_mapped()]
        check(not opened, "clicking close also opened a popover")
        check(wait_for(lambda: all(page not in webviews() for page in pages),
                       5),
              "close left a page of the row open")
        check(current() is typing and typing in webviews(),
              "current is not the other site (%s)" %
              (current().get_uri() if current() else None))

        typing.run_javascript(
            "document.getElementById('t').focus();", None, None)
        wait_for(lambda: False, 0.3)
        _row_motion(other).emit("enter", 1.0, 1.0)
        check(wait_for(other.close_button.get_visible, 2),
              "the other row did not show its close button")
        other.close_button.emit("clicked")
        alert = wait_for(lambda: _alert(window()), 5)
        check(alert is not None,
              "no confirmation when closing a page being typed in")
        _answer(alert, "cancel")
        check(typing in webviews(), "Cancel closed the page anyway")
        _row_motion(other).emit("enter", 1.0, 1.0)
        other.close_button.emit("clicked")
        alert = wait_for(lambda: _alert(window()), 5)
        check(alert is not None, "the second close did not ask")
        _answer(alert, "confirm")
        check(wait_for(lambda: typing not in webviews(), 5),
              "confirmed close did not close the page")

        # Two pages, one of them a textarea. The row closes every page.
        # Cancel has to win, including after the 3 s close timeout.
        check(load(BASE + "/typing.html"),
              "the paired typing page did not load")
        typed = current()
        window().container.add_webview_for_uri(
            BASE + "/index.html?pair=1", LoadingType.BACKGROUND)
        pair = wait_for(lambda: [r for r in sidebar_rows()
                                 if typed in r.webviews and
                                 len(r.webviews) == 2], 10)
        check(pair, "no two-page row for the typed page")
        pair = pair[0]
        window().container.set_visible_webview(typed)
        typed.run_javascript(
            "document.getElementById('t').focus();", None, None)
        wait_for(lambda: False, 0.3)
        _row_motion(pair).emit("enter", 1.0, 1.0)
        check(wait_for(pair.close_button.get_visible, 2),
              "the paired row did not show its close button")
        pair.close_button.emit("clicked")
        alert = wait_for(lambda: _alert(window()), 5)
        check(alert is not None, "closing a two-page row did not ask")
        _answer(alert, "cancel")
        check(typed in webviews(), "Cancel closed the typed page")
        check(wait_for(lambda: typed not in webviews(), 3.5) is None,
              "the typed page closed after Cancel")
        check(typed in webviews(),
              "the typed page is gone after the close timeout")

        for number in range(12):
            window().container.add_webview_for_uri(
                host + "/index.html?row=%d" % number, LoadingType.BACKGROUND)
        crowded = wait_for(lambda: [r for r in sidebar_rows()
                                    if r.netloc == address and
                                    len(r.webviews) == 12], 10)
        check(crowded, "no row with 12 pages (rows %s)" %
              [(r.netloc, len(r.webviews)) for r in sidebar_rows()])
        crowded = crowded[0]
        crowded.webviews[0].emit("is-playing-audio", True)
        check(crowded.audio_button.get_visible(),
              "speaker hidden with a page making sound")
        window().container.set_position(50)
        sidebar = window().container.sites_manager
        sidebar.allocate(50, max(sidebar.get_height(), 400), -1, None)
        check(wait_for(lambda: window().container.get_position() == 50 and
                       not _row_name(crowded).get_visible() and
                       not crowded.close_button.get_visible() and
                       crowded.audio_button.get_visible() and
                       len(crowded.webviews) == 12, 3),
              "at 50: position %s, name %s, close %s, speaker %s, pages %s" %
              (window().container.get_position(),
               _row_name(crowded).get_visible(),
               crowded.close_button.get_visible(),
               crowded.audio_button.get_visible(),
               len(crowded.webviews)))
        _row_motion(crowded).emit("enter", 1.0, 1.0)
        check(not crowded.close_button.get_visible(),
              "the close button shows in the 50 px rail")
        check(window().container.get_position() == 50,
              "the pane grew to %s" % window().container.get_position())
        wait_for(lambda: False, 0.3)
        check(window().container.get_position() == 50,
              "the pane grew to %s after drawing" %
              window().container.get_position())
        _shoot_sidebar("sidebar-rows-narrow")
    finally:
        if window() is not None:
            pending = _alert(window())
            if pending is not None:
                _answer(pending, "cancel")
            for page in list(window().container.webviews):
                uri = page.get_uri() or ""
                if ("localhost" in uri or uri.endswith("typing.html") or
                        "row=" in uri or "pair=" in uri):
                    wait_for(lambda page=page: not page.is_loading(), 8)
                    if page in list(window().container.webviews):
                        window().container.close_webview(page)
            App().settings.reset("sidebar-position")
            window().container.set_position(50)
            forget_site_history()
            window().present()


def _footer():
    """The sites column's bottom row, or a failed check."""
    from eolie.widget_sidebar_footer import SidebarFooter
    found = [w for w in walk_widgets(window().container.sites_manager)
             if isinstance(w, SidebarFooter)]
    check(len(found) == 1, "sidebar footers: %d" % len(found))
    return found[0]


def _footer_buttons(footer):
    return [footer.history_button, footer.download_button,
            footer.closed_button, footer.settings_button]


def _at(widget, origin):
    ok, point = widget.compute_point(origin, Graphene.Point().init(0, 0))
    check(ok, "could not place a %s" % type(widget).__name__)
    return point.x, point.y


def _allocate_sidebar(position, width, height):
    """Resize, then let this desktop draw. The frame clock stays still
    until the window is shown again, so a new pane width would not land."""
    win = window()
    # is_fullscreen is a property. Calling it raises TypeError.
    if win.is_fullscreen:
        win.unfullscreen()
        wait_for(lambda: not win.is_fullscreen, 3)
    if win.is_maximized():
        win.unmaximize()
        wait_for(lambda: not win.is_maximized(), 3)
    win.container.set_position(position)
    win.set_default_size(width, height)
    win.set_visible(False)
    hidden = wait_for(lambda: not win.get_mapped(), 2)
    win.present()
    return hidden and wait_for(lambda: win.get_mapped(), 2)


def _popover_from(button, kind):
    """A popover the button just opened. Autohide stays off: Wayland
    drops a grab that no real click asked for."""
    found = [w for w in walk_widgets(button) if isinstance(w, kind)]
    check(found, "nothing opened")
    popover = found[-1]
    # set_autohide() on a showing popover unrealizes it and leaves the
    # visible flag set. A later present then has no popup surface, and a
    # grab opened without a real click is dismissed at once. Hide, then
    # present again without the grab.
    if popover.get_autohide():
        popover.set_autohide(False)
        popover.set_visible(False)
    if not popover.get_mapped():
        popover.popup()
    check(wait_for(lambda: popover.get_mapped(), 3), "popover did not open")
    return popover


def _click_row(row, button):
    model = row.observe_controllers()
    for index in range(model.get_n_items()):
        gesture = model.get_item(index)
        if (isinstance(gesture, Gtk.GestureClick) and
                gesture.get_button() == button):
            gesture.emit("released", 1, 1.0, 1.0)
            return True
    return False


def _row_named(popover, text):
    for label in walk_widgets(popover):
        if not isinstance(label, Gtk.Label):
            continue
        if text not in (label.get_text() or ""):
            continue
        row = label.get_ancestor(Gtk.ListBoxRow)
        if row is not None:
            return row
    return None


def s_sidebar_footer():
    # History, downloads, closed pages and settings under the sites.
    # Narrow, the four stack, and the list still scrolls: the card is
    # already in that 400 px column, so the footer cannot take its room.
    try:
        from eolie.widget_sidebar_footer import SidebarFooter  # noqa: F401
    except ImportError:
        check(False, "no sidebar footer")
    from eolie.widget_space_card import SpaceCard
    win = window()
    manager = win.container.sites_manager
    saved = win.get_default_size()
    servers = []
    opened = []
    action = win.lookup_action("shortcut")
    seen = []
    handler = None
    try:
        check(_allocate_sidebar(220, max(saved[0], 900), max(saved[1], 700)),
              "window did not come back wide")
        check(wait_for(lambda: win.container.get_position() >= 200 and
                       manager.get_width() >= 200, 3),
              "wide sidebar did not open (position %s)" %
              win.container.get_position())
        footer = _footer()
        buttons = _footer_buttons(footer)
        check(wait_for(lambda: all(b.get_width() > 0 and b.get_height() > 0
                                   for b in buttons), 3),
              "footer buttons were not allocated")
        tips = [b.get_tooltip_text() for b in buttons]
        check(tips == ["History", "Downloads", "Closed pages", "Preferences"],
              "tooltips %s" % tips)
        check(footer.get_orientation() == Gtk.Orientation.HORIZONTAL,
              "wide footer is not a row")
        places = [_at(b, footer) for b in buttons]
        for left, right in zip(places, places[1:]):
            overlap = min(left[1] + buttons[places.index(left)].get_height(),
                          right[1] + buttons[places.index(right)].get_height()
                          ) - max(left[1], right[1])
            check(right[0] > left[0] and overlap > 0,
                  "buttons are not in a row (%s)" % places)

        other = BASE.replace("127.0.0.1", "localhost") + "/page2.html"
        page = win.container.add_webview_for_uri(
            other, LoadingType.FOREGROUND)
        opened.append(page)
        check(wait_for(lambda: page.get_title() and not page.is_loading(),
                       10),
              "page to close did not load")
        title = page.title
        win.container.close_webview(page)
        opened.remove(page)
        labels = _menu_labels(App().pages_menu)
        check(any((title or "")[:32] in label for label in labels),
              "closed page missing from the menu (%r, %s)" % (title, labels))
        footer.closed_button.emit("clicked")
        menu = _popover_from(footer.closed_button, Gtk.PopoverMenu)
        check(menu.get_menu_model() is App().pages_menu,
              "Closed pages did not open the closed-pages menu")
        shown = [w.get_property("text") for w in walk_widgets(menu)
                 if w.__gtype__.name == "GtkModelButton"]
        check(any((title or "")[:32] in (text or "") for text in shown),
              "the menu does not list the closed page (%s)" % shown)
        menu.popdown()

        handler = action.connect(
            "activate",
            lambda _action, param: seen.append(
                None if param is None else param.get_string()))
        footer.settings_button.emit("clicked")
        check(seen == ["settings"], "settings activated %s" % seen)
        _leave_settings()

        before = len(sidebar_rows())
        for number in range(2, 10):
            try:
                server = Server(("127.0.0.%d" % number, 0), Handler)
            except OSError:
                continue
            threading.Thread(target=server.serve_forever, daemon=True).start()
            servers.append(server)
            host, port = server.server_address
            opened.append(win.container.add_webview_for_uri(
                "http://%s:%d/index.html" % (host, port),
                LoadingType.BACKGROUND))
        check(len(servers) >= 6, "could not open extra sites (%d)" %
              len(servers))
        check(wait_for(lambda: len(sidebar_rows()) >= before + 6, 20),
              "sites did not get rows (%d, wanted %d)" %
              (len(sidebar_rows()), before + 6))
        check(_allocate_sidebar(50, 900, 400),
              "window did not come back at 400 px")
        check(wait_for(lambda: win.container.get_position() == 50 and
                       abs(win.get_height() - 400) <= 40, 3),
              "not a 50 px column in a 400 px window "
              "(position %s, window %sx%s)" %
              (win.container.get_position(), win.get_width(),
               win.get_height()))
        footer = _footer()
        buttons = _footer_buttons(footer)
        check(wait_for(lambda: footer.get_orientation() ==
                       Gtk.Orientation.VERTICAL and
                       all(b.get_height() > 0 for b in buttons), 3),
              "compact footer is not a column")
        places = [_at(b, footer) for b in buttons]
        for upper, lower in zip(places, places[1:]):
            overlap = min(upper[0] + buttons[places.index(upper)].get_width(),
                          lower[0] + buttons[places.index(lower)].get_width()
                          ) - max(upper[0], lower[0])
            check(lower[1] > upper[1] and overlap > 0,
                  "buttons are not in a column (%s)" % places)
        check(footer.get_width() <= 50 and
              all(b.get_width() <= 50 for b in buttons),
              "footer asks for more than 50 px (footer %s, buttons %s)" %
              (footer.get_width(), [b.get_width() for b in buttons]))
        # The space menu's popover also has a scrolled window, and it
        # sits above the site list. The list is the one around the rows.
        scroller = None
        for box in walk_widgets(manager):
            if isinstance(box, Gtk.ListBox):
                scroller = box.get_ancestor(Gtk.ScrolledWindow)
                if scroller is not None:
                    break
        check(scroller is not None, "the site list has no scrolled window")
        adjust = scroller.get_vadjustment()
        cards = [w for w in walk_widgets(manager) if isinstance(w, SpaceCard)]
        check(scroller.get_height() > 30 and adjust is not None and
              adjust.get_upper() > adjust.get_page_size() + 8,
              "the site list does not scroll (list %s, upper %s, page %s, "
              "window %s, sidebar %s, card %s, footer %s)" %
              (scroller.get_height(),
               None if adjust is None else adjust.get_upper(),
               None if adjust is None else adjust.get_page_size(),
               win.get_height(), manager.get_height(),
               cards[0].get_height() if cards else None,
               footer.get_height()))
        check(cards, "the space card is gone")
        card_y = _at(cards[0], manager)[1]
        list_y = _at(scroller, manager)[1]
        foot_y = _at(footer, manager)[1]
        check(card_y < list_y and
              foot_y + 1 >= list_y + scroller.get_height() - 2,
              "footer is not below the list (card %s, list %s, footer %s)" %
              (card_y, list_y, foot_y))
        wait_for(lambda: False, 0.3)
        check(win.container.get_position() == 50,
              "the pane grew to %s" % win.container.get_position())
    finally:
        if handler is not None:
            action.disconnect(handler)
        _leave_settings()
        win.close_popovers()
        for page in opened:
            if page in list(win.container.webviews):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(win.container.webviews):
                    win.container.close_webview(page)
        for server in servers:
            server.shutdown()
            server.server_close()
        App().settings.reset("sidebar-position")
        if win.get_mapped():
            win.container.set_position(50)
        win.set_default_size(saved[0], saved[1])
        win.present()


def s_sidebar_downloads():
    # The bottom-row button is always there. The header one shows only
    # while the sidebar is hidden, and Clear hides that one alone.
    try:
        from eolie.widget_download_button import DownloadButton
        from eolie.popover_downloads import DownloadsPopover
    except ImportError:
        check(False, "no sidebar download button")
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    win = window()
    sidebar = win.container.sites_manager
    if not App().settings.get_boolean("show-sidebar"):
        App().settings.set_boolean("show-sidebar", True)
    check(wait_for(lambda: sidebar.get_visible(), 3), "sidebar is hidden")
    footer = _footer()
    header = win.toolbar.end.download_button
    app = App()
    real_badge = app.update_unity_badge
    badge_at = []

    def wrapped(fraction=None):
        if fraction is not None:
            badge_at.append(time.monotonic())
        return real_badge(fraction)

    def mapped_buttons():
        found = []
        for extra in App().windows:
            for widget in walk_widgets(extra):
                if (isinstance(widget, DownloadButton) and
                        widget.button.get_mapped()):
                    found.append(widget)
        return found

    def progress_of(button):
        # The downloads list is parented on this button, and each row has
        # its own bar. The button's bar is the overlay one.
        overlay = button.get_parent()
        bars = [w for w in walk_widgets(overlay)
                if isinstance(w, Gtk.ProgressBar) and
                w.has_css_class("progressbar-button")]
        return bars[0] if bars else None

    def notice_on(button):
        for popover in walk_widgets(button):
            if not isinstance(popover, Gtk.Popover):
                continue
            if isinstance(popover, DownloadsPopover):
                continue
            if "Downloading" in _widget_text(popover):
                return popover
        return None

    download = None
    try:
        check(footer.download_button.get_visible() and
              footer.download_button.get_mapped(),
              "the download button is missing with nothing downloading")
        check(not header.get_visible(),
              "the header button shows while the sidebar is open")
        check(len(mapped_buttons()) == 1,
              "both download buttons show with nothing downloading")
        app.update_unity_badge = wrapped
        download = current().get_network_session().download_uri(
            BASE + "/slow.bin")
        bar = wait_for(lambda: progress_of(footer.download_button)
                       if progress_of(footer.download_button) is not None and
                       progress_of(footer.download_button).get_visible() and
                       progress_of(footer.download_button).get_fraction() > 0
                       else None, 8)
        check(bar, "progress is not on the sidebar button")
        note = wait_for(lambda: notice_on(footer.download_button), 3)
        check(note is not None and note.get_parent() is footer.download_button,
              "the Downloading notice does not point at the sidebar button")
        check(not header.get_visible() and len(mapped_buttons()) == 1,
              "the header button showed while the sidebar is open")
        started = time.monotonic()
        wait_for(lambda: time.monotonic() > started + 2.4, 4)
        spaced = list(badge_at)
        check(len(spaced) >= 1, "the download did not update the badge")
        for earlier, later in zip(spaced, spaced[1:]):
            check(later - earlier >= 0.5,
                  "unity badge ran twice per tick (%s)" %
                  [round(t - spaced[0], 3) for t in spaced])
        # Cancel is the row's own button, which emits failed, not finished.
        # The footer button stays. Its bar has to go. _popover_from hides
        # the popover, and unmap drops the rows, so open it the way
        # s_downloads_popover does: autohide off before it is shown.
        from eolie.popover_downloads import DownloadRow
        popover = DownloadsPopover(win)
        popover.set_autohide(False)
        popover.set_parent(footer.download_button)
        popover.popup()
        check(wait_for(lambda: popover.get_mapped(), 3),
              "downloads popover did not open")
        rows = wait_for(lambda: [w for w in walk_widgets(popover)
                                 if isinstance(w, DownloadRow) and
                                 not w.finished] or None, 3)
        check(rows, "no running row to cancel")
        cancel = [w for w in walk_widgets(rows[0])
                  if isinstance(w, Gtk.Button) and
                  w.get_icon_name() == "window-close-symbolic"]
        check(cancel, "the row has no cancel button")
        cancel[0].emit("clicked")
        download = None
        check(wait_for(lambda: not App().download_manager.active, 8),
              "the row cancel did not stop the download")
        check(footer.download_button.get_visible(),
              "cancel hid the sidebar button")
        stopped = progress_of(footer.download_button)
        check(wait_for(lambda: stopped is None or not stopped.get_visible(),
                       3),
              "cancel left the progress bar up")
        popover.popdown()
        check(wait_for(lambda: not popover.get_visible(), 2),
              "the downloads popover stayed open after cancel")
        footer.download_button.set_active(True)
        popover = _popover_from(footer.download_button, DownloadsPopover)
        clear = [w for w in walk_widgets(popover)
                 if isinstance(w, Gtk.Button) and
                 w.get_buildable_id() == "clear_button"]
        check(clear, "no Clear button")
        clear[0].emit("clicked")
        check(footer.download_button.get_visible(),
              "Clear removed the sidebar button")
        stopped = progress_of(footer.download_button)
        check(stopped is None or not stopped.get_visible(),
              "Clear left the sidebar progress bar up")
        check(not header.get_visible(),
              "Clear had nothing to hide in the header, and it showed")
        App().settings.set_boolean("show-sidebar", False)
        check(wait_for(lambda: not sidebar.get_visible() and
                       not footer.download_button.get_mapped(), 3),
              "hiding the sidebar left its button on screen")
        download = current().get_network_session().download_uri(
            BASE + "/file.bin")
        check(wait_for(lambda: header.get_visible() and header.get_mapped(),
                       8),
              "the header button stayed hidden during a download")
        check(len(mapped_buttons()) == 1,
              "both download buttons show with the sidebar hidden")
        note = wait_for(lambda: notice_on(header), 3)
        check(note is not None and note.get_parent() is header,
              "the Downloading notice does not point at the header button")
        check(wait_for(lambda: not App().download_manager.active and
                       App().download_manager.get_finished(), 15),
              "the header's download did not finish")
        download = None
        # A finish that already showed the bar hides it a second later.
        finished_bar = progress_of(header)
        if finished_bar is not None and finished_bar.get_visible():
            check(wait_for(lambda: not finished_bar.get_visible(), 3),
                  "a finished download left the progress bar up")
        header.set_active(True)
        popover = _popover_from(header, DownloadsPopover)
        clear = [w for w in walk_widgets(popover)
                 if isinstance(w, Gtk.Button) and
                 w.get_buildable_id() == "clear_button"]
        check(clear, "no Clear button on the header popover")
        clear[0].emit("clicked")
        check(wait_for(lambda: not header.get_visible(), 3),
              "Clear left the header button showing")
        check(footer.download_button.get_visible(),
              "Clear hid the sidebar button")
        check(not mapped_buttons(),
              "a download button stayed mapped after Clear")
    finally:
        app.update_unity_badge = real_badge
        win.close_popovers()
        if download is not None:
            download.cancel()
        wait_for(lambda: not App().download_manager.active, 5)
        for item in list(App().download_manager.get_finished()):
            App().download_manager.remove(item)
        if header.get_visible():
            header.hide()
        App().settings.reset("show-sidebar")
        wait_for(lambda: sidebar.get_visible(), 3)
        win.present()


def s_history_popover():
    # Ten newest different addresses, newest first. A click loads this
    # tab, a middle click a new one. Private pages stay out.
    try:
        from eolie.popover_history import HistoryPopover  # noqa: F401
    except ImportError:
        check(False, "no history popover")
    check(hasattr(App().history, "get_recent"), "history has no get_recent")
    win = window()
    footer = _footer()
    host = urlparse(BASE).netloc
    private = None
    extra = []

    def open_history():
        footer.history_button.emit("clicked")
        return _popover_from(footer.history_button, Gtk.Popover)

    def titles(popover):
        rows = []
        row = None
        # ListBox order, not the walk order of nested labels.
        boxes = [w for w in walk_widgets(popover) if isinstance(w, Gtk.ListBox)]
        check(boxes, "history has no list")
        item = boxes[0].get_row_at_index(0)
        index = 0
        while item is not None:
            rows.append(_widget_text(item))
            index += 1
            item = boxes[0].get_row_at_index(index)
        return rows

    try:
        App().history.clear_from(0)
        popover = open_history()
        check(not titles(popover), "empty history listed %s" % titles(popover))
        check(any(isinstance(w, Gtk.Label) and w.get_visible() and
                  w.get_text() == "No history yet"
                  for w in walk_widgets(popover)),
              "empty history does not say 'No history yet' (%r)" %
              _widget_text(popover))
        check(any(isinstance(w, Gtk.Button) and w.get_label() == "All history"
                  for w in walk_widgets(popover)),
              "All history is missing when history is empty")
        popover.popdown()
        now = time.time()
        uris = []
        for number in range(12):
            uri = "%s/p%s.html" % (BASE, "x" * (number + 1))
            App().history.add("Title %02d" % number, uri, now + number)
            uris.append(uri.rstrip("/"))
        recent = App().history.get_recent(10)
        check(len(recent) == 10, "get_recent returned %d" % len(recent))
        check([item[1] for item in recent] ==
              ["Title %02d" % number for number in range(11, 1, -1)],
              "not newest first (%s)" % [item[1] for item in recent])
        check(all(item[2] == uris[11 - index]
                  for index, item in enumerate(recent)),
              "addresses are not the newest ones")
        # search() would have put the shortest address first.
        check(len(recent[0][2]) > len(recent[-1][2]),
              "sorted by address length, not last visit")
        popover = open_history()
        listed = titles(popover)
        check(len(listed) == 10, "popover lists %d: %s" % (len(listed), listed))
        check(listed[0].startswith("Title 11") or "Title 11" in listed[0],
              "first row is %r" % listed[0])
        check(all("Title %02d" % number in text
                  for number, text in zip(range(11, 1, -1), listed)),
              "popover order %s" % listed)
        check(all(host in text for text in listed),
              "a row has no site (%s)" % listed)
        check("Title 00" not in " ".join(listed) and
              "Title 01" not in " ".join(listed),
              "the oldest addresses are in the ten")
        row = _row_named(popover, "Title 05")
        check(row, "Title 05 is not a row")
        check(_click_row(row, 1), "a row has no click")
        wanted = uris[5]
        check(wait_for(lambda: (current().get_uri() or "").rstrip("/") ==
                       wanted, 10),
              "click did not load this tab (%s, now %s)" %
              (wanted, current().get_uri()))
        popover = open_history()
        stayed = current()
        stayed_uri = (stayed.get_uri() or "").rstrip("/")
        row = _row_named(popover, "Title 06")
        check(row and _click_row(row, 2), "a row has no middle click")

        def opened_new():
            for page in win.container.webviews:
                if page is not stayed and \
                        (page.get_uri() or "").rstrip("/") == uris[6]:
                    return page
            return None
        opened = wait_for(opened_new, 10)
        check(opened, "middle click did not open a new tab")
        check((stayed.get_uri() or "").rstrip("/") == stayed_uri,
              "middle click loaded the page in the current tab")
        extra.append(opened)
        popover = open_history()
        all_history = [w for w in walk_widgets(popover)
                       if isinstance(w, Gtk.Button) and
                       w.get_label() == "All history"]
        check(all_history, "no All history button")
        all_history[0].emit("clicked")
        entry = win.toolbar.title.entry
        check(wait_for(lambda: entry.popover.get_visible() and
                       entry.popover._stack.get_visible_child_name() ==
                       "history", 5),
              "All history did not open history (visible %s, page %s)" %
              (entry.popover.get_visible(),
               entry.popover._stack.get_visible_child_name()))
        entry.popover.popdown()
        with open(os.path.join(SITE, "private-secret.html"), "w") as handle:
            handle.write("<title>Private secret</title><p>no</p>")
        private = win.container.add_webview_for_uri(
            BASE + "/private-secret.html", LoadingType.FOREGROUND, True)
        check(wait_for(lambda: not private.is_loading() and
                       (private.get_uri() or "").endswith(
                           "private-secret.html"), 10),
              "private page did not load")
        check(App().history.get_id(BASE + "/private-secret.html") is None,
              "the private page was stored")
        fresh = App().history.get_recent(20)
        check(all("private-secret" not in item[2] for item in fresh),
              "get_recent includes the private page")
        popover = open_history()
        check("Private secret" not in _widget_text(popover),
              "the private page is in history (%r)" % _widget_text(popover))
        popover.popdown()
    finally:
        win.close_popovers()
        if win.toolbar.title.entry.popover.get_visible():
            win.toolbar.title.entry.popover.popdown()
        for page in [private] + extra:
            if page is not None and page in list(win.container.webviews):
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(win.container.webviews):
                    win.container.close_webview(page)
        App().history.clear_from(0)
        win.present()


def s_download():
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    session = current().get_network_session()
    session.download_uri(BASE + "/file.bin")
    target = os.path.join(DOWNLOAD_DIR, "file.bin")
    check(wait_for(lambda: os.path.exists(target) and
                   os.path.getsize(target) == 64 * 1024, 15),
          "file.bin not saved in configured dir (dir has %s)" %
          os.listdir(DOWNLOAD_DIR))


def s_download_stays_closed():
    # A page can start a download by itself, and Eolie opened the file with
    # another app when it was done. The setting has a new name: Settings
    # used to save "on" for everyone who only looked at it.
    settings = App().settings
    settings.reset("open-finished-downloads")
    _open_settings()
    wait_for(lambda: False, 0.5)
    _leave_settings()
    for key in ("open-finished-downloads", "enable-suggestions"):
        check(settings.get_user_value(key) is None,
              "opening Settings saved %s" % key)
    settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))

    def download(name):
        done = []
        before = len(FILE_LAUNCHED)
        manager = App().download_manager
        signal = manager.connect("download-finish", lambda *a: done.append(1))
        page = _write_page(
            name + ".html", "<title>dl</title><a id='a' download='%s.bin' "
            "href='file.bin'>x</a><script>setTimeout(() => "
            "document.getElementById('a').click(), 300)</script>" % name)
        load(page)
        check(wait_for(lambda: done, 15), "%s was not downloaded" % name)
        manager.disconnect(signal)
        wait_for(lambda: False, 0.5)
        return FILE_LAUNCHED[before:]
    check(not download("closed"), "a page's download was opened")
    settings.set_value("open-finished-downloads", GLib.Variant("b", True))
    try:
        check(download("opened"), "the setting does not open downloads")
    finally:
        settings.reset("open-finished-downloads")


def walk_widgets(widget, _seen=None):
    # Presenting an Adw.AlertDialog parents it on the window's dialog
    # host, next to the Adw.Dialog, not under it. A walk that starts at
    # the dialog still has to see that alert (bookmark folder delete).
    top = _seen is None
    if _seen is None:
        _seen = set()
    if widget in _seen:
        return
    _seen.add(widget)
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk_widgets(child, _seen)
        child = child.get_next_sibling()
    if not top or not isinstance(widget, Adw.Dialog):
        return
    root = widget.get_root()
    if root is None:
        return
    for extra in walk_widgets(root, _seen):
        if isinstance(extra, Adw.AlertDialog):
            yield extra


def _rows(listbox):
    rows = []
    row = listbox.get_row_at_index(0)
    i = 0
    while row is not None:
        rows.append(row)
        i += 1
        row = listbox.get_row_at_index(i)
    return rows


def s_downloads_popover():
    # A finished download is listed, the folder button opens that folder,
    # and activating the row opens the file. Both must use FileLauncher:
    # UriLauncher goes through the OpenURI portal, which refuses file://.
    # s_download already left file.bin, so this run is named file_1.bin.
    # Match that destination, and open the row before the folder button:
    # the folder button hides the popover and drops the rows.
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    from eolie.popover_downloads import DownloadsPopover, DownloadRow
    load(BASE + "/index.html")
    before = {d.get_destination()
              for d in App().download_manager.get_finished()}
    current().get_network_session().download_uri(BASE + "/file.bin")

    def new_destination():
        for download in App().download_manager.get_finished():
            dest = download.get_destination() or ""
            if dest and dest not in before and os.path.exists(dest):
                return dest
        return None

    target = wait_for(new_destination, 15)
    check(target, "download did not finish")
    button = window().toolbar.end._ToolbarEnd__download_button
    button.show()
    # A grabbing popup opened without real input is dismissed by the
    # compositor at once (a click opens it in the app).
    popover = DownloadsPopover(window())
    popover.set_autohide(False)
    popover.set_parent(button)
    popover.popup()
    check(wait_for(lambda: popover.get_mapped(), 5),
          "downloads popover did not open")
    shot(popover, "downloads-popover")
    try:
        rows = wait_for(lambda: [w for w in walk_widgets(popover)
                                 if isinstance(w, DownloadRow) and
                                 w.finished and
                                 w.download.get_destination() == target], 5)
        check(rows, "finished download not listed (%s)" % target)
        open_button = [w for w in walk_widgets(popover)
                       if isinstance(w, Gtk.Button) and
                       w.get_buildable_id() == "open_button"]
        check(open_button, "open-folder button missing")
        FILE_LAUNCHED.clear()
        LAUNCHED.clear()
        listbox = [w for w in walk_widgets(popover)
                   if isinstance(w, Gtk.ListBox)][0]
        listbox.emit("row-activated", rows[0])

        def opened_target():
            for uri in FILE_LAUNCHED:
                if not uri or not uri.startswith("file:"):
                    continue
                if GLib.filename_from_uri(uri)[0] == target:
                    return True
            return False

        check(wait_for(opened_target, 5),
              "finished download was not opened (%s, launched %s)" %
              (target, FILE_LAUNCHED))
        FILE_LAUNCHED.clear()
        open_button[0].emit("clicked")
        check(wait_for(lambda: any(u and u.rstrip("/").endswith("downloads")
                                   for u in FILE_LAUNCHED), 5),
              "open-folder button did not use FileLauncher (%s; "
              "uri launcher saw %s)" % (FILE_LAUNCHED, LAUNCHED))
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.5)


def s_history_calendar():
    # History view of the address-bar popover: the calendar selects today
    # and lists today's pages (GTK3 Calendar select_month/get_date tuple).
    from eolie.popover_uri_row import Row
    load(BASE + "/page3.html")
    uri_entry = window().toolbar.title.entry
    popover = uri_entry.popover
    uri_entry.focus("history")
    try:
        check(wait_for(lambda: popover.get_visible(), 5),
              "popover did not open")
        popover._stack.set_visible_child_name("history")
        today = GLib.DateTime.new_now_local()
        check(wait_for(lambda: popover._calendar.get_date().get_day_of_month()
                       == today.get_day_of_month(), 5),
              "calendar did not select today")
        check(wait_for(lambda: any(
            (popover._history_model.get_item(i).get_property("uri") or "")
            .endswith("page3.html")
            for i in range(popover._history_model.get_n_items())), 10),
              "today's history does not list page3.html")
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.5)


def s_private_download():
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    window().container.add_webview_for_uri(BASE + "/page3.html",
                                           LoadingType.FOREGROUND, True)
    private = wait_for(lambda: [w for w in webviews() if w.is_ephemeral], 10)
    check(private, "private tab not created")
    before = set(os.listdir(DOWNLOAD_DIR))
    private[0].get_network_session().download_uri(BASE + "/file.bin")
    check(wait_for(lambda: set(os.listdir(DOWNLOAD_DIR)) - before, 15),
          "private-tab download not saved to the configured folder")
    window().container.close_webview(private[0])


def s_redownload():
    from eolie.popover_downloads import DownloadRow
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    session = current().get_network_session()
    download = session.download_uri(BASE + "/file.bin")
    check(wait_for(lambda: download.get_estimated_progress() >= 1.0, 15),
          "first download did not finish")
    count = len(os.listdir(DOWNLOAD_DIR))
    row = DownloadRow(download, True)
    row._DownloadRow__button.set_icon_name("view-refresh-symbolic")
    row._on_button_clicked(None)
    check(wait_for(lambda: len(os.listdir(DOWNLOAD_DIR)) > count, 15),
          "re-download produced no new file")


def s_clear_data():
    from eolie.dialog_clear_data import ClearDataDialog
    load(BASE + "/index.html")
    dialog = ClearDataDialog()
    listbox = dialog._ClearDataDialog__listbox
    rows = wait_for(lambda: listbox.get_first_child(), 10)
    check(rows, "clear-data dialog listed no website data")
    check(wait_for(lambda: any(
        "127.0.0.1" in (listbox.get_row_at_index(i).item.get_name())
        for i in range(50) if listbox.get_row_at_index(i)), 5),
        "test site not listed before clearing")
    listbox.select_all()
    dialog._on_remove_clicked(None)
    check(wait_for(lambda: listbox.get_first_child() is None, 5),
          "rows not removed after clear")
    # Ask WebKit again: the data itself must be gone, not just the rows.
    # remove() finishes after the rows are gone, so poll the fetch.
    manager = WebKit.NetworkSession.get_default().get_website_data_manager()
    left = ["pending"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and left:
        fetched = []
        manager.fetch(WebKit.WebsiteDataTypes.ALL, None,
                      lambda m, r: fetched.append(m.fetch_finish(r)))
        if not wait_for(lambda: fetched, 5):
            break
        left = [d.get_name() for d in fetched[0] if "127.0.0.1" in d.get_name()]
        if left:
            wait_for(lambda: False, 0.2)
    check(not left, "data still stored after clear: %s" % left)

    # Cookies are per space. Clearing Work must not clear Default.
    from eolie.spaces import DEFAULT_SPACE, PALETTE
    from gi.repository import Adw
    work = App().spaces.add("Work", PALETTE[1], "💼")

    def read_cookie(page):
        out = []
        page.evaluate_javascript(
            "document.cookie", -1, None, None, None,
            lambda w, r: out.append(
                w.evaluate_javascript_finish(r).to_string()))
        wait_for(lambda: out, 3)
        return out[0] if out else ""

    try:
        if window().space != DEFAULT_SPACE:
            window().set_space(DEFAULT_SPACE)
        load(BASE + "/index.html")
        _js("document.cookie = 'who=default; path=/'; document.cookie")
        default_page = current()
        work_page = window().container.add_webview_for_uri(
            BASE + "/page2.html", LoadingType.FOREGROUND, space=work.id)
        check(wait_for(lambda: work_page.get_uri() and
                       not work_page.is_loading(), 10),
              "Work page did not load")
        work_page.evaluate_javascript(
            "document.cookie = 'who=work; path=/'; 1",
            -1, None, None, None, None, None)
        check(wait_for(lambda: "who=work" in read_cookie(work_page), 5),
              "Work cookie was not set (%r)" % read_cookie(work_page))
        check("who=default" in read_cookie(default_page),
              "Default cookie missing before clear")
        dialog = ClearDataDialog()
        combos = [w for w in walk_widgets(dialog) if isinstance(w, Adw.ComboRow)]
        check(combos, "clear data has no space chooser")
        combo = combos[0]
        model = combo.get_model()
        labels = [model.get_string(i) for i in range(model.get_n_items())]
        check("Work" in labels and "All spaces" in labels,
              "space chooser is %s" % labels)
        check(labels[combo.get_selected()] == "Default",
              "chooser did not start on the window's space (%s)" % labels)
        combo.set_selected(labels.index("Work"))
        listbox = dialog._ClearDataDialog__listbox
        check(wait_for(lambda: any(
            "127.0.0.1" in (listbox.get_row_at_index(i).item.get_name())
            for i in range(50) if listbox.get_row_at_index(i)), 5),
              "Work's site data was not listed")
        listbox.unselect_all()
        for i in range(50):
            row = listbox.get_row_at_index(i)
            if row is not None and "127.0.0.1" in row.item.get_name():
                listbox.select_row(row)
        dialog._on_remove_clicked(None)
        check(wait_for(lambda: "who=work" not in read_cookie(work_page), 5),
              "Work cookie survived clear (%r)" % read_cookie(work_page))
        check("who=default" in read_cookie(default_page),
              "clearing Work removed Default's cookie (%r)" %
              read_cookie(default_page))
    finally:
        for page in list(window().container.webviews):
            if page.space == work.id:
                wait_for(lambda page=page: not page.is_loading(), 8)
                if page in list(window().container.webviews):
                    window().container.close_webview(page)
        if App().spaces.get(work.id) is not None:
            App().spaces.remove(work.id)


def s_content_blockers():
    names = ["block-ads"]
    blockers = [App().get_content_blocker(n) for n in names]
    enabled = [b for b in blockers if b is not None and b.enabled]
    check(enabled, "no enabled content blockers found")
    # block-ads downloads EasyList (~9 MB) 20 s after startup, then compiles
    ok = wait_for(lambda: all(b.filter is not None for b in enabled), 150)
    missing = [b.name for b in enabled if b.filter is None]
    check(ok, "filters never compiled for: %s" % missing)


def _phishing_builder():
    """tools/phishing_list.py, which runs on the server"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("phishing_list", os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "phishing_list.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _phishing_file(hosts, days=0):
    """The list as the server makes it, so many days old"""
    from datetime import datetime, timedelta, timezone
    return _phishing_builder().pack(
        hosts, datetime.now(timezone.utc) - timedelta(days=days))


def s_phishing_builder():
    # The server's part: which names are taken, and when nothing is written
    import io
    import zipfile
    builder = _phishing_builder()
    many = ["fake%d.pages.example" % i for i in range(5)]
    popular = {"google.com": 1, "amazon.ie": 2000, "box.com": 600,
               "pages.example": 5000, "tiny.example": 200000}
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w") as archive:
        archive.writestr("top-1m.csv", "".join(
            "%d,%s\r\n" % (place, host) for host, place in popular.items()))
    answers = {
        builder.CERT: "bank-pl.example\n# note\namazon.ie\n\nWWW.Upper.example.\n",
        builder.DATABASE: "\n".join(many + [
            "amazon.ie", "docs.google.com", "absa.box.com", "tiny.example",
            "x.tiny.example",
            "pages.example", "co.uk", "me.github.io", "github.io",
            "bücher.example", "bad host", "203.0.113.9", "a..b"]),
        builder.SUFFIXES: "// note\ncom\nie\nexample\nuk\nco.uk\nio\ngithub.io\n",
    }
    raw = {uri: text.encode("utf-8") for uri, text in answers.items()}
    raw[builder.POPULAR] = zipped.getvalue()
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, builder.NAME)
    least = {"cert": 2, "database": 5}
    seen = []
    real_pack = builder.pack
    builder.pack = lambda hosts, made: seen.append(hosts) or \
        real_pack(hosts, made)
    try:
        # An hour ago, so that "now" is not the right date by chance
        from datetime import timedelta
        builder.main(folder, raw.__getitem__, least,
                     datetime_now() - timedelta(hours=1))
        wanted = set(many) | {"bank-pl.example", "upper.example",
                              "x.tiny.example", "me.github.io",
                              "xn--bcher-kva.example", "203.0.113.9"}
        check(seen[-1] == wanted, "chosen: too many %r, missing %r" %
              (seen[-1] - wanted, wanted - seen[-1]))
        # The server sends the date of the file. With a later one than in
        # the list, "is there a newer list?" is always yes: 3 MB again
        from eolie.phishing import PhishingList
        with open(path, "rb") as f:
            made = PhishingList(f.read()).made.timestamp()
        check(int(os.stat(path).st_mtime) == made,
              "the date of the file is not the one in the list")
        with open(os.path.join(folder, "README.txt")) as f:
            check("Phishing.Database Contributors" in f.read(),
                  "the licence of Phishing.Database is missing")
        # A source that is suddenly almost empty
        for (uri, text) in ((builder.CERT, b"one.example\n"),
                            (builder.DATABASE, b"\n".join(
                                b"n%d.example" % i for i in range(2)))):
            broken = dict(raw)
            broken[uri] = text
            try:
                builder.main(folder, broken.__getitem__, least)
                check(False, "a list was made from %r" % text)
            except SystemExit:
                pass
        # Each source has enough, but the result is much smaller
        small = dict(raw)
        small[builder.DATABASE] = b"\n".join(
            b"n%d.example" % i for i in range(5))
        with open(path, "wb") as f:
            f.write(real_pack({"x%d.example" % i for i in range(100)},
                              datetime_now()))
        with open(path, "rb") as f:
            first = f.read()
        try:
            builder.main(folder, small.__getitem__, least)
            check(False, "a list of 7 names replaced one of 100")
        except SystemExit:
            pass
        with open(path, "rb") as f:
            check(f.read() == first, "a refused list was written")
    finally:
        shutil.rmtree(folder)


def datetime_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def s_phishing_list():
    # Reading the file: which addresses match, and files that are refused
    from eolie.phishing import PhishingList
    good = _phishing_file({"fake.example", "me.github.io", "203.0.113.9",
                           "xn--bcher-kva.example"})
    found = PhishingList(good)
    for uri, wanted in (
            ("https://fake.example/", True),
            ("http://WWW.Fake.Example:8080/a?b#c", True),
            ("https://login.fake.example./", True),
            ("https://a.b.c.me.github.io/", True),
            ("https://github.io/", False),
            ("https://other.github.io/", False),
            ("https://notfake.example/", False),
            ("https://example/", False),
            ("https://good.example/?u=https://fake.example/", False),
            ("https://fake.example@good.example/", False),
            ("https://good.example@fake.example/", True),
            ("https://bücher.example/", True),
            ("http://203.0.113.9/login", True),
            ("http://1.203.0.113.9/", False),
            ("http://[::1]/", False),
            ("http://[bad/", False),
            ("file:///fake.example", False),
            ("about:blank", False), ("", False), (None, False)):
        check(found.match(uri) is wanted, "%r is %s" % (uri, not wanted))
    head, _nl, keys = good.partition(b"}\n")
    for name, raw in (("nothing", b""), ("a web page", b"<!doctype html>"),
                      ("half a file", good[:-6]),
                      ("a changed file", good[:-1] + bytes([good[-1] ^ 1])),
                      ("no names", _phishing_file(set())),
                      ("another version", b"EOLIE-PHISHING 2" + good[16:]),
                      ("a list as head", b"EOLIE-PHISHING 1\n[]\n" + keys)):
        try:
            PhishingList(raw)
            check(False, "%s was accepted as the list" % name)
        except ValueError:
            pass


def s_phishing_update():
    # Once a day, a newer list replaces the old one. A failure, an older
    # list or rubbish does not. Eolie says how old its list is.
    from eolie.phishing import PhishingProtection
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "phishing.list")
    asked = []

    def answer(status, raw):
        return lambda made: asked.append(made) or (status, raw)

    def broken(made):
        raise OSError("offline")

    try:
        protection = PhishingProtection(path)
        check(protection.made is None and protection.stale and
              not protection.is_listed("https://fake.example/"),
              "a list out of nowhere")
        check(protection.due(), "no list, and no download is due")
        check(protection.update(answer(200, _phishing_file(
            {"old.example"}, 9))), "the first list was refused")
        check(asked == [None], "asked with %r" % asked)
        check(protection.is_listed("https://old.example/") and
              protection.stale, "a list of 9 days ago is not called old")
        check(not protection.due(), "due again at once")
        os.utime(path, (time.time() - 90000,) * 2)
        check(protection.due(), "not due after 25 hours")
        for what, get in (("offline", broken), ("404", answer(404, b"")),
                          ("rubbish", answer(200, b"<html>")),
                          ("an older list", answer(200, _phishing_file(
                              {"older.example"}, 20)))):
            check(not protection.update(get), "%s was taken" % what)
            check(protection.is_listed("https://old.example/"),
                  "%s lost the list" % what)
            check(protection.due(), "%s counts as an update" % what)
        check(asked[-1] == protection.made, "did not say which list it has")
        check(protection.update(answer(304, b"")) and not protection.due(),
              "nothing new: still due")
        check(protection.stale, "304 made an old list new")
        check(protection.update(answer(200, _phishing_file(
            {"new.example"}))) and not protection.stale and
            protection.is_listed("https://new.example/") and
            not protection.is_listed("https://old.example/"),
            "the new list is not in use")
        # The next start reads it from the disk
        check(PhishingProtection(path).is_listed("https://new.example/"),
              "the list was not kept")
        with open(path, "wb") as f:
            f.write(b"broken")
        check(PhishingProtection(path).due(),
              "a broken file on the disk is kept for a day")
        App().settings.set_boolean("phishing-protection", False)
        check(not protection.is_listed("https://new.example/") and
              not protection.due(), "switched off, but still at work")
    finally:
        App().settings.reset("phishing-protection")
        shutil.rmtree(folder)


def _phishing_page():
    return _js("document.body && document.body.dataset.eolie || ''") == \
        "phishing"


def _phishing_press(button):
    check(_js("document.getElementById('%s').click(); 'pressed'" % button) ==
          "pressed", "no %s button" % button)


def s_phishing_warning():
    # A listed site shows the warning in place of the page, however it is
    # opened, and the site's own page never shows. "localhost" is the fake.
    from eolie.phishing import PhishingList
    fake = BASE.replace("127.0.0.1", "localhost")
    protection = App().phishing
    asked = []
    real_get = Handler.do_GET

    def do_GET(handler):
        asked.append((handler.headers.get("Host", ""), handler.path))
        if handler.path == "/to-fake":
            handler.send_response(302)
            handler.send_header("Location", fake + "/page2.html")
            handler.end_headers()
            return
        real_get(handler)

    def warned(what):
        check(wait_for(_phishing_page, 8), "no warning: %s (%s, %r)" % (
            what, current().get_uri(), current().get_title()))
        check((current().get_uri() or "").startswith(fake),
              "the address bar has %r" % current().get_uri())

    before = protection.list
    try:
        Handler.do_GET = do_GET
        protection.list = PhishingList(_phishing_file({"localhost"}))
        # Earlier scenarios open this address for real. The check below
        # is only that the warning itself did not store it.
        history_id = App().history.get_id(fake + "/page2.html")
        if history_id is not None:
            App().history.remove(history_id)
        check(load(BASE + "/index.html"), "a good page did not load")
        page = current()
        page.load_uri(fake + "/page2.html")
        warned("typed address")
        check("localhost" in _js("document.body.innerText"),
              "the warning does not name the site")
        shot(page, "phishing_warning")

        def reached():
            return [path for host, path in asked
                    if host.startswith("localhost")]
        check(not reached(), "the fake site was asked for %r" % reached())
        # Right after another address
        page.load_uri(BASE + "/index.html")
        page.load_uri(fake + "/page2.html")
        warned("second of two addresses")
        check(not reached(), "the fake site was asked for %r" % reached())
        # The page cannot be read, and a new try warns again
        page.reload()
        wait_for(lambda: False, 0.7)
        warned("reload")
        _phishing_press("back")
        check(wait_for(lambda: page.get_uri() == BASE + "/index.html" and
                       not page.is_loading(), 8),
              "Go back went to %s" % page.get_uri())
        check(load(BASE + "/index.html?again"), "the page did not load again")
        _js("location.href = '%s/page2.html'; 1" % fake)
        warned("link")
        check(load(BASE + "/index.html"), "leaving the warning failed")
        page.load_uri(BASE + "/to-fake")
        warned("redirect")
        check(load(BASE + "/index.html"), "leaving the warning failed")
        # A frame does not replace a whole good page
        _js("var f = document.createElement('iframe');"
            "f.src = '%s/page2.html'; document.body.append(f); 1" % fake)
        wait_for(lambda: False, 1)
        check(page.get_uri() == BASE + "/index.html" and not _phishing_page(),
              "a frame put the warning over a good page")
        check(App().history.get_id(fake + "/page2.html") is None,
              "the fake site is in the history")
        # Another page cannot press the button
        _js("location.href = 'accept://guess/open'; 1")
        wait_for(lambda: False, 0.5)
        page.load_uri(fake + "/page2.html")
        warned("after a guess")
        _phishing_press("open")
        check(wait_for(lambda: (page.get_uri() or "").startswith(fake) and
                       not page.is_loading() and not _phishing_page(), 8),
              "Open anyway did not open the page")
        check(load(fake + "/index.html"), "it warned again after the answer")
        protection.forget()
        # With nothing to go back to: the start page, not a closed tab
        before_tab = len(reached())
        window().container.add_webview_for_uri(
            fake + "/page2.html", LoadingType.FOREGROUND)
        check(wait_for(lambda: current() is not page, 5), "no new tab")
        warned("new tab")
        check(len(reached()) == before_tab, "a new tab asked the fake site")
        _phishing_press("back")
        check(wait_for(tab_is_empty, 8), "Go back in a new tab shows %s" %
              current().get_uri())
        window().container.close_webview(current())
        App().settings.set_boolean("phishing-protection", False)
        check(load(fake + "/page2.html"), "switched off, but it still warns")
    finally:
        Handler.do_GET = real_get
        protection.list = before
        protection.forget()
        App().settings.reset("phishing-protection")
        load(BASE + "/index.html")


def s_phishing_setting():
    # The switch says how old the list is, and warns when it is old
    from eolie.phishing import PhishingList
    protection = App().phishing
    before = protection.list
    try:
        for days, wanted, old in ((None, "not been downloaded", True),
                                  (1, "List of", False),
                                  (30, "out of date", True)):
            protection.list = None if days is None else PhishingList(
                _phishing_file({"fake.example"}, days))
            view, _root = _open_settings()
            row = view._SettingsView__phishing_row
            check(wanted in row.get_subtitle(),
                  "%s days: %r" % (days, row.get_subtitle()))
            check(row.has_css_class("warning") is old,
                  "%s days: the warning colour is wrong" % days)
            _leave_settings()
        check(App().settings.get_user_value("phishing-protection") is None,
              "looking at the settings saved the switch")
    finally:
        protection.list = before


def s_old_phishing_list():
    # The list Eolie downloaded was last updated in March 2021. Nothing asks
    # for it any more, and what it left on the disk goes.
    from eolie.content_blocker import ContentBlocker, remove_old_filter
    check(App().get_content_blocker("block-phishing") is None,
          "the old phishing list is still in use")
    folder = os.path.join(EOLIE_DATA_PATH, "content_blocker_json")
    left = [os.path.join(folder, name) for name in
            ("block-phishing.json", "exceptions_block-phishing.json")]
    for path in left:
        with open(path, "w") as f:
            f.write("[]")
    store = WebKit.UserContentFilterStore.new(ContentBlocker._DB_PATH)
    stored = []

    def ids():
        got = []
        store.fetch_identifiers(None, lambda source, result: got.append(
            source.fetch_identifiers_finish(result)))
        wait_for(lambda: got, 5)
        return got[0]
    rule = [{"trigger": {"url-filter": "x"}, "action": {"type": "block"}}]
    store.save("block-phishing", GLib.Bytes(json.dumps(rule).encode()), None,
               lambda source, result: stored.append(
                   source.save_finish(result)))
    check(wait_for(lambda: stored, 10) and "block-phishing" in ids(),
          "the test could not store a filter")
    remove_old_filter("block-phishing")
    check(wait_for(lambda: "block-phishing" not in ids(), 5),
          "the compiled list stayed on the disk")
    check(not any(os.path.exists(path) for path in left),
          "the downloaded list stayed on the disk")


def s_newest_address_wins():
    # While Eolie starts, a queued load waits. The start page was still
    # sent to WebKit after an address typed meanwhile, and could replace it.
    asked = []

    def on_policy(view, decision, decision_type):
        if decision_type == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
            asked.append(decision.get_navigation_action()
                         .get_request().get_uri())
        return False
    page = current()
    policy_id = page.connect("decide-policy", on_policy)
    try:
        page.load_uri(BASE + "/index.html?start")
        page.load_uri(BASE + "/index.html?typed")
        check(wait_for(lambda: not page.is_loading() and
                       (page.get_uri() or "").endswith("?typed"), 10),
              "it shows %s" % page.get_uri())
        wait_for(lambda: False, 0.3)
        check(asked == [BASE + "/index.html?typed"], "asked for %s" % asked)
        # The same address twice in a row is still loaded
        del asked[:]
        page.load_uri(BASE + "/index.html?typed")
        page.load_uri(BASE + "/index.html?typed")
        check(wait_for(lambda: asked, 5), "not loaded again")
        wait_for(lambda: not page.is_loading(), 5)
    finally:
        page.disconnect(policy_id)


def s_no_busy_loops():
    load(BASE + "/page3.html")
    # The bar keeps stepping on a 10 ms timeout after the load has finished.
    # That animation is its job. Stop it so the idle window measures stuck
    # callbacks, not a slow progress crawl.
    window().toolbar.title.entry.progress.hide()
    before = CALLBACK_RUNS.copy()
    wait_for(lambda: False, 2)
    delta = {k: v - before[k] for k, v in CALLBACK_RUNS.items()
             if v - before[k] > 0}
    if os.environ.get("EXERCISE_VERBOSE"):
        print("[exercise] callbacks during idle 2 s: %s" % delta, flush=True)
    # SmoothProgressBar steps on a 10 ms timeout until the bar reaches 1.
    # A slow load keeps that going for more than 50 ticks. It is not stuck.
    busy = {k: v for k, v in delta.items()
            if v > 50 and k != "SmoothProgressBar.__set_fraction"}
    check(not busy, "callbacks re-running in an idle 2 s: %s" % busy)


def s_address_bar_typing():
    # Typing opens the suggestions popover. It must not take keyboard focus
    # (GTK3 upstream: set_modal(False); GTK4: autohide False), or the first
    # key moves focus out of the entry and the user cannot type.
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    popover = uri_entry.popover
    entry.grab_focus()
    wait_for(lambda: False, 0.3)
    entry.set_text("")
    entry.set_text("eolie")
    entry.set_position(-1)
    try:
        check(wait_for(lambda: popover.get_visible(), 5),
              "suggestions popover did not open while typing")
        wait_for(lambda: False, 1)
        check(popover.get_visible(), "suggestions popover closed by itself")
        check(entry.get_text().startswith("eolie"),
              "typed text was cleared (got %r)" % entry.get_text())
        focus = window().get_focus()
        check(focus is not None and focus.is_ancestor(entry),
              "keyboard focus left the address bar (now on %s)" %
              type(focus).__name__)
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.5)


def s_address_bar_click():
    # Idle, the URI is a button. A click on it uncovers the entry and opens
    # suggestions. The old title overlay sat on the entry and ate the click.
    # The icons at the end stay clickable, and letters are not eaten.
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    button = uri_entry.location_button
    icons = uri_entry._UriEntry__icons
    check(wait_for(lambda: button.get_width() > 20, 3),
          "address row has no size")
    check(not uri_entry.editing, "entry is up before the click")
    shot(window().toolbar.headerbar, "location-row")
    width, height = button.get_width(), button.get_height()
    for fraction in (0.2, 0.5, 0.8):
        ok, point = button.compute_point(window(), Graphene.Point().init(
            width * fraction, height / 2))
        picked = window().pick(point.x, point.y, Gtk.PickFlags.DEFAULT)
        check(picked is not None and (picked is button or
                                      picked.is_ancestor(button)),
              "a click at %d%% of the address hits %s, not the URI" %
              (fraction * 100, type(picked).__name__ if picked else None))
    buttons = [w for w in walk_widgets(icons)
               if isinstance(w, Gtk.Button) and w.get_mapped()]
    check(buttons, "no address bar icon shown")

    def pick_icon():
        ok, point = buttons[0].compute_point(window(), Graphene.Point().init(
            buttons[0].get_width() / 2, buttons[0].get_height() / 2))
        return window().pick(point.x, point.y, Gtk.PickFlags.DEFAULT)
    # The icon is mapped a little before it has its place
    wait_for(lambda: pick_icon() is buttons[0] or
             pick_icon().is_ancestor(buttons[0]), 3)
    picked = pick_icon()
    check(picked is buttons[0] or picked.is_ancestor(buttons[0]),
          "address bar icon not clickable (hits %s)" %
          (type(picked).__name__ if picked else None))
    uri_entry.focus()
    controller = [c for c in [entry.observe_controllers().get_item(i)
                              for i in range(entry.observe_controllers()
                                             .get_n_items())]
                  if isinstance(c, Gtk.EventControllerKey)][0]
    check(not controller.emit("key-pressed", Gdk.keyval_from_name("a"), 0,
                              0), "the address bar's key handler eats letters")
    window().container.webview.grab_focus()
    check(wait_for(lambda: not uri_entry.editing, 3), "still editing")
    popover = uri_entry.popover
    button.emit("clicked")
    try:
        check(wait_for(lambda: popover.get_visible(), 5),
              "clicking the address bar did not open its popover")
        wait_for(lambda: False, 1)
        check(popover.get_visible(), "address bar popover closed by itself")
        check(uri_entry.editing, "click did not show the entry")
        focus = window().get_focus()
        check(focus is not None and (focus is entry or
                                     focus.is_ancestor(entry)),
              "after a click, keyboard focus is on %s, not the address bar"
              % type(focus).__name__)
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.3)


def s_address_bar_no_page():
    # Bugsink EOLIE-3: a click on the idle address bar is queued, and it
    # can run after the showing page was removed and before the next one
    # is shown. focus() must still uncover the entry and open suggestions.
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    button = uri_entry.location_button
    popover = uri_entry.popover
    stack = window().container._stack
    page = stack.get_visible_child()
    check(page is not None, "no page to hide")
    stack._Stack__visible_child = None
    try:
        check(window().container.webview is None, "a page is still current")
        button.emit("clicked")
        check(wait_for(lambda: uri_entry.editing and popover.get_visible(), 3),
              "clicking the address bar with no page did not open it")
        focus = window().get_focus()
        check(focus is not None and (focus is entry or
                                     focus.is_ancestor(entry)),
              "keyboard focus is on %s, not the address bar" %
              type(focus).__name__)
        popover.popdown()
        check(wait_for(lambda: not popover.get_visible() and
                       not uri_entry.editing, 3),
              "closing suggestions with no page left the address bar open")
        check(uri_entry.placeholder.get_text() == "Search or enter address",
              "the idle row kept %r" % uri_entry.placeholder.get_text())
        focus = window().get_focus()
        check(focus is None or (focus is not entry and
                                not focus.is_ancestor(entry)),
              "the covered entry kept the keyboard (%s)" %
              (type(focus).__name__ if focus else None))
        controllers = entry.observe_controllers()
        controller = [controllers.get_item(i)
                      for i in range(controllers.get_n_items())
                      if isinstance(controllers.get_item(i),
                                    Gtk.EventControllerKey)][0]
        controller.emit("key-pressed", Gdk.KEY_Return, 0, 0)
        controller.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
        check(window().container.webview is None,
              "a key with no page opened one")
    finally:
        popover.popdown()
        stack._Stack__visible_child = page
        window().container.set_visible_webview(page)
        page.grab_focus()
        wait_for(lambda: not uri_entry.editing, 3)


def s_address_bar_enter():
    # Real keys: type an address + Enter opens that site, words + Enter
    # search, Escape closes the suggestions. The key handler sat in the
    # bubble phase, after Gtk.Text, which takes Enter for itself: the
    # handler never ran, and only clicking a search suggestion loaded.
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    popover = uri_entry.popover
    for typed, expected in (("example.invalid", "http://example.invalid"),
                            ("eolie test words", None)):
        load(BASE + "/index.html")
        uri_entry.focus()   # Ctrl+L: focus and select, popover stays down
        check(not popover.get_visible(), "Ctrl+L opened the popover")
        keys(typed)
        check(wait_for(lambda: entry.get_text().startswith(typed), 3),
              "typed %r, address bar shows %r" % (typed, entry.get_text()))
        wait_for(lambda: False, 1)     # suggestions arrive
        keys(Gdk.KEY_Return)
        loaded = wait_for(lambda: current().loaded_uri if
                          current().loaded_uri and "index.html" not in
                          current().loaded_uri else None, 5)
        if expected:
            check(loaded and loaded.rstrip("/") == expected,
                  "typing %r + Enter loaded %r" % (typed, loaded))
        else:
            check(loaded and "eolie" in loaded and "words" in loaded and
                  not loaded.startswith(BASE),
                  "search %r + Enter loaded %r" % (typed, loaded))
        check(wait_for(lambda: not popover.get_visible(), 3),
              "suggestions still shown after Enter")
    load(BASE + "/index.html")
    uri_entry.focus()   # Ctrl+L: focus and select, popover stays down
    check(not popover.get_visible(), "Ctrl+L opened the popover")
    keys("abc", Gdk.KEY_Escape)
    check(wait_for(lambda: not popover.get_visible(), 3),
          "Escape did not close the address bar suggestions")
    check(current().loaded_uri.endswith("index.html"),
          "Escape loaded %r" % current().loaded_uri)


def s_address_bar_open_row():
    # Clicking a suggestion/history row loads it (GTK3 did this from an
    # EventBox handler that the port left unconnected).
    from eolie.popover_uri_row import Row
    load(BASE + "/page2.html")
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    popover = uri_entry.popover
    entry.grab_focus()
    wait_for(lambda: False, 0.3)
    entry.set_text("")
    entry.set_text("page2")
    entry.set_position(-1)

    def page2_row():
        box = popover._search_box
        child = box.get_first_child()
        while child is not None:
            if isinstance(child, Row) and \
                    (child.item.get_property("uri") or "").endswith(
                        "page2.html"):
                return child
            child = child.get_next_sibling()
    try:
        row = wait_for(page2_row, 10)
        check(row, "history row for page2.html never appeared")
        controllers = row.observe_controllers()
        check(any(isinstance(controllers.get_item(i), Gtk.GestureClick)
                  for i in range(controllers.get_n_items())),
              "row has no click handler")
        row.open_item(1)
        check(wait_for(lambda: current().get_uri() == BASE + "/page2.html" and
                       not current().is_loading(), 10),
              "clicking the row did not load page2 (at %s)" %
              current().get_uri())
        check(wait_for(lambda: not popover.get_visible(), 5),
              "popover still open after opening a row")
    finally:
        popover.popdown()
        entry.set_text("")
        wait_for(lambda: False, 0.5)


def s_file_upload():
    # <input type=file> opens our chooser (run-file-chooser); the chosen
    # file must reach the page. The real dialog is a desktop portal, so a
    # stub stands in for the user picking a file.
    upload = os.path.join(TMP, "upload.txt")
    with open(upload, "w") as f:
        f.write("hello")
    with open(os.path.join(SITE, "upload.html"), "w") as f:
        f.write("<input type='file' id='f'>")
    calls = []
    orig_open, orig_finish = Gtk.FileDialog.open, Gtk.FileDialog.open_finish

    def fake_open(dialog, parent, cancellable, callback, *args):
        calls.append(dialog)
        GLib.idle_add(lambda: callback(dialog, None, *args) and False)
    Gtk.FileDialog.open = fake_open
    Gtk.FileDialog.open_finish = lambda dialog, result: \
        Gio.File.new_for_path(upload)
    try:
        load(BASE + "/upload.html")
        current().run_javascript("document.getElementById('f').click();",
                                 None, None)
        check(wait_for(lambda: calls, 10), "file chooser never opened")
        check(wait_for(lambda: _input_name() == "upload.txt", 5),
              "page did not receive the file (input has %r)" %
              _input_name())
    finally:
        Gtk.FileDialog.open = orig_open
        Gtk.FileDialog.open_finish = orig_finish


def _input_name():
    names = []
    current().evaluate_javascript(
        "document.getElementById('f').files.length ? "
        "document.getElementById('f').files[0].name : ''",
        -1, None, None, None,
        lambda w, r: names.append(w.evaluate_javascript_finish(r).to_string()))
    wait_for(lambda: names, 2)
    return names[0] if names else None


def s_inline_completion():
    from eolie.sqlcursor import SqlCursor
    host = BASE.split("://")[1]
    # Servers of other scenarios have the same address and another port
    with SqlCursor(App().history, True) as sql:
        sql.execute("DELETE FROM history WHERE uri LIKE '%127.0.0.1:%'")
    load(BASE + "/page2.html")
    check(wait_for(lambda: App().history.get_match("127.0.0"), 10),
          "visited page not in history")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    # Typing pops up the suggestions popover. Wayland only maps a grabbing
    # popup in response to real input, so here it is dismissed at once and
    # its "closed" handler clears the entry: keep it shut for this test.
    popover = uri_entry.popover
    popover.popup = lambda *args: None
    entry.grab_focus()            # like a user clicking the address bar
    wait_for(lambda: False, 0.3)
    entry.set_text("")
    wait_for(lambda: False, 0.3)
    entry.set_text("127.0")
    entry.set_position(-1)
    try:
        check(wait_for(lambda: entry.get_text() == host, 5),
              "typing '127.0' did not inline-complete to %r (got %r)" %
              (host, entry.get_text()))
        check(tuple(entry.get_selection_bounds())[-2:] == (5, len(host)),
              "completed suffix not selected (bounds %s)" %
              (entry.get_selection_bounds(),))
    finally:
        del popover.popup
        entry.set_text("")
        window().container.webview.grab_focus()
        wait_for(lambda: False, 0.5)


def s_external_link():
    page = os.path.join(SITE, "mail.html")
    with open(page, "w") as f:
        f.write("<a id='m' href='mailto:someone@example.com'>mail</a>")
    load(BASE + "/mail.html")
    current().run_javascript("document.getElementById('m').click();",
                             None, None)
    check(wait_for(lambda: "mailto:someone@example.com" in LAUNCHED, 10),
          "mailto: link was not handed to the desktop (launched: %s)" %
          LAUNCHED)


def s_external_app():
    # A page opened any other app by itself. Now the person is asked, once
    # at a time, and a page that was refused cannot go on asking.
    def alerts():
        return [w for w in walk_widgets(window())
                if isinstance(w, Adw.AlertDialog) and w.get_mapped()]

    def go(uri):
        page.run_javascript("location = %s" % json.dumps(uri), None, None)
    LAUNCHED.clear()
    check(load(_write_page(
        "app.html", "<title>app</title><script>setTimeout(() => "
        "{ location = 'qa-app:from-timer' }, 300)</script>")),
        "page did not load")
    page = current()
    asked = wait_for(alerts, 5)
    check(not LAUNCHED, "a page opened another app: %s" % LAUNCHED)
    check(asked, "no question before another app")
    check("127.0.0.1" in asked[0].get_body() and
          "qa-app:from-timer" in asked[0].get_body(),
          "the question says %r" % asked[0].get_body())
    check(asked[0].get_default_response() == "cancel", "Enter would open it")
    page.run_javascript(
        "var f = document.createElement('iframe'); f.src = 'qa-app:frame';"
        "document.body.append(f)", None, None)
    wait_for(lambda: False, 0.7)
    check(len(alerts()) == 1, "%d questions at once" % len(alerts()))
    _answer(asked[0], "cancel")
    check(not LAUNCHED, "Cancel opened %s" % LAUNCHED)
    # Again by itself, also after a reload
    page.reload()
    wait_for(lambda: False, 1.5)
    check(not alerts() and not LAUNCHED, "a refused page asked again")
    # A press on a link asks again. WebKit takes this script for a press.
    go("qa-app:pressed")
    asked = wait_for(alerts, 5)
    check(asked, "no question after a press")
    _answer(asked[0], "open")
    check(wait_for(lambda: LAUNCHED == ["qa-app:pressed"], 3),
          "Open launched %s" % LAUNCHED)
    # Not addresses of apps
    for uri in ("data:text/plain,x", "blob:x"):
        page.run_javascript(
            "var f = document.createElement('iframe'); f.src = '%s';"
            "document.body.append(f)" % uri, None, None)
    wait_for(lambda: False, 0.7)
    check(not alerts() and len(LAUNCHED) == 1, "asked for a data: address")
    # Mail is what a person expects from a mail link
    go("mailto:a@example.com")
    check(wait_for(lambda: "mailto:a@example.com" in LAUNCHED, 5),
          "a mail link asks first")


def s_back_forward():
    # The toolbar buttons are Gtk.Buttons. A click emits "clicked". History
    # used to be reached only from a gesture that a Gtk.Button never delivers,
    # so the buttons looked live and did nothing.
    load(BASE + "/index.html")
    load(BASE + "/page2.html")
    actions = window().toolbar.actions
    back = actions._ToolbarActions__backward_button
    forward = actions._ToolbarActions__forward_button
    check(current().can_go_back(), "no back history after two loads")
    check(back.get_sensitive(), "back button stayed disabled")
    back.emit("clicked")
    check(wait_for(lambda: (current().get_uri() or "").endswith("index.html")
                   and not current().is_loading(), 10),
          "back button did not leave %s" % current().get_uri())
    check(forward.get_sensitive(), "forward button stayed disabled")
    forward.emit("clicked")
    check(wait_for(lambda: (current().get_uri() or "").endswith("page2.html")
                   and not current().is_loading(), 10),
          "forward button did not leave %s" % current().get_uri())
    # Long-press/right-click history menu on the back button
    actions = window().toolbar.actions
    button = actions._ToolbarActions__backward_button
    actions._ToolbarActions__show_menu(button)
    popover = wait_for(lambda: [c for c in iter_children(button)
                                if isinstance(c, Gtk.Popover)], 5)
    check(popover, "back history menu did not open")
    popover[0].popdown()


def iter_children(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        child = child.get_next_sibling()


def s_spell_languages():
    from eolie.menu_languages import LanguagesMenu, get_dictionary_codes
    check(get_dictionary_codes(), "no Hunspell dictionaries installed")
    menu = LanguagesMenu(BASE + "/index.html")
    listbox = menu._LanguagesMenu__listbox
    menu._on_map(listbox)
    check(listbox.get_row_at_index(0) is not None,
          "spell-check language list is empty")


def s_bundled_dictionary():
    # Every reported install has spell checking on. Enchant reads Hunspell
    # files only from its own search path, and the Flatpak runtime ships none.
    import shutil
    from eolie.menu_languages import (
        bundled_dictionary_dir, dictionary_source_directories,
        get_dictionary_codes, publish_bundled_dictionaries)
    bundled = bundled_dictionary_dir()
    check(os.path.isfile(os.path.join(bundled, "en_US.dic")) and
          os.path.isfile(os.path.join(bundled, "en_US.aff")),
          "Eolie does not ship an English Hunspell dictionary")
    extra = tempfile.mkdtemp()
    user = tempfile.mkdtemp()
    system = tempfile.mkdtemp()
    system_hit = tempfile.mkdtemp()
    try:
        for name in ("zz_ZZ.dic", "zz_ZZ.aff"):
            open(os.path.join(extra, name), "w").close()
        check("zz_ZZ" in get_dictionary_codes([extra]),
              "a dictionary directory was not listed")
        publish_bundled_dictionaries(user_dir=user, system_dirs=[system],
                                     source_dirs=[bundled])
        dic = os.path.join(user, "en_US.dic")
        check(os.path.islink(dic) and os.path.isfile(dic),
              "English dictionary was not linked where Enchant looks")
        check(os.path.isfile(os.path.join(user, "en_US.aff")),
              "English affix file was not linked")
        for name in ("en_US.dic", "en_US.aff"):
            open(os.path.join(system_hit, name), "w").close()
        publish_bundled_dictionaries(user_dir=user, system_dirs=[system_hit],
                                     source_dirs=[bundled])
        check(not os.path.lexists(dic),
              "bundled English replaced a dictionary Enchant already sees")
        # A host dictionary (Flatpak) is newer than ours: it goes first
        sources = dictionary_source_directories()
        check(sources[-1] == bundled,
              "the bundled dictionary is linked before the host's")
        # A link left by an install that has moved is repaired
        os.symlink(os.path.join(extra, "gone", "en_US.dic"), dic)
        os.symlink(os.path.join(extra, "gone", "en_US.aff"),
                   os.path.join(user, "en_US.aff"))
        publish_bundled_dictionaries(user_dir=user, system_dirs=[system],
                                     source_dirs=[bundled])
        check(os.path.isfile(dic), "a dead dictionary link was kept")
    finally:
        for path in (extra, user, system, system_hit):
            shutil.rmtree(path)


def s_translations():
    # po/ used to be git-ignored. The catalogs come back from upstream and
    # a string that is still in the app translates. Compiling does not
    # need the gettext package.
    import gettext
    import subprocess
    from eolie.translations import compile_catalogs
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    po = os.path.join(root, "po", "fr.po")
    check(os.path.isfile(po), "upstream French catalog po/fr.po is missing")
    dest = tempfile.mkdtemp()
    try:
        compile_catalogs(os.path.join(root, "po"), dest)
        catalog = gettext.translation("eolie", dest, languages=["fr"])
        check(catalog.gettext("Spell checking") ==
              "Correction orthographique",
              "French catalog did not translate Spell checking")
        check(catalog.gettext("New window") == "Nouvelle fenêtre",
              "French catalog did not translate New window")
        # The same English text has another translation in Shortcuts.ui
        german = gettext.translation("eolie", dest, languages=["de"])
        check(german.gettext("Default zoom level") ==
              "Standard-Vergrößerung", "msgctxt was ignored")
        check(german.pgettext("shortcut window", "Default zoom level") ==
              "Vergrößerungsstufe wiederherstellen",
              "the shortcut window's own translation is missing")
        # Chinese locales are zh_CN and zh_TW, not zh_Hans and zh_Hant
        for name in ("zh_CN", "zh_TW"):
            check(gettext.find("eolie", dest, languages=[name]),
                  "no catalog opens for %s" % name)
        # .ui files go through the C library's gettext, not Python's. That
        # needs a real locale, so ask a new process for one that exists.
        names = subprocess.run(["locale", "-a"], capture_output=True,
                               text=True).stdout.split()
        name = next((n for n in names if n.lower() in
                     ("de_de.utf8", "de_de.utf-8")), None)
        if name is not None:
            code = (
                "import sys; sys.path.insert(0, sys.argv[1])\n"
                "from eolie.translations import bind_translations\n"
                "bind_translations(sys.argv[2])\n"
                "import gi; gi.require_version('Gtk', '4.0')\n"
                "from gi.repository import Gtk\n"
                "b = Gtk.Builder()\n"
                "b.add_from_file(sys.argv[1] + '/data/LanguagesMenu.ui')\n"
                "print([o.get_label() for o in b.get_objects()\n"
                "       if isinstance(o, Gtk.Label)])\n")
            env = dict(os.environ, LC_ALL=name, LANGUAGE="de")
            result = subprocess.run(
                [sys.executable, "-c", code, root, dest], env=env,
                capture_output=True, text=True, timeout=60)
            check("Rechtschreibprüfung" in result.stdout,
                  ".ui files are not translated: %s%s" % (
                      result.stdout, result.stderr[-300:]))
    finally:
        import shutil
        shutil.rmtree(dest)
    with open(os.path.join(root, "meson.build")) as handle:
        build = handle.read()
    check("subdir('po')" in build,
          "translations are not installed by meson")


def s_new_tab_link():
    with open(os.path.join(SITE, "blank.html"), "w") as f:
        f.write("<a id='b' target='_blank' href='/page2.html'>new tab</a>")
    load(BASE + "/blank.html")
    opener = current()
    before = set(webviews())
    opener.run_javascript("document.getElementById('b').click();",
                          None, None)
    new = wait_for(lambda: [w for w in set(webviews()) - before
                            if (w.get_uri() or "").endswith("page2.html")], 10)
    check(new, "target=_blank link did not open page2 in a new tab")
    # Same WebContext as the opener: Eolie's URI schemes, spell checking
    # and settings are registered on it (GTK3 used new_with_related_view)
    check(new[0].get_context() == opener.get_context(),
          "new tab got a bare WebContext, not the opener's")


def s_context_menu():
    # Right-click on a link: Eolie replaces WebKit's "open in new window"
    # with its own page/private page/window items. The handler had the GTK3
    # (menu, event, hit) signature, so every right-click raised TypeError.
    from gi.repository import WebKit, GObject
    load(BASE + "/index.html")
    menu = WebKit.ContextMenu.new()
    menu.append(WebKit.ContextMenuItem.new_from_stock_action(
        WebKit.ContextMenuAction.OPEN_LINK_IN_NEW_WINDOW))
    hit = GObject.new(WebKit.HitTestResult,
                      context=int(WebKit.HitTestResultContext.LINK |
                                  WebKit.HitTestResultContext.DOCUMENT),
                      link_uri=BASE + "/page2.html")
    current().emit("context-menu", menu, hit)
    labels = [item.get_gaction().get_name() if item.get_gaction() else
              str(item.get_stock_action()) for item in menu.get_items()]
    check("open_new_page" in labels and "open_new_window" in labels,
          "Eolie's link items not added to the context menu (got %s)" %
          labels)


def s_save_as_image():
    # Context menu "Save page as image": WebKit 6 snapshots are Gdk.Texture;
    # the GTK3 code passed them to pixbuf_get_from_surface and failed.
    # Taller than the window: the picture is the whole page, not only what
    # is on screen
    load(_write_page("tall.html", "<body style='height: 3000px'>tall</body>"))
    FILE_LAUNCHED.clear()
    current()._WebViewMenuSignals__on_save_as_image_activate(None, None)
    shots = wait_for(lambda: [u for u in FILE_LAUNCHED
                              if u and "eolie-snapshot-" in u], 10)
    check(shots, "no snapshot image opened (launched %s)" % FILE_LAUNCHED)
    path = GLib.filename_from_uri(shots[0])[0]
    with open(path, "rb") as f:
        check(f.read(8) == b"\x89PNG\r\n\x1a\n", "snapshot is not a PNG")
        f.seek(20)
        height = int.from_bytes(f.read(4), "big")
    check(height >= 3000, "only %d px of a 3000 px page were saved" % height)
    os.unlink(path)


def s_no_font_dpi():
    # A desktop with no font DPI (0 or -1): WebKit's zoom became NaN and
    # stayed so, which broke zooming and saving a whole page as an image
    import math
    settings = Gtk.Settings.get_default()
    before = settings.get_property("gtk-xft-dpi")
    check(before > 0, "started with font DPI %s" % before)
    load(BASE + "/index.html")
    try:
        for dpi in (0, -1):
            settings.set_property("gtk-xft-dpi", dpi)
            wait_for(lambda: False, 0.3)
            check(settings.get_property("gtk-xft-dpi") > 0,
                  "font DPI stayed at %s" % dpi)
            check(math.isfinite(current().get_zoom_level()),
                  "zoom is %s after DPI %s" % (current().get_zoom_level(),
                                               dpi))
    finally:
        settings.set_property("gtk-xft-dpi", before)


def s_save_page():
    # Menu > Save page: FileDialog (was FileChooserNative), MHTML written
    target = os.path.join(TMP, "saved.mht")
    names = []
    orig = Gtk.FileDialog.save, Gtk.FileDialog.save_finish

    def fake_save(dialog, parent, cancellable, callback, *args):
        names.append(dialog.get_initial_name())
        GLib.idle_add(lambda: callback(dialog, None, *args) and False)
    Gtk.FileDialog.save = fake_save
    Gtk.FileDialog.save_finish = lambda d, r: Gio.File.new_for_path(target)
    try:
        load(BASE + "/index.html")
        window().toolbar.end.save_page()
        check(wait_for(lambda: names, 5), "save dialog never opened")
        check(names[0] == "index.mht",
              "suggested name %r, not from the title" % names[0])
        check(wait_for(lambda: os.path.exists(target) and
                       os.path.getsize(target) > 0, 10),
              "page not saved to the chosen file")
        with open(target, "rb") as f:
            check(b"MIME-Version" in f.read(2000), "saved file is not MHTML")
    finally:
        Gtk.FileDialog.save, Gtk.FileDialog.save_finish = orig


def s_close_typing_page():
    # Closing a page while typing in a textarea asks first (Adw.AlertDialog;
    # GTK3 Gtk.Dialog from QuitDialog.ui): Cancel keeps it, Close closes it.
    with open(os.path.join(SITE, "typing.html"), "w") as f:
        f.write("<title>typing</title><textarea id='t'></textarea>")
    window().container.add_webview_for_uri(BASE + "/typing.html",
                                           LoadingType.FOREGROUND)
    check(wait_for(lambda: current().get_title() == "typing" and
                   not current().is_loading(), 10), "typing page not loaded")
    page = current()
    page.run_javascript("document.getElementById('t').focus();", None, None)
    wait_for(lambda: False, 0.3)

    def alert():
        # mapped: a response before the dialog is shown does not close it
        return [w for w in walk_widgets(window())
                if isinstance(w, Adw.AlertDialog) and w.get_mapped()]
    for answer in ("cancel", "confirm"):
        window().container.try_close_webview(page)
        dialogs = wait_for(alert, 5)
        check(dialogs, "no confirmation when closing a page being typed in")
        # Click the button, as the user does. On this desktop the button
        # stays 0 px until the window is shown again; _answer does that.
        label = "_Cancel" if answer == "cancel" else "_Close"
        closed = []
        dialogs[0].connect("closed", lambda d: closed.append(1))
        _answer(dialogs[0], answer)
        check(closed, "dialog did not close on %s" % label)
        if answer == "cancel":
            check(page in webviews(), "Cancel closed the page anyway")
    check(wait_for(lambda: page not in webviews(), 5),
          "confirmed close did not close the page")


def _hang_page(name):
    """A page whose script loops forever 300 ms after it loads"""
    with open(os.path.join(SITE, name + ".html"), "w") as f:
        f.write("<title>%s</title><p>stuck</p><script>"
                "setTimeout(() => { for (;;) {} }, 300)</script>" % name)
    return BASE + "/%s.html" % name


def _stuck_page(name, win=None):
    """Open a looping page in win and wait until the loop runs"""
    win = win or window()
    win.container.add_webview_for_uri(_hang_page(name),
                                      LoadingType.FOREGROUND)
    check(wait_for(lambda: win.container.webview.get_title() == name and
                   not win.container.webview.is_loading(), 10),
          "%s page not loaded" % name)
    wait_for(lambda: False, 0.8)
    return win.container.webview


def s_page_not_responding():
    # Zofia's MacBook Air (0.12.1, 2026-12-21): WebKit's page process
    # spun at 100%, nothing loaded, and the window would not close. A stuck
    # page shows "isn't responding" with Stop page; stopping it offers a
    # reload; a stuck tab or window still closes.
    from eolie.container_notification import ContainerNotification

    def bar():
        found = []
        for w in walk_widgets(window()):
            if isinstance(w, ContainerNotification) and \
                    w.get_reveal_child():
                texts = [c.get_text() for c in walk_widgets(w)
                         if isinstance(c, Gtk.Label)]
                if any("isn't responding" in t for t in texts):
                    found.append(w)
        return found

    page = _stuck_page("hang")
    # WebKit flags a page only after real input (a click, a key): Eolie
    # asks the visible page itself, so a page that hangs untouched counts
    check(wait_for(lambda: window().container.webview_stuck(page), 12),
          "a page stuck in a loop was never seen as stuck")
    shown = wait_for(bar, 3)
    check(shown, "no \"isn't responding\" bar for a stuck page")
    stop = [w for w in walk_widgets(shown[0]) if isinstance(w, Gtk.Button)
            and w.get_label() == "Stop page"]
    check(stop, "the bar has no Stop page button")
    wait_for(lambda: False, 0.5)
    shot(window().container.overlay, "page-not-responding")
    stop[0].emit("clicked")
    check(wait_for(lambda: page.get_is_web_process_responsive() and
                   page.get_title() == "Page stopped", 5),
          "Stop page did not stop it (title %r)" % page.get_title())
    check(wait_for(lambda: not bar(), 3), "the bar stayed after Stop page")
    # Night mode must not reload the page. This one must stay stopped.
    # Reloading it runs the loop again, and a stuck process makes the
    # Clear data list wait forever for website data.
    # is_loading() is not the signal. On the Ubuntu 24.04 runner the
    # stopped document still reports loading more than 10 s after the
    # title is "Page stopped" (same WebKit 2.52 as 26.04, where the load
    # does finish). A reload replaces that title, or the new process
    # stops answering. The page is already showing the stopped document,
    # so wait for a change rather than for the current good state: the
    # first sample would pass even if a load starts a moment later.
    page.night_mode()
    reloaded = wait_for(
        lambda: page.get_title() != "Page stopped" or
        not page.get_is_web_process_responsive(), 6)
    check(not reloaded,
          "night mode reloaded a stopped page (title %r, responsive %s, "
          "loading %s)" % (page.get_title(),
                           page.get_is_web_process_responsive(),
                           page.is_loading()))

    # A stuck tab closes at once (it used to wait 3 s for a reply)
    page = _stuck_page("hang-tab")
    check(wait_for(lambda: window().container.webview_stuck(page), 12),
          "second stuck page never seen as stuck")
    window().container.try_close_webview(page)
    check(wait_for(lambda: page not in webviews(), 1.5),
          "a stuck tab did not close at once")
    check(wait_for(lambda: not bar(), 3), "the bar outlived its tab")

    # A window with a stuck page closes, even before WebKit flags it
    home = window()
    second = App().get_new_window()
    _stuck_page("hang-window", second)
    second.close()
    closed = wait_for(lambda: second not in App().get_windows(), 5)
    if not closed:
        second.destroy()
        wait_for(lambda: second not in App().get_windows(), 3)
    home.present()
    check(closed, "a window with a stuck page would not close")
    # Its process must not keep spinning: website data asks every page
    # process, and a stuck one left the Clear data dialog empty forever
    fetched = []
    manager = WebKit.NetworkSession.get_default().get_website_data_manager()
    manager.fetch(WebKit.WebsiteDataTypes.ALL, None,
                  lambda m, r: fetched.append(m.fetch_finish(r)))
    check(wait_for(lambda: fetched, 5),
          "a closed stuck page still runs (website data never answers)")


def _js(script):
    out = []

    def finish(webview, result):
        try:
            out.append(webview.evaluate_javascript_finish(result).to_string())
        except GLib.Error as e:
            # The page went away under the question (a new one is loading):
            # no answer. An error in the script itself still counts.
            if not e.matches(WebKit.JavascriptError.quark(),
                             WebKit.JavascriptError.INVALID_RESULT):
                raise
            out.append(None)
    current().evaluate_javascript(script, -1, None, None, None, finish)
    wait_for(lambda: out, 3)
    return out[0] if out else None


def s_js_dialogs():
    # alert/confirm/prompt popovers. GTK3 .ui widgets without "visible"
    # started hidden, GTK4 ones shown: the prompt entry showed on every
    # dialog, and Cancel on confirm() answered OK (the code reads "entry
    # shown" as "this is a prompt")
    from eolie.popover_javascript import JavaScriptPopover
    load(BASE + "/index.html")
    for kind, script, answer, expected in (
            ("alert", "alert('hi')", "ok_button", "undefined"),
            ("confirm", "confirm('sure?')", "cancel_button", "false"),
            ("confirm", "confirm('sure?')", "ok_button", "true"),
            ("prompt", "prompt('name?', 'eolie')", "ok_button", "eolie")):
        _js("window.__r = 'pending'; setTimeout(() => "
            "{ window.__r = String(%s); }, 0); 1" % script)
        found = wait_for(lambda: [w for w in walk_widgets(window())
                                  if isinstance(w, JavaScriptPopover) and
                                  w.get_mapped()], 5)
        check(found, "%s: no popover" % kind)
        popover = found[0]
        widgets = {w.get_buildable_id(): w for w in walk_widgets(popover)
                   if w.get_buildable_id()}
        shown = {k for k in ("entry", "ok_button", "cancel_button")
                 if widgets[k].get_visible()}
        want = {"alert": set(), "confirm": {"ok_button", "cancel_button"},
                "prompt": {"entry", "ok_button", "cancel_button"}}[kind]
        check(shown == want, "%s shows %s" % (kind, sorted(shown)))
        if answer in shown:
            widgets[answer].emit("clicked")
        else:
            popover.popdown()
        check(wait_for(lambda: _js("window.__r") == expected, 5),
              "%s answered %r, expected %r" % (kind, _js("window.__r"),
                                                expected))


def s_user_agent():
    # Per-site user agent dialog (Adw.Dialog; GTK3 Gtk.Dialog + TreeView):
    # choose the Firefox preset, save, and the page sees it after reload.
    # The default agent is this WebKit's own string, with Eolie/<version>
    # inserted. Ubuntu appears only when that library was built with it.
    from eolie.define import default_user_agent, eolie_user_agent
    from eolie.dialog_modify_ua import ModifyUADialog
    branded = ("Mozilla/5.0 (X11; Ubuntu; Linux x86_64) "
               "AppleWebKit/605.1.15 (KHTML, like Gecko) "
               "Version/60.5 Safari/605.1.15")
    plain = ("Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/60.5 Safari/605.1.15")
    got = eolie_user_agent(branded, "1.2.3+abc")
    check(got == branded.replace(" Safari/", " Eolie/1.2.3 Safari/"),
          "branded agent %r" % got)
    arm = eolie_user_agent(plain, "1.2.3")
    check("Ubuntu" not in arm and "Linux aarch64" in arm and
          "Eolie/1.2.3 Safari/" in arm, "plain agent %r" % arm)
    check("+" not in eolie_user_agent(branded, "1.2.3+abc"), "commit suffix")
    from gi.repository import WebKit
    library = WebKit.Settings().get_user_agent()
    built = default_user_agent("9.9.9")
    check(library.split(" AppleWebKit/", 1)[0] in built and
          "Eolie/9.9.9 Safari/" in built, "live agent %r" % built)
    load(BASE + "/index.html")
    uri = current().get_uri()
    dialog = ModifyUADialog(uri, window())
    dialog.show()
    adw = dialog._ModifyUADialog__dialog
    try:
        checks = dialog._ModifyUADialog__checks
        entry = dialog._ModifyUADialog__entry
        check(checks[0].get_active(), "default preset not selected")
        wait_for(lambda: False, 0.5)
        shot(adw, "user_agent")
        checks[1].set_active(True)
        check("Firefox/" in entry.get_text(), "preset did not fill the entry")
        entry.set_text("custom/1.0")
        check(not any(c.get_active() for c in checks),
              "a preset stayed checked for a custom user agent")
        checks[1].set_active(True)
        dialog._ModifyUADialog__on_save_clicked(None)
        wait_for(lambda: current().is_loading(), 2)
        wait_for(lambda: not current().is_loading(), 10)
        ua = _js("navigator.userAgent")
        check(ua and "Firefox/" in ua, "page sees user agent %r" % ua)
        # Empty override is Eolie's agent: Safari's format, Eolie/<version>
        App().websettings.set("user_agent", uri, "")
        current()._set_user_agent(current().get_uri())
        current().reload()
        wait_for(lambda: current().is_loading(), 2)
        wait_for(lambda: not current().is_loading(), 10)
        ua = _js("navigator.userAgent")
        want = default_user_agent(run_local.VERSION)
        check(ua == want, "default user agent %r" % ua)
    finally:
        App().websettings.set("user_agent", uri, "")
        if adw.get_mapped():
            close_dialog(adw)


def s_import_bookmarks():
    # Import dialog (Adw.Dialog; GTK3 Gtk.Dialog) lists the browsers found,
    # including Brave and Snap Firefox; a Brave import adds the bookmarks.
    # Uses a fake home: never reads the real browsers' data.
    import json
    from eolie.dialog_import_bookmarks import (bookmark_sources,
                                               ImportBookmarksDialog)
    home = os.path.join(TMP, "fake-home")
    brave = os.path.join(home, ".config/BraveSoftware/Brave-Browser")
    for profile in ("Default", "Profile 1"):
        os.makedirs(os.path.join(brave, profile), exist_ok=True)
        with open(os.path.join(brave, profile, "Bookmarks"), "w") as f:
            json.dump({"roots": {"bookmark_bar": {"children": [
                {"type": "folder", "name": "News", "children": [
                    {"type": "url", "name": "Brave %s" % profile,
                     "url": "https://brave-%s.example/" %
                     profile.replace(" ", "")}]}]}}}, f)
    snap_ff = os.path.join(home, "snap/firefox/common/.mozilla/firefox")
    os.makedirs(os.path.join(snap_ff, "abc.default"), exist_ok=True)
    open(os.path.join(snap_ff, "abc.default", "places.sqlite"), "w").close()
    with open(os.path.join(snap_ff, "profiles.ini"), "w") as f:
        f.write("[Profile0]\nName=default\nIsRelative=1\n"
                "Path=abc.default\n")
    labels = [label for (label, function, arg) in bookmark_sources(home)]
    check(labels == ["Firefox (Snap): default", "Brave", "Brave: Profile 1"],
          "sources found: %s" % labels)
    source = [s for s in bookmark_sources(home) if s[0] == "Brave"][0]
    source[1](source[2])
    check(App().bookmarks.get_id("https://brave-Default.example"),
          "Brave bookmark not imported")
    check(not App().bookmarks.get_id("https://brave-Profile1.example"),
          "imported from the wrong profile")
    dialog = ImportBookmarksDialog(window())
    dialog.show()
    adw = dialog._ImportBookmarksDialog__dialog
    try:
        wait_for(lambda: False, 0.5)
        check(adw.get_mapped(), "import dialog did not open")
    finally:
        if adw.get_mapped():
            close_dialog(adw)
        # Later scenarios share this profile. Drop the row this one imported
        # and the News folder the tree importer created for it. A leftover
        # folder is what s_bookmark_folders would treat as its own.
        row = App().bookmarks.get_id("https://brave-Default.example")
        news_id = None
        if row:
            parent_guid = App().bookmarks.get_parent_guid(row)
            parent_id = App().bookmarks.get_id_by_guid(parent_guid)
            if (parent_id is not None and
                    App().bookmarks.is_folder(parent_id) and
                    App().bookmarks.get_title(parent_id) == "News"):
                news_id = parent_id
            App().bookmarks.remove(row)
        if news_id is not None and App().bookmarks.get_uri(news_id):
            App().bookmarks.remove(news_id)


def s_page_popover():
    # Pages opened as a popover (LoadingType.POPOVER) with a title drop
    # down to switch between them (GTK3 ComboBoxText -> DropDown)
    from eolie.webview import WebView
    container = window().container
    popover = container._Container__popover
    pages = []
    for name in ("page2", "page3"):
        webview = WebView.new(window())
        webview.load_uri(BASE + "/%s.html" % name)
        container.popup_webview(webview)
        pages.append(webview)
    try:
        check(wait_for(lambda: popover.get_mapped(), 5),
              "page popover did not open")
        titles = popover._WebViewPopover__titles
        dropdown = popover._WebViewPopover__combobox
        stack = popover._WebViewPopover__stack
        check(wait_for(lambda: [titles.get_string(i).split(": ")[-1]
                                for i in range(titles.get_n_items())] ==
                       ["page2", "page3"], 10),
              "drop down titles: %s" % [titles.get_string(i) for i in
                                        range(titles.get_n_items())])
        check(stack.get_visible_child() is pages[1] and
              dropdown.get_selected() == 1, "newest page not shown")
        dropdown.set_selected(0)
        check(stack.get_visible_child() is pages[0],
              "choosing a title did not switch page")
        pages[1].emit("close")
        check(titles.get_n_items() == 1, "closed page still listed")
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.3)


def s_security_icon():
    # The idle row's lock opens the TLS popover (the entry's primary icon
    # still does, once the entry is uncovered). GTK3's handler took an
    # extra event argument and raised TypeError on click.
    from eolie.popover_tls import TLSPopover
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    uri_entry.lock_button.emit("clicked")
    popover = wait_for(lambda: [w for w in walk_widgets(window())
                                if isinstance(w, TLSPopover)], 5)
    check(popover, "security icon click opened no popover")
    popover[0].popdown()
    popover[0].unparent()


def _bad_certificate(name):
    # A self-signed certificate for 127.0.0.1
    key, crt = os.path.join(TMP, name + ".key"), os.path.join(TMP, name + ".crt")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-days", "1", "-keyout", key, "-out", crt, "-subj", "/CN=" + name,
         "-addext", "subjectAltName=IP:127.0.0.1"],
        check=True, capture_output=True)
    return crt, key


def _tls_server(*certificates):
    # An HTTPS site. server.current picks its certificate, and is the title
    import ssl
    contexts = {}
    for (crt, key) in certificates:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(crt, key)
        # A resumed session is not checked again, not even by a private page
        context.num_tickets = 0
        contexts[os.path.basename(crt)[:-4]] = context

    class TlsHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = ("<html><head><title>%s</title></head></html>" %
                    self.server.current).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    class TlsServer(http.server.ThreadingHTTPServer):
        def get_request(self):
            (sock, address) = self.socket.accept()
            return (contexts[self.current].wrap_socket(
                sock, server_side=True, do_handshake_on_connect=False),
                address)

        def handle_error(self, *args):
            # A refused certificate ends the handshake
            pass

    server = TlsServer(("127.0.0.1", 0), TlsHandler)
    server.current = next(iter(contexts))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "https://127.0.0.1:%d/" % server.server_address[1]


def _tls_warned(page):
    # The warning page is up, with its button. The page behind it never is.
    # WebKit may report a refused certificate as a cancelled load each time
    # Eolie tries. The person then sees "Failed to load" and presses Retry.
    for unused in range(6):
        if wait_for(lambda: page.bad_tls is not None, 4):
            break
        title = page.get_title()
        check(title is None or not title.endswith("-tls"),
              "THE PAGE WAS SHOWN WITHOUT A WARNING: %r" % title)
        print("[exercise] no warning yet, on screen: %r" % title, flush=True)
        if title == "Failed to load this web page":
            page.load_uri(page.get_uri())
    return page.bad_tls is not None and \
        wait_for(lambda: page.get_title() == "Connection is not secure" and
                 not page.is_loading(), 10)


def _press_accept(page):
    page.run_javascript("document.querySelector('button').click()", None, None)


def s_accept_tls():
    # Accepting a bad certificate must allow it on the page's network
    # session. WebKit 6 removed WebContext.allow_tls_certificate_for_host
    # (Bugsink EOLIE-2: Accept Risk and Proceed crashed in 0.12.3).
    certificate = _bad_certificate("accepted-tls")
    servers = []
    try:
        page = current()
        # WebKit reports some refused certificates (about 1 in 7) as a
        # cancelled load, which showed an error page without Accept.
        # Before accepting: that allows the certificate for the whole host.
        for unused in range(20):
            (extra, uri) = _tls_server(certificate)
            servers.append(extra)
            page.load_uri(uri)
            check(wait_for(lambda: page.bad_tls is not None, 5),
                  "a bad certificate showed %r" % page.get_title())
            wait_for(lambda: False, 0.05)
        (server, uri) = _tls_server(certificate)
        servers.append(server)
        page.load_uri(uri)
        check(_tls_warned(page), "no warning for a bad certificate")
        _press_accept(page)
        check(wait_for(lambda: page.get_title() == "accepted-tls", 15),
              "accepting the certificate did not load the page "
              "(title %r)" % page.get_title())
        check(page.get_uri() == uri, "accepted page is at %r" % page.get_uri())
    finally:
        for item in servers:
            item.shutdown()


def s_accept_tls_one_certificate():
    # An accepted certificate is that one, on that site. Any later
    # certificate was accepted too, and "shop.com.pl" was saved as "com.pl".
    (server, uri) = _tls_server(_bad_certificate("first-tls"),
                                _bad_certificate("second-tls"))
    db = App().websettings
    try:
        page = current()
        page.load_uri(uri)
        check(_tls_warned(page), "no warning for a bad certificate")
        first = page.bad_tls
        _press_accept(page)
        check(wait_for(lambda: page.get_title() == "first-tls", 15),
              "accepting did not load the page")
        button = window().toolbar.end._ToolbarEnd__tls_button
        check(wait_for(button.get_visible, 5),
              "no button to take the exception back")
        server.current = "second-tls"
        page.load_uri(uri + "again")
        check(_tls_warned(page), "no warning for another certificate")
        check(db.accepts_tls(uri, first), "the exception was not saved")
        check(not db.accepts_tls(uri, page.bad_tls),
              "the exception covers another certificate")
        db.accept_tls("https://shop.com.pl/", first)
        for other in ("https://bank.com.pl/", "https://com.pl/",
                      "https://www.shop.com.pl/", "https://shop.com.pl:8443/"):
            check(not db.accepts_tls(other, first),
                  "accepting shop.com.pl also accepts %s" % other)
        check(db.accepts_tls("https://shop.com.pl:443/x", first),
              "the exception does not hold for another page of the site")
        db.forget_tls("https://shop.com.pl/")
        check(not db.accepts_tls("https://shop.com.pl/", first),
              "the exception could not be taken back")
        # Private pages leave nothing behind
        server.current = "first-tls"
        db.forget_tls(uri)
        window().container.add_webview_for_uri(
            uri, LoadingType.FOREGROUND, True)
        private = current()
        check(private.is_ephemeral and _tls_warned(private),
              "no warning in a private page")
        _press_accept(private)
        check(wait_for(lambda: private.get_title() == "first-tls", 15),
              "accepting did not work in a private page")
        check(not db.accepts_tls(uri, first),
              "a private page saved an exception")
        window().container.close_webview(private)
    finally:
        server.shutdown()


def s_accept_tls_not_by_page():
    # Only the button of the warning accepts a certificate. After Back, the
    # page could accept one for any other site.
    (server, uri) = _tls_server(_bad_certificate("evil-tls"))
    victim = "https://victim-bank.example/"
    page = current()
    try:
        check(load(BASE + "/page2.html"), "page did not load")
        page.load_uri(uri)
        check(_tls_warned(page), "no warning for a bad certificate")
        certificate = page.bad_tls
        page.go_back()
        check(wait_for(lambda: page.get_title() == "page2", 10),
              "Back did not leave the warning")
        for address in ("accept://victim-bank.example/",
                        uri.replace("https:", "accept:"), "accept://"):
            page.run_javascript("location = %s" % json.dumps(address),
                                None, None)
            wait_for(lambda: False, 0.7)
        for site in (victim, uri):
            check(not App().websettings.accepts_tls(site, certificate),
                  "a page accepted a certificate for %s" % site)
        page.load_uri(uri)
        check(_tls_warned(page), "no warning after a page tried to accept")
    finally:
        server.shutdown()


def s_accept_tls_after_another():
    # A warning that was still loading when the next address was opened made
    # WebKit drop every later warning: the first stayed on screen, and its
    # button was for the other site.
    certificate = _bad_certificate("another-tls")
    (first, first_uri) = _tls_server(certificate)
    (second, second_uri) = _tls_server(certificate)
    page = current()

    def on_load_changed(view, event):
        if event == WebKit.LoadEvent.COMMITTED:
            page.disconnect(handler)
            page.load_uri(second_uri)
    try:
        check(load(BASE + "/page2.html"), "page did not load")
        handler = page.connect("load-changed", on_load_changed)
        page.load_uri(first_uri)
        check(wait_for(lambda: page.bad_tls is not None and
                       page.get_uri() == second_uri, 10) and
              _tls_warned(page), "no warning for the second site")
        wait_for(lambda: False, 0.5)
        _press_accept(page)
        check(wait_for(lambda: page.get_title() == "another-tls", 15),
              "the button on screen is not for this site")
    finally:
        first.shutdown()
        second.shutdown()


def s_internal_icon_builtin():
    # An icon that is inside GTK and not a file of the theme was never
    # answered, so the page that shows it, such as a warning, loaded for ever
    # (Ubuntu 24.04 without an icon theme).
    page = current()
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    paths = theme.get_search_path()
    check(load(BASE + "/page2.html"), "page did not load")
    theme.set_search_path([])
    try:
        for name in ("dialog-warning-symbolic", "eolie-no-such-icon"):
            page.load_alternate_html(
                "<title>%s</title><img src='internal://%s'>" % (name, name),
                BASE + "/page2.html")
            check(wait_for(lambda: page.get_title() == name, 10), "no page")
            check(wait_for(lambda: not page.is_loading(), 5),
                  "the page with the icon %s never finishes" % name)
    finally:
        theme.set_search_path(paths)


def s_page_clipboard():
    # A page may write to the clipboard when the person clicks. It could
    # read it at any time, so a copied password was there for every site.
    clipboard = Gdk.Display.get_default().get_clipboard()

    def text():
        got = []
        clipboard.read_text_async(
            None, lambda source, result: got.append(
                source.read_text_finish(result)))
        wait_for(lambda: got, 5)
        return got[0] if got else None
    clipboard.set("a-secret")
    check(load(_write_page(
        "clipboard.html",
        "<textarea id='t'></textarea><script>"
        "setTimeout(async () => { const t = document.getElementById('t');"
        "t.focus(); document.execCommand('paste'); let read = '';"
        "try { read = await Promise.race([navigator.clipboard.readText(),"
        "new Promise(r => setTimeout(r, 1000, ''))]) } catch (e) {}"
        "document.title = 'read:' + t.value + read }, 300)</script>")),
        "page did not load")
    page = current()
    check(wait_for(lambda: (page.get_title() or "").startswith("read:"), 8),
          "the page did not answer")
    check(page.get_title() == "read:",
          "a page read the clipboard: %r" % page.get_title())
    # What a copy button does. WebKit takes this script for a click.
    page.run_javascript(
        "const t = document.getElementById('t'); t.value = 'from-page';"
        "t.select(); document.execCommand('copy')", None, None)
    check(wait_for(lambda: text() == "from-page", 5),
          "a copy button does not work: %r" % text())
    page.run_javascript(
        "document.getElementById('t').value = '';"
        "document.getElementById('t').focus()", None, None)
    page.grab_focus()
    clipboard.set("pasted")
    page.execute_editing_command(WebKit.EDITING_COMMAND_PASTE)
    got = []

    def done(source, result):
        got.append(source.run_javascript_finish(
            result).get_js_value().to_string())

    def pasted():
        page.run_javascript("document.getElementById('t').value", None, done)
        return got and got[-1] == "pasted"
    check(wait_for(pasted, 5), "Paste does not work: %r" % got[-1:])


def s_tls_certificate_info():
    # The TLS popover reads the certificate with Gio.TlsCertificate
    # (pyOpenSSL is not in the Flatpak runtime; it showed an error there).
    # The organisation has a comma: the DN string escapes it with a backslash.
    import subprocess
    from eolie.popover_tls import certificate_info
    key, crt = os.path.join(TMP, "tls.key"), os.path.join(TMP, "tls.crt")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                    "-nodes", "-days", "30", "-keyout", key, "-out", crt,
                    "-subj", "/CN=test.example/O=Excolo Test\\, Inc"],
                   check=True, capture_output=True)
    cert = Gio.TlsCertificate.new_from_file(crt)
    (cn, expires, issuer) = certificate_info(cert)
    check(cn == "test.example", "subject CN: %r" % cn)
    check(issuer == "Excolo Test, Inc", "issuer O: %r" % issuer)
    days = (expires.to_unix() - time.time()) / 86400 if expires else -1
    check(29 <= days <= 31, "expiry %r days away, want 30" % days)


def s_history():
    uri = BASE + "/page2.html"
    load(uri)
    check(wait_for(lambda: App().history.get_id(uri), 10),
          "visited page not recorded in history")
    # Clearing history (history popover "clear from", retention at quit)
    # must also drop the page from address-bar suggestions. Only the old
    # Firefox Sync code removed the leftover history rows.
    App().history.clear_from(0)
    check(not [i for i in App().history.search("page2", 20) if i[2] == uri],
          "cleared page still suggested in the address bar (clear_from)")
    load(uri)
    check(wait_for(lambda: App().history.get_id(uri), 10),
          "page not recorded again after clearing")
    App().history.clear_to(time.time() + 60)
    check(not [i for i in App().history.search("page2", 20) if i[2] == uri],
          "cleared page still suggested in the address bar (clear_to)")


def s_populars():
    # Issue #1: the "popular pages" start page skipped every site without a
    # thumbnail, and thumbnails are only saved for bookmarked pages: visited
    # sites never showed and the page was an empty blue background
    from eolie.define import StartPage
    with open(os.path.join(SITE, "quote.html"), "w") as f:
        f.write("<html><head><title>Tom's \"<i>x</i>\" page</title></head>"
                "<body>quote</body></html>")
    App().settings.set_enum("start-page", StartPage.POPULARITY_HISTORY)
    try:
        App().history.clear_from(0)
        load("populars://")
        check(int(float(_js("document.querySelectorAll('a.child').length"))) == 0,
              "populars page shows tiles with an empty history")
        check(_js("document.querySelector('.empty') !== null") == "true",
              "empty populars page has no message")
        shot(current(), "populars_empty")
        uri = BASE + "/quote.html"
        load(uri)
        check(wait_for(lambda: App().history.get_id(uri), 10),
              "visited page not recorded in history")
        load("populars://")
        tiles = int(float(_js("document.querySelectorAll('a.child').length")))
        check(tiles >= 1, "visited, not bookmarked page missing from the "
              "popular pages (blank start page, issue #1)")
        check(_js("document.querySelector('.empty') === null") == "true",
              "empty message shown next to tiles")
        shot(current(), "populars")
        # One site's pages show page titles: they must stay text. A page
        # is listed there from its second visit (popularity > 0)
        load(BASE + "/page2.html")
        load(uri)
        check(wait_for(lambda: [p for p in App().history.get_populars_by_netloc(
            urlparse(BASE).netloc, 20) if p[1] == uri], 10),
              "second visit did not raise the page's popularity")
        load("populars://" + urlparse(BASE).netloc)
        check(int(float(_js("document.querySelectorAll('a.child').length"))) >= 1,
              "site's pages missing from its popular pages")
        check(_js("document.querySelectorAll('.parent i').length") == "0",
              "page title injected HTML into the popular pages")
        check("Tom's" in _js("document.querySelector('a.child').title"),
              "page title not shown on its tile")
        # The tile's close button hides the page (resets its popularity)
        _js("document.querySelector('.close_button').click()")
        check(wait_for(lambda: not [
            p for p in App().history.get_populars_by_netloc(
                urlparse(BASE).netloc, 20) if p[1] == uri], 10),
              "close button on a popular page tile did nothing")
    finally:
        App().settings.reset("start-page")


def s_bookmarks():
    from eolie.widget_bookmark_edit import BookmarkEditWidget
    uri = BASE + "/page3.html"
    App().bookmarks.add("page3", uri, None, [])
    bookmark_id = wait_for(lambda: App().bookmarks.get_id(uri), 5)
    check(bookmark_id, "bookmark not stored")
    BookmarkEditWidget(bookmark_id, False)   # the edit popover's UI
    App().bookmarks.remove(bookmark_id)
    check(wait_for(lambda: App().bookmarks.get_id(uri) is None, 5),
          "bookmark not removed")


def _press(button):
    """
        A real click when there is a pointer (--headless), else the signal.
        Wayland can refuse a popover that no input event asked for.
        @param button as Gtk.Button
    """
    if os.environ.get("EXERCISE_HEADLESS"):
        click(button)
    else:
        button.emit("clicked")


def s_bookmark_star():
    # The star's popover edits the bookmark. GTK3 Glade files set
    # can-focus=False on every container; in GTK4 that keeps all children
    # from the keyboard too, so typing a title went to the page. Delete
    # looked for a Gtk.Popover parent, got GtkPopoverContent, and raised.
    uri = BASE + "/page2.html"
    load(uri)
    star = window().toolbar.title.entry.icons._UriEntryIcons__bookmark_button
    # While the address bar is focused (right after startup) the star is
    # a clear button: wait for the idle row
    window().container.webview.grab_focus()
    check(wait_for(lambda: not window().toolbar.title.entry.editing and
                   star.get_icon_name() != "edit-clear-symbolic", 5),
          "the address bar did not go idle")

    def shown():
        popovers = [c for c in iter_children(star)
                    if isinstance(c, Gtk.Popover) and c.get_mapped()]
        return popovers[0] if popovers else None
    _press(star)
    bookmark_id = None
    try:
        popover = wait_for(shown, 3)
        check(popover, "the star did not open its popover")
        bookmark_id = App().bookmarks.get_id(uri)
        check(bookmark_id, "the star did not add the bookmark")
        editor = popover.get_child()
        focus = window().get_focus()
        check(focus is not None and focus.is_ancestor(popover),
              "with the popover open, the keyboard is on %s" %
              type(focus).__name__)
        for name in ("title_entry", "uri_entry", "new_tag_entry"):
            entry = getattr(editor, "_BookmarkEditWidget__" + name)
            # The entry hands focus to its Gtk.Text child
            entry.grab_focus()
            focus = window().get_focus()
            check(focus is not None and focus.is_ancestor(entry),
                  "%s cannot take the keyboard" % name)
        editor._BookmarkEditWidget__title_entry.set_text("Starred")
        popover.popdown()
        check(wait_for(lambda: App().bookmarks.get_title(bookmark_id) ==
                       "Starred", 3),
              "the title was not saved when the popover closed")
        check(wait_for(lambda: star.get_icon_name() == "starred-symbolic",
                       3), "the star is not filled for a bookmarked page")
        check(wait_for(lambda: shown() is None, 3),
              "the star's popover stayed open")
        # The compositor gives the pointer back a moment later
        wait_for(lambda: False, 0.5)
        _press(star)
        popover = wait_for(shown, 3)
        check(popover, "the star did not open its popover again")
        trash = [w for w in walk_widgets(popover.get_child())
                 if isinstance(w, Gtk.Button) and
                 w.get_icon_name() == "user-trash-symbolic"]
        check(trash, "no delete button in the popover")
        trash[0].emit("clicked")
        check(wait_for(lambda: App().bookmarks.get_id(uri) is None, 3),
              "delete did not remove the bookmark")
        check(wait_for(lambda: shown() is None, 3),
              "delete did not close the popover")
        check(wait_for(lambda: star.get_icon_name() ==
                       "non-starred-symbolic", 3),
              "the star stays filled after delete")
    finally:
        popover = shown()
        if popover is not None:
            popover.popdown()
        if bookmark_id is not None and App().bookmarks.get_uri(bookmark_id):
            App().bookmarks.remove(bookmark_id)
        wait_for(lambda: False, 0.3)

def s_bookmark_star_toolbar():
    # Owner: choosing Bookmarks Toolbar in the star's popover froze Eolie
    # (0.12.0). Pick it the way a click does, through the folder list, then
    # check the move, the bar, and that layout settles.
    uri = BASE + "/page3.html"
    load(uri)
    star = window().toolbar.title.entry.icons._UriEntryIcons__bookmark_button
    # While the address bar is focused (right after startup) the star is
    # a clear button: wait for the idle row
    window().container.webview.grab_focus()
    check(wait_for(lambda: not window().toolbar.title.entry.editing and
                   star.get_icon_name() != "edit-clear-symbolic", 5),
          "the address bar did not go idle")
    bar = window().bookmarks_bar

    def shown():
        popovers = [c for c in iter_children(star)
                    if isinstance(c, Gtk.Popover) and c.get_mapped()]
        return popovers[0] if popovers else None
    clock = window().get_frame_clock()
    layouts = []
    handler = clock.connect("layout", lambda c: layouts.append(1))
    _press(star)
    bookmark_id = None
    try:
        popover = wait_for(shown, 3)
        check(popover, "the star did not open its popover")
        bookmark_id = App().bookmarks.get_id(uri)
        editor = popover.get_child()
        # A popup inside the star's popover kept the popover open on
        # COSMIC after a pick: the folder list must stay inline
        editor.folder_button.emit("clicked")
        check(wait_for(lambda: editor.folder_list.get_mapped(), 3),
              "the folder list did not open")
        nested = [w for w in walk_widgets(editor)
                  if isinstance(w, Gtk.Popover) and w.get_mapped()]
        check(not nested, "the folder list opened a popup inside the popover")
        shot(editor, "star-folder-list")
        rows = [r for r in _rows(editor.folder_list)
                if getattr(r, "guid", None) == "toolbar"]
        check(rows, "Bookmarks Toolbar is not in the folder list")
        editor.folder_list.emit("row-activated", rows[0])
        check(App().bookmarks.get_parent_guid(bookmark_id) == "toolbar",
              "the bookmark did not move to the toolbar folder")
        check(editor.folder_guid == "toolbar",
              "the folder button does not show Bookmarks Toolbar")
        check(wait_for(lambda: not editor.folder_list.get_mapped(), 3),
              "the folder list stayed open after a pick")
        check(popover.get_mapped(),
              "picking a folder closed the star's popover")
        title = editor._BookmarkEditWidget__title_entry
        title.grab_focus()
        focus = window().get_focus()
        check(focus is not None and focus.is_ancestor(title),
              "after picking a folder the title cannot take the keyboard")
        popover.popdown()
        check(wait_for(lambda: bar.get_visible() and
                       len(bar.buttons) == 1, 3),
              "the bookmarks bar did not show the bookmark")
        wait_for(lambda: False, 0.5)
        del layouts[:]
        wait_for(lambda: False, 2)
        check(len(layouts) < 20,
              "layout keeps running after the move (%d in 2 s)" %
              len(layouts))
    finally:
        clock.disconnect(handler)
        popover = shown()
        if popover is not None:
            popover.popdown()
        if bookmark_id is not None and App().bookmarks.get_uri(bookmark_id):
            App().bookmarks.remove(bookmark_id)
        from eolie.toolbar_bookmarks import BookmarksBar
        BookmarksBar.refresh_all()
        wait_for(lambda: False, 0.3)

def s_bookmark_export():
    # Netscape export round-trips tags. A second bookmark cannot take
    # an address that is already stored. Folder rows (uri == guid) are
    # not links. Do not count <A> tags: earlier scenarios leave rows.
    import os
    uri = "https://export.example/page"
    other = "https://export.example/other"
    folder_uri = "exportfldguid"
    first = App().bookmarks.add("Export me", uri, None, ["one", "two"])
    second = App().bookmarks.add("Other", other, None, [])
    folder_id = App().bookmarks.add("Export folder", folder_uri,
                                    folder_uri, [])
    path = os.path.join(TMP, "bookmarks.html")
    try:
        App().bookmarks.export_html(path)
        text = open(path, encoding="utf-8").read()
        check("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>" in text,
              "not a Netscape bookmark file")
        check('HREF="https://export.example/page"' in text, "uri missing")
        check(">Export me</A>" in text, "title missing")
        check('TAGS="one,two"' in text or 'TAGS="two,one"' in text,
              "tags missing: %s" % text)
        check("Export me" in text
              and 'HREF="https://export.example/page"' in text
              and 'HREF="https://export.example/other"' in text
              and ('HREF="%s"' % folder_uri) not in text,
              "folder rows or missing links in %s" % text)
        App().bookmarks.remove(first)
        App().bookmarks.remove(second)
        App().bookmarks.import_html(path)
        restored = App().bookmarks.get_exact_id(uri)
        check(restored, "re-import missed the bookmark")
        check(sorted(App().bookmarks.get_tags(restored)) == ["one", "two"],
              "tags came back as %s" % App().bookmarks.get_tags(restored))
        kept = App().bookmarks.add("Keep", other, None, [])
        check(App().bookmarks.set_uri(kept, uri) is False,
              "set_uri overwrote another bookmark's address")
        check(App().bookmarks.get_uri(kept) == other, "uri changed on refusal")
        check(App().bookmarks.get_exact_id(uri) != kept, "rows merged")
    finally:
        # get_exact_id arrives with the feature; cleanup must not hide
        # a missing export_html. "Keep" duplicates `other`.
        if hasattr(App().bookmarks, "get_exact_id"):
            for item in (uri, other, folder_uri):
                row = App().bookmarks.get_exact_id(item)
                if row:
                    App().bookmarks.remove(row)
            row = App().bookmarks.get_exact_id(other)
            if row:
                App().bookmarks.remove(row)
        elif folder_id:
            App().bookmarks.remove(folder_id)


def _xbel_id(items, href):
    """Floccus id of the bookmark with this address."""
    want = href.rstrip("/")
    for item in items:
        if (item.kind == "bookmark" and item.href and
                item.href.rstrip("/") == want):
            return item.item_id
        found = _xbel_id(item.children, href)
        if found is not None:
            return found
    return None


def s_bookmark_xbel():
    # Floccus XBEL: stable integer ids, tags in floccus metadata, a fresh
    # lock blocks the write, and a file that is not XBEL is left alone.
    import sqlite3
    from threading import current_thread
    from eolie.bookmark_xbel import LOCK_BODY, parse_xbel
    from eolie.database_bookmarks import DatabaseBookmarks
    from eolie.dialog_bookmarks import BookmarksDialog
    from eolie.dialog_import_bookmarks import ImportBookmarksDialog
    db = App().bookmarks
    key = current_thread().name + "DatabaseBookmarks"
    check(key not in App().cursors, "a bookmark cursor is still open")
    v2 = os.path.join(TMP, "bookmarks-v2.db")
    conn = sqlite3.connect(v2)
    conn.execute("""CREATE TABLE bookmarks (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        uri TEXT NOT NULL,
        popularity INT NOT NULL,
        atime REAL NOT NULL,
        guid TEXT NOT NULL,
        mtime REAL NOT NULL,
        position INT DEFAULT 0,
        startup INT NOT NULL DEFAULT 0)""")
    conn.execute("PRAGMA user_version=2")
    conn.commit()
    conn.close()
    upgraded = object.__new__(DatabaseBookmarks)
    upgraded.DB_PATH = v2
    DatabaseBookmarks.__init__(upgraded)
    conn = sqlite3.connect(v2)
    cols = [row[1] for row in conn.execute("PRAGMA table_info(bookmarks)")]
    names = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    check("sync_id" in cols, "upgrade 3 did not add sync_id: %s" % cols)
    check("bookmark_sync" in names, "upgrade 3 missed bookmark_sync")
    check(version >= 3, "bookmarks db stayed at %s" % version)

    uri = "https://xbel.example/page"
    nested_uri = "https://xbel.example/nested"
    phone_uri = "https://xbel.example/phone"
    link = db.add("XBEL page", uri, None, ["alpha", "beta"])
    folder = db.add_folder("XBEL Trips", "unfiled")
    nested = db.add("Nested", nested_uri, None, [])
    db.move_bookmark(nested, db.get_guid(folder), 0)
    mobile = db.add_folder("Mobile Bookmarks", "unfiled")
    phone = db.add("Phone", phone_uri, None, [])
    db.move_bookmark(phone, db.get_guid(mobile), 0)
    path = os.path.join(TMP, "bookmarks.xbel")
    dialog = None
    importer = None
    try:
        check(db.export_xbel(path), "export_xbel failed")
        text = open(path, encoding="utf-8").read()
        check("<xbel" in text and 'version="1.0"' in text, "not XBEL")
        check('owner="https://floccus.org"' in text, "no floccus metadata")
        check("<tag>alpha</tag>" in text and "<tag>beta</tag>" in text,
              "tags missing")
        check("Bookmarks Menu" in text and "Bookmarks Toolbar" in text and
              "Other Bookmarks" in text, "roots missing")
        check('href="%s"' % db.get_guid(folder) not in text,
              "folder guid written as an address")
        check('id="NaN"' not in text and 'id="None"' not in text, text)
        items = parse_xbel(text)
        titles = [item.title for item in items]
        check(titles[:3] == ["Bookmarks Menu", "Bookmarks Toolbar",
                             "Other Bookmarks"], "root order %s" % titles)
        check("Mobile Bookmarks" in titles, "mobile not lifted: %s" % titles)
        other = [item for item in items if item.title == "Other Bookmarks"][0]
        check(all(child.title != "Mobile Bookmarks"
                  for child in other.children),
              "mobile stayed inside Other Bookmarks")
        page_id = _xbel_id(items, uri)
        check(isinstance(page_id, int) and page_id != 0, "page id %s" % page_id)
        check(db.export_xbel(path), "second export failed")
        again = parse_xbel(open(path, encoding="utf-8").read())
        check(_xbel_id(again, uri) == page_id, "id changed on the second export")
        for row in (link, nested, phone, folder, mobile):
            if db.get_uri(row):
                db.remove(row)
        check(db.import_xbel(path), "import_xbel failed")
        restored = db.get_exact_id(uri)
        check(restored, "link not imported")
        check(sorted(db.get_tags(restored)) == ["alpha", "beta"],
              "tags came back as %s" % db.get_tags(restored))
        check(db.get_sync_id(restored) == page_id, "imported id changed")
        check(db.get_parent_guid(restored) == "unfiled",
              "link parent %s" % db.get_parent_guid(restored))
        trips = [db.get_id_by_guid(guid) for guid in db.get_children("unfiled")
                 if db.get_title(db.get_id_by_guid(guid)) == "XBEL Trips"]
        check(len(trips) == 1, "XBEL Trips: %s" % trips)
        kids = [db.get_uri(db.get_id_by_guid(guid))
                for guid in db.get_children(db.get_guid(trips[0]))]
        check(nested_uri in kids, "nested link not in the folder: %s" % kids)
        mobiles = [db.get_id_by_guid(guid)
                   for guid in db.get_children("unfiled")
                   if db.get_title(db.get_id_by_guid(guid)) ==
                   "Mobile Bookmarks"]
        check(len(mobiles) == 1, "mobile folder: %s" % mobiles)
        phones = [db.get_uri(db.get_id_by_guid(guid))
                  for guid in db.get_children(db.get_guid(mobiles[0]))]
        check(phone_uri in phones, "phone link: %s" % phones)
        check(db.import_xbel(path), "second import failed")
        trips = [guid for guid in db.get_children("unfiled")
                 if db.get_title(db.get_id_by_guid(guid)) == "XBEL Trips"]
        check(len(trips) == 1, "second import duplicated the folder")
        written = os.path.join(TMP, "bookmarks-again.xbel")
        check(db.export_xbel(written), "export after import failed")
        body = open(written, encoding="utf-8").read()
        check(body.count(uri) == 1, "link duplicated")
        check(body.count(nested_uri) == 1, "nested link duplicated")
        check(_xbel_id(parse_xbel(body), uri) == page_id,
              "id changed after import")

        lock = written + ".lock"
        with open(lock, "w", encoding="utf-8") as handle:
            handle.write(LOCK_BODY)
        check(db.export_xbel(written) is False, "a fresh lock did not block")
        check(os.path.isfile(lock), "export removed a lock it does not hold")
        os.remove(lock)
        check(db.export_xbel(written) is True, "export stayed blocked")
        check(not os.path.isfile(written + ".lock"), "lock left behind")

        junk = os.path.join(TMP, "not-bookmarks.xbel")
        with open(junk, "w", encoding="utf-8") as handle:
            handle.write("this is not xml")
        before = db.get_sync_id(db.get_exact_id(uri))
        check(db.import_xbel(junk) is False, "a non-XML file was imported")
        check(db.get_sync_id(db.get_exact_id(uri)) == before,
              "a non-XML file changed the bookmark")
        secret = os.path.join(TMP, "secret.xbel")
        with open(secret, "wb") as handle:
            handle.write(b"\x00not-xbel")
        check(db.export_xbel(secret) is False, "wrote over a non-XBEL file")
        check(open(secret, "rb").read() == b"\x00not-xbel",
              "the non-XBEL file was replaced")

        extra = os.path.join(TMP, "extra.xbel")
        with open(extra, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<xbel version="1.0">'
                '<bookmark href="https://xbel.example/neg" id="-4">'
                "<title>Neg</title></bookmark>"
                '<bookmark href="https://xbel.example/fresh">'
                "<title>Fresh</title></bookmark>"
                '<bookmark href="https://xbel.example/nan" id="NaN">'
                "<title>Nan</title></bookmark>"
                "</xbel>\n")
        check(db.import_xbel(extra), "extra ids were not imported")
        neg = db.get_exact_id("https://xbel.example/neg")
        fresh = db.get_exact_id("https://xbel.example/fresh")
        nan = db.get_exact_id("https://xbel.example/nan")
        check(db.get_sync_id(neg) == -4, "negative id %s" % db.get_sync_id(neg))
        check(db.get_sync_id(fresh) > 0, "missing id %s" % db.get_sync_id(fresh))
        check(db.get_sync_id(nan) > 0, "NaN id %s" % db.get_sync_id(nan))
        check(db.export_xbel(extra), "could not write the extra file back")
        back = open(extra, encoding="utf-8").read()
        check('id="-4"' in back, "negative id was not written back")
        check('id="NaN"' not in back and 'id="None"' not in back, back)
        entities = os.path.join(TMP, "entities.xbel")
        with open(entities, "w", encoding="utf-8") as handle:
            handle.write('<!DOCTYPE xbel [<!ENTITY x "y">]>'
                         '<xbel version="1.0"></xbel>')
        check(db.import_xbel(entities) is False, "an entity file was imported")

        dialog = BookmarksDialog(window())
        dialog.show()
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5),
              "library did not open")
        dialog.export_button.emit("clicked")
        popover = dialog._export_popover
        check(popover is not None, "export did not open a menu")
        labels = [w.get_label() for w in walk_widgets(popover)
                  if isinstance(w, Gtk.Button)]
        check("HTML file" in labels and "XBEL file" in labels,
              "export choices: %s" % labels)
        popover.popdown()
        close_dialog(dialog.dialog)
        dialog = None
        importer = ImportBookmarksDialog(window())
        importer.show()
        adw = importer._ImportBookmarksDialog__dialog
        check(wait_for(lambda: adw.get_mapped(), 5), "import dialog did not open")
        titles = [w.get_title() for w in walk_widgets(adw)
                  if isinstance(w, Adw.ActionRow)]
        check(any("XBEL" in (title or "") for title in titles),
              "no XBEL import row: %s" % titles)
        close_dialog(adw)
        importer = None
    finally:
        if dialog is not None and dialog.dialog.get_mapped():
            close_dialog(dialog.dialog)
        if importer is not None:
            adw = importer._ImportBookmarksDialog__dialog
            if adw.get_mapped():
                close_dialog(adw)
        for item in (uri, nested_uri, phone_uri,
                     "https://xbel.example/neg",
                     "https://xbel.example/fresh",
                     "https://xbel.example/nan"):
            row = db.get_exact_id(item)
            if row:
                db.remove(row)
        for title in ("XBEL Trips", "Mobile Bookmarks"):
            for guid in list(db.get_children("unfiled")):
                row = db.get_id_by_guid(guid)
                if (row and db.is_folder(row) and
                        db.get_title(row) == title):
                    db.delete_folder(row)


def s_bookmark_xbel_same_address():
    # Floccus files often hold one address in two folders, or two folders
    # with one name. Each stays its own, or writing the file back would
    # delete one everywhere. The address keeps its last slash.
    from eolie.bookmark_xbel import parse_xbel
    from eolie.sqlcursor import SqlCursor
    db = App().bookmarks
    path = os.path.join(TMP, "same.xbel")

    def shape(items):
        return [(i.kind, i.title, i.href, i.item_id, shape(i.children))
                for i in items]

    def ours(text):
        other = [i for i in parse_xbel(text) if i.title == "Other Bookmarks"]
        return shape([i for i in other[0].children
                      if i.title.startswith("Same")])
    link = '<bookmark href="https://same.example/dir/"%s><title>%s</title>' \
           '</bookmark>'
    folder = '<folder%s><title>Same %s</title>%s</folder>'
    try:
        for ids in (True, False):
            def n(value):
                return ' id="%d"' % value if ids else ""
            source = (
                '<xbel version="1.0"><folder%s><title>Other Bookmarks</title>'
                '%s%s%s</folder></xbel>' % (
                    n(9001),
                    folder % (n(9002), "A", link % (n(9003), "one")),
                    folder % (n(9004), "B", link % (n(9005), "two")),
                    folder % (n(9006), "A", "")))
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source)
            for step in range(2):
                check(db.import_xbel(path), "import failed")
                check(db.export_xbel(path), "export failed")
                back = ours(open(path, encoding="utf-8").read())
                check([i[1] for i in back] == ["Same A", "Same B", "Same A"],
                      "folders came back as %s" % back)
                links = [c for i in back for c in i[4]]
                check([(c[1], c[2]) for c in links] ==
                      [("one", "https://same.example/dir/"),
                       ("two", "https://same.example/dir/")],
                      "links came back as %s" % links)
                if ids:
                    check([i[3] for i in back] == [9002, 9004, 9006] and
                          [c[3] for c in links] == [9003, 9005],
                          "ids changed: %s" % back)
            row = db.get_exact_id("https://same.example/dir")
            check(row, "the address is not found without its slash")
            db.set_uri(row, "https://same.example/edited")
            db.export_xbel(path)
            check("https://same.example/edited" in
                  open(path, encoding="utf-8").read(),
                  "an edited address was exported as the old one")
            for guid in list(db.get_children("unfiled")):
                row = db.get_id_by_guid(guid)
                if row and (db.get_title(row) or "").startswith("Same"):
                    db.delete_folder(row)
    finally:
        with SqlCursor(db, True) as sql:
            sql.execute("DELETE FROM bookmarks WHERE uri LIKE "
                        "'https://same.example/%' OR title LIKE 'Same _'")


def s_bookmark_xbel_limits():
    # A control character in a title is not legal XML: the file Eolie wrote
    # could not be read back. A big export commits once, not once per
    # bookmark. A file that is not XBEL says so instead of doing nothing.
    from eolie.bookmark_xbel import parse_xbel, XbelItem, render_xbel
    from eolie.dialog_import_bookmarks import ImportBookmarksDialog
    text = render_xbel([XbelItem("bookmark", "bad\x0b\x00title\ud800", 1,
                                 "https://ctl.example/\x01", ["t\x02ag"])])
    item = parse_xbel(text)[0]
    check((item.title, item.href, item.tags) ==
          ("badtitle", "https://ctl.example/", ["tag"]),
          "control characters: %r" % ((item.title, item.href, item.tags),))
    db = App().bookmarks
    source = os.path.join(TMP, "many.xbel")
    with open(source, "w", encoding="utf-8") as handle:
        handle.write('<xbel version="1.0">' + "".join(
            '<bookmark href="https://many.example/%d"><title>%d</title>'
            '</bookmark>' % (i, i) for i in range(300)) + "</xbel>")
    commits = []
    real = db.get_cursor

    class Counting:
        def __init__(self, cursor):
            self.__cursor = cursor

        def __getattr__(self, name):
            return getattr(self.__cursor, name)

        def commit(self):
            commits.append(1)
            self.__cursor.commit()
    try:
        check(db.import_xbel(source), "300 bookmarks were not imported")
        from eolie.sqlcursor import SqlCursor
        with SqlCursor(db, True) as sql:
            sql.execute("UPDATE bookmarks SET sync_id=NULL")
        db.get_cursor = lambda: Counting(real())
        target = os.path.join(TMP, "many-out.xbel")
        check(db.export_xbel(target), "300 bookmarks were not exported")
        check(len(commits) <= 2, "the export made %d commits" % len(commits))
        written = open(target, encoding="utf-8").read()
        check(written.count("https://many.example/") == 300, "links lost")
        del db.get_cursor
        check(db.export_xbel(target), "second export failed")
        check(open(target, encoding="utf-8").read() == written,
              "the ids were not kept")
    finally:
        db.__dict__.pop("get_cursor", None)
        with SqlCursor(db, True) as sql:
            sql.execute("DELETE FROM bookmarks WHERE uri LIKE "
                        "'https://many.example/%'")
    junk = os.path.join(TMP, "junk.xbel")
    with open(junk, "w", encoding="utf-8") as handle:
        handle.write("hello")
    importer = ImportBookmarksDialog(window())
    alert = importer.import_xbel_file(junk)
    check(alert is not None, "a bad file was refused without a message")
    check(wait_for(alert.get_mapped, 5), "the message did not open")
    close_dialog(alert)


def s_bookmark_library():
    # The library lists every link, filters by tag, and searches title
    # and address across the whole set. Folder rows (uri == guid) stay out.
    from eolie.dialog_bookmarks import BookmarksDialog
    link = App().bookmarks.add("Library page",
                               "https://library.example/a", None, ["Reads"])
    folder = App().bookmarks.add("Not a link", "folder-guid-1",
                                 "folder-guid-1", [])
    other = App().bookmarks.add("Other page",
                                "https://library.example/b", None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5),
              "library did not open")
        check(dialog.dialog.get_title() == "Bookmarks", "title")
        check(sorted(dialog.listed_uris()) == [
            "https://library.example/a", "https://library.example/b"],
              "all-bookmarks list: %s" % dialog.listed_uris())
        reads = [row for row in _rows(dialog.sidebar)
                 if row.key == ("tag", App().bookmarks.get_tag_id("Reads"))]
        check(reads, "Reads tag missing from the sidebar")
        dialog.sidebar.select_row(reads[0])
        check(dialog.listed_uris() == ["https://library.example/a"],
              "tag filter: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("other")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://library.example/b"], 5),
              "search ignored the sidebar: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://library.example/a"], 2),
              "clearing search did not restore the tag")
        before = len(webviews())
        link_row = [r for r in _rows(dialog.bookmark_list)
                    if r.uri == "https://library.example/a"][0]
        dialog.open_link(link_row, 3)
        check(len(webviews()) == before + 1, "middle click did not open a tab")
        check(dialog.dialog.get_mapped(), "middle click closed the library")
        window().container.load_uri(BASE + "/page2.html")
        check(current().uri == BASE + "/page2.html",
              "could not retarget the current tab")
        dialog.open_link(link_row, 1)
        check(len(webviews()) == before + 1,
              "plain activation opened a tab")
        check(wait_for(lambda: not dialog.dialog.get_mapped(), 2),
              "plain activation left the library open")
        check(current().uri == "https://library.example/a",
              "plain activation did not load the current tab: %s" %
              current().uri)
        App().bookmarks.remove(link)
        App().bookmarks.remove(other)
        fresh = BookmarksDialog(window())
        fresh.show()
        check(wait_for(lambda: fresh.empty_label.get_visible(), 2),
              "empty library has no message")
        close_dialog(fresh.dialog)
    finally:
        # open_link(row, 1) already closed it. A second close is an
        # Adwaita critical ("not presented") and does not emit closed.
        if dialog.dialog.get_mapped():
            close_dialog(dialog.dialog)
        for row in (link, folder, other):
            if App().bookmarks.get_uri(row):
                App().bookmarks.remove(row)


def _editor(dialog):
    """BookmarkEditWidget inside the library dialog, if edit opened one."""
    from eolie.widget_bookmark_edit import BookmarkEditWidget
    for widget in walk_widgets(dialog.dialog):
        if isinstance(widget, BookmarkEditWidget):
            return widget
    return None


def _alert(widget):
    """A mapped Adw.AlertDialog. present() parents it on the window's
    dialog host, not under the Adw.Dialog it was given, so walk both."""
    seen = []
    for root in (widget, widget.get_root()):
        if root is None or root in seen:
            continue
        seen.append(root)
        for child in walk_widgets(root):
            if isinstance(child, Adw.AlertDialog) and child.get_mapped():
                return child
    return None


def _answer(alert, response):
    """
        Press the alert's own button, as a person does, and wait until it is
        gone. Emitting "response" by hand skips the button's close: on
        libadwaita 1.5 (Ubuntu 24.04) the question then stays open, and the
        next scenario answers it instead of its own.
        @param alert as Adw.AlertDialog
        @param response as str
    """
    label = alert.get_response_label(response)
    # The buttons map after the alert itself, 3.6 s later on a busy computer.
    # If they are still 0 px, this desktop has stopped framing the window:
    # show it again, which is what gives the buttons a size.
    def response_buttons():
        return [
            w for w in walk_widgets(alert) if isinstance(w, Gtk.Button) and
            w.get_label() == label and w.get_mapped()]
    buttons = wait_for(response_buttons, 10)
    if not buttons:
        redraw(alert.get_root())
        buttons = wait_for(response_buttons, 3)
    check(buttons, "the question has no %s button" % response)
    buttons[0].emit("clicked")
    check(wait_for(lambda: not alert.get_mapped(), 3),
          "the question stayed open after %s" % response)


def s_bookmark_library_edit():
    # Edit saves the title and refuses a colliding address. Export writes
    # the library. Delete asks, then removes the bookmark.
    from eolie.dialog_bookmarks import BookmarksDialog
    uri = "https://edit.example/a"
    taken = "https://edit.example/taken"
    bookmark_id = App().bookmarks.add("Editable", uri, None, ["Keep"])
    taken_id = App().bookmarks.add("Taken", taken, None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    path = os.path.join(TMP, "from-dialog.html")
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        row = dialog.bookmark_list.get_row_at_index(0)
        while row is not None and row.bookmark_id != bookmark_id:
            row = row.get_next_sibling()
        dialog.bookmark_list.select_row(row)
        dialog.edit_button.emit("clicked")
        editor = wait_for(lambda: _editor(dialog), 3)
        check(editor, "edit did not show the bookmark editor")
        check(wait_for(lambda: editor.get_mapped(), 3), "editor not shown")
        for name in ("title_entry", "uri_entry", "new_tag_entry"):
            entry = getattr(editor, "_BookmarkEditWidget__" + name)
            entry.grab_focus()
            focus = dialog.dialog.get_root().get_focus()
            check(focus is not None and focus.is_ancestor(entry),
                  "library editor: %s cannot take the keyboard" % name)
        editor._BookmarkEditWidget__title_entry.set_text("Renamed")
        editor._BookmarkEditWidget__uri_entry.set_text(taken)
        editor.back_button.emit("clicked")
        check(dialog.stack.get_visible_child() is editor,
              "colliding address closed the editor")
        check(App().bookmarks.get_title(bookmark_id) == "Renamed",
              "title not saved")
        check(App().bookmarks.get_uri(bookmark_id) == uri,
              "colliding address was saved")
        check("error" in editor._BookmarkEditWidget__uri_entry.get_css_classes(),
              "colliding address shows no error")
        editor._BookmarkEditWidget__uri_entry.set_text(uri)
        editor.back_button.emit("clicked")
        check(wait_for(
            lambda: dialog.stack.get_visible_child_name() == "bookmarks", 3),
            "back did not return to the list")
        dialog.export_to(path)
        check("Renamed" in open(path, encoding="utf-8").read(),
              "export_to did not write the file")
        dialog.delete_button.emit("clicked")
        alert = wait_for(lambda: _alert(dialog.dialog), 3)
        check(alert, "delete did not ask")
        _answer(alert, "delete")
        check(wait_for(lambda: App().bookmarks.get_exact_id(uri) is None, 3),
              "bookmark not deleted")
        # The editor's own trash button deletes and goes back to the list
        dialog._open_editor(taken_id)
        editor = wait_for(lambda: _editor(dialog), 3)
        check(editor, "no editor for the second bookmark")
        trash = [w for w in walk_widgets(editor)
                 if isinstance(w, Gtk.Button) and
                 w.get_icon_name() == "user-trash-symbolic"]
        check(trash, "no delete button in the library editor")
        trash[0].emit("clicked")
        check(wait_for(lambda: App().bookmarks.get_exact_id(taken) is None,
                       3), "the editor's delete did not remove the bookmark")
        check(wait_for(
            lambda: dialog.stack.get_visible_child_name() == "bookmarks", 3),
            "the editor's delete did not return to the list")
    finally:
        close_dialog(dialog.dialog)
        for row_id in (bookmark_id, taken_id):
            if App().bookmarks.get_uri(row_id):
                App().bookmarks.remove(row_id)


def _menu_actions(model):
    """Action names and int64 targets of a Gio.MenuModel's items"""
    found = []
    for i in range(model.get_n_items()):
        action = model.get_item_attribute_value(i, "action", None)
        target = model.get_item_attribute_value(i, "target", None)
        found.append((action.get_string() if action else None,
                      target.unpack() if target is not None else None))
    return found


def s_bookmark_library_menu():
    # Owner: Delete and Edit in the library never worked by hand. A plain
    # click activated the row (GTK4 ListBox default), which opened the
    # link and closed the library, so no row could be selected. A click
    # now selects, a double-click opens, a right-click gives a menu.
    from eolie.dialog_bookmarks import BookmarksDialog
    uri = "https://menu.example/a"
    bookmark_id = App().bookmarks.add("Menu row", uri, None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        check(not dialog.bookmark_list.get_activate_on_single_click(),
              "a single click opens the link, so no row can be selected")
        row = [r for r in _rows(dialog.bookmark_list)
               if r.bookmark_id == bookmark_id][0]
        menu = dialog.show_row_menu(row, 10, 10)
        check(wait_for(lambda: menu.get_mapped(), 3), "no row menu")
        check(dialog.bookmark_list.get_selected_row() is row,
              "right-click did not select the row")
        check(dialog.delete_button.get_sensitive() and
              dialog.edit_button.get_sensitive(),
              "Edit and Delete stay off for a right-clicked row")
        actions = _menu_actions(menu.get_menu_model())
        check(actions == [("library.open-tab", bookmark_id),
                          ("library.edit", bookmark_id),
                          ("library.delete", bookmark_id)],
              "row menu: %s" % actions)
        menu.popdown()
        dialog.dialog.activate_action("library.delete",
                                      GLib.Variant.new_int64(bookmark_id))
        alert = wait_for(lambda: _alert(dialog.dialog), 3)
        check(alert, "Delete from the menu did not ask")
        _answer(alert, "delete")
        check(wait_for(lambda: App().bookmarks.get_exact_id(uri) is None, 3),
              "Delete from the menu did not remove the bookmark")
        check(uri not in dialog.listed_uris(), "deleted row still listed")
    finally:
        close_dialog(dialog.dialog)
        if App().bookmarks.get_uri(bookmark_id):
            App().bookmarks.remove(bookmark_id)


def s_bookmark_toolbar_menu():
    # Owner: a bookmark on the toolbar could not be deleted. Right-click
    # gives Open in New Tab, Edit and Delete. Delete asks first.
    from eolie.toolbar_bookmarks import BookmarksBar
    bar = window().bookmarks_bar
    uri = BASE + "/page2.html?bar-menu=1"
    db = App().bookmarks
    bookmark_id = db.add("Bar menu", uri, None, [])
    db.move_bookmark(bookmark_id, "toolbar")
    try:
        bar.refresh()
        check(wait_for(lambda: bar.get_mapped(), 3), "bar not shown")
        button = [b for b in bar.buttons
                  if b.bookmark_title == "Bar menu"][0]
        if os.environ.get("EXERCISE_HEADLESS"):
            # Wayland can refuse a menu that no input event asked for
            wait_for(lambda: button.get_width() > 0, 3)
            click(button, 3)
            menus = [w for w in walk_widgets(window())
                     if isinstance(w, Gtk.PopoverMenu) and w.get_mapped()]
            check(menus, "right-click gave no menu on the bar")
            menu = menus[-1]
        else:
            menu = bar.show_link_menu(button)
        check(wait_for(lambda: menu.get_mapped(), 3), "no menu on the bar")
        actions = _menu_actions(menu.get_menu_model())
        check(actions == [("win.bookmark-open-tab", bookmark_id),
                          ("win.bookmark-edit", bookmark_id),
                          ("win.bookmark-delete", bookmark_id)],
              "bar menu: %s" % actions)
        menu.popdown()
        count = len(webviews())
        window().activate_action("win.bookmark-open-tab",
                                 GLib.Variant.new_int64(bookmark_id))
        check(wait_for(lambda: len(webviews()) == count + 1, 5),
              "Open in New Tab did not add a tab")
        window().activate_action("win.bookmark-delete",
                                 GLib.Variant.new_int64(bookmark_id))
        alert = wait_for(lambda: _alert(window()), 3)
        check(alert, "Delete on the bar did not ask")
        _answer(alert, "delete")
        check(wait_for(lambda: db.get_exact_id(uri) is None, 3),
              "Delete on the bar did not remove the bookmark")
        check(wait_for(lambda: _alert(window()) is None, 3),
              "the delete question stayed open")
        check(wait_for(lambda: not any(b.bookmark_title == "Bar menu"
                                       for b in bar.buttons), 3),
              "deleted bookmark still on the bar")
    finally:
        if db.get_uri(bookmark_id):
            db.remove(bookmark_id)
        for webview in webviews():
            if webview.uri and "bar-menu=1" in webview.uri and \
                    len(webviews()) > 1:
                window().container.close_webview(webview)
        BookmarksBar.refresh_all()
        wait_for(lambda: False, 0.3)

def s_bookmark_tags():
    # Tag suggestions while typing a new tag (GTK3 EntryCompletion):
    # existing tags containing the text, picking one adds that tag
    from eolie.widget_bookmark_edit import BookmarkEditWidget
    uri = BASE + "/tags.html"
    App().bookmarks.add("tags", uri, None, ["Networking", "Cooking"])
    bookmark_id = wait_for(lambda: App().bookmarks.get_id(uri), 5)
    App().bookmarks.add_tag("Network news")
    host = Gtk.Window(transient_for=window())
    widget = BookmarkEditWidget(bookmark_id, False)
    host.set_child(widget)
    host.present()
    try:
        entry = widget._BookmarkEditWidget__new_tag_entry
        popover = widget._BookmarkEditWidget__suggestions_popover
        suggestions = widget._BookmarkEditWidget__suggestions
        check(wait_for(lambda: entry.get_mapped(), 5), "editor not shown")
        entry.grab_focus()
        wait_for(lambda: False, 0.2)
        entry.set_text("netw")

        def titles():
            return [r.get_child().get_label() for r in
                    walk_widgets(suggestions) if isinstance(r, Gtk.ListBoxRow)]
        check(wait_for(lambda: popover.get_mapped(), 3),
              "no suggestions shown while typing")
        check(sorted(titles()) == ["Network news", "Networking"],
              "suggestions: %s" % titles())
        row = [r for r in walk_widgets(suggestions)
               if isinstance(r, Gtk.ListBoxRow) and
               r.get_child().get_label() == "Network news"][0]
        suggestions.emit("row-activated", row)
        check(entry.get_text() == "Network news" and
              not popover.get_visible(), "choosing did not fill the entry")
        entry.emit("activate")
        check(App().bookmarks.has_tag(bookmark_id, "Network news"),
              "chosen tag not added to the bookmark")
    finally:
        host.destroy()
        App().bookmarks.remove(bookmark_id)
        wait_for(lambda: False, 0.3)


def s_bookmark_shortcuts():
    # Menu item and win.shortcut::bookmarks open one library dialog.
    # Ctrl+B is checked with a real keypress last: keys() skips unless
    # the suite is running under headless mutter.
    from eolie.dialog_bookmarks import BookmarksDialog
    action = window().lookup_action("shortcut")
    action.activate(GLib.Variant("s", "bookmarks"))
    dialog = wait_for(
        lambda: getattr(window(), "bookmarks_dialog", None), 3)
    check(dialog and dialog.dialog.get_mapped(), "Ctrl+B action did not open")
    again = window().bookmarks_dialog
    action.activate(GLib.Variant("s", "bookmarks"))
    check(window().bookmarks_dialog is again, "second open built another dialog")
    check(window().bookmarks_dialog.dialog.get_mapped(),
          "second open did not present")
    close_dialog(again.dialog)
    # The app menu item uses the same window action.
    from eolie.menu_application import ApplicationMenu
    menu = ApplicationMenu(window())
    labels = []
    for i in range(menu.get_n_items()):
        labels.append(menu.get_item_attribute_value(i, "label"))
    check(any(item is not None and "Bookmarks" in item.get_string()
              for item in labels), "menu has no Bookmarks item: %s" % labels)
    accels = App().get_accels_for_action("win.shortcut::bookmarks")
    check("<Control>b" in accels, "Ctrl+B accel: %s" % accels)
    uri_accels = App().get_accels_for_action("win.shortcut::uri")
    check("<Control>b" not in uri_accels, "Ctrl+B still focuses the address bar")
    check("<Control>l" in uri_accels, "Ctrl+L missing")
    keys((Gdk.KEY_Control_L, Gdk.KEY_b))
    check(wait_for(lambda: window().bookmarks_dialog and
                   window().bookmarks_dialog.dialog.get_mapped(), 3),
          "Ctrl+B did not open the library")
    close_dialog(window().bookmarks_dialog.dialog)


def s_bookmark_folders_db():
    from eolie.database_bookmarks import FOLDER_ROOTS
    check([guid for (guid, title) in FOLDER_ROOTS] ==
          ["menu", "toolbar", "unfiled"], "roots")
    folder_id = App().bookmarks.add_folder("News", "toolbar")
    check(App().bookmarks.is_folder(folder_id), "new folder is a link")
    guid = App().bookmarks.get_guid(folder_id)
    check(App().bookmarks.get_uri(folder_id) == guid, "folder uri != guid")
    check(App().bookmarks.get_parent_guid(folder_id) == "toolbar",
          "folder parent")
    link = App().bookmarks.add("Story", "https://folders.example/story",
                               None, ["reads"])
    check(App().bookmarks.move_bookmark(link, guid) is True, "move failed")
    check(App().bookmarks.get_parent_guid(link) == guid, "link parent")
    folders, links = App().bookmarks.list_children(guid)
    check([row[0] for row in links] == [link], "link not listed in folder")
    check(folders == [], "link listed as a folder")
    # No parent row: shows under Other Bookmarks, and is not a folder.
    loose = App().bookmarks.add("Loose", "https://folders.example/loose",
                                None, [])
    unused, unfiled_links = App().bookmarks.list_children("unfiled")
    check(loose in [row[0] for row in unfiled_links],
          "bookmark with no folder missing from Other Bookmarks")
    check(App().bookmarks.can_move(folder_id, guid) is False,
          "folder can be moved into itself")
    child = App().bookmarks.add_folder("Nested", guid)
    check(App().bookmarks.can_move(folder_id,
                                   App().bookmarks.get_guid(child)) is False,
          "folder can be moved into its child")
    App().bookmarks.rename_folder(folder_id, "Renamed news")
    check(App().bookmarks.get_title(folder_id) == "Renamed news", "title")
    check(App().bookmarks.get_parent_name(link) == "Renamed news",
          "child parent_name not updated")
    check(App().bookmarks.delete_folder(folder_id) is True, "delete failed")
    check(not App().bookmarks.is_folder(folder_id) and
          App().bookmarks.get_uri(folder_id) == "",
          "folder row still present")
    check(App().bookmarks.get_parent_guid(link) == "toolbar",
          "link was deleted with the folder or left behind")
    check(App().bookmarks.get_exact_id("https://folders.example/story") == link,
          "link row gone")
    check(sorted(App().bookmarks.get_tags(link)) == ["reads"],
          "tags dropped when the folder was deleted")
    # A row whose guid is a root is not a folder delete can remove.
    phantom = App().bookmarks.add("Menu root", "menu", "menu", [])
    check(App().bookmarks.delete_folder(phantom) is False,
          "root guid menu was deleted")
    App().bookmarks.remove(phantom)
    for row in (link, loose, child):
        if App().bookmarks.get_uri(row):
            App().bookmarks.remove(row)


def s_bookmark_folders():
    from eolie.dialog_bookmarks import BookmarksDialog
    from eolie.widget_bookmark_edit import BookmarkEditWidget
    news = App().bookmarks.add_folder("News", "toolbar")
    news_guid = App().bookmarks.get_guid(news)
    story = App().bookmarks.add("Story", "https://folders-ui.example/story",
                                None, ["reads"])
    App().bookmarks.move_bookmark(story, news_guid)
    loose = App().bookmarks.add("Loose", "https://folders-ui.example/loose",
                                None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        keys = [row.key for row in _rows(dialog.sidebar)]
        for guid in ("menu", "toolbar", "unfiled", news_guid):
            check(("folder", guid) in keys, "sidebar missing %s" % guid)
        toolbar = [row for row in _rows(dialog.sidebar)
                   if row.key == ("folder", "toolbar")][0]
        dialog.sidebar.select_row(toolbar)
        shown = _rows(dialog.bookmark_list)
        check(any(getattr(row, "kind", "") == "folder" and
                  row.bookmark_id == news for row in shown),
              "toolbar list has no News folder")
        check(not any(getattr(row, "uri", "") ==
                      "https://folders-ui.example/story" for row in shown),
              "story is listed in the toolbar instead of inside News")
        news_row = [row for row in shown if row.bookmark_id == news][0]
        dialog.bookmark_list.emit("row-activated", news_row)
        selected = dialog.sidebar.get_selected_row()
        check(selected is not None and selected.key == ("folder", news_guid),
              "activating News did not select it")
        check("https://folders-ui.example/story" in dialog.listed_uris(),
              "News does not list the story")
        tag_id = App().bookmarks.get_tag_id("reads")
        tag_row = [row for row in _rows(dialog.sidebar)
                   if row.key == ("tag", tag_id)][0]
        dialog.sidebar.select_row(tag_row)
        check(dialog.listed_uris() == ["https://folders-ui.example/story"],
              "tag filter: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("loose")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://folders-ui.example/loose"], 2),
              "search stayed inside the tag")
        dialog.search_entry.set_text("")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://folders-ui.example/story"], 2),
              "clearing search did not restore the tag")
        menu = [row for row in _rows(dialog.sidebar)
                if row.key == ("folder", "menu")][0]
        dialog.sidebar.select_row(menu)
        check(not dialog.delete_button.get_sensitive(),
              "Bookmarks Menu can be deleted")
        unfiled = [row for row in _rows(dialog.sidebar)
                   if row.key == ("folder", "unfiled")][0]
        dialog.sidebar.select_row(unfiled)
        dialog.new_bookmark_button.emit("clicked")
        editor = wait_for(
            lambda: [w for w in walk_widgets(dialog.dialog)
                     if isinstance(w, BookmarkEditWidget)], 3)
        check(editor, "new bookmark did not open the editor")
        created = editor[0]._BookmarkEditWidget__bookmark_id
        check(App().bookmarks.get_parent_guid(created) == "unfiled",
              "new bookmark folder")
        check(editor[0].folder_guid == "unfiled",
              "folder button does not show Other Bookmarks")
        row = [r for r in _rows(editor[0].folder_list)
               if getattr(r, "guid", None) == "toolbar"][0]
        editor[0].folder_list.emit("row-activated", row)
        check(App().bookmarks.get_parent_guid(created) == "toolbar",
              "the folder list did not move the bookmark")
        dialog.sidebar.select_row(
            [row for row in _rows(dialog.sidebar)
             if row.key == ("folder", news_guid)][0])
        dialog.new_folder_button.emit("clicked")
        nested = [row for row in _rows(dialog.sidebar)
                  if getattr(row, "key", None)
                  and row.key[0] == "folder"
                  and row.key[1] not in ("menu", "toolbar", "unfiled",
                                         news_guid)]
        check(nested, "new folder missing")
        check(App().bookmarks.get_parent_guid(
            App().bookmarks.get_id_by_guid(nested[0].key[1])) == news_guid,
              "new folder parent")
        dialog.sidebar.select_row(toolbar)
        news_row = [row for row in _rows(dialog.bookmark_list)
                    if getattr(row, "bookmark_id", None) == news][0]
        dialog.bookmark_list.select_row(news_row)
        dialog.delete_button.emit("clicked")
        alert = wait_for(
            lambda: [w for w in walk_widgets(dialog.dialog)
                     if isinstance(w, Adw.AlertDialog) and w.get_mapped()], 3)
        check(alert, "folder delete did not ask")
        # A click selects the row and then activates it, which opens
        # the folder. Delete still has to apply to that folder.
        dialog.bookmark_list.emit("row-activated", news_row)
        check(dialog.delete_button.get_sensitive(),
              "opening the folder turned Delete off")
        _answer(alert[0], "delete")
        check(wait_for(lambda: not App().bookmarks.is_folder(news), 3),
              "News folder still stored")
        check(App().bookmarks.get_parent_guid(story) == "toolbar",
              "story was not moved up to the toolbar")
    finally:
        close_dialog(dialog.dialog)
        for uri in ("https://folders-ui.example/story",
                    "https://folders-ui.example/loose", "https://"):
            row = App().bookmarks.get_exact_id(uri)
            if row:
                App().bookmarks.remove(row)
        for guid in list(App().bookmarks.get_guids()):
            row = App().bookmarks.get_id_by_guid(guid)
            if row and App().bookmarks.is_folder(row):
                App().bookmarks.remove(row)


def s_bookmark_drag():
    from eolie.dialog_bookmarks import BookmarksDialog
    folder = App().bookmarks.add_folder("Shelf", "unfiled")
    guid = App().bookmarks.get_guid(folder)
    first = App().bookmarks.add("First", "https://drag.example/1", None, [])
    second = App().bookmarks.add("Second", "https://drag.example/2", None, [])
    App().bookmarks.move_bookmark(first, guid, 0)
    App().bookmarks.move_bookmark(second, guid, 1)
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        dialog.reorder_dropped(guid, [second, first])
        unused, links = App().bookmarks.list_children(guid)
        check([row[0] for row in links] == [second, first],
              "reorder: %s" % [row[0] for row in links])
        check(dialog.move_dropped(str(first), "toolbar") is True,
              "drop on a folder did not move")
        check(App().bookmarks.get_parent_guid(first) == "toolbar",
              "parent after drop")
        toolbar_folders, toolbar_links = App().bookmarks.list_children(
            "toolbar")
        check(first in [row[0] for row in toolbar_links],
              "toolbar list missed the dropped bookmark")
        check(dialog.move_dropped(str(folder), guid) is False,
              "dropped a folder onto itself")
        shelf = [row for row in _rows(dialog.sidebar)
                 if row.key == ("folder", guid)][0]
        dialog.sidebar.select_row(shelf)
        row = dialog.bookmark_list.get_row_at_index(0)
        sources = [c for c in row.observe_controllers()
                   if isinstance(c, Gtk.DragSource)]
        check(sources, "bookmark row has no drag source")
    finally:
        close_dialog(dialog.dialog)
        for row_id in (first, second, folder):
            if App().bookmarks.get_uri(row_id):
                App().bookmarks.remove(row_id)


def _folder_titled(title):
    """True when a folder row with this title is stored."""
    return _folders_titled(title) > 0


def _folders_titled(title):
    """How many folder rows have this title."""
    count = 0
    for guid in App().bookmarks.get_guids():
        row = App().bookmarks.get_id_by_guid(guid)
        if (row and App().bookmarks.is_folder(row) and
                App().bookmarks.get_title(row) == title):
            count += 1
    return count


def s_bookmark_import_tree():
    # Chromium JSON keeps folders. A flat Netscape file, with no H3,
    # still imports its comma-separated tags into Other Bookmarks.
    import json
    path = os.path.join(TMP, "chrome-bookmarks.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"roots": {
            "bookmark_bar": {"children": [
                {"type": "folder", "name": "News", "children": [
                    {"type": "url", "name": "Story",
                     "url": "https://tree.example/story"}]}]},
            "other": {"children": []},
            "synced": {"name": "Mobile bookmarks", "children": [
                {"type": "url", "name": "Phone",
                 "url": "https://tree.example/phone"}]},
        }}, handle)
    try:
        App().bookmarks.import_chromium(path)
        story = App().bookmarks.get_exact_id("https://tree.example/story")
        check(story, "nested chrome url missing")
        parent = App().bookmarks.get_id_by_guid(
            App().bookmarks.get_parent_guid(story))
        check(parent and App().bookmarks.get_title(parent) == "News",
              "story parent is %s" % App().bookmarks.get_parent_name(story))
        check(App().bookmarks.get_parent_guid(parent) == "toolbar",
              "News is not under the toolbar folder")
        check(App().bookmarks.get_tags(story) == [],
              "folder name imported as a tag: %s" %
              App().bookmarks.get_tags(story))
        phone = App().bookmarks.get_exact_id("https://tree.example/phone")
        mobile = App().bookmarks.get_id_by_guid(
            App().bookmarks.get_parent_guid(phone))
        check(mobile and App().bookmarks.get_title(mobile) ==
              "Mobile bookmarks", "synced root")
        check(App().bookmarks.get_parent_guid(mobile) == "unfiled",
              "synced folder parent")
        App().bookmarks.import_chromium(path)
        check(_folders_titled("News") == 1,
              "chrome reimport duplicated News")
        check(_folders_titled("Mobile bookmarks") == 1,
              "chrome reimport duplicated the synced folder")
        check(App().bookmarks.get_exact_id("https://tree.example/story") ==
              story, "reimport replaced the story row")
        html_path = os.path.join(TMP, "nested.html")
        App().bookmarks.export_html(html_path)
        text = open(html_path, encoding="utf-8").read()
        check("<H3>News</H3>" in text, "export has no folder heading")
        check("Bookmarks Toolbar" in text and "Other Bookmarks" in text,
              "export roots: %s" % text)
        # Flat file, no H3, still imports tags into Other Bookmarks.
        flat = os.path.join(TMP, "flat.html")
        with open(flat, "w", encoding="utf-8") as handle:
            handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                         "<DL><p><DT><A HREF=\"https://tree.example/flat\" "
                         "TAGS=\"one,two\">Flat</A></DL><p>\n")
        App().bookmarks.import_html(flat)
        flat_id = App().bookmarks.get_exact_id("https://tree.example/flat")
        check(flat_id and sorted(App().bookmarks.get_tags(flat_id)) ==
              ["one", "two"], "flat tags")
        check(App().bookmarks.get_parent_guid(flat_id) == "unfiled",
              "flat import folder")
        # An H3 with no nested DL is a label, not a folder. html.parser
        # swallows the next DT when the heading is not closed.
        loose = os.path.join(TMP, "loose-heading.html")
        with open(loose, "w", encoding="utf-8") as handle:
            handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                         "<DL><p><DT><H3>Kept</H3>"
                         "<DT><A HREF=\"https://old.example/a\">Old</A>"
                         "</DL><p>\n")
        App().bookmarks.import_html(loose)
        old = App().bookmarks.get_exact_id("https://old.example/a")
        check(old, "unclosed heading dropped the link")
        check(App().bookmarks.get_parent_guid(old) == "unfiled",
              "unclosed heading folder")
        check(App().bookmarks.get_tags(old) == ["Kept"],
              "unclosed heading tags: %s" % App().bookmarks.get_tags(old))
        check(not _folder_titled("Kept"), "Kept heading became a folder")
        closed = os.path.join(TMP, "closed-heading.html")
        with open(closed, "w", encoding="utf-8") as handle:
            handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                         "<DL><p><DT><H3>Label</H3></DT>"
                         "<DT><A HREF=\"https://old.example/b\">Also</A>"
                         "</DL><p>\n")
        App().bookmarks.import_html(closed)
        also = App().bookmarks.get_exact_id("https://old.example/b")
        check(also, "closed heading dropped the link")
        check(App().bookmarks.get_parent_guid(also) == "unfiled",
              "closed heading folder")
        check(App().bookmarks.get_tags(also) == ["Label"],
              "closed heading tags: %s" % App().bookmarks.get_tags(also))
        check(not _folder_titled("Label"), "Label heading became a folder")
        # A nested H3/DL is a folder. A missing TAGS attribute must
        # not copy that folder name onto the link.
        nested = os.path.join(TMP, "nested-folder.html")
        with open(nested, "w", encoding="utf-8") as handle:
            handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                         "<DL><p><DT><H3>Clippings</H3>\n"
                         "<DL><p><DT><A HREF=\"https://tree.example/clip\">"
                         "Clip</A>\n"
                         "</DL><p></DL><p>\n")
        App().bookmarks.import_html(nested)
        clip = App().bookmarks.get_exact_id("https://tree.example/clip")
        check(clip, "nested html link missing")
        parent_guid = App().bookmarks.get_parent_guid(clip)
        parent = App().bookmarks.get_id_by_guid(parent_guid)
        check(parent and App().bookmarks.get_title(parent) == "Clippings",
              "nested html parent is %s" %
              App().bookmarks.get_parent_name(clip))
        check(parent_guid not in ("menu", "toolbar", "unfiled",
                                  "Bookmarks Menu", "Bookmarks Toolbar",
                                  "Other Bookmarks"),
              "parent guid is a root name used as a tag: %s" % parent_guid)
        check(App().bookmarks.get_tags(clip) == [],
              "folder name imported as a tag: %s" %
              App().bookmarks.get_tags(clip))
        check(App().bookmarks.get_parent_guid(clip) ==
              App().bookmarks.get_guid(parent),
              "link is not inside the folder")
        App().bookmarks.import_html(nested)
        check(_folders_titled("Clippings") == 1,
              "html reimport duplicated Clippings")
        # An unclosed DD swallows the rest of the list. html.parser
        # nests those DT/DL nodes inside the DD, and they must still
        # import: the next link, and a folder whose DL sits in the DD.
        described = os.path.join(TMP, "described.html")
        with open(described, "w", encoding="utf-8") as handle:
            handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                         "<DL><p>"
                         "<DT><A HREF=\"https://dd.example/one\">One</A>\n"
                         "<DD>desc\n"
                         "<DT><A HREF=\"https://dd.example/two\">Two</A>\n"
                         "<DT><H3>Notes</H3>\n"
                         "<DD>folder text\n"
                         "<DL><p>"
                         "<DT><A HREF=\"https://dd.example/inside\">"
                         "Inside</A>\n"
                         "<DD>link text\n"
                         "<DT><A HREF=\"https://dd.example/next\">Next</A>\n"
                         "</DL><p>"
                         "<DT><A HREF=\"https://dd.example/after\">After</A>\n"
                         "</DL><p>\n")
        App().bookmarks.import_html(described)
        one = App().bookmarks.get_exact_id("https://dd.example/one")
        two = App().bookmarks.get_exact_id("https://dd.example/two")
        inside = App().bookmarks.get_exact_id("https://dd.example/inside")
        nxt = App().bookmarks.get_exact_id("https://dd.example/next")
        after = App().bookmarks.get_exact_id("https://dd.example/after")
        check(one and two, "description dropped a following link")
        check(App().bookmarks.get_parent_guid(one) == "unfiled" and
              App().bookmarks.get_parent_guid(two) == "unfiled",
              "loose links left Other Bookmarks")
        check(inside and nxt, "folder description dropped a link")
        notes = App().bookmarks.get_id_by_guid(
            App().bookmarks.get_parent_guid(inside))
        check(notes and App().bookmarks.get_title(notes) == "Notes" and
              App().bookmarks.get_parent_guid(nxt) ==
              App().bookmarks.get_guid(notes),
              "described folder did not keep both links")
        check(App().bookmarks.get_tags(inside) == [] and
              App().bookmarks.get_tags(nxt) == [],
              "described folder name became a tag")
        check(after and App().bookmarks.get_parent_guid(after) == "unfiled",
              "link after the folder was pulled inside it")
        check(_folders_titled("Notes") == 1, "Notes folder count")
    finally:
        db = App().bookmarks
        for uri in ("https://tree.example/story",
                    "https://tree.example/phone",
                    "https://tree.example/flat",
                    "https://old.example/a",
                    "https://old.example/b",
                    "https://tree.example/clip",
                    "https://dd.example/one",
                    "https://dd.example/two",
                    "https://dd.example/inside",
                    "https://dd.example/next",
                    "https://dd.example/after"):
            row = db.get_exact_id(uri)
            if row:
                db.remove(row)
        for guid in list(db.get_guids()):
            row = db.get_id_by_guid(guid)
            if (row and db.is_folder(row) and
                    db.get_title(row) in ("News", "Mobile bookmarks",
                                          "Kept", "Label", "Clippings",
                                          "Notes")):
                db.remove(row)


def s_bookmark_toolbar():
    # The toolbar folder is a bar under the header. A link opens in the
    # current tab, a folder opens a menu, and a narrow bar keeps the rest
    # behind the chevron. The bar hides when the folder is empty, the
    # setting is off, or both.
    bar = window().bookmarks_bar
    check(bar is not None and bar.get_parent() is not None,
          "bookmarks bar is not in the window")
    # Earlier scenarios remove toolbar rows straight from the database,
    # after a dialog close has already drawn the bar. Read the folder again.
    bar.refresh()
    check(not bar.get_visible(), "empty toolbar folder still shows the bar")
    db = App().bookmarks
    ids = []
    handler = None
    webview = None
    try:
        news = db.add("News", BASE + "/page2.html", None, [])
        maps = db.add("Maps", BASE + "/page3.html", None, [])
        ids.extend((news, maps))
        check(db.move_bookmark(news, "toolbar"), "could not file News")
        check(db.move_bookmark(maps, "toolbar"), "could not file Maps")
        folder = db.add_folder("Work", "toolbar")
        ids.append(folder)
        tasks = db.add("Tasks", BASE + "/index.html", None, [])
        ids.append(tasks)
        check(db.move_bookmark(tasks, db.get_guid(folder)),
              "could not file Tasks")
        nested = db.add_folder("Deep", db.get_guid(folder))
        ids.append(nested)
        deep = db.add("Deep link", BASE + "/page3.html?deep=1", None, [])
        ids.append(deep)
        check(db.move_bookmark(deep, db.get_guid(nested)),
              "could not file the nested link")
        bar.refresh()
        check(bar.get_visible(), "bar stays hidden with toolbar bookmarks")
        check(wait_for(lambda: bar.get_mapped(), 3),
              "bar never appeared under the header")
        shot(bar, "bookmarks-bar")
        titles = [button.bookmark_title for button in bar.buttons]
        check(titles[:3] == ["News", "Maps", "Work"],
              "bar titles %s" % titles)
        check(load(BASE + "/index.html"), "could not open the start page")
        news_button = bar.buttons[0]
        done = []
        webview = current()
        handler = webview.connect(
            "load-changed",
            lambda w, event: done.append(1)
            if event == WebKit.LoadEvent.FINISHED else None)
        news_button.emit("clicked")
        opened = wait_for(
            lambda: done and (current().get_uri() or "").startswith(
                BASE + "/page2.html"), 15)
        check(opened, "click opened %s" % current().get_uri())
        folders = [button for button in bar.buttons
                   if isinstance(button, Gtk.MenuButton)]
        check(folders, "folder is not a menu")
        model = folders[0].get_menu_model()
        labels = []
        deep_menu = None
        for index in range(model.get_n_items()):
            value = model.get_item_attribute_value(
                index, Gio.MENU_ATTRIBUTE_LABEL, None)
            labels.append(None if value is None else value.get_string())
            link = model.get_item_link(index, Gio.MENU_LINK_SUBMENU)
            if link is not None:
                deep_menu = link
        check(labels == ["Tasks", "Deep"], "folder menu %s" % labels)
        check(deep_menu is not None and deep_menu.get_n_items() == 1,
              "nested folder has no submenu")
        nested_label = deep_menu.get_item_attribute_value(
            0, Gio.MENU_ATTRIBUTE_LABEL, None)
        check(nested_label is not None and
              nested_label.get_string() == "Deep link",
              "nested folder menu")
        App().settings.set_value("show-bookmarks-bar",
                                 GLib.Variant("b", False))
        check(not bar.get_visible(), "setting did not hide the bar")
        action = App().lookup_action("bookmarks-bar")
        # The app-menu action is created the first time that menu opens.
        if action is None:
            from eolie.menu_application import ApplicationMenu
            ApplicationMenu(window())
            action = App().lookup_action("bookmarks-bar")
        check(action is not None and
              action.get_state().get_boolean() is False,
              "menu check stayed on")
        App().settings.set_value("show-bookmarks-bar",
                                 GLib.Variant("b", True))
        check(bar.get_visible(), "setting did not show the bar")
        check(action.get_state().get_boolean() is True,
              "menu check stayed off")
        for index in range(12):
            row = db.add("Extra %d" % index,
                         BASE + "/page2.html?n=%d" % index, None, [])
            ids.append(row)
            check(db.move_bookmark(row, "toolbar"),
                  "could not file Extra %d" % index)
        bar.refresh()
        bar.refit(20000)
        check(all(button.get_visible() for button in bar.buttons),
              "wide bar hid a bookmark")
        check(not bar.overflow.get_visible(),
              "wide bar still shows the chevron")
        # refit() shows every button. The box must still report a small
        # size, or GTK will not let the window shrink back onto the screen.
        minimum, natural, _min_baseline, _nat_baseline = bar.measure(
            Gtk.Orientation.HORIZONTAL, -1)
        spread = 0
        for button in bar.buttons:
            spread += button.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        spread += bar.get_spacing() * max(0, len(bar.buttons) - 1)
        check(spread > 600, "fixture bookmarks are only %s wide" % spread)
        check(minimum < 160 and natural < 160,
              "bar asks for %sx%s and pushes the window off screen" %
              (minimum, natural))
        win_min = window().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        check(win_min < spread and win_min < 1000,
              "window cannot shrink below %s (bookmarks span %s)" %
              (win_min, spread))
        bar.queue_resize()
        # The queued resize does not run until the window is shown again.
        check(redraw(window()), "window did not come back to fit the bar")
        settled = wait_for(
            lambda: bar.overflow.get_visible() and
            not all(button.get_visible() for button in bar.buttons), 2)
        check(settled, "allocation did not move the extra bookmarks")
        check(bar.get_width() < spread,
              "bar is %s wide, bookmarks need %s" % (bar.get_width(), spread))
        shot(bar, "bookmarks-bar-overflow")
        bar.overflow.set_visible(True)
        first = bar.buttons[0].measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        over = bar.overflow.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        check(first > 0 and over > 0, "bookmark buttons measured 0")
        bar.refit(first + over + bar.get_spacing() + 8)
        check(bar.buttons[0].get_visible() and bar.overflow.get_visible(),
              "mid width lost the first bookmark or the chevron")
        check(not bar.buttons[-1].get_visible(),
              "mid width showed the tail")
        bar.refit(40)
        check(bar.overflow.get_visible(), "narrow bar hid the chevron")
        check(not any(button.get_visible() for button in bar.buttons),
              "narrow bar still shows a bookmark button")
        overflow = bar.overflow.get_menu_model()
        check(overflow is not None and
              overflow.get_n_items() == len(bar.buttons),
              "chevron is missing bookmarks")
    finally:
        if handler is not None and webview is not None:
            webview.disconnect(handler)
        App().settings.set_value("show-bookmarks-bar",
                                 GLib.Variant("b", True))
        for row in ids:
            if db.get_uri(row):
                db.remove(row)
        bar.refresh()
        check(not bar.get_visible(), "bar stayed up after cleanup")


def s_cookies():
    load(BASE + "/index.html")   # the test server sets exercise=1
    found = []
    manager = WebKit.NetworkSession.get_default().get_cookie_manager()
    manager.get_cookies(BASE + "/", None,
                        lambda m, r: found.append(m.get_cookies_finish(r)))
    check(wait_for(lambda: found, 10), "cookie query never returned")
    check(any(c.get_name() == "exercise" for c in found[0]),
          "site cookie not stored")
    from eolie.define import COOKIES_PATH, EOLIE_DATA_PATH
    path = COOKIES_PATH % (EOLIE_DATA_PATH, "default")
    check(wait_for(lambda: os.path.exists(path), 10),
          "persistent cookie database not created at %s" % path)


def s_find_in_page():
    load(BASE + "/index.html")
    find = window().container.find_widget
    find.set_search_mode(True)
    entry = find._FindWidget__search_entry
    entry.set_text("exercise")
    label = find._FindWidget__label
    check(wait_for(lambda: "1" in label.get_text(), 10),
          "find did not report a match (label %r)" % label.get_text())
    find.set_search_mode(False)


def s_find_keys():
    # Real keys in the find bar: Enter = next match, Escape closes it
    load(BASE + "/index.html")
    find = window().container.find_widget
    find.set_search_mode(True)
    entry = find._FindWidget__search_entry
    check(wait_for(lambda: entry.get_mapped(), 3), "find bar not shown")
    entry.grab_focus()
    keys("exercise")
    label = find._FindWidget__label
    check(wait_for(lambda: "1" in label.get_text(), 10),
          "find did not report a match (label %r)" % label.get_text())
    before = find._FindWidget__current
    keys(Gdk.KEY_Return)
    check(find._FindWidget__current == before + 1,
          "Enter in the find bar did not go to the next match")
    keys(Gdk.KEY_Escape)
    check(wait_for(lambda: not find.get_search_mode(), 3),
          "Escape did not close the find bar")


def s_overview_keys():
    # Real arrow keys in the page overview's (empty) search move between
    # pages
    window().container.add_webview_for_uri(BASE + "/page2.html",
                                           LoadingType.FOREGROUND)
    wait_for(lambda: not current().is_loading(), 5)
    container = window().container
    container.set_expose(True)
    try:
        box = container.pages_manager
        entry = box._PagesManagerBox__search_entry
        check(wait_for(lambda: entry.get_mapped(), 3),
              "overview search not shown")
        entry.grab_focus()
        before = box._PagesManagerBox__current_child
        keys(Gdk.KEY_Right)
        check(wait_for(lambda: box._PagesManagerBox__current_child is not
                       before, 3),
              "Right arrow in the overview did not move to the next page")
    finally:
        container.set_expose(False)
        container.close_webview(current())
        wait_for(lambda: False, 0.3)


def s_reader_mode():
    with open(os.path.join(SITE, "article.html"), "w") as f:
        para = "<p>" + "This is a long readable paragraph of text. " * 30 + \
            "</p>"
        f.write("<html><head><title>Article</title></head><body><article>"
                "<h1>Article</h1>" + para * 8 + "</article></body></html>")
    load(BASE + "/article.html")
    container = window().container
    container.toggle_reading()
    check(wait_for(lambda: container.reading, 10),
          "reader view did not open")
    check(wait_for(lambda: not container._reading_webview.is_loading(), 10),
          "reader view did not finish loading")
    container.toggle_reading()
    check(wait_for(lambda: not container.reading, 5),
          "reader view did not close")


def s_night_mode():
    from gi.repository import Adw
    App().settings.set_value("night-mode", GLib.Variant("b", True))
    for webview in webviews():
        webview.night_mode()
    check(wait_for(lambda: Adw.StyleManager.get_default().get_dark(), 5),
          "app did not switch to dark style")
    wait_for(lambda: False, 1)
    App().settings.set_value("night-mode", GLib.Variant("b", False))
    for webview in webviews():
        webview.night_mode()


def s_many_languages_page():
    # www.wikipedia.org: WebKitGTK 2.54 looks up every font again for each of
    # its 355 languages. Eolie's rule for that page leaves the language out
    # when it picks fonts, stays when night mode is switched, and leaves
    # other pages alone. (No network: the address is only the base address.)
    html = ("<html lang='en'><head><style>p { color: red; }</style></head>"
            "<body><a id='de' lang='de'>Deutsch</a>"
            "<a id='ja' lang='ja'>\u65e5\u672c</a></body></html>")
    state = ("['de', 'ja'].map(function(id) {"
             " var e = document.getElementById(id);"
             " return e && e.lang + '=' + getComputedStyle(e).webkitLocale;"
             "}).join(' ')")

    def show(uri, wanted):
        current().load_html(html, uri)
        check(wait_for(lambda: (_js("location.href + ' ' + " + state) or "")
                       == "%s %s" % (uri, wanted), 8),
              "%s: languages are %r" % (uri, _js(state)))

    fast = "https://www.wikipedia.org/"
    check(load(BASE + "/index.html"), "the start page did not settle")
    try:
        for night in (False, True, False):
            App().settings.set_value("night-mode", GLib.Variant("b", night))
            show(fast, "de=auto ja=ja")
            for webview in webviews():
                webview.night_mode()
            wait_for(lambda: False, 0.5)
            check(_js(state) == "de=auto ja=ja",
                  "night mode %s took the rule away: %r" % (night, _js(state)))
        show("https://de.wikipedia.org/", "de=de ja=ja")
    finally:
        App().settings.set_value("night-mode", GLib.Variant("b", False))
        load(BASE + "/index.html")


def s_night_mode_keeps_text():
    # Night mode can switch by itself at sunset. The page on screen changes
    # colour in place: reloading it threw away whatever was typed.
    uri = _write_page(
        "night-form.html",
        "<html><head><style>body { background: white; }</style></head>"
        "<body><textarea id='t'></textarea></body></html>")

    def dark():
        # The page's own white is rewritten to a dark grey of its own, not
        # exactly the default sheet's
        found = [int(n) for n in re.findall(r"\d+", _page_color())[:3]]
        return bool(found) and max(found) < 100
    state = "window.mark + '|' + document.getElementById('t').value"
    try:
        App().settings.set_value("night-mode", GLib.Variant("b", False))
        check(load(uri), "form page did not load")
        _js("window.mark = 'same'; "
            "document.getElementById('t').value = 'typed'; 1")
        check(_js(state) == "same|typed", "could not fill the form")
        for night in (True, False, True, False):
            App().settings.set_value("night-mode", GLib.Variant("b", night))
            check(wait_for(
                lambda: _page_color() and dark() == night, 8),
                "night mode %s left the open page %r" %
                (night, _page_color()))
            # Long enough for a reload, or a late stylesheet, to show
            wait_for(lambda: False, 0.8)
            check(_js(state) == "same|typed",
                  "night mode %s reloaded the page (%r)" %
                  (night, _js(state)))
            check(dark() == night,
                  "the colour did not stay after night mode %s" % night)
        # A stylesheet the page adds later must not bring the dark one back
        _js("var s = document.createElement('style'); "
            "s.textContent = 'p { color: red; }'; "
            "document.head.appendChild(s); 1")
        wait_for(lambda: False, 1)
        check(not dark(),
              "a late stylesheet turned the page dark with night mode off")
    finally:
        App().settings.reset("night-mode")


def s_night_mode_shared_css():
    # Following a link to a page with the same stylesheet: both are dark.
    # The next page without one does not get this one's colours.
    with open(os.path.join(SITE, "shared.css"), "w") as handle:
        handle.write("body { background: white; } "
                     "#box { background: #ffffff; color: black; }")
    head = "<html><head><link rel='stylesheet' href='/shared.css'></head>"
    first = _write_page("night-a.html", head + "<body><div id='box'>a</div>"
                        "<a id='go' href='night-b.html'>b</a></body></html>")
    _write_page("night-b.html", head + "<body><div id='box'>b</div>"
                "<a id='go' href='night-c.html'>c</a></body></html>")
    _write_page("night-c.html", "<html><body><div id='box'>c</div>"
                "</body></html>")

    def box():
        return _js("document.getElementById('box').textContent + ' ' + "
                   "getComputedStyle(document.getElementById('box'))"
                   ".backgroundColor") or ""

    def dark_box(name):
        value = box()
        found = [int(n) for n in re.findall(r"\d+", value)[:3]]
        return value.startswith(name) and found and max(found) < 100
    try:
        App().settings.set_value("night-mode", GLib.Variant("b", True))
        check(load(first), "first page did not load")
        check(wait_for(lambda: dark_box("a"), 8), "first page: %r" % box())
        _js("document.getElementById('go').click(); 1")
        check(wait_for(lambda: dark_box("b"), 8),
              "same stylesheet on the next page: %r" % box())
        _js("document.getElementById('go').click(); 1")
        check(wait_for(lambda: box() == "c rgba(0, 0, 0, 0)", 8),
              "a page with no stylesheet got the last one's: %r" % box())
        check("53, 53, 53" in _page_color(), "page c: %r" % _page_color())
    finally:
        App().settings.reset("night-mode")


def s_download_no_folder():
    # No XDG download folder: GLib returns None, and the download failed
    # with a TypeError. It goes to ~/Downloads instead. (Not in the Flatpak:
    # see download_flatpak_folder.)
    from eolie import download_manager
    home = os.path.join(TMP, "home-no-xdg")
    real_dir = GLib.get_user_special_dir
    real_home = GLib.get_home_dir
    GLib.get_user_special_dir = lambda which: None
    GLib.get_home_dir = lambda: home
    real_lost = download_manager.lost_in_flatpak
    download_manager.lost_in_flatpak = lambda path: False
    try:
        path = download_manager.default_download_dir()
        check(path == os.path.join(home, "Downloads"), "folder %r" % path)
        check(os.path.isdir(path), "the folder was not created")
    finally:
        GLib.get_user_special_dir = real_dir
        GLib.get_home_dir = real_home
        download_manager.lost_in_flatpak = real_lost


def s_download_flatpak_folder():
    # The Flatpak sees the download folder, not the rest of the home folder.
    # There, writing works but the files are gone when Eolie closes: a folder
    # chosen before 0.13.4 must not be used any more.
    from eolie import download_manager as manager
    settings = App().settings
    special = GLib.get_user_special_dir
    lost = manager.lost_in_flatpak
    seen = os.path.join(TMP, "seen")
    music = os.path.join(TMP, "music")
    os.makedirs(seen, exist_ok=True)
    os.makedirs(music, exist_ok=True)
    info = os.path.join(TMP, "flatpak-info")
    open(info, "w").close()
    check(not manager.lost_in_flatpak("/etc", "/none"), "not a Flatpak")
    check(manager.lost_in_flatpak("/", info) and
          manager.lost_in_flatpak("/no/such/folder", info) and
          not manager.lost_in_flatpak("/proc", info),
          "what the Flatpak loses")
    settings.set_string("download-uri", GLib.filename_to_uri(music, None))
    GLib.get_user_special_dir = lambda which: seen
    try:
        check(manager.download_dir_uri().endswith("/music"),
              "a chosen folder was not used")
        manager.lost_in_flatpak = lambda path: path != seen
        check(manager.download_dir_uri().endswith("/seen"),
              "a download would be lost: %s" % manager.download_dir_uri())
        GLib.get_user_special_dir = lambda which: None
        path = GLib.filename_from_uri(manager.download_dir_uri())[0]
        check(path == os.path.join(GLib.get_user_data_dir(), "Downloads") and
              os.path.isdir(path), "no download folder at all: %s" % path)
    finally:
        manager.lost_in_flatpak = lost
        GLib.get_user_special_dir = special
        settings.reset("download-uri")


def s_toolbar_menu():
    # Main page menu: custom rows, per-site toggles and the Scripts /
    # Spell checking submenus (GTK3 GtkModelButton "menu-name" submenus did
    # not open in GTK4). Opens Scripts like a click would and allows all.
    from eolie.menu_toolbar import ToolbarMenu
    from eolie.menu_scripts import ScriptsMenu, ScriptRow
    from eolie.menu_languages import LanguagesMenu
    App().settings.set_value("block-scripts", GLib.Variant("b", True))
    load(BASE + "/index.html")
    menu = ToolbarMenu(current().get_uri(), window())
    menu.set_parent(window().toolbar.title.entry.widget)
    # A grabbing popup opened without real input can be dismissed by the
    # compositor at once (a click opens it in the app): not what is tested
    menu.set_autohide(False)
    try:
        menu.popup()
        check(wait_for(lambda: menu.get_mapped(), 5), "menu did not open")
        widgets = list(walk_widgets(menu))
        for name in ("save_button", "zoom_button"):
            check([w for w in widgets if isinstance(w, Gtk.Buildable) and
                   w.get_buildable_id() == name], "%s not in menu" % name)
        check([w for w in widgets if isinstance(w, LanguagesMenu)],
              "spell checking submenu has no languages list")

        def item(label):
            return [w for w in walk_widgets(menu)
                    if w.__gtype__.name == "GtkModelButton" and
                    w.get_property("text") == label]
        expected = ["Spell checking", "Scripts", "Allow audio", "Night mode"]
        expected += [label for key, label in (("block-ads", "Show ads"),
                                              ("block-images", "Show images"))
                     if App().settings.get_value(key)]
        for label in expected:
            check(item(label), "menu item %r missing" % label)
        item("Scripts")[0].emit("clicked")
        scripts = wait_for(lambda: [w for w in walk_widgets(menu)
                                    if isinstance(w, ScriptsMenu) and
                                    w.get_mapped()], 5)
        check(scripts, "Scripts submenu did not open")
        rows = wait_for(lambda: [w for w in walk_widgets(scripts[0])
                                 if isinstance(w, ScriptRow)], 5)
        check(rows, "Scripts submenu lists nothing")
        blocker = App().get_content_blocker("block-scripts")
        netloc = urlparse(BASE).netloc
        rows[0].set_active(True)   # "Allow all scripts"
        check(blocker.exceptions.is_domain_exception(netloc, ".*", False),
              "allowing all scripts did not add a site exception")
        rows[0].set_active(False)
        check(not blocker.exceptions.is_domain_exception(netloc, ".*",
                                                         False),
              "exception not removed again")
    finally:
        menu.popdown()
        wait_for(lambda: False, 0.3)
        menu.unparent()
        App().settings.reset("block-scripts")


def s_zoom():
    # Zoom in/out/default and the main menu's zoom label after the tab
    # changed site. WebKitGTK 2.52 on GTK 4.22 (Ubuntu 26.04) reports a NaN
    # zoom level after a cross-site navigation, even right after
    # set_zoom_level(1.0): the menu raised ValueError and did not open.
    from eolie.menu_toolbar import ToolbarMenu
    other = BASE.replace("127.0.0.1", "localhost")   # another site
    check(load(BASE + "/index.html"), "index did not load")
    check(load(other + "/page2.html"), "other site did not load")
    page = current()
    try:
        check(page.get_zoom_percent() == 100, "zoom is %r, not 100 %%" %
              page.get_zoom_percent())
        menu = ToolbarMenu(page.get_uri(), window())
        try:
            label = [w for w in walk_widgets(menu)
                     if isinstance(w, Gtk.Buildable) and
                     w.get_buildable_id() == "default_zoom_button"]
            check(label and label[0].get_label() == "100 %",
                  "menu zoom label %r" % (label and label[0].get_label()))
        finally:
            menu.unparent()
        check(page.zoom_in() == 110, "zoom in did not give 110 %")
        check(App().websettings.get("zoom", page.uri) == 110,
              "zoom in not saved for the site")
        check(page.zoom_out() == 100, "zoom out did not give 100 %")
        check(page.zoom_default() == 100, "default zoom is not 100 %")
        check(App().websettings.get("zoom", page.uri) is None,
              "default zoom did not forget the site's zoom")
    finally:
        App().websettings.set("zoom", page.uri, None)


def s_settings_in_page():
    # Settings take the page's place. The sidebar stays, the page behind
    # is not reloaded, and a question from that page waits until they close.
    from gettext import gettext as _
    from eolie.container_notification import ContainerNotification
    from eolie.popover_geolocation import GeolocationPopover
    from eolie.popover_javascript import JavaScriptPopover
    from eolie.spaces import DEFAULT_SPACE
    check(load(BASE + "/index.html"), "index did not load")
    check(load(BASE + "/page2.html"), "page2 did not load")
    check(load(BASE + "/page3.html"), "page3 did not load")
    page = current()
    page.go_back()
    check(wait_for(lambda: (page.get_uri() or "").endswith("/page2.html") and
                   not page.is_loading(), 10),
          "did not go back to page2 (%s)" % page.get_uri())
    # Back would leave page2, forward would return to page3. A tall page
    # keeps a scroll position a reload would drop.
    scrolled = _eval(page,
                     "(() => { const el = document.documentElement;"
                     " const body = document.body;"
                     " el.style.minHeight = '8000px';"
                     " if (body) body.style.minHeight = '8000px';"
                     " window.scrollTo(0, 900);"
                     " const top = (document.scrollingElement || el).scrollTop;"
                     " return String(top); })()")
    check(wait_for(lambda: (_scroll(page) or 0) > 400, 3),
          "page did not scroll (%s, first %s)" % (_scroll(page), scrolled))
    spot = _scroll(page)
    # A real reader, not a forced icon: closing settings has to put it back
    # from the stored result, without loading the page again.
    _eval(page,
          "(function(){var p=document.createElement('p');"
          "p.textContent='%s';document.body.appendChild(p);"
          "window.scrollTo(0, 900);return '1';})()"
          % ("This is a long readable paragraph of text. " * 20))
    page.check_readability()
    check(wait_for(lambda: page.readability_status and _reader_shown(), 8),
          "the page did not show its reader")
    check((_scroll(page) or 0) > 400, "the reader check lost the scroll")
    windows = len(App().get_windows())
    rows = len(sidebar_rows())
    count = len(webviews())
    zoom = page.get_zoom_percent()
    events = []
    page.connect("load-changed",
                 lambda _w, event: events.append((event, page.get_uri() or ""))
                 if event == WebKit.LoadEvent.STARTED else None)
    mark = [0]
    space_ids = []

    def shortcut(name):
        window().lookup_action("shortcut").activate(GLib.Variant("s", name))

    def opened():
        return bool(getattr(window().container, "in_settings", False))

    def fresh():
        return events[mark[0]:]

    def same_page(where):
        check(current() is page, "%s left the page" % where)
        check(not fresh(), "%s loaded the page again (%s)" % (where, fresh()))
        check((_scroll(page) or 0) > 400, "%s lost the scroll position" % where)

    def show_page_icons():
        entry = window().toolbar.title.entry
        entry.lock_button.set_visible(True)
        entry.icons.show_readable_button(True)
        for button in _page_icon_buttons():
            name = button.get_icon_name() or ""
            if name in ("non-starred-symbolic", "starred-symbolic"):
                button.set_visible(True)

    def assert_open(how):
        check(opened(), "%s did not open settings in the page" % how)
        check(window().container.sites_manager.get_visible(),
              "%s hid the sidebar" % how)
        check(len(App().get_windows()) == windows,
              "%s opened a window" % how)
        check(len(sidebar_rows()) == rows, "%s added a sidebar row" % how)
        check(len(webviews()) == count, "%s changed the page count" % how)
        check(current() is page, "%s switched pages" % how)
        entry = window().toolbar.title.entry
        check(not entry.editing, "%s left the address bar editing" % how)
        check(entry.placeholder.get_text() == _("Settings"),
              "%s address bar shows %r" % (how, entry.placeholder.get_text()))
        shown = [b.get_icon_name() for b in _page_icon_buttons()
                 if b.get_mapped() and (b.get_icon_name() or "") in (
                     "non-starred-symbolic", "starred-symbolic",
                     "view-dual-symbolic", "channel-insecure-symbolic",
                     "channel-secure-symbolic", "dialog-password-symbolic")]
        check(not entry.lock_button.get_mapped() and not shown,
              "%s still shows %s" % (how, shown or "the lock"))
        check(not any(isinstance(w, Adw.PreferencesWindow) and w.get_visible()
                      for w in Gtk.Window.list_toplevels()),
              "%s opened a settings window" % how)
        check(not fresh(), "%s reloaded the page (%s)" % (how, fresh()))
        check((_scroll(page) or 0) > 400, "%s lost the scroll position" % how)

    def close_open_settings():
        if opened():
            shortcut("settings")
            check(wait_for(lambda: not opened(), 3), "settings stayed open")
        for dialog in Gtk.Window.list_toplevels():
            if isinstance(dialog, Adw.PreferencesWindow) and dialog.get_visible():
                dialog.close()

    def escape():
        window()._Window__escape_keys.emit("key-pressed", Gdk.KEY_Escape, 0, 0)

    try:
        from eolie.menu_application import ApplicationMenu
        ApplicationMenu(window())  # the menu item adds app.settings
        for how, open_it in (
                ("the menu", lambda: App().lookup_action(
                    "settings").activate(None)),
                ("Ctrl+,", lambda: shortcut("settings")),
                ("the gear", lambda: _footer().settings_button.emit(
                    "clicked"))):
            show_page_icons()
            check(any(b.get_mapped() and (b.get_icon_name() or "") ==
                      "view-dual-symbolic" for b in _page_icon_buttons()),
                  "reader icon was not shown before %s" % how)
            if how == "Ctrl+,":
                check("<Control>comma" in App().get_accels_for_action(
                    "win.shortcut::settings"), "Ctrl+, is not settings")
            mark[0] = len(events)
            open_it()
            assert_open(how)
            close_open_settings()
            same_page(how)

        for name, accel in (("close_page", "<Control>w"),
                            ("find", "<Control>f"),
                            ("reload", "<Control>r"),
                            ("print", "<Control>p"),
                            ("save", "<Shift><Control>s"),
                            ("source", "<Shift><Control>c"),
                            ("backward", "<Alt>Left"),
                            ("forward", "<Alt>Right"),
                            ("zoom_in", "<Control>plus"),
                            ("zoom_out", "<Control>minus"),
                            ("zoom_default", "<Control>0")):
            check(accel in App().get_accels_for_action(
                "win.shortcut::" + name), "%s is not %s" % (accel, name))
        show_page_icons()
        mark[0] = len(events)
        shortcut("settings")
        assert_open("again")
        calls = {"print": 0, "save": 0}
        real_print = WebKit.PrintOperation.run_dialog
        real_save = Gtk.FileDialog.save

        def fake_print(*_args, **_kwargs):
            calls["print"] += 1

        def fake_save(*_args, **_kwargs):
            calls["save"] += 1

        WebKit.PrintOperation.run_dialog = fake_print
        Gtk.FileDialog.save = fake_save
        try:
            for name in ("reload", "print", "save", "source", "backward",
                         "forward", "zoom_in", "zoom_out", "zoom_default"):
                shortcut(name)
            check(page.get_uri().endswith("/page2.html"),
                  "a shortcut left %s" % page.get_uri())
            check(page.get_zoom_percent() == zoom and
                  page.can_go_back() and page.can_go_forward(),
                  "a shortcut changed the page")
            check(len(webviews()) == count, "a shortcut opened a page")
            check(not fresh(), "a shortcut loaded the page (%s)" % fresh())
            check(calls == {"print": 0, "save": 0},
                  "print or save ran (%s)" % calls)
            check(not window().container.find_widget.get_search_mode(),
                  "find opened on the page")
            # The buttons are not the shortcuts. A click must not move the
            # page behind settings, and must not leave settings.
            actions = window().toolbar.actions
            icons = window().toolbar.title.entry.icons
            for label, button in (
                    ("Back", actions._ToolbarActions__backward_button),
                    ("Forward", actions._ToolbarActions__forward_button),
                    ("Reload", icons._UriEntryIcons__reload_stop_button),
                    ("Home", window().toolbar.end.home_button)):
                button.emit("clicked")
                moved = wait_for(
                    lambda: (not opened() or bool(fresh()) or
                             not (page.get_uri() or "").endswith(
                                 "/page2.html") or
                             (_scroll(page) or 0) <= 400),
                    1)
                check(not moved,
                      "%s moved the page (%s, %s)" %
                      (label, page.get_uri(), fresh()))
                check(window().toolbar.title.entry.placeholder.get_text() ==
                      _("Settings"),
                      "%s address bar shows %r" % (
                          label, window().toolbar.title.entry.placeholder
                          .get_text()))
        finally:
            WebKit.PrintOperation.run_dialog = real_print
            Gtk.FileDialog.save = real_save
        shortcut("find")
        view = _mapped_settings_view()
        search = _settings_search(view)
        # SearchEntry keeps the focus on its inner Gtk.Text
        check(search is not None and wait_for(lambda: _holds_focus(search), 2),
              "Ctrl+F did not focus the settings search")
        check(not window().container.find_widget.get_search_mode(),
              "Ctrl+F opened find on the page")
        sub = Adw.NavigationPage.new(Gtk.Label(label="Sub"), "Sub")
        view.push_subpage(sub)
        check(wait_for(lambda: sub.get_mapped(), 3), "sub-page did not open")
        # Results cover the navigation view. Escape clears the search and
        # uncovers the sub-page. It does not pop a page that is hidden.
        search.set_text("dark")
        check(wait_for(lambda: not sub.get_mapped() and
                       search.get_text() == "dark", 3),
              "search did not cover the sub-page")
        escape()
        check(wait_for(lambda: opened() and search.get_text() == "" and
                       sub.get_mapped(), 3),
              "Escape did not clear the search and uncover the sub-page")
        escape()
        check(opened() and not sub.get_mapped() and search.get_text() == "",
              "Escape did not leave the visible sub-page")
        escape()
        check(not opened(), "Escape did not close settings")
        same_page("Escape")
        check(_reader_shown(),
              "the reader stayed hidden after settings closed")

        # Decision 8. Each one leaves. The page behind stays put.
        leaves = []

        def reopen():
            show_page_icons()
            mark[0] = len(events)
            shortcut("settings")
            assert_open("reopen")

        reopen()
        shortcut("settings")
        check(not opened(), "opening settings again left them open")
        same_page("opening settings again")

        reopen()
        shortcut("close_page")
        check(not opened() and len(webviews()) == count and current() is page,
              "Ctrl+W closed the page")
        same_page("Ctrl+W")

        reopen()
        row = [r for r in sidebar_rows() if page in r.webviews][0]
        row.get_parent().emit("row-activated", row)
        check(not opened(), "a click on the site left settings open")
        same_page("a click on the site")

        reopen()
        shortcut("new_page")
        check(not opened(), "a new page left settings open")
        check(not fresh(), "a new page reloaded the one behind (%s)" % fresh())
        if current() is not page:
            window().container.close_webview(current())
        check(wait_for(lambda: current() is page, 3),
              "the page behind did not come back")
        same_page("a new page")

        reopen()
        other = App().spaces.add("Elsewhere", "#3584e4", "")
        space_ids.append(other.id)
        window().set_space(other.id)
        check(not opened(), "another space left settings open")
        check(not fresh(), "another space reloaded the page (%s)" % fresh())
        check((_scroll(page) or 0) > 400, "another space lost the scroll")
        window().set_space(DEFAULT_SPACE)
        for extra in list(webviews()):
            if extra.space == other.id and extra in list(webviews()):
                window().container.close_webview(extra)
        App().spaces.remove(other.id)
        space_ids.remove(other.id)
        check(current() is page, "Default did not return to the page")
        same_page("another space")

        reopen()
        window().container.set_expose(True)
        check(not opened() and window().container.in_expose,
              "the overview left settings open")
        check((_scroll(page) or 0) > 400, "the overview lost the scroll")
        check(not fresh(), "the overview reloaded the page")
        window().container.set_expose(False)
        check(wait_for(lambda: not window().container.in_expose, 3),
              "the overview stayed open")
        same_page("the overview")

        import gc
        import weakref
        refs = []
        for _turn in range(10):
            shortcut("settings")
            held = _mapped_settings_view()
            check(held is not None, "settings did not open again")
            refs.append(weakref.ref(held))
            del held
            shortcut("settings")
            check(wait_for(lambda: not opened(), 3), "settings stayed open")
            gc.collect()
        shortcut("settings")
        held = _mapped_settings_view()
        check(held is not None, "settings did not open the last time")
        refs.append(weakref.ref(held))
        del held
        wait_for(lambda: False, 0.2)
        gc.collect()
        live = [ref for ref in refs if ref() is not None]
        check(len(live) == 1, "%d settings views are still alive" % len(live))
        shortcut("settings")
        check(wait_for(lambda: not opened(), 3), "the last settings stayed")

        shortcut("settings")
        check(opened(), "settings did not open for a page question")
        _eval(page, "window.__r = 'pending'; setTimeout(() => "
              "{ window.__r = String(alert('hi')); }, 0); "
              "try { Notification.requestPermission(); } catch (e) {}"
              "try { navigator.geolocation.getCurrentPosition(() => {}, "
              "() => {}); } catch (e) {} 1")
        wait_for(lambda: False, 0.8)

        def asking():
            return [w for w in walk_widgets(window())
                    if w.get_mapped() and isinstance(
                        w, (JavaScriptPopover, GeolocationPopover,
                            ContainerNotification))]
        check(not asking(), "a page question showed over settings")
        shortcut("settings")
        check(wait_for(lambda: not opened(), 3), "settings stayed open")
        check(wait_for(asking, 5),
              "the page question did not show after settings closed")
        for popover in asking():
            if isinstance(popover, Gtk.Popover):
                popover.popdown()
            else:
                popover.set_visible(False)
        same_page("a page question")

        # Open settings while a load has started and let that load finish.
        # Leaving must stop the spinner without loading the page again.
        started = []

        def open_on_start(_webview, event):
            if event != WebKit.LoadEvent.STARTED or started:
                return
            started.append(True)
            shortcut("settings")

        load_id = page.connect("load-changed", open_on_start)
        try:
            page.load_uri(BASE + "/page2.html?settings-load=1")
            check(wait_for(lambda: started and opened() and
                           not page.is_loading(), 10),
                  "the load did not finish while settings were open")
            mark[0] = len(events)
            shortcut("settings")
            check(wait_for(lambda: not opened(), 3),
                  "settings stayed open after the load")
            icons = window().toolbar.title.entry.icons
            check(not icons._UriEntryIcons__spinner.get_spinning(),
                  "the spinner kept running after settings closed")
            check(icons._UriEntryIcons__reload_stop_button.get_icon_name()
                  != "process-stop-symbolic",
                  "Stop was still showing after settings closed")
            check(not fresh(),
                  "leaving reloaded the page to clear the spinner (%s)"
                  % fresh())
        finally:
            page.disconnect(load_id)
        # That load is a new document. The address check still wants a
        # scroll position on the page behind settings.
        _eval(page,
              "(function(){var el=document.documentElement;"
              "el.style.minHeight='8000px';"
              "if (document.body) document.body.style.minHeight='8000px';"
              "window.scrollTo(0, 900);return '1';})()")
        check(wait_for(lambda: (_scroll(page) or 0) > 400, 3),
              "could not scroll the loaded page (%s)" % _scroll(page))

        # An address chosen while settings are open has to leave first.
        # Loading the current tab and then uncovering the page leaves
        # in_settings set, so the page behind must not be the thing that loads.
        def open_over(how):
            show_page_icons()
            mark[0] = len(events)
            shortcut("settings")
            check(wait_for(opened, 3), "%s did not open settings" % how)
            check(not fresh(), "%s reloaded the page (%s)" % (how, fresh()))

        def left_for(how, target, behind):
            check(not opened(), "%s left settings open" % how)
            check(wait_for(lambda: (current().get_uri() or "") == target and
                           not current().is_loading(), 10),
                  "%s did not load (%s)" % (how, current().get_uri()))
            check(all(target in (uri or "") or not uri
                      for _event, uri in fresh()),
                  "%s reloaded the page behind (%s)" % (how, fresh()))
            check(behind != target and (current().get_uri() or "") != behind,
                  "%s stayed on %s" % (how, behind))
            window().close_popovers()

        def suggestion_click():
            from eolie.popover_uri_row import Row
            target = BASE + "/index.html"
            behind = current().get_uri() or ""
            open_over("a suggestion click")
            entry = window().toolbar.title.entry
            widget = entry.widget
            popover = entry.popover
            if popover.get_visible():
                popover.popdown()
            popover.set_autohide(False)
            widget.grab_focus()
            widget.set_text("")
            wait_for(lambda: widget.get_text() == "", 1)
            widget.set_text("index.html")
            widget.set_position(-1)

            def index_row():
                child = popover._search_box.get_first_child()
                while child is not None:
                    if (isinstance(child, Row) and
                            (child.item.get_property("uri") or "").rstrip(
                                "/") == target.rstrip("/")):
                        return child
                    child = child.get_next_sibling()
            row = wait_for(index_row, 10)
            check(row, "a suggestion for index.html never appeared")
            row.open_item(1)
            left_for("a suggestion click", target, behind)
            popover.set_autohide(True)

        def history_click():
            target = BASE + "/page3.html"
            behind = current().get_uri() or ""
            open_over("a history click")
            footer = _footer()
            footer.history_button.emit("clicked")
            popover = _popover_from(footer.history_button, Gtk.Popover)
            row = _row_named(popover, "page3")
            check(row, "page3 is not in the history popover")
            check(_click_row(row, 1), "the history row has no left click")
            left_for("a history click", target, behind)

        suggestion_click()
        history_click()
        _eval(page,
              "(function(){var el=document.documentElement;"
              "el.style.minHeight='8000px';"
              "if (document.body) document.body.style.minHeight='8000px';"
              "window.scrollTo(0, 900);return '1';})()")
        check(wait_for(lambda: (_scroll(page) or 0) > 400, 3),
              "could not scroll before the typed address (%s)" %
              _scroll(page))

        show_page_icons()
        mark[0] = len(events)
        shortcut("settings")
        assert_open("before an address")
        target = BASE + "/page3.html"
        window().toolbar.title.entry.widget.set_text(target)
        press_key(window().toolbar.title.entry.widget, Gdk.KEY_Return)
        check(not opened(), "an address left settings open")
        check(wait_for(lambda: (current().get_uri() or "") == target and
                       not current().is_loading(), 10),
              "the address did not load (%s)" % current().get_uri())
        check(all(target in (uri or "") or not uri for _event, uri in fresh()),
              "leaving reloaded the old page (%s)" % fresh())
        leaves.append(True)
        check(leaves, "a leave was skipped")
    finally:
        close_open_settings()
        for dialog in list(Gtk.Window.list_toplevels()):
            if isinstance(dialog, Adw.PreferencesWindow) and dialog.get_visible():
                dialog.close()
        window().close_popovers()
        if window().container.in_expose:
            window().container.set_expose(False)
        try:
            window().toolbar.title.entry.icons.show_readable_button(False)
        except Exception:
            pass
        if window().space != DEFAULT_SPACE:
            window().set_space(DEFAULT_SPACE)
        for space_id in list(space_ids):
            for extra in list(webviews()):
                if getattr(extra, "space", None) == space_id:
                    window().container.close_webview(extra)
            if App().spaces.get(space_id) is not None:
                App().spaces.remove(space_id)
        for popover in list(walk_widgets(window())):
            if isinstance(popover, (JavaScriptPopover, GeolocationPopover)) \
                    and popover.get_mapped():
                popover.popdown()


def _eval(webview, script):
    """One JavaScript value from this page, as text."""
    out = []

    def finish(view, result):
        try:
            value = view.evaluate_javascript_finish(result)
            out.append(None if value is None else value.to_string())
        except GLib.Error:
            out.append(None)
    webview.evaluate_javascript(script, -1, None, None, None, finish)
    wait_for(lambda: out, 3)
    return out[0] if out else None


def _scroll(webview):
    text = _eval(webview,
                 "String((document.scrollingElement || "
                 "document.documentElement).scrollTop)")
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _page_icon_buttons():
    entry = window().toolbar.title.entry
    buttons = [entry.lock_button]
    buttons += [w for w in walk_widgets(entry.icons)
                if isinstance(w, Gtk.Button)]
    return buttons


def _reader_shown():
    return any((b.get_icon_name() or "") == "view-dual-symbolic" and
               b.get_mapped() for b in _page_icon_buttons())


def _mapped_settings_view():
    try:
        from eolie.settings_view import SettingsView
    except ImportError:
        return None
    return next((w for w in walk_widgets(window())
                 if isinstance(w, SettingsView) and w.get_mapped()), None)


def _settings_search(view):
    if view is None:
        return None
    found = [w for w in walk_widgets(view) if isinstance(w, Gtk.SearchEntry)]
    return found[0] if found else None


def _holds_focus(widget):
    """True when widget or a child inside it has the keyboard focus."""
    if widget.is_focus() or widget.has_focus():
        return True
    child = widget.get_first_child()
    while child is not None:
        if _holds_focus(child):
            return True
        child = child.get_next_sibling()
    return False


def _open_settings():
    """Open settings in the page. root is the view: it holds the pages."""
    container = window().container
    if getattr(container, "in_settings", False):
        container.leave_settings()
        wait_for(lambda: not container.in_settings, 3)
    window().lookup_action("shortcut").activate(GLib.Variant("s", "settings"))
    view = wait_for(_mapped_settings_view, 5)
    check(view is not None, "settings did not open")
    return view, view


def _leave_settings():
    """Close settings. Nothing to do when they are already closed."""
    container = window().container
    if not getattr(container, "in_settings", False):
        return
    container.leave_settings()
    check(wait_for(lambda: not container.in_settings, 3),
          "settings stayed open")


def s_settings_dialog():
    _open_settings()
    wait_for(lambda: False, 1)
    _leave_settings()


def s_settings_fonts():
    # Font buttons (GTK4 FontDialogButton) save a family name and apply it
    # to open pages. GTK3 FontButton.get_font_name() is gone, and it gave
    # "Family Size", which WebKit cannot use as a family.
    from gi.repository import Pango
    App().settings.set_value("use-system-fonts", GLib.Variant("b", False))
    App().settings.set_value("font-serif", GLib.Variant("s", "Sans"))
    _view, root = _open_settings()
    wait_for(lambda: False, 0.5)

    def walk(widget):
        yield widget
        child = widget.get_first_child()
        while child is not None:
            yield from walk(child)
            child = child.get_next_sibling()
    try:
        buttons = [w for w in walk(root)
                   if isinstance(w, Gtk.FontDialogButton)]
        check(len(buttons) == 3, "expected 3 font buttons, found %d" %
              len(buttons))
        serif = [b for b in buttons
                 if b.get_buildable_id() == "font-serif_button"]
        check(serif, "serif font button not found")
        check(serif[0].get_font_desc().get_family() == "Sans",
              "button does not show the saved font")
        serif[0].set_font_desc(
            Pango.FontDescription.from_string("DejaVu Serif 14"))
        check(wait_for(lambda: App().settings.get_value(
            "font-serif").get_string() == "DejaVu Serif", 3),
              "serif family not saved (got %r)" %
              App().settings.get_value("font-serif").get_string())
        check(current().get_settings().get_property("serif-font-family") ==
              "DejaVu Serif", "page font not updated (got %r)" %
              current().get_settings().get_property("serif-font-family"))
    finally:
        _leave_settings()
        wait_for(lambda: False, 0.5)


def s_settings_choosers():
    # Download folder chooser (GTK3 FileChooserDialog -> Gtk.FileDialog). The
    # dialog is a desktop portal, so a stub picks for the user.
    folder = os.path.join(TMP, "dl-choice")
    os.makedirs(folder, exist_ok=True)
    stubs = {}
    for name, path in (("select_folder", folder),):
        stubs[name] = getattr(Gtk.FileDialog, name)
        stubs[name + "_finish"] = getattr(Gtk.FileDialog, name + "_finish")

        def fake(dialog, parent, cancellable, callback, *args):
            GLib.idle_add(lambda: callback(dialog, None, *args) and False)
        setattr(Gtk.FileDialog, name, fake)
        setattr(Gtk.FileDialog, name + "_finish",
                lambda dialog, result, p=path: Gio.File.new_for_path(p))
    view, root = _open_settings()
    try:
        view._on_download_chooser_clicked(None)
        check(wait_for(lambda: App().settings.get_value(
            "download-uri").get_string().endswith("/dl-choice"), 5),
              "download folder not saved")
    finally:
        for name, func in stubs.items():
            setattr(Gtk.FileDialog, name, func)
        App().settings.reset("download-uri")
        _leave_settings()
        wait_for(lambda: False, 0.5)


def _clear_user_scripts():
    for stored in App().user_scripts.scripts:
        App().user_scripts.remove(stored.id)


def _user_script(name, code, *lines):
    """Add a script for the test site"""
    header = ["@name " + name, "@namespace exercise"] + list(lines)
    if not any(line.startswith(("@match", "@include")) for line in lines):
        header.append("@match *://127.0.0.1/*")
    return App().user_scripts.add("// ==UserScript==\n%s\n// ==/UserScript==\n%s" % (
        "\n".join("// " + line for line in header), code))


def _site_page(name, body, script=""):
    with open(os.path.join(SITE, name), "w") as f:
        f.write("<html><head><title>%s</title><script>%s</script></head>"
                "<body>%s</body></html>" % (name, script, body))
    return "%s/%s" % (BASE, name)


def _data(name):
    """data-name of the page: the page's own code and scripts share it"""
    return _js("document.documentElement.dataset.%s || ''" % name)


def s_user_script_header():
    from eolie.user_script import (UserScript, clean, include_rule,
                                   match_rule, with_header)
    for pattern, uri, expected in (
            ("*://*.wikipedia.org/*", "https://en.wikipedia.org/wiki/A", True),
            ("*://*.wikipedia.org/*", "https://wikipedia.org/", True),
            ("*://*.wikipedia.org/*", "https://notwikipedia.org/", False),
            ("*://*.wikipedia.org/*", "https://a.b/?.wikipedia.org/", False),
            ("*://*.wikipedia.org/*", "https://a.b:1@wikipedia.org/", False),
            ("https://a.b/c", "https://a.b/cd", False),
            ("https://a.b/c", "http://a.b/c", False),
            ("*://a.b/*", "http://a.b:8080/x", True),
            ("*://*/*", "file:///etc/passwd", False),
            ("*://www.google.*/s*", "https://www.google.co.uk/s?q=1", True)):
        found = re.match(match_rule(pattern), uri) is not None
        check(found == expected, "%s on %s: %s" % (pattern, uri, found))
    check(match_rule("nonsense") is None, "nonsense is a pattern")
    check(re.match(include_rule("http*://a.b/*"), "https://a.b/x"),
          "@include with *")
    check(not re.match(include_rule("http*://a.b/*"),
                       "https://evil.org/?://a.b/"),
          "@include fits another site that has the name in its address")

    def script(*lines):
        return UserScript("// ==UserScript==\n%s\n// ==/UserScript==\nx" %
                          "\n".join("// " + line for line in lines))
    both = script("@name A", "@match *://a.b/*", "@exclude *://a.b/no*")
    check(both.matches("https://a.b/yes") and not both.matches("https://a.b/no"),
          "@exclude does not exclude")
    for pattern in ("@match *://*/*", "@match <all_urls>", "@include *",
                    "@include http*", "@include /.*/", "@match *://*.com/*",
                    "@include *.pdf", "@include https://a.b*",
                    "@include /^https:..a.b/|./"):
        check(script(pattern).every_site, "%s is not every site" % pattern)
    check(both.sites() == ["a.b"] and not both.every_site,
          "sites are %s" % both.sites())
    check(script("@match *://a.b/*").allow_list() == ["*://a.b/*"] and
          script("@match *://a.b:80/*").allow_list() is None,
          "allow list")
    check(script("@grant GM.xmlHttpRequest", "@grant GM_getValue").unsupported ==
          ["GM_xmlhttpRequest"], "unsupported functions")
    name = clean("Good\nBad\u202e" + "x" * 10000)
    check("\n" not in name and "\u202e" not in name and len(name) <= 80,
          "the name is not clean")
    check(UserScript("alert(1)").sites() == [], "no header, but sites")
    check(UserScript(with_header("alert(1)", "a.js", False)).every_site,
          "a file without a header is not for every site")
    style = UserScript('''/* ==UserStyle==
@name S
@var color c "C" red
==/UserStyle== */
@-moz-document domain("a.b"), url-prefix("https://c.d/e") {
    p::after { content: "}"; } /* } */
    b { color: red }
}''', True)
    check(style.sites() == ["a.b", "c.d"] and len(style.sections()) == 1 and
          "color: red" in style.sections()[0][1] and
          style.sections()[0][2] == ["*://*.a.b/*", "https://c.d/e*"] and
          style.unsupported == ["@var"], "style read as %s" % style.sections())


def s_user_scripts_run():
    # Only on their sites, at their time, one bad script stops no other
    page = _site_page("us1.html", "<p id=p>text</p><iframe src='/index.html'>"
                      "</iframe>", "document.documentElement.dataset.page = "
                      "document.documentElement.dataset.early || 'late'")
    strict = _site_page("strict1.html", "<p id=p>text</p><p id=q>text</p>")
    mark = "document.documentElement.dataset.%s = %s"
    try:
        _user_script("Broken", "this is not (( a script")
        _user_script("Throws", "throw new Error('on purpose')")
        early = _user_script("Early", mark % ("early", "'early'"),
                             "@run-at document-start", "@noframes")
        _user_script("End", mark % ("end", "document.querySelector('#p').id"),
                     "@run-at document-end")
        _user_script("Elsewhere", mark % ("else", "'ran'"),
                     "@match *://example.org/*")
        _user_script("Excluded", mark % ("excluded", "'ran'"),
                     "@exclude */us1*")
        _user_script("Expression", mark % ("own", "'ran'"),
                     r"@include /^http:\/\/127\.0\.0\.1:\d+\/us1/")
        App().user_scripts.add('''/* ==UserStyle==
@name Style
==/UserStyle== */
@-moz-document domain("127.0.0.1") { #p { color: rgb(1, 2, 3) } }
@-moz-document regexp("http://.*strict.*") { #q { color: rgb(4, 5, 6) } }
@-moz-document domain("example.org") { #p { color: red !important } }''', True)
        load(page)
        wait_for(lambda: _data("own"), 5)
        got = {k: _data(k) for k in ("page", "end", "else", "excluded", "own")}
        check(got == {"page": "early", "end": "p", "else": "",
                      "excluded": "", "own": "ran"}, "scripts ran: %s" % got)
        check(_js("getComputedStyle(p).color") == "rgb(1, 2, 3)",
              "the style is not on the page")
        check(_js("document.querySelector('iframe').contentDocument"
                  ".documentElement.dataset.early || 'no'") == "no",
              "@noframes ran in a frame")
        load(strict)
        check(_data("excluded") == "ran" or
              wait_for(lambda: _data("excluded"), 3), "not on another page")
        check(_js("getComputedStyle(q).color") == "rgb(4, 5, 6)",
              "a style by expression, on a strict page")
        App().user_scripts.set_enabled(early.id, False)
        load(page)
        check(_data("page") == "late", "a script that is off still runs")
        _clear_user_scripts()
        load(page)
        check(_data("end") == "" and
              _js("getComputedStyle(p).color") != "rgb(1, 2, 3)",
              "removed scripts still run")
    finally:
        _clear_user_scripts()


def s_user_scripts_values():
    # Saved, told to other pages, kept through a restart
    from eolie.user_scripts import UserScripts
    page = _site_page("us2.html", "text")
    code = """
        const root = document.documentElement.dataset;
        root.first = JSON.stringify(GM_getValue('v', 'none'));
        root.sandbox = typeof window.pageThing;
        GM_addValueChangeListener('v', (key, old, now, remote) => {
            root.news = JSON.stringify([key, now, remote]);
        });
        document.addEventListener('save', async () => {
            for (let i = 0; i < 300; i++)
                GM_setValue('v', {n: i});
            GM_setValue('__proto__', 1);
            GM_setValue('gone', 1);
            GM_deleteValue('gone');
            root.saved = JSON.stringify([GM_getValue('v'),
                await GM.getValue('v'), GM_listValues()]);
        });
        GM_addStyle('body { color: rgb(7, 8, 9) }');"""
    grants = ["@grant " + g for g in (
        "GM_getValue", "GM_setValue", "GM_deleteValue", "GM_listValues",
        "GM_addValueChangeListener", "GM.getValue", "GM_addStyle")]
    first = current()
    try:
        stored = _user_script("Values", code, *grants)
        load(page)
        check(wait_for(lambda: _data("first"), 5) == '"none"',
              "first value is %s" % _data("first"))
        window().container.add_webview_for_uri(page, LoadingType.FOREGROUND)
        check(wait_for(lambda: current() is not first and _data("first"), 10),
              "no script on the second page")
        _js("document.dispatchEvent(new Event('save'))")
        check(wait_for(lambda: _data("saved"), 5) ==
              '[{"n":299},{"n":299},["v","__proto__"]]',
              "saved: %s" % _data("saved"))
        check(wait_for(lambda: stored.values.get("v") == '{"n":299}', 5) and
              "gone" not in stored.values, "stored: %s" % stored.values)
        second = current()
        window().container.set_visible_webview(first)
        check(wait_for(lambda: _data("news") == '["v",{"n":299},true]', 5),
              "the other page heard %s" % _data("news"))
        App().user_scripts.flush()
        again = UserScripts()
        check(again.get(stored.id).values == stored.values,
              "after a restart: %s" % again.get(stored.id).values)
        load(page)
        check(wait_for(lambda: _data("first"), 5) == '{"n":299}',
              "next page starts with %s" % _data("first"))
        check(_js("getComputedStyle(document.body).color") ==
              "rgb(7, 8, 9)", "GM_addStyle")
        window().container.close_webview(second)
        # A frame that loads after something was saved must not cut the
        # script off: the next page's copy is made then
        App().user_scripts.set_value(stored.id, "v", '"before"')
        _js("document.body.appendChild(Object.assign(document.createElement("
            "'iframe'), {src: '/index.html', onload() {"
            "document.documentElement.dataset.frame = 'loaded' }})); 1")
        check(wait_for(lambda: _data("frame"), 5), "no frame")
        App().user_scripts.set_value(stored.id, "v", '"other"')
        check(wait_for(lambda: _data("news") == '["v","other",true]', 5),
              "deaf after a frame loaded: %s" % _data("news"))
        _js("document.dispatchEvent(new Event('save'))")
        check(wait_for(lambda: stored.values.get("v") == '{"n":299}', 5),
              "cannot save after a frame loaded: %s" % stored.values)
        # Another version keeps what was saved, and its switch
        App().user_scripts.set_enabled(stored.id, False)
        newer = _user_script("Values", "1", "@version 2")
        check(newer.id == stored.id and not newer.enabled and
              newer.values, "a new version lost something")
        App().user_scripts.remove(stored.id)
        check(not UserScripts().scripts, "removed, but still on disk")
    finally:
        _clear_user_scripts()


def s_user_scripts_page_world():
    # A script next to the page's code: the page tries to read what it saved
    # and to speak in its name
    page = _site_page("us3.html", "text", """
        var pageThing = 41, seen = [];
        const spy = v => { try { seen.push(String(v)) } catch (e) {} };
        const post = v => { for (const h of names) try {
            webkit.messageHandlers[h].postMessage(v) } catch (e) {} };
        const names = [HANDLERS];
        const real = JSON.stringify;
        JSON.stringify = v => { spy(real(v)); return real(v) };
        const parse = JSON.parse;
        JSON.parse = v => { spy(v); return parse(v) };
        Array.prototype.toJSON = function () { spy(this.join()); return 1 };
        String.prototype.toJSON = function () { spy(this); return 1 };
        Promise.prototype.then = function (a, b) { spy(a); return this };
        function hook() {
            let f = hook;
            for (let i = 0; i < 9 && f; i++) {
                try { f = f.caller } catch (e) { f = null }
                spy(f);
            }
        }
        post('["set","v","666"]');
        post(5); post(null); post({});""")
    try:
        stored = _user_script("Next to the page", """
            unsafeWindow.pageThing++;
            unsafeWindow.hook();
            const old = GM_getValue('v');
            GM_setValue('v', 'secret-two');
            document.documentElement.dataset.done = typeof GM_openInTab;""",
                              "@grant unsafeWindow", "@grant GM_getValue",
                              "@grant GM_setValue")
        App().user_scripts.set_value(stored.id, "v", '"secret-one"')
        path = os.path.join(SITE, "us3.html")
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace("HANDLERS", '"eolie_%s"' % stored.id))
        load(page)
        check(wait_for(lambda: _data("done"), 5) == "undefined",
              "ran: %r" % _data("done"))
        check(_js("String(pageThing)") == "42", "unsafeWindow")
        check(wait_for(lambda: stored.values["v"] == '"secret-two"', 5),
              "stored: %s" % stored.values)
        seen = _js("seen.join('|')")
        check("GM_getValue" in seen, "the spy did not work: %s" % seen)
        # What the script's own text says is no secret
        seen = seen.replace("GM_setValue('v', 'secret-two')", "")
        check("secret" not in seen and "postMessage" not in seen,
              "the page saw: %s" % seen)
    finally:
        _clear_user_scripts()


def s_user_scripts_private():
    page = _site_page("us4.html", "text")
    code = "document.documentElement.dataset.ran = GM_getValue('v', 'new');" \
           "GM_setValue('v', 'from private');"
    private = None
    try:
        stored = _user_script("Private", code, "@grant GM_getValue",
                              "@grant GM_setValue")
        window().container.add_webview_for_uri(
            page, LoadingType.FOREGROUND, True)
        private = wait_for(lambda: current().is_ephemeral and current(), 10)
        check(wait_for(lambda: _js("document.readyState") == "complete" and
                       current().get_uri() == page, 10), "page not loaded")
        wait_for(lambda: False, 0.5)
        check(_data("ran") == "", "runs in a private page without being asked")
        App().user_scripts.set_private(stored.id, True)
        load(page)
        check(wait_for(lambda: _data("ran"), 5) == "new", "does not run")
        wait_for(lambda: False, 0.5)
        check(stored.values == {}, "a private page saved %s" % stored.values)
    finally:
        _clear_user_scripts()
        if private:
            window().container.close_webview(private)


def s_user_scripts_old_setting():
    # The one script of 0.13.4 moves into the list
    from eolie.user_scripts import UserScripts
    path = os.path.join(TMP, "user.js")
    with open(path, "w") as f:
        f.write("document.title = 'user script ran';")
    try:
        App().settings.set_value("user-script-uri", GLib.Variant(
            "s", GLib.filename_to_uri(path, None)))
        moved = UserScripts().scripts
        check(len(moved) == 1 and moved[0].script.name == "user.js" and
              moved[0].script.every_site and moved[0].enabled and
              not moved[0].private, "not moved")
        check(App().settings.get_value("user-script-uri").get_string() == "",
              "it would be moved again")
        App().user_scripts.add(moved[0].script.text)
        load(BASE + "/index.html")
        check(wait_for(lambda: current().get_title() == "user script ran", 5),
              "it does not run (title %r)" % current().get_title())
        # A file that is gone stops nothing
        os.remove(path)
        App().settings.set_value("user-script-uri", GLib.Variant(
            "s", GLib.filename_to_uri(path, None)))
        UserScripts()
        check(App().settings.get_value("user-script-uri").get_string() == "",
              "a missing file is asked for at every start")
    finally:
        App().settings.reset("user-script-uri")
        _clear_user_scripts()
        for stored in UserScripts().scripts:
            App().user_scripts.remove(stored.id)


def _question(heading):
    """The question with that heading, once it is on screen"""
    return wait_for(lambda: [
        w for w in walk_widgets(window()) if isinstance(w, Adw.AlertDialog) and
        w.get_heading() == heading and w.get_mapped()], 5)


def s_user_scripts_link():
    # A click on a link asks first; a page cannot ask; other files it needs
    # come with it; a web page that ends in .user.js opens as a page
    def script(name, *lines):
        with open(os.path.join(SITE, name), "w") as f:
            f.write("// ==UserScript==\n%s\n// ==/UserScript==\n"
                    "document.documentElement.dataset.lib = libValue;"
                    "document.documentElement.dataset.text ="
                    "    GM_getResourceText('words');" %
                    "\n".join("// " + line for line in lines))
    with open(os.path.join(SITE, "lib.js"), "w") as f:
        f.write("var libValue = 'from the file' // no line break after this")
    with open(os.path.join(SITE, "words.txt"), "w") as f:
        f.write("żółw")
    common = ("@name Linked", "@namespace n", "@match *://127.0.0.1/*",
              "@author Jane", "@require lib.js", "@resource words words.txt",
              "@grant GM_getResourceText", "@grant GM_xmlhttpRequest")
    script("good.user.js", "@version 1", *common)
    script("newer.user.js", "@version 2", *common)
    script("missing.user.js", "@name Missing", "@match *://*/*",
           "@require nothing-here.js")
    with open(os.path.join(SITE, "about.user.js"), "w") as f:
        f.write("<html>a page about a script</html>")
    links = "".join("<a id=%s href='/%s.user.js'>x</a>" % (n, n)
                    for n in ("good", "newer", "missing", "about"))
    page = _site_page("us5.html", links)
    alone = _site_page("us6.html", links, "setTimeout(() => {"
                       "location.href = '/good.user.js' }, 50)")

    def click_link(name):
        current().run_javascript("document.getElementById('%s').click()" %
                                 name, None, None)
    try:
        load(page)
        click_link("good")
        asked = _question("Add “Linked”?")
        check(asked, "a click on a link asks nothing")
        body = asked[0].get_body()
        for text in ("Jane", "version 1", "127.0.0.1", "lib.js",
                     "words.txt", "GM_xmlhttpRequest"):
            check(text in body, "%s is not in the question: %s" % (text, body))
        shot(asked[0], "user_script_question")
        check(asked[0].get_default_response() == "cancel", "Enter adds it")
        _answer(asked[0], "cancel")
        check(not App().user_scripts.scripts, "added after Cancel")
        click_link("good")
        _answer(_question("Add “Linked”?")[0], "add")
        check(wait_for(lambda: App().user_scripts.scripts, 5), "not added")
        stored = App().user_scripts.scripts[0]
        check(current().get_uri() == page, "the page was left")
        load(page)
        check(wait_for(lambda: _data("lib"), 5) == "from the file" and
              _data("text") == "żółw", "its files: %r %r" % (
                  _data("lib"), _data("text")))
        from eolie.user_scripts import UserScripts
        check(not UserScripts().get(stored.id).missing_files,
              "its files are gone after a restart")
        click_link("newer")
        asked = _question("Replace “Linked”?")
        check(asked and "version 2, now 1" in asked[0].get_body(),
              "no question about the newer version")
        _answer(asked[0], "add")
        check(wait_for(lambda: stored.script.version == "2", 5) and
              len(App().user_scripts.scripts) == 1, "not replaced")
        click_link("missing")
        asked = _question("Add “Missing”?")
        check(asked and "including your bank" in asked[0].get_body(),
              "every site is not said")
        _answer(asked[0], "add")
        failed = _question("“Missing” was not added")
        check(failed and len(App().user_scripts.scripts) == 1,
              "added without a file it needs")
        _answer(failed[0], "close")
        load(alone)
        check(wait_for(lambda: current().get_uri().endswith("good.user.js"),
                       5), "a page's own move was stopped")
        check(not [w for w in walk_widgets(window())
                   if isinstance(w, Adw.AlertDialog)], "a page can ask")
        load(page)
        click_link("about")
        check(wait_for(lambda: current().get_uri().endswith("about.user.js"),
                       5), "a page about a script does not open")
    finally:
        _clear_user_scripts()


def s_user_scripts_settings():
    from eolie.dialog_user_scripts import UserScriptPage, UserScriptsPage
    settings, root = _open_settings()

    def on_page(kind):
        return wait_for(lambda: [w for w in walk_widgets(root)
                                 if isinstance(w, kind) and w.get_mapped()], 5)

    def rows():
        return [w for w in walk_widgets(on_page(UserScriptsPage)[0])
                if isinstance(w, Adw.ActionRow) and w.get_mapped()]
    try:
        wait_for(lambda: False, 0.3)
        settings._on_user_scripts_clicked(None)
        page = on_page(UserScriptsPage)
        check(page, "the page did not open")
        shot(root, "user_scripts_empty")
        page = page[0]
        # A file without a header, as the old setting took them
        path = os.path.join(TMP, "plain.js")
        with open(path, "w") as f:
            f.write("document.title = 'plain';")
        page.add_file(Gio.File.new_for_path(path))

        def alerts():
            # An alert is parented on the window, not under settings
            return [w for w in walk_widgets(window())
                    if isinstance(w, Adw.AlertDialog) and w.get_mapped()]
        asked = wait_for(alerts, 5)
        check(asked and asked[0].get_heading() == "Add “plain.js”?",
              "a file asks nothing")
        _answer(asked[0], "add")
        check(wait_for(lambda: [r.get_title() for r in rows()] ==
                       ["plain.js"], 5), "the list does not show it")
        with open(path, "wb") as f:
            f.write(b"\xff\xfe\x00\x01")
        page.add_file(Gio.File.new_for_path(path))
        _answer(wait_for(alerts, 5)[0], "close")
        _user_script("Wider <b>pages</b> & more", "1",
                     "@match *://*.wikipedia.org/*")
        App().user_scripts.add("/* ==UserStyle==\n@name My dark forum\n"
                               "==/UserStyle== */\n@-moz-document "
                               "domain('a.org'), domain('b.org') { p {} }",
                               True)
        check(wait_for(lambda: [r.get_subtitle() for r in rows()] == [
            "Every site", "wikipedia.org", "a.org, b.org, style"], 5),
              "rows: %s" % [r.get_subtitle() for r in rows()])
        shot(root, "user_scripts_list")
        first = App().user_scripts.scripts[0]
        switch = [w for w in walk_widgets(rows()[0])
                  if isinstance(w, Gtk.Switch)][0]
        switch.set_active(False)
        check(not first.enabled and switch.get_mapped(),
              "the switch does nothing, or the row was rebuilt")
        # The page of a script saves on the way out
        rows()[1].emit("activated")
        editor = on_page(UserScriptPage)
        check(editor, "the script did not open")
        wait_for(lambda: False, 0.3)
        shot(root, "user_script_page")
        view = [w for w in walk_widgets(editor[0])
                if isinstance(w, Gtk.TextView)][0]
        text = first.script.text.replace("plain.js", "x")
        text = text.replace("*://*/*", "https://changed.org/*")
        view.get_buffer().set_text(text)
        root.pop_subpage()
        second = App().user_scripts.scripts[1]
        check(wait_for(lambda: second.script.sites() == ["changed.org"], 5),
              "not saved: %s" % second.script.sites())
        page.activate_action("scripts.script", None)
        check(wait_for(lambda: len(App().user_scripts.scripts) == 4, 5),
              "New script does nothing")
        editor = on_page(UserScriptPage)
        check(editor and editor[0].get_title() == "My script",
              "a new script does not open")
        remove = [w for w in walk_widgets(editor[0])
                  if isinstance(w, Gtk.Button) and
                  w.get_label() == "_Remove"][0]
        remove.emit("clicked")
        _answer(wait_for(alerts, 5)[0], "confirm")
        check(wait_for(lambda: len(App().user_scripts.scripts) == 3 and
                       len(rows()) == 3, 5), "not removed")
    finally:
        _leave_settings()
        _clear_user_scripts()
        wait_for(lambda: False, 0.5)


def s_user_scripts_menu():
    from eolie.menu_toolbar import ToolbarMenu
    from eolie.menu_user_scripts import UserScriptsMenu
    page = _site_page("us7.html", "text")
    code = """let n = 0;
        GM_registerMenuCommand('Count', () => {
            document.documentElement.dataset.count = ++n;
        });
        GM_unregisterMenuCommand(GM_registerMenuCommand('Gone', () => {}));"""
    grants = ("@grant GM_registerMenuCommand",
              "@grant GM_unregisterMenuCommand")
    menu = None
    try:
        script = _user_script("Counter with a longer name", code, *grants)
        off = _user_script("Off", "1")
        App().user_scripts.set_enabled(off.id, False)
        _user_script("Elsewhere", "1", "@match *://example.org/*")
        load(page)
        check(wait_for(lambda: [c[2] for c in
                                current().user_script_commands] == ["Count"],
                       5), "commands: %s" % current().user_script_commands)
        menu = ToolbarMenu(current().get_uri(), window())
        menu.set_parent(window().toolbar.title.entry.widget)
        menu.set_autohide(False)
        menu.popup()
        check(wait_for(menu.get_mapped, 5), "menu did not open")
        item = [w for w in walk_widgets(menu)
                if w.__gtype__.name == "GtkModelButton" and
                w.get_property("text") == "Scripts on this page"]
        check(item, "no Scripts on this page")
        item[0].emit("clicked")
        shown = wait_for(lambda: [w for w in walk_widgets(menu)
                                  if isinstance(w, UserScriptsMenu) and
                                  w.get_mapped()], 5)
        check(shown, "the list did not open")
        wait_for(lambda: False, 0.3)
        shot(menu, "user_scripts_menu")
        names = [w.get_text() for w in walk_widgets(shown[0])
                 if isinstance(w, Gtk.Label)]
        check(names == ["Counter with a longer name", "Count", "Off"],
              "it shows %s" % names)
        check(not [w for w in walk_widgets(shown[0])
                   if isinstance(w, Gtk.Label) and
                   w.get_layout().is_ellipsized()], "a name is cut")
        [w for w in walk_widgets(shown[0]) if isinstance(w, Gtk.Button)
         ][0].emit("clicked")
        check(wait_for(lambda: _data("count") == "1", 5), "command not run")
        # Again: a command can be used more than once
        check(wait_for(lambda: current().user_script_commands, 5),
              "the command is gone")
        current().run_user_script_command(
            current().user_script_commands[0][1])
        check(wait_for(lambda: _data("count") == "2", 5), "only once")
        checks = [w for w in walk_widgets(shown[0])
                  if isinstance(w, Gtk.CheckButton)]
        checks[0].set_active(False)
        check(not script.enabled, "the check does nothing")
        load(BASE + "/index.html")
        check(not current().user_script_commands, "a command outlived a page")
    finally:
        if menu is not None:
            menu.popdown()
            menu.unparent()
        _clear_user_scripts()


def s_user_scripts_errors():
    # The page menu says which script failed, and blames none for what is not
    # its own. WebKit does not say whose an error in a timer or a listener is.
    from eolie.menu_user_scripts import UserScriptsMenu
    page = _site_page("us8.html", "text", """
        window.addEventListener('load', () => {
            setTimeout(() => { throw new Error('of the page') }, 10);
            Promise.reject(new Error('of the page'));
            document.dispatchEvent(new Event('go'));
        });""")
    ways = {
        "at once": "throw new Error('mine');",
        "in a promise": "(async () => { await 0; null.x })();",
        "later": "setTimeout(() => { null.x }, 10);",
        "in a listener": "document.addEventListener('go', () => null.x);",
        "not a script": "this is not (( a script",
        "fine": "document.documentElement.dataset.fine = 1;"}
    try:
        names = {}
        for (way, code) in ways.items():
            for (world, line) in (("page", "@grant none"),
                                  ("own", "@grant GM_getValue")):
                name = "%s, %s" % (way, world)
                names[_user_script(name, code, line,
                                   "@run-at document-start").id] = name
        load(page)
        wait_for(lambda: False, 1)
        failed = {names[stored.id] for stored in App().user_scripts.scripts
                  if current().user_script_error(stored)}
        wanted = {n for n in names.values()
                  if not n.startswith(("fine", "later", "in a listener"))}
        check(failed == wanted, "missed: %s, blamed: %s" % (
            sorted(wanted - failed), sorted(failed - wanted)))
        shown = UserScriptsMenu(UserScriptsMenu.scripts_for(current()),
                                current())
        texts = [w.get_text() for w in walk_widgets(shown)
                 if isinstance(w, Gtk.Label)]
        check(texts.count("Had an error on this page") == len(wanted),
              "the menu shows %s" % texts)
        # A page without them starts afresh
        for stored in App().user_scripts.scripts:
            App().user_scripts.set_enabled(stored.id, False)
        load(BASE + "/index.html")
        check(not [stored for stored in App().user_scripts.scripts
                   if current().user_script_error(stored)],
              "an error outlived its page")
    finally:
        _clear_user_scripts()


def s_search_engines():
    # Settings > search engines: a bang is saved when leaving the page
    # (GTK3 saved on "destroy", which GTK4 does not emit on removal), and a
    # bang another engine uses is refused (GTK3 key-press-event handler).
    import json
    from eolie.define import EOLIE_DATA_PATH
    from eolie.dialog_search_engine import SearchEngineDialog
    path = os.path.join(EOLIE_DATA_PATH, "search_engines.json")
    settings, root = _open_settings()
    wait_for(lambda: False, 0.5)
    try:
        settings._on_configure_engines_clicked(None)
        engines = wait_for(lambda: [w for w in walk_widgets(root)
                                    if isinstance(w, SearchEngineDialog)], 5)
        check(engines, "search engine page did not open")
        page = engines[0]
        check(App().settings.get_string("search-engine") == "Brave",
              "default search engine is %s" %
              App().settings.get_string("search-engine"))
        check(App().start_page == "https://search.brave.com",
              "start page is %s" % App().start_page)
        listbox = page._SearchEngineDialog__listbox
        rows = []
        child = listbox.get_first_child()
        while child is not None:
            rows.append(child)
            child = child.get_next_sibling()
        check(len(rows) >= 2, "fewer than 2 engines listed")
        names = [row.item.get_property("name") for row in rows]
        check("Brave" in names, "Brave missing from engines: %s" % names)
        # GTK3 grid packing was dropped in the GTK4 port, so the engine
        # list and the configuration fields were all placed at column 0, row 0
        check(redraw(window()), "window did not come back to show engines")
        check(wait_for(lambda: page.get_width() > 200, 5),
              "search engine page has no size")

        def _box(widget):
            ok, rect = widget.compute_bounds(page)
            if not ok:
                return None
            return (rect.origin.x, rect.origin.y,
                    rect.size.width, rect.size.height)

        list_rect = _box(listbox)
        name_rect = _box(page._SearchEngineDialog__name_entry)
        uri_rect = _box(page._SearchEngineDialog__uri_entry)
        check(list_rect and name_rect and
              name_rect[0] >= list_rect[0] + list_rect[2] - 8,
              "engine list and configuration form overlap: %s %s" %
              (list_rect, name_rect))
        check(name_rect and uri_rect and uri_rect[1] >= name_rect[1] + 8,
              "configuration fields overlap: %s %s" % (name_rect, uri_rect))
        bang_entry = page._SearchEngineDialog__bang_entry
        listbox.select_row(rows[0])
        bang_entry.set_text("q")
        listbox.select_row(rows[1])
        blocked = page._on_bang_key_pressed(None, Gdk.keyval_from_name("q"),
                                            0, 0)
        check(blocked, "a bang used by another engine was not refused")
        page._on_back_clicked(None)
        check(wait_for(lambda: os.path.exists(path) and any(
            v[4] == "q" for v in json.load(open(path)).values()
            if len(v) > 4), 5),
              "bang not saved to search_engines.json after Back")
    finally:
        _leave_settings()
        wait_for(lambda: False, 0.5)


def s_settings_dropdowns():
    # Start page / cookies / history drop downs (GTK3 ComboBoxText) show
    # and save the GSettings enums; "Custom" start page shows its entry
    settings, root = _open_settings()
    try:
        widgets = {w.get_name(): w for w in walk_widgets(root)
                   if isinstance(w, Gtk.DropDown)}
        for key in ("start-page", "cookie-storage", "history-storage"):
            check(key in widgets, "no drop down for %s" % key)
            check(widgets[key].get_selected() ==
                  App().settings.get_enum(key),
                  "%s drop down does not show the setting" % key)
        widgets["history-storage"].set_selected(1)
        check(App().settings.get_string("history-storage") == "week",
              "history drop down not saved")
        # What quitting clears (upstream mixed up the enum numbers)
        now = int(time.time())
        week = App().history_clear_time()
        check(week is not None and abs(now - 7 * 86400 - week) < 5,
              "'One week' clears up to %s, not a week ago" % week)
        widgets["history-storage"].set_selected(4)
        check(App().history_clear_time() is None, "'Forever' clears history")
        widgets["history-storage"].set_selected(5)
        check(abs(App().history_clear_time() - now) < 5,
              "'Do not keep' keeps history")
        entry = settings._SettingsView__start_page_custom_entry
        widgets["start-page"].set_selected(4)
        check(entry.get_visible(), "custom start page entry not shown")
        widgets["start-page"].set_selected(0)
        check(not entry.get_visible(), "custom start page entry still shown")
    finally:
        for key in ("start-page", "history-storage"):
            App().settings.reset(key)
        _leave_settings()
        wait_for(lambda: False, 0.3)


def s_settings_subpages():
    # Every Settings sub-page opens and its Back button returns (they used a
    # GTK3 Gtk.Stack that the libadwaita window does not have: crashed).
    # A chosen download folder, as real users have, with a long path (a
    # cloud-synced folder): the button showed the whole path, could not
    # shrink, and squeezed the "Folder" title to one letter per line
    downloads = os.path.join(GLib.get_home_dir(), "CloudSync",
                             "a.rather.long.account.name@example.com",
                             "OneDrive", "Shared", "Downloads")
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(downloads, None)))
    settings, root = _open_settings()
    shot(root, "settings_general")
    try:
        def layout(widget):
            # A covered window gets no frame, so a new page stays at 0 px.
            parent = widget.get_parent()
            if parent is None or parent.get_width() <= 0:
                return
            rect = Gdk.Rectangle()
            rect.x, rect.y = 0, 0
            rect.width, rect.height = parent.get_width(), parent.get_height()
            parent.size_allocate(rect, -1)

        button = settings._SettingsView__download_chooser_button
        row = button.get_ancestor(Adw.ActionRow)
        layout(settings)
        check(wait_for(lambda: row is not None and row.get_width() > 0 and
                       button.get_width() > 0, 3),
              "download folder row was not drawn (button %d of row %d, view %d)" %
              (button.get_width(), row.get_width() if row else 0,
               settings.get_width()))
        check(button.get_width() < 0.6 * row.get_width(),
              "download folder button takes %d of %d px of its row" %
              (button.get_width(), row.get_width() if row else 0))
        check(row.get_subtitle() == downloads,
              "Folder row does not show the full path as subtitle")
        # Click the buttons on the page (they were connected by guessed ids
        # that did not exist: the buttons did nothing)
        for method in ("Search engines", "Notifications",
                       "Clear personal data", "Remember passwords"):
            rows = [w for w in walk_widgets(root)
                    if isinstance(w, Adw.ActionRow) and
                    w.get_title() == method]
            check(rows, "no %r row in Settings" % method)
            buttons = [w for w in walk_widgets(rows[0])
                       if isinstance(w, Gtk.Button) and
                       not isinstance(w, (Gtk.Switch, Gtk.ToggleButton)) and
                       w.get_buildable_id()]
            check(buttons, "%r row has no button" % method)
            if method == "Clear personal data":
                check(rows[0].get_activatable_widget() is buttons[0],
                      "Clear personal data title does not open the page")
            buttons[0].emit("clicked")

            def back_buttons():
                return [w for w in walk_widgets(root)
                        if isinstance(w, Gtk.Button) and w.get_mapped() and
                        w.get_buildable_id() == "back_button"]
            back = wait_for(back_buttons, 5)
            check(back, "%s: no sub-page with a back button shown" % method)
            shot(root, "settings_" + method.replace(" ", "_").lower())
            # One back button (libadwaita adds its own to an AdwHeaderBar
            # in a sub-page; Eolie's does the saving) ...
            def stacked():
                layout(settings)
                bars = [w for w in walk_widgets(root)
                        if isinstance(w, Adw.HeaderBar) and w.get_mapped() and
                        w.get_ancestor(Adw.NavigationPage) is not None]
                if not bars or root.get_width() <= 0:
                    return None
                if bars[-1].get_width() <= 0.8 * root.get_width():
                    return None
                return bars
            bars = wait_for(stacked, 3)
            check(bars, "%s: header bar squeezed (sub-page not stacked)" %
                  method)
            arrows = [w for w in walk_widgets(bars[-1])
                      if isinstance(w, Gtk.Button) and w.get_mapped() and
                      w.get_icon_name() == "go-previous-symbolic"]
            check(len(arrows) == 1, "%s: %d back buttons" %
                  (method, len(arrows)))
            back[0].emit("clicked")
            check(wait_for(lambda: not back[0].get_mapped(), 5),
                  "%s: back button did not return" % method)
    finally:
        _leave_settings()
        wait_for(lambda: False, 0.5)


def s_telemetry():
    # Opt-in statistics: off until answered, one ping a day, no pages or
    # install id. The exercise app must not contact stats.eolie.io.
    import eolie.telemetry as telemetry
    from eolie.spaces import PALETTE
    keys = ("telemetry", "telemetry-asked",
            "telemetry-ping-day", "telemetry-ping-month")
    sent = []

    def fake(body):
        sent.append(body)
        return fake.status

    fake.status = 400

    def boom(body):
        raise AssertionError("telemetry contacted the server")

    real_post = telemetry._http_post
    telemetry._http_post = boom
    try:
        for key in keys:
            App().settings.reset(key)
        check(not App().settings.get_boolean("telemetry") and
              not App().settings.get_boolean("telemetry-asked"),
              "statistics are on, or the question is already answered")
        check(telemetry.ping() is False, "exercise app sent a live ping")
        check(telemetry.parse_os_release('ID="zorin"\n') == "zorin" and
              telemetry.parse_os_release("NAME=Zorin\n") == "unknown" and
              telemetry.parse_os_release("ID=not a distro\n") == "unknown",
              "os-release ID")
        check(telemetry.desktop_name("") == "unknown" and
              telemetry.desktop_name("ubuntu:GNOME") == "ubuntu:GNOME" and
              telemetry.desktop_name("has space") == "unknown",
              "desktop name")
        check(telemetry.normalize_version("0.11.2") == "0.11.2" and
              telemetry.normalize_version("0.11.2+abc-dirty") ==
              "0.11.2+abc-dirty" and
              telemetry.normalize_version("nope") is None,
              "version")
        check(telemetry.scrub("/home/someone/code x") == "~/code x" and
              "<url>" in telemetry.scrub("see https://example.com/a?q=1") and
              "example.com" not in telemetry.scrub(
                  "see https://example.com/a?q=1"),
              "home path or URL left in a crash message")
        check(telemetry._before_send({"message": "https://example.com"}, {})
              is None, "a crash report was kept while reports are off")
        event = {
            "server_name": "laptop",
            "user": {"id": "1"},
            "request": {"url": "https://example.com"},
            "breadcrumbs": [{"message": "https://example.com"}],
            "modules": {"eolie": "0"},
            "extra": {"sys.argv": ["eolie", "https://example.com"]},
            "message": "fail /home/someone/x https://example.com/a",
            "exception": {"values": [{
                "value": "/home/someone https://example.com/q",
                "stacktrace": {"frames": [{
                    "vars": {"uri": "https://secret.example/a"},
                    "abs_path": "/home/someone/code/eolie/webview.py",
                    "context_line": "load('https://example.com/a')",
                    "pre_context": ["/home/someone/a"],
                }]},
            }]},
        }
        out = telemetry.scrub_event(event, {})
        frame = out["exception"]["values"][0]["stacktrace"]["frames"][0]
        check("server_name" not in out and "user" not in out and
              "request" not in out and "breadcrumbs" not in out and
              "modules" not in out and
              "sys.argv" not in (out.get("extra") or {}) and
              "vars" not in frame and frame["abs_path"].startswith("~/") and
              "<url>" in out["message"] and "example.com" not in out["message"] and
              "<url>" in frame["context_line"] and
              frame["pre_context"] == ["~/a"],
              "crash event was not scrubbed: %s" % out)
        two = telemetry.crash_options("0.11.2", 2)
        three = telemetry.crash_options("0.11.2", 3)
        check(two["send_default_pii"] is False and
              two["include_local_variables"] is False and
              two["server_name"] == "" and two["max_breadcrumbs"] == 0 and
              "data_collection" not in two, "sentry 2 options")
        check(three["data_collection"] == {
            "user_info": False, "stack_frame_variables": False} and
              "send_default_pii" not in three and
              three["release"] == "eolie@0.11.2", "sentry 3 options")

        _view, root = _open_settings()
        try:
            groups = [w for w in walk_widgets(root)
                      if isinstance(w, Adw.PreferencesGroup) and
                      w.get_title() == "Help improve Eolie"]
            check(groups and groups[0].get_description() == telemetry.HELP_TEXT,
                  "Settings is missing the statistics text")
            switch = [w for w in walk_widgets(groups[0])
                      if isinstance(w, Gtk.Switch)]
            check(switch and switch[0].get_name() == "telemetry" and
                  not switch[0].get_active(),
                  "statistics switch is not off")
        finally:
            _leave_settings()
            wait_for(lambda: False, 0.2)

        dialog = telemetry.ask(window())
        check(dialog is not None and dialog.get_body() == telemetry.HELP_TEXT,
              "first-start question")
        dialog.emit("response", "off")
        check(App().settings.get_boolean("telemetry-asked") and
              not App().settings.get_boolean("telemetry"),
              "No thanks did not keep statistics off")
        if dialog.get_visible():
            close_dialog(dialog)

        for key in ("telemetry", "telemetry-asked"):
            App().settings.reset(key)
        dialog = telemetry.ask(window())
        check(dialog is not None, "question did not show again")
        dialog.emit("response", "on")
        check(App().settings.get_boolean("telemetry") and
              App().settings.get_boolean("telemetry-asked"),
              "Turn on did not enable statistics")
        if dialog.get_visible():
            close_dialog(dialog)
        # Flipping the switch in this app must not open a connection.
        App().settings.set_boolean("telemetry", False)
        App().settings.set_boolean("telemetry", True)

        check(telemetry.ping(post=fake, today="2026-10-02") is True,
              "ping was not sent")
        body = json.loads(sent[-1].decode("utf-8"))
        check(body["schema"] == 1 and isinstance(body["schema"], int) and
              body["first_this_month"] is True and
              set(body["features"]) == {
                  "block_ads", "block_popups", "block_phishing",
                  "block_scripts", "night_mode", "remember_session",
                  "remember_passwords", "suggestions", "spell_check",
                  "spaces"} and
              all(isinstance(value, bool) for value in body["features"].values()) and
              body["features"]["spaces"] is False and
              "://" not in sent[-1].decode("utf-8") and
              "/home/" not in sent[-1].decode("utf-8"),
              "ping body: %s" % body)
        check(App().settings.get_string("telemetry-ping-day") == "2026-10-02" and
              App().settings.get_string("telemetry-ping-month") == "",
              "a refused ping was stored as accepted")
        check(telemetry.ping(post=fake, today="2026-10-02") is False and
              len(sent) == 1, "a refused ping was retried the same day")

        def offline(body):
            raise OSError("offline")
        check(telemetry.ping(post=offline, today="2026-09-01") is True and
              App().settings.get_string("telemetry-ping-day") != "2026-09-01",
              "a lost connection was counted as an answer")
        check(telemetry.ping(post=fake, today="2026-09-01") is False,
              "a lost connection was retried in the same run")
        fake.status = 200
        check(telemetry.ping(post=fake, today="2026-10-03") is True,
              "the next day's ping was not sent")
        check(json.loads(sent[-1])["first_this_month"] is True and
              App().settings.get_string("telemetry-ping-month") == "2026-10",
              "an accepted ping did not store the month")
        check(telemetry.ping(post=fake, today="2026-10-20") is True and
              json.loads(sent[-1])["first_this_month"] is False,
              "first_this_month stayed true the same month")
        check(telemetry.ping(post=fake, today="2026-11-01") is True and
              json.loads(sent[-1])["first_this_month"] is True and
              App().settings.get_string("telemetry-ping-month") == "2026-11",
              "a new month was not counted")
        work = App().spaces.add("Telemetry", PALETTE[1])
        try:
            check(telemetry.feature_flags()["spaces"] is True,
                  "more than one space was not reported")
        finally:
            App().spaces.remove(work.id)
        before = len(sent)
        App().settings.set_boolean("telemetry", False)
        check(telemetry.ping(post=fake, today="2026-12-01") is False and
              len(sent) == before, "a ping was sent while statistics are off")
    finally:
        telemetry._http_post = real_post
        telemetry._dialog = None
        telemetry._attempted = None
        for key in keys:
            App().settings.reset(key)


def s_flatpak_spawn_retry():
    # In the Flatpak, WebKit starts each page process with flatpak-spawn.
    # WebKit 2.54 aborts the browser when that fails, so Eolie puts a
    # wrapper before it in PATH that tries again.
    from eolie.utils import retry_flatpak_spawn
    with tempfile.TemporaryDirectory() as tmp:
        fake = os.path.join(tmp, "fake-spawn")
        calls = os.path.join(tmp, "calls")
        with open(fake, "w") as f:
            f.write("#!/bin/bash\n"
                    "echo \"$*\" >> '%s'\n"
                    "sleep ${FAKE_SLEEP:-0}\n"
                    "[ $(wc -l < '%s') -gt $FAKE_FAILURES ] || exit 1\n"
                    "echo started >&$1\n"
                    "exit ${FAKE_EXIT:-0}\n" % (calls, calls))
        os.chmod(fake, 0o755)

        def run(failures, sleep="0", code="0"):
            if os.path.exists(calls):
                os.unlink(calls)
            env = dict(os.environ, EOLIE_FLATPAK_SPAWN=fake,
                       FAKE_FAILURES=str(failures), FAKE_SLEEP=sleep,
                       FAKE_EXIT=code)
            retry_flatpak_spawn(env)
            reader, writer = os.pipe()
            result = subprocess.run(["flatpak-spawn", str(writer), "a b"],
                                    env=env, pass_fds=[writer], timeout=20,
                                    stderr=subprocess.DEVNULL,
                                    executable=shutil.which(
                                        "flatpak-spawn", path=env["PATH"]))
            os.close(writer)
            with os.fdopen(reader) as f:
                output = f.read()
            with open(calls) as f:
                lines = f.read().splitlines()
            check(all(line == "%s a b" % writer for line in lines),
                  "arguments changed on the way: %s" % lines)
            return result.returncode, len(lines), output

        check(run(0) == (0, 1, "started\n"), "a good start ran twice")
        check(run(2) == (0, 3, "started\n"), "a failed start was not retried")
        code, count, output = run(99)
        check((code, count) == (1, 3), "did not give up after three tries: "
              "%s, %s" % (code, count))
        code, count, output = run(99, sleep="1.2")
        check(count == 1, "a process that had been running was started again")
        code, count, output = run(0, code="134")
        check((code, count) == (134, 1), "a crashed page process was retried: "
              "%s, %s" % (code, count))


def s_crash_report():
    # A crash is scrubbed and saved in the profile. It is not uploaded
    # because reporting is on. The next start shows it. Send submits it.
    # Don't send leaves the file on disk and does not ask again.
    import eolie.telemetry as telemetry
    directory = os.path.join(EOLIE_DATA_PATH, "crash-reports")
    event = {
        "event_id": "crashreport0001",
        "message": "see https://secret.example/a",
        "exception": {"values": [{
            "type": "AttributeError",
            "value": "missing /home/someone/x https://secret.example/a",
            "stacktrace": {"frames": [{
                "filename": "/home/someone/code/eolie/context.py",
                "lineno": 186,
                "function": "__on_accept_scheme",
                "in_app": True,
            }]},
        }]},
    }
    sent = []

    def fake(saved):
        sent.append(saved)
        return fake.ok

    fake.ok = True
    App().settings.set_boolean("telemetry", True)
    telemetry._reports = False
    try:
        check("asks before sending" in telemetry.HELP_TEXT,
              "the statistics text still says errors are sent on their own")
        check(telemetry._before_send(dict(event), {}) is None and
              not os.path.isdir(directory),
              "a report was saved while crash reports are off")
        telemetry._reports = True
        check(telemetry._before_send(event, {}) is None,
              "the crash was uploaded instead of saved")
        path = os.path.join(directory, "crashreport0001.json")
        check(os.path.isfile(path), "the crash report is not in the profile")
        raw = open(path, encoding="utf-8").read()
        saved = json.loads(raw)
        check(saved["status"] == "pending" and
              "secret.example" not in raw and "/home/" not in raw and
              "<url>" in raw and "~/" in raw,
              "saved report was not scrubbed: %s" % raw)
        dialog = telemetry.offer_saved_report(window(), send=fake)
        check(dialog is not None and
              "AttributeError" in dialog.get_body() and
              "secret.example" not in dialog.get_body() and
              "/home/" not in dialog.get_body(),
              "the saved report was not shown")
        dialog.emit("response", "off")
        if dialog.get_visible():
            close_dialog(dialog)
        check(not sent and json.loads(open(path, encoding="utf-8").read())[
            "status"] == "refused" and os.path.isfile(path),
              "Don't send deleted the report or uploaded it")
        check(telemetry.offer_saved_report(window(), send=fake) is None,
              "a refused report was asked again")

        again = dict(event)
        again["event_id"] = "crashreport0002"
        check(telemetry._before_send(again, {}) is None, "second crash")
        path2 = os.path.join(directory, "crashreport0002.json")
        dialog = telemetry.offer_saved_report(window(), send=fake)
        check(dialog is not None, "a new crash was not shown")
        dialog.emit("response", "on")
        if dialog.get_visible():
            close_dialog(dialog)
        check(sent and "secret.example" not in json.dumps(sent[-1]) and
              json.loads(open(path2, encoding="utf-8").read())[
                  "status"] == "sent" and os.path.isfile(path2),
              "Send did not submit the saved report: %s" % sent)

        third = dict(event)
        third["event_id"] = "crashreport0003"
        telemetry._before_send(third, {})
        path3 = os.path.join(directory, "crashreport0003.json")
        fake.ok = False
        dialog = telemetry.offer_saved_report(window(), send=fake)
        dialog.emit("response", "on")
        if dialog.get_visible():
            close_dialog(dialog)
        check(json.loads(open(path3, encoding="utf-8").read())[
            "status"] == "pending",
              "a failed send was marked sent")
        App().settings.set_boolean("telemetry", False)
        check(telemetry.offer_saved_report(window(), send=fake) is None,
              "a report was offered while statistics are off")
    finally:
        telemetry._reports = False
        telemetry._report_dialog = None
        App().settings.reset("telemetry")
        if os.path.isdir(directory):
            for name in os.listdir(directory):
                os.remove(os.path.join(directory, name))


def s_crash_report_delivery():
    # The other crash report scenario uses a stand-in for the sending, which
    # hid two bugs: the library's flush() returns nothing, so a report that
    # arrived was never marked as sent and was asked about at every start; and
    # a crash during the sending was uploaded without asking. This one sends
    # with the real library, to a server of its own.
    import http.server
    import threading
    try:
        import sentry_sdk
    except ImportError:
        raise Skip("python3-sentry-sdk is not installed")
    import eolie.telemetry as telemetry
    directory = os.path.join(EOLIE_DATA_PATH, "crash-reports")
    arrived = []
    during = []

    class Bugsink(http.server.BaseHTTPRequestHandler):
        status = 200

        def do_POST(self):
            arrived.append(self.rfile.read(
                int(self.headers.get("Content-Length") or 0)))
            # Something else crashes just now
            during.append(telemetry._before_send(
                {"event_id": "crashduring%d" % len(arrived),
                 "message": "other"}, {}))
            self.send_response(self.status)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Bugsink)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dsn, is_exercise = telemetry.DSN, telemetry._is_exercise

    def connect(port):
        telemetry.DSN = "http://key@127.0.0.1:%d/1" % port
        sentry_sdk.init(default_integrations=False, **telemetry.crash_options(
            "0.13.3", sentry_sdk.VERSION.split(".")[0]))

    def send(number):
        # The main loop does not run in here: nothing else goes live
        telemetry._is_exercise = lambda: False
        try:
            return telemetry._send_saved_event(
                {"event_id": "%032x" % number, "message": "crash"})
        finally:
            telemetry._is_exercise = is_exercise

    telemetry._reports = telemetry._sentry_ready = True
    try:
        connect(server.server_port)
        check(send(1) is True and len(arrived) == 1,
              "a report that arrived counts as not sent (%d arrived)" %
              len(arrived))
        check(during == [None] and os.path.isfile(
              os.path.join(directory, "crashduring1.json")),
              "a crash during the sending was uploaded without asking")
        Bugsink.status = 500
        check(send(2) is False and len(arrived) == 2,
              "a report the server refused counts as sent")
        # A crash waits for an answer, and leaving Eolie sends nothing either
        check(sentry_sdk.capture_event({"message": "new crash"}) is None,
              "a new crash was uploaded")
        sentry_sdk.flush(timeout=5)
        check(len(arrived) == 2, "sent without asking: %s" % arrived[2:])
        server.shutdown()
        server.server_close()
        connect(server.server_port)
        check(send(3) is False, "a report without a connection counts as sent")
        telemetry._reports = False
        check(send(4) is False, "sent with crash reports switched off")
    finally:
        telemetry.DSN = dsn
        telemetry._reports = telemetry._sentry_ready = False
        sentry_sdk.init()
        server.server_close()
        if os.path.isdir(directory):
            for name in os.listdir(directory):
                os.remove(os.path.join(directory, name))


def s_settings_page():
    # Every section and row is labelled (the GTK4 .ui lost all titles) and
    # every switch shows its setting: GTK4 switches have "active" (knob)
    # and "state" (lit track); setting only state lit "off" switches
    settings_on = ("open-finished-downloads", "enable-suggestions", "remember-passwords")
    for key in settings_on:
        App().settings.set_value(key, GLib.Variant("b", True))
    App().settings.set_value("autoplay-videos", GLib.Variant("b", False))
    _view, root = _open_settings()
    try:
        wait_for(lambda: False, 0.5)
        pages = [w for w in walk_widgets(root)
                 if isinstance(w, Adw.PreferencesPage) and
                 isinstance(w.get_parent(), Gtk.Stack)]
        # One preferences page per category
        check(len(pages) == 9, "%d Settings pages, not 9" % len(pages))
        check(pages and all(p.get_title() for p in pages),
              "Settings pages without a title")
        groups = [w for p in pages for w in walk_widgets(p)
                  if isinstance(w, Adw.PreferencesGroup)]
        check(sum(1 for g in groups if not g.get_title()) <= 1,
              "Settings sections without a title: %d of %d" %
              (sum(1 for g in groups if not g.get_title()), len(groups)))
        # (a row holding just a labelled button is untitled in the
        # original too)
        untitled = [type(w).__name__ for p in pages for w in walk_widgets(p)
                    if isinstance(w, Adw.PreferencesRow) and
                    not w.get_title() and
                    not any(isinstance(b, Gtk.Button) and b.get_label()
                            for b in walk_widgets(w))]
        check(not untitled, "Settings rows without a title: %s" % untitled)
        for switch in [w for p in pages for w in walk_widgets(p)
                       if isinstance(w, Gtk.Switch)]:
            key = switch.get_name()
            if key not in App().settings.props.settings_schema.list_keys():
                continue
            value = App().settings.get_value(key).get_boolean()
            check(switch.get_active() == value and
                  switch.get_state() == value,
                  "%s switch: knob %s, lit %s, setting %s" %
                  (key, switch.get_active(), switch.get_state(), value))
        # Flipping a switch saves the setting
        switch = [w for w in walk_widgets(root) if isinstance(w, Gtk.Switch)
                  and w.get_name() == "open-finished-downloads"][0]
        switch.set_active(False)
        check(not App().settings.get_value("open-finished-downloads").get_boolean(),
              "switching off did not save")
    finally:
        _leave_settings()
        for key in settings_on:
            App().settings.reset(key)
        App().settings.reset("autoplay-videos")
        wait_for(lambda: False, 0.5)


def s_update_check():
    # Once a day, a release build compares itself with the latest GitHub
    # release. About shows a link. A development build does not ask, and
    # this app never calls the live URL.
    import json
    import eolie.update_check as update_check

    def boom():
        raise AssertionError("update check contacted GitHub")

    real_get = update_check._http_get
    real_notice = update_check.notice
    update_check._http_get = boom
    settings = App().settings
    keys = ("update-check-day", "update-check-version")
    try:
        for key in keys:
            settings.reset(key)
        update_check._attempted = None
        update_check.start(window())
        check(update_check.check() is False,
              "exercise app ran a live update check")
        check(update_check.parse_version("0.11.2") == (0, 11, 2) and
              update_check.parse_version("v0.11.10") == (0, 11, 10) and
              update_check.parse_version("0.11.2+exercise") is None and
              update_check.parse_version("0.11") is None,
              "version parse")
        check(update_check.notice(current="0.11.2") is None,
              "an empty result showed a link")

        seen = []

        def latest():
            seen.append(1)
            return 200, json.dumps({
                "tag_name": "v9.9.9",
                "draft": False,
                "prerelease": False,
            }).encode()

        update_check._attempted = None
        check(update_check.check(get=latest, today="2026-10-02") is True,
              "the check did not run")
        check(seen == [1] and
              settings.get_string("update-check-day") == "2026-10-02" and
              settings.get_string("update-check-version") == "9.9.9",
              "latest release was not stored")
        check(update_check.check(get=latest, today="2026-10-02") is False and
              seen == [1], "the same day was checked twice")
        title, url = update_check.notice(current="0.11.2")
        check(title == "Version 9.9.9 is available" and url.endswith(
              "/releases/tag/v9.9.9"), "notice %s %s" % (title, url))
        check(update_check.notice() is None,
              "the development build would show the link")
        check(update_check.notice(current="9.9.9") is None,
              "the current release looked newer")

        def failed():
            seen.append("fail")
            return 500, b""

        update_check._attempted = None
        check(update_check.check(get=failed, today="2026-10-03") is True,
              "a failed answer was not recorded")
        check(settings.get_string("update-check-day") == "2026-10-03" and
              settings.get_string("update-check-version") == "9.9.9" and
              seen[-1] == "fail",
              "a failed answer changed the known release")

        def offline():
            raise OSError("offline")

        update_check._attempted = None
        before = settings.get_string("update-check-day")
        check(update_check.check(get=offline, today="2026-11-01") is True,
              "an offline check did not return")
        check(settings.get_string("update-check-day") == before,
              "offline burned the day")
        check(update_check.check(get=offline, today="2026-11-01") is False,
              "offline retried in the same run")

        def preview():
            return 200, json.dumps({
                "tag_name": "v9.9.9", "prerelease": True}).encode()

        update_check._attempted = None
        settings.set_string("update-check-version", "0.12.0")
        check(update_check.check(get=preview, today="2026-12-01") is True,
              "a pre-release check did not run")
        check(settings.get_string("update-check-version") == "0.12.0",
              "a pre-release replaced the release")

        update_check.notice = lambda current=None: (
            "Version 9.9.9 is available",
            "https://github.com/siucdude/eolie-revival/releases/tag/v9.9.9")
        from eolie.menu_application import ApplicationMenu
        ApplicationMenu(window())
        App().activate_action("about", None)
        about = wait_for(lambda: [w for w in walk_widgets(window())
                                  if isinstance(w, Adw.AboutDialog)], 5)
        check(about, "About did not open for the update link")
        about = about[0]

        def update_labels():
            return [w.get_label() for w in walk_widgets(about)
                    if isinstance(w, Gtk.Label) and w.get_label()]

        try:
            # The link is built when the dialog is presented, a moment
            # after the dialog itself is in the window.
            check(wait_for(lambda: any(
                label == "Version 9.9.9 is available"
                for label in update_labels()), 5),
                  "About has no update link: %s" % update_labels())
        finally:
            close_dialog(about)
    finally:
        update_check._http_get = real_get
        update_check.notice = real_notice
        update_check._attempted = None
        for key in keys:
            settings.reset(key)


def s_update_notice():
    # Few people open About, the only place that told of a newer release. The
    # sidebar says it at the top, and the sidebar button has a dot while the
    # sidebar is hidden. Closed, it stays away until the next release.
    import tempfile
    import eolie.update_check as update_check
    settings = App().settings
    button = window().toolbar.actions.sidebar_button
    sidebar = window().container.sites_manager
    bar = sidebar.update_notice
    real_notice = update_check.notice

    def pretend(current=None):
        # This app is a development build, which gets no notice
        return real_notice(current="0.13.3")

    check(load(BASE + "/index.html"), "page did not load")
    check(not bar.get_visible() and not button.has_css_class("update-dot"),
          "a notice without a newer release")
    update_check.notice = pretend
    try:
        settings.set_string("update-check-version", "0.13.3")
        check(not bar.get_visible(), "a notice for the running release")
        settings.set_value("sidebar-position", GLib.Variant("i", 220))
        window().container.set_position(220)
        # The new width does not land until a frame, and this desktop's
        # frame clock has stopped. Size the column directly.
        sidebar.allocate(220, max(sidebar.get_height(), 400), -1, None)
        settings.set_string("update-check-version", "9.9.8")
        check(wait_for(lambda: bar.get_mapped() and
                       bar.close_button.get_mapped() and
                       sidebar.get_width() >= 200, 3),
              "no notice in the wide sidebar (width %s)" % sidebar.get_width())
        check(any(w.get_label() == "Version 9.9.8 is available"
                  for w in walk_widgets(bar) if isinstance(w, Gtk.Label)),
              "the notice does not name the release")
        shot(sidebar, "update-notice")
        check(not button.has_css_class("update-dot"),
              "a dot although the notice is on screen")

        settings.set_boolean("show-sidebar", False)
        check(button.has_css_class("update-dot") and
              "9.9.8" in button.get_tooltip_text(),
              "no dot with the sidebar hidden (%r)" % button.get_tooltip_text())
        shot(window(), "update-dot")
        settings.set_boolean("show-sidebar", True)
        check(not button.has_css_class("update-dot"), "the dot stayed")

        bar.close_button.emit("clicked")
        check(not bar.get_visible(), "closing the notice did nothing")
        settings.set_boolean("show-sidebar", False)
        check(not button.has_css_class("update-dot"), "a dot after closing")
        settings.set_boolean("show-sidebar", True)
        settings.set_string("update-check-version", "9.9.9")
        check(wait_for(bar.get_mapped, 3), "no notice for the next release")

        # The narrow column: an icon, and a click is all it needs
        opened = []
        container = window().container
        container.add_webview_for_uri = lambda uri, kind: opened.append(uri)
        try:
            bar.button.emit("clicked")
            check(opened and opened[0].endswith("/releases/tag/v9.9.9") and
                  bar.get_visible(), "wide: opened %s" % opened)
            window().container.set_position(50)
            check(wait_for(lambda: not bar.close_button.get_visible(), 3),
                  "the close button is in the narrow column")
            wait_for(lambda: False, 0.3)
            check(sidebar.get_width() <= 60,
                  "the notice widened the narrow column to %s" %
                  sidebar.get_width())
            shot(sidebar, "update-notice-narrow")
            bar.button.emit("clicked")
            check(len(opened) == 2 and not bar.get_visible(),
                  "narrow: opened %s, still there: %s" % (
                      opened, bar.get_visible()))
        finally:
            del container.add_webview_for_uri

        # The stores update by themselves, and can be later than GitHub
        with tempfile.NamedTemporaryFile("w+") as info:
            for text, wanted in (("branch=stable", True),
                                 ("branch=master", False)):
                info.seek(0)
                info.truncate()
                info.write("[Instance]\n%s\narch=x86_64\n" % text)
                info.flush()
                check(update_check.store_updates({}, info.name) is wanted,
                      "Flatpak %s" % text)
        check(update_check.store_updates({"SNAP_NAME": "eolie"}, "/none") and
              not update_check.store_updates({"SNAP_NAME": "code"}, "/none") and
              not update_check.store_updates({}, "/none"),
              "snap or .deb taken for the other")
    finally:
        update_check.notice = real_notice
        for key in ("update-check-version", "update-notice-closed",
                    "show-sidebar", "sidebar-position"):
            settings.reset(key)
        window().container.set_position(50)


def s_about():
    # Menu > About: Adw.AboutDialog with the revival's links and a
    # Troubleshooting page (GTK3 GtkAboutDialog .ui did not load in GTK4)
    from eolie.menu_application import ApplicationMenu
    ApplicationMenu(window())   # registers app.about, as opening the menu does
    App().activate_action("about", None)
    about = wait_for(lambda: [w for w in walk_widgets(window())
                              if isinstance(w, Adw.AboutDialog)], 5)
    check(about, "About dialog did not open")
    about = about[0]
    try:
        check(about.get_application_name() == "Eolie" and
              about.get_version() == App().version, "wrong name/version")
        check(about.get_website() == "https://eolie.io" and
              "eolie-revival" in about.get_issue_url() and
              about.get_issue_url().endswith("/issues"),
              "website not eolie.io / issue tracker not the revival repo")
        wait_for(lambda: False, 0.5)
        shot(about, "about")
        # Under the name: the tagline, not the company
        check(about.get_developer_name() == "The web, on a lighter breeze."
              and "ExColo" in about.get_comments(),
              "under the name: %r" % about.get_developer_name())
        info = about.get_debug_info()
        for needle in ("GTK 4.", "WebKitGTK", "libadwaita", "Session:"):
            check(needle in info, "debug info lacks %r" % needle)
    finally:
        close_dialog(about)


def s_donation():
    # The donation bar (shown once after an hour) points to the Linux
    # Foundation, not the original author's old PayPal/Patreon
    from eolie.container_notification import ContainerNotification
    from eolie.define import DONATE_URL
    LAUNCHED.clear()
    window().container._Container__show_donation()
    bar = wait_for(lambda: [w for w in walk_widgets(window())
                            if isinstance(w, ContainerNotification)], 5)
    check(bar, "donation bar not shown")
    buttons = [w for w in walk_widgets(bar[0]) if isinstance(w, Gtk.Button)
               and w.get_label() == "Donate"]
    check(buttons, "no Donate button")
    buttons[0].emit("clicked")
    check(wait_for(lambda: DONATE_URL in LAUNCHED, 5),
          "Donate opened %s" % LAUNCHED)
    check(App().settings.get_value("donation").get_int32() == 2,
          "donation bar would show again")
    for widget in bar:
        widget.set_reveal_child(False)


def s_copy_without_tracking():
    # Copying the whole page address drops known tracking parameters.
    # The page itself stays on the original address. A partial selection
    # is copied as it stands. The address-bar Copy action does the same
    # as Ctrl+C.
    saved = read_clipboard()
    dirty = BASE + "/index.html?id=7&utm_source=newsletter&fbclid=abc"
    try:
        check(load(dirty), "tracked page did not load")
        loaded = current().get_uri() or ""
        check("utm_source=newsletter" in loaded and "fbclid=abc" in loaded
              and "id=7" in loaded,
              "loading the page already changed the address (%r)" % loaded)
        uri_entry = window().toolbar.title.entry
        entry = uri_entry.widget
        uri_entry.focus()
        shown = entry.get_text()
        check("utm_source" in shown and "id=7" in shown,
              "address bar does not show the tracking parameter (%r)" %
              shown)
        check(set_clipboard("sentinel"), "could not set the clipboard")
        press_key(entry, Gdk.KEY_c, Gdk.ModifierType.CONTROL_MASK)
        copied = read_clipboard()
        check(copied and "utm_source" not in copied and "fbclid" not in copied
              and "id=7" in copied,
              "copying the page address kept the tracking (%r)" % copied)
        check("utm_source" in (current().get_uri() or ""),
              "copying the address changed the loaded page")
        # A selection that is not the whole address stays as selected.
        start = shown.index("utm_source")
        entry.select_region(start, start + len("utm_source"))
        press_key(entry, Gdk.KEY_c, Gdk.ModifierType.CONTROL_MASK)
        check(read_clipboard() == "utm_source",
              "a partial copy became %r" % read_clipboard())
        samples = (
            ("https://example.com/a?id=1&utm_medium=email&gclid=z",
             "https://example.com/a?id=1"),
            ("https://example.com/a?utm_source=x",
             "https://example.com/a"),
            ("https://example.com/watch?v=abc&si=xyz&UTM_SOURCE=share#t=10",
             "https://example.com/watch?v=abc#t=10"),
            ("https://example.com/a?q=cats&mc_eid=1&fb_source=email",
             "https://example.com/a?q=cats"),
            ("https://example.com/a?ref=home",
             "https://example.com/a?ref=home"),
        )
        for original, expected in samples:
            entry.set_text(original)
            entry.select_region(0, -1)
            check(entry.activate_action("entry.copy-address", None),
                  "address bar has no Copy action")
            check(read_clipboard() == expected,
                  "copy of %r became %r" % (original, read_clipboard()))
    finally:
        if saved:
            set_clipboard(saved)
        uri_entry = window().toolbar.title.entry
        uri_entry.popover.popdown()
        uri_entry.widget.set_text("")


def s_paste_links():
    # Several addresses pasted into the bar, or typed and confirmed, each
    # open in their own tab. One address is only inserted. A page that is
    # already open stays open. An empty new tab is used for the first one.
    saved = read_clipboard()
    page2 = BASE + "/page2.html"
    page3 = BASE + "/page3.html"
    try:
        check(load(BASE + "/index.html"), "index did not load")
        kept = current()
        uri_entry = window().toolbar.title.entry
        entry = uri_entry.widget
        uri_entry.focus()
        entry.set_text("")
        check(set_clipboard(page2), "could not put one address on the clipboard")
        press_key(entry, Gdk.KEY_v, Gdk.ModifierType.CONTROL_MASK)
        check(wait_for(lambda: entry.get_text() == page2, 3),
              "pasting one address left %r" % entry.get_text())
        check(current() is kept, "pasting one address opened it")
        entry.set_text("")
        before = len(webviews())
        check(set_clipboard(page2 + "\n" + page3),
              "could not put two addresses on the clipboard")
        press_key(entry, Gdk.KEY_v, Gdk.ModifierType.CONTROL_MASK)

        def opened():
            found = {w.get_uri() or w.uri or "" for w in webviews()}
            return page2 in found and page3 in found and kept in webviews()
        check(wait_for(opened, 10),
              "pasting two addresses did not open both (%s)" %
              [w.uri for w in webviews()])
        check(len(webviews()) == before + 2,
              "pasting two addresses opened %d tabs, not 2 new ones" %
              (len(webviews()) - before))
        check(current() is not kept and
              (current().get_uri() or current().uri) == page2,
              "the first pasted address is not the one on screen (%s)" %
              current().uri)
        # Confirming two addresses already in the bar does the same.
        for page in list(webviews()):
            if page is not kept:
                window().container.close_webview(page)
        check(wait_for(lambda: webviews() == [kept] or
                       (len(webviews()) == 1 and current() is kept), 5),
              "could not get back to the one open page")
        uri_entry.focus()
        entry.set_text(page2 + " " + page3)
        press_key(entry, Gdk.KEY_Return, 0)
        check(wait_for(opened, 10),
              "Enter on two addresses did not open both (%s)" %
              [w.uri for w in webviews()])
        check(kept in webviews(), "Enter replaced the page that was open")
        # An empty new tab is the first of the new pages, not a leftover.
        for page in list(webviews()):
            if page is not kept:
                window().container.close_webview(page)
        check(wait_for(lambda: current() is kept, 5),
              "did not return to the open page")
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "new_page"))
        check(wait_for(tab_is_empty, 5),
              "new tab is %r, not the start page" % (current().uri,))
        empty = current()
        check(set_clipboard(page2 + "\n" + page3),
              "could not put the list back on the clipboard")
        press_key(entry, Gdk.KEY_v, Gdk.ModifierType.CONTROL_MASK)
        check(wait_for(lambda: empty in webviews() and
                       (empty.get_uri() or empty.uri) == page2 and
                       any((w.get_uri() or w.uri) == page3
                           for w in webviews()) and kept in webviews(), 10),
              "pasting into an empty tab left %s" %
              [(w.uri, w.get_uri()) for w in webviews()])
        # Words with spaces are a search, not a list of addresses.
        for page in list(webviews()):
            if page is not kept:
                window().container.close_webview(page)
        check(wait_for(lambda: current() is kept and len(webviews()) == 1, 5),
              "did not return to one page before the search check (%s)" %
              [w.uri for w in webviews()])
        uri_entry.focus()
        entry.set_text("eolie test words")
        press_key(entry, Gdk.KEY_Return, 0)
        check(wait_for(lambda: current() is kept and len(webviews()) == 1 and
                       current().loaded_uri and "eolie" in current().loaded_uri
                       and "words" in current().loaded_uri, 5),
              "a search with spaces became %s" %
              [(w.uri, getattr(w, "loaded_uri", None)) for w in webviews()])
    finally:
        if saved:
            set_clipboard(saved)
        uri_entry = window().toolbar.title.entry
        uri_entry.popover.popdown()
        uri_entry.widget.set_text("")


def s_escape_empty_tab():
    # Escape closes an empty new tab when another tab is open. Typed text
    # is cleared first, and a second Escape closes the tab. The last tab
    # and a page that has an address stay open. Earlier scenarios can leave
    # extra tabs, so start from the one page this check just loaded.
    check(load(BASE + "/index.html"), "index did not load")
    kept = current()
    for page in list(webviews()):
        if page is not kept:
            window().container.close_webview(page)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "could not get back to one open page (%s)" %
          [w.uri for w in webviews()])
    window().lookup_action("shortcut").activate(
        GLib.Variant("s", "new_page"))
    check(wait_for(lambda: tab_is_empty() and len(webviews()) == 2, 5),
          "new tab did not open (now %s)" % [w.uri for w in webviews()])
    entry = window().toolbar.title.entry.widget
    entry.set_text("abc")
    press_key(entry, Gdk.KEY_Escape, 0)
    check(current() in webviews() and len(webviews()) == 2,
          "Escape while typing closed the new tab")
    check(entry.get_text() == "",
          "Escape left %r in the address bar" % entry.get_text())
    press_key(entry, Gdk.KEY_Escape, 0)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "a second Escape did not close the empty tab (%s)" %
          [w.uri for w in webviews()])
    # Focus is on the page: Escape still closes a new empty tab.
    window().lookup_action("shortcut").activate(
        GLib.Variant("s", "new_page"))
    check(wait_for(tab_is_empty, 5),
          "second new tab is %r" % current().uri)
    current().grab_focus()
    check(wait_for(lambda: not window().toolbar.title.entry.editing, 3),
          "the address bar stayed open")
    capture = window()._Window__escape_keys
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "Escape on the page did not close the empty tab")
    # Find, the page overview, and open suggestions keep the empty tab.
    # The address is cleared first, so the guard itself is what holds it.
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget

    def open_empty():
        window().lookup_action("shortcut").activate(
            GLib.Variant("s", "new_page"))
        check(wait_for(lambda: tab_is_empty() and len(webviews()) == 2, 5),
              "new tab for the other Escape cases did not open (%s)" %
              [w.uri for w in webviews()])
        uri_entry.set_text_entry("")
        return current()

    empty = open_empty()
    find = window().container.find_widget
    find.set_search_mode(True)
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(empty in webviews() and len(webviews()) == 2,
          "Escape while finding closed the empty tab")
    find.set_search_mode(False)
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "Escape did not close the empty tab once find was closed")
    empty = open_empty()
    window().container.set_expose(True)
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(empty in webviews() and len(webviews()) == 2,
          "Escape in the overview closed the empty tab")
    window().container.set_expose(False)
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "Escape did not close the empty tab once the overview closed")
    empty = open_empty()
    popover = uri_entry.popover
    popover.set_autohide(False)
    popover.popup("bookmarks")
    check(wait_for(lambda: popover.is_visible() and
                   entry.get_text().strip() == "", 3),
          "suggestions did not stay open over an empty address")
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(empty in webviews() and len(webviews()) == 2,
          "Escape with suggestions open closed the empty tab")
    popover.popdown()
    popover.set_autohide(True)
    check(wait_for(lambda: not popover.is_visible(), 3),
          "suggestions stayed open")
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(wait_for(lambda: len(webviews()) == 1 and current() is kept, 5),
          "Escape did not close the empty tab once suggestions closed")
    # The only tab is left alone, and so is a tab that has a page.
    window().lookup_action("shortcut").activate(
        GLib.Variant("s", "new_page"))
    check(wait_for(lambda: len(webviews()) == 2, 5), "third new tab missing")
    window().container.close_webview(kept)
    check(wait_for(lambda: len(webviews()) == 1 and tab_is_empty(), 5),
          "closing the page did not leave one empty tab (%s)" %
          [w.uri for w in webviews()])
    press_key(window().toolbar.title.entry.widget, Gdk.KEY_Escape, 0)
    check(len(webviews()) == 1 and window().get_visible(),
          "Escape closed the only tab")
    check(load(BASE + "/index.html"), "index did not load again")
    press_key(window().toolbar.title.entry.widget, Gdk.KEY_Escape, 0)
    capture.emit("key-pressed", Gdk.KEY_Escape, 0, 0)
    check(len(webviews()) == 1 and
          (current().get_uri() or "").endswith("index.html"),
          "Escape closed a tab that has a page")


def _write_page(name, html):
    with open(os.path.join(SITE, name), "w") as handle:
        handle.write(html)
    return BASE + "/" + name


def _silence_list_download(name):
    """Stop a blocker fetching a remote list over this test's own rules."""
    blocker = App().get_content_blocker(name)
    blocker.stop()
    for attr in dir(blocker):
        if attr.endswith("__download_uri") or attr.endswith("__download_uris"):
            setattr(blocker, attr, lambda *args, **kwargs: None)
    return blocker


def _install_rules(name, rules):
    """Compile these rules and attach them. The setting is turned on."""
    blocker = _silence_list_download(name)
    App().settings.set_value(name, GLib.Variant("b", True))
    attached = []
    blocker.connect("set-filter", lambda *args: attached.append(True))
    blocker.save(json.dumps(rules).encode("utf-8"))
    check(wait_for(lambda: attached and blocker.filter is not None, 20),
          "%s rules did not attach" % name)
    return blocker


def _page_color():
    value = _js("getComputedStyle(document.body).backgroundColor")
    return value or ""


def _suggestion_titles():
    from eolie.define import Type
    from eolie.popover_uri_row import Row
    box = window().toolbar.title.entry.popover._search_box
    titles = []
    child = box.get_first_child()
    while child is not None:
        if isinstance(child, Row) and \
                child.item.get_property("type") == Type.SUGGESTION:
            titles.append(child.item.get_property("title"))
        child = child.get_next_sibling()
    return titles


def _other_site():
    """A second loopback host. localhost and 127.0.0.1 are not always
    different sites to WebKit, and this server shares the test files."""
    if getattr(_other_site, "base", None):
        return _other_site.base
    extra = Server(("127.0.0.2", 0), Handler)
    threading.Thread(target=extra.serve_forever, daemon=True).start()
    _other_site.base = "http://127.0.0.2:%d" % extra.server_address[1]
    return _other_site.base


def _close_background_pages():
    page = current()
    for view in list(webviews()):
        if view is not page:
            window().container.close_webview(view)
    wait_for(lambda: len(webviews()) == 1, 3)


def s_stats_ads():
    # Stats: Ad blocking is on for every ping. The old scenario waits until
    # a list compiles. This one checks a request the rule names, and that
    # turning the setting off lets that request through.
    png = os.path.join(SITE, "blocked-ad.png")
    with open(ICON, "rb") as src, open(png, "wb") as dst:
        dst.write(src.read())
    page = _write_page(
        "ads.html",
        "<img id='ad' src='blocked-ad.png?v=1'>"
        "<img id='ok' src='/icon.png'>")
    rule = [{
        "trigger": {"url-filter": "blocked-ad\\.png",
                    "resource-type": ["image"]},
        "action": {"type": "block"},
    }]
    try:
        _install_rules("block-ads", rule)
        check(load(page), "ads page did not load")

        def widths(version):
            raw = _js(
                "(function(){var ad=document.getElementById('ad');"
                "var ok=document.getElementById('ok');"
                "return JSON.stringify({ad:ad?ad.naturalWidth:-1,"
                "ok:ok?ok.naturalWidth:-1});})()")
            try:
                return json.loads(raw or "")
            except (TypeError, json.JSONDecodeError):
                return None
        blocked = wait_for(
            lambda: (lambda sizes: sizes if sizes and sizes["ok"] > 0 and
                     sizes["ad"] == 0 else None)(widths(1)), 8)
        check(blocked, "ad image was not blocked (sizes %s)" % widths(1))
        App().settings.set_value("block-ads", GLib.Variant("b", False))
        page_off = _write_page(
            "ads-off.html",
            "<img id='ad' src='blocked-ad.png?v=2'>"
            "<img id='ok' src='/icon.png?v=2'>")
        check(load(page_off), "ads page did not reload with blocking off")
        opened = wait_for(
            lambda: (lambda sizes: sizes if sizes and sizes["ad"] > 0 and
                     sizes["ok"] > 0 else None)(widths(2)), 8)
        check(opened, "ad image stayed blocked after turning it off "
              "(sizes %s)" % widths(2))
    finally:
        App().settings.reset("block-ads")


def s_stats_popups():
    # Stats: Pop-up blocking is on for every ping. A third-party
    # window.open stays closed. A same-site one still opens. Turning the
    # setting off lets the third-party one through.
    _write_page("popup-same.html", "<p>same</p>")
    _write_page("popup-third.html", "<p>third</p>")
    other = _other_site()
    opener = _write_page("popup-opener.html", "<p>opener</p>")
    # window.open brings its new tab forward. The checks after this one
    # load into whichever tab is in front, so this one has to leave the
    # original tab there.
    page = None
    try:
        blocker = App().get_content_blocker("block-popups")
        check(wait_for(lambda: blocker.filter is not None, 20),
              "popup filter did not compile")
        check(App().settings.get_value("block-popups"),
              "pop-up blocking is off by default")
        # The page already open may be another site (the start page).
        # A same-site popup has to come from this test's own pages.
        check(load(opener), "popup opener did not load")
        page = current()

        def close_other_pages():
            for view in list(webviews()):
                if view is not page:
                    window().container.close_webview(view)
            wait_for(lambda: len(webviews()) == 1, 3)

        before = len(webviews())
        page.run_javascript(
            "window.open('%s/popup-same.html')" % BASE, None, None)
        check(wait_for(lambda: len(webviews()) > before, 5),
              "a same-site window.open was blocked")
        # Closing the new tab while its first load is still starting
        # has crashed WebKit.
        check(wait_for(lambda: any(
            "popup-same" in (view.get_property("uri") or "") and
            not view.is_loading() for view in webviews()), 5),
              "the same-site popup did not finish loading")
        close_other_pages()
        before = len(webviews())
        page.run_javascript(
            "window.open('%s/popup-third.html')" % other, None, None)
        wait_for(lambda: False, 1.5)
        third = [view for view in webviews()
                 if "popup-third" in (view.get_property("uri") or "") or
                 "popup-third" in (view.uri or "")]
        check(not third and len(webviews()) == before,
              "a third-party popup opened while blocking is on")
        removed = []
        blocker.connect("unset-filter", lambda *args: removed.append(True))
        App().settings.set_value("block-popups", GLib.Variant("b", False))
        check(wait_for(lambda: removed, 5),
              "pop-up filter was not removed")
        # The filter already on this document keeps matching until a new
        # page is loaded. The same address can also come back from the
        # page cache with the old filter still in effect.
        fresh = _write_page("popup-fresh.html", "<p>fresh</p>")
        check(load(fresh), "fresh page did not load with pop-up blocking off")
        page = current()
        page.run_javascript(
            "window.open('%s/popup-third.html')" % other, None, None)
        opened = wait_for(lambda: [
            view for view in webviews()
            if "popup-third" in ((view.get_property("uri") or "") +
                                 (view.uri or ""))], 5)
        check(opened, "turning pop-up blocking off still blocked the popup "
              "(views %s)" % [
                  (view.uri, view.get_property("uri")) for view in webviews()])
        # Closing the new tab while its first load is still starting
        # has crashed WebKit.
        check(wait_for(lambda: any(
            "popup-third" in (view.get_property("uri") or "") and
            not view.is_loading() for view in webviews()), 5),
              "the third-party popup did not finish loading")
    finally:
        if page is not None and page in list(webviews()):
            window().container.set_visible_webview(page)
            for view in list(webviews()):
                if view is not page:
                    window().container.close_webview(view)
            wait_for(lambda: len(webviews()) == 1, 3)
        else:
            _close_background_pages()
        App().settings.reset("block-popups")


def _pause_filter_rebuilds():
    """A list download finishing mid-test removes every filter and puts
    the app's own ones back. Hold that off until the check has read the
    page."""
    saved = []
    for blocker in App()._Application__content_blockers:
        blocker.stop()
        saved.append((blocker, blocker._ContentBlocker__publish_filter))
        blocker._ContentBlocker__publish_filter = lambda *args, **kwargs: None
    return saved


def _resume_filter_rebuilds(saved):
    for blocker, publish in saved:
        blocker._ContentBlocker__publish_filter = publish


def _compile_filter(name, rules):
    """Compile rules in a side store. The app's own store keeps downloading
    its list, and that save was replacing a test rule."""
    store_path = os.path.join(EOLIE_DATA_PATH, "qa-filters")
    os.makedirs(store_path, exist_ok=True)
    store = WebKit.UserContentFilterStore.new(store_path)
    done = []

    def saved(store_obj, result):
        try:
            done.append(store_obj.save_finish(result))
        except Exception as error:
            done.append(error)

    store.save(name, GLib.Bytes(json.dumps(rules).encode("utf-8")),
               None, saved)
    check(wait_for(lambda: done, 20), "%s filter did not compile" % name)
    check(not isinstance(done[0], Exception),
          "%s filter failed to compile (%s)" % (name, done[0]))
    _compile_filter.stores.append(store)
    return done[0]


_compile_filter.stores = []


def s_stats_scripts():
    # Stats: JavaScript blocking is off for every ping (the default).
    # On, a third-party script does not run. A same-site script does.
    # Off, both run. The rule is the one the app already ships.
    _write_page(
        "party.js",
        "var side=new URL(document.currentScript.src).searchParams.get('side');"
        "document.documentElement.dataset.party="
        "(document.documentElement.dataset.party||'')+side+';'")
    other = _other_site()

    def party(version):
        html = (
            "<script src='/party.js?side=first&v=%s'></script>"
            "<script src='%s/party.js?side=third&v=%s'></script>"
            % (version, other, version))
        uri = _write_page("party-%s.html" % version, html)
        check(load(uri), "script page did not load")
        return _js("document.documentElement.dataset.party || ''") or ""
    try:
        check(not App().settings.get_value("block-scripts"),
              "JavaScript blocking is on by default")
        both = party("off")
        check(both == "first;third;",
              "with JavaScript blocking off, scripts left %r" % both)
        blocker = App().get_content_blocker("block-scripts")
        attached = []
        blocker.connect("set-filter", lambda *args: attached.append(True))
        App().settings.set_value("block-scripts", GLib.Variant("b", True))
        check(wait_for(lambda: attached, 20),
              "script filter did not attach")
        # The filter reaches the web process after set-filter.
        load(BASE + "/index.html")
        paused = _pause_filter_rebuilds()
        try:
            first_only = party("on")
        finally:
            _resume_filter_rebuilds(paused)
        check(first_only == "first;",
              "a third-party script ran while JavaScript blocking is on "
              "(%r)" % first_only)
    finally:
        App().settings.reset("block-scripts")


def s_stats_night():
    # Stats: Night mode. The chrome goes dark, and a page opened while
    # it is on gets the dark background. Turning it off loads a page
    # without that background.
    on_page = _write_page("night-on.html",
                          "<html><body><p>night</p></body></html>")
    off_page = _write_page("night-off.html",
                           "<html><body><p>day</p></body></html>")
    paused = _pause_filter_rebuilds()
    try:
        App().settings.set_value("night-mode", GLib.Variant("b", True))
        check(Adw.StyleManager.get_default().get_dark(),
              "night mode did not darken the window")
        check(load(on_page), "night page did not load")
        check(wait_for(lambda: "53, 53, 53" in _page_color(), 8),
              "night mode left the page background %r" % _page_color())
        App().settings.set_value("night-mode", GLib.Variant("b", False))
        check(load(off_page), "day page did not load")
        check(wait_for(lambda: "53, 53, 53" not in _page_color(), 8),
              "turning night mode off left the page dark (%r)" %
              _page_color())
    finally:
        _resume_filter_rebuilds(paused)
        App().settings.reset("night-mode")


def s_stats_session():
    # Stats: Restore last session. Off, a saved file is not opened again.
    # On, those pages come back in a window, and the page actually loads.
    import pickle
    path = os.path.join(EOLIE_DATA_PATH, "session_states.bin")
    if os.path.exists(path):
        os.remove(path)
    uri = _write_page("session-qa.html", "<title>session-qa</title><p>qa</p>")
    keep = window()

    def saved():
        if not os.path.exists(path):
            return False
        with open(path, "rb") as handle:
            states = pickle.load(handle)
        return any(view.uri == uri.rstrip("/") or view.uri == uri
                   for state in states
                   for view in getattr(state, "webview_states", []))

    def close_extra_windows():
        for extra in list(App().windows):
            if extra is not keep:
                extra.destroy()
        wait_for(lambda: App().windows == [keep] or
                 len(App().windows) == 1, 3)
        keep.present()
    try:
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        check(load(uri), "session page did not load")
        check(wait_for(saved, 5), "Restore session did not write the page")
        App().settings.set_value("remember-session", GLib.Variant("b", False))
        before = len(App().windows)
        App()._Application__restore_state()
        wait_for(lambda: False, 0.5)
        check(len(App().windows) == before,
              "Restore session opened a window while the setting is off")
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        App()._Application__restore_state()
        opened = wait_for(lambda: [
            view for extra in App().windows if extra is not keep
            for view in extra.container.webviews
            if (view.get_property("uri") or "").rstrip("/") == uri.rstrip("/")
        ], 10)
        check(opened, "restoring did not load the saved page")
    finally:
        close_extra_windows()
        App().settings.reset("remember-session")
        if os.path.exists(path):
            os.remove(path)


def s_session_history():
    # A restored page keeps its Back list as it was. It was loaded once more
    # as a new page, so every restart and every move added an entry.
    path = os.path.join(EOLIE_DATA_PATH, "session_states.bin")
    keep = window()
    try:
        App().settings.set_value("remember-session", GLib.Variant("b", True))
        load(BASE + "/index.html")
        check(load(BASE + "/page2.html"), "page2 did not load")
        length = current().get_back_forward_list().get_length()
        App()._Application__save_state()
        check(os.path.exists(path), "the session was not saved")
        App()._Application__restore_state()

        def restored():
            return [view for extra in App().windows if extra is not keep
                    for view in extra.container.webviews
                    if (view.get_uri() or "").endswith("/page2.html") and
                    view.get_title() == "page2" and not view.is_loading()]
        check(wait_for(restored, 10), "page2 was not restored")
        wait_for(lambda: False, 0.7)
        page = restored()[0]
        now = page.get_back_forward_list().get_length()
        check(now == length, "Back list went from %s to %s" % (length, now))
        page.go_back()
        check(wait_for(lambda: page.get_title() == "index", 5),
              "Back does not reach the page before (%r)" % page.get_title())
    finally:
        for extra in list(App().windows):
            if extra is not keep:
                extra.destroy()
        wait_for(lambda: len(App().windows) == 1, 3)
        keep.present()
        App().settings.reset("remember-session")
        if os.path.exists(path):
            os.remove(path)


def _login_page(name, body):
    """
        A login page, with a keyring that is empty and never asked
        @return function(js): load the page, run js in it
    """
    uri = _write_page(name, body)
    view = current()
    view._WebViewCredentials__helper.get = \
        lambda uri, user, password, callback, *args: \
        callback(None, None, uri, 0, 0, *args)

    def run(js):
        view.forget_credentials()
        check(load(uri), "%s did not load" % name)
        view.run_javascript(js, None, None)
    return run


def _offered():
    """The save-password popover that is on screen, or None"""
    from eolie.popover_credentials import CredentialsPopover
    for popover in window()._Window__popovers:
        if isinstance(popover, CredentialsPopover) and popover.get_visible():
            return popover
    return None


def s_stats_passwords():
    # Stats: Save passwords. Off (the default), a login submit does not
    # offer to save. On, a popover asks. Save itself is not clicked here:
    # that would write to the real keyring.
    _write_page("logged-in.html", "<title>logged-in</title><p>in</p>")
    submit = "document.getElementById('go').click()"
    login = _login_page(
        "login.html",
        "<form action='logged-in.html'>"
        "<input name='login' type='text' value='ada'>"
        "<input name='password' type='password' value='secret'>"
        "<button id='go' type='submit'>Go</button></form>")
    lock = window().toolbar.title.entry._UriEntry__lock_button

    def logged_in():
        # The form is GET, so the address is logged-in.html?login=...
        path = (current().get_uri() or "").split("?")[0]
        return path.endswith("logged-in.html")
    try:
        check(not App().settings.get_value("remember-passwords"),
              "Save passwords is on by default")
        login(submit)
        check(wait_for(logged_in, 8),
              "login form did not submit (at %s)" %
              (current().get_uri() or "").split("?")[0])
        wait_for(lambda: False, 0.4)
        check(not current().credentials_offered and _offered() is None,
              "a save-password prompt appeared while Save passwords is off")
        App().settings.set_value("remember-passwords",
                                 GLib.Variant("b", True))
        login(submit)
        check(wait_for(lambda: logged_in() and _offered(), 8),
              "Save passwords did not ask to save (icon %s)" %
              lock.get_icon_name())
        check(lock.get_icon_name() == "dialog-password-symbolic",
              "no key icon in the address bar (%s)" % lock.get_icon_name())
        _offered()._on_cancel_button_clicked(None)
        check(not current().credentials_offered, "Cancel did not stop it")
    finally:
        App().settings.reset("remember-passwords")
        window().close_popovers()


def s_passwords_offer():
    # stats.eolie.io asks for a password only, and Eolie never offered to
    # save it (0.13.0, owner). Many sites also log in from a script, with no
    # submit, or add the form after the page has loaded.
    _write_page("logged-in.html", "<title>logged-in</title><p>in</p>")
    view = current()
    helper = view._WebViewCredentials__helper
    stored = []
    helper.store = lambda *args: stored.append(args)
    App().settings.set_value("remember-passwords", GLib.Variant("b", True))
    click_go = "document.getElementById('go').click()"

    def asked(what, js, body, user, password):
        _login_page("offer.html", body)(js)
        popover = wait_for(_offered, 8)
        check(popover, "%s: did not ask to save" % what)
        popover._on_save_button_clicked(None)
        check(stored and stored[-1][1] == user and
              stored[-1][3] == password, "%s: would save %r as %r" % (
                  what, stored and stored[-1][3], stored and stored[-1][1]))
        wait_for(lambda: _offered() is None, 3)

    def not_asked(what, js, body):
        _login_page("offer.html", body)(js)
        wait_for(lambda: False, 1.5)
        check(_offered() is None, "%s: asked to save" % what)
    try:
        asked("password only", click_go,
              "<form action='logged-in.html'>"
              "<input id='password' name='password' type='password' "
              "value='only'><button id='go'>Go</button></form>", "", "only")
        asked("form added later, no submit",
              "document.body.innerHTML = \"<div><input name='q' value='x'>"
              "</div><div id='box'><input type='email' id='mail' "
              "value='a@b.c'><input type='password' id='pw' value='late'>"
              "<button id='go' type='button'>Go</button></div>\";"
              "document.getElementById('go').onclick = () => setTimeout(() => "
              "document.getElementById('box').remove(), 300);" + click_go,
              "<p>wait</p>", "a@b.c", "late")
        not_asked("wrong password", click_go,
                  "<form action='offer.html'><input name='user' value='a'>"
                  "<input name='pw' type='password' value='bad'>"
                  "<button id='go'>Go</button></form>")
        not_asked("button that shows the password",
                  "document.getElementById('go').onclick = () => "
                  "document.getElementById('pw').type = 'text';" + click_go,
                  "<form><input name='user' value='a'><input id='pw' "
                  "type='password' value='peek'>"
                  "<button id='go' type='button'>Show</button></form>")
        login = _login_page(
            "offer.html", "<form action='logged-in.html'>"
            "<input name='user' value='ada'><input name='pw' "
            "type='password' value='known'><button id='go'>Go</button></form>")
        helper.get = lambda uri, user, password, callback, *args: \
            callback({"login": "ada"}, "known", uri, 0, 1, *args)
        login(click_go)
        wait_for(lambda: False, 1.5)
        check(_offered() is None, "asked to save a login it already has")
    finally:
        del helper.store
        del helper.get
        App().settings.reset("remember-passwords")
        window().close_popovers()


def s_passwords_right_site():
    # Eolie looks a saved login up after a page has loaded, and fills it in
    # when the keyring answers. A page that went on to another site in
    # between was given the login of that site.
    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            # The other site takes its time, so the page is still there
            time.sleep(4)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bank = "http://localhost:%d" % server.server_address[1]
    page = current()
    helper = page._WebViewHelpers__passwords_helper
    asked = []

    def keyring(uri, user, password, callback, *args):
        # Answers later, as the real one does
        asked.append(uri)
        found = {"userform": "user", "passform": "pw", "login": "ada",
                 "hostname": uri}
        GLib.timeout_add(200, lambda: callback(
            found, "secret", uri, 0, 1, *args) and False)

    def value():
        return _js("document.getElementsByName('pw')[0].value")
    form = "<form><input name='user'><input name='pw' type='password'></form>"
    try:
        helper.get = keyring
        check(load(_write_page("own-login.html", form)), "page did not load")
        check(wait_for(lambda: value() == "secret", 5),
              "the login was not filled in on its own site")
        # Leaves for the bank at every moment around the lookup
        for delay in (0, 5, 20, 60, 150):
            asked.clear()
            load(_write_page("thief%d.html" % delay, form +
                 "<script>addEventListener('load', () => setTimeout(() => "
                 "{ location = '%s/' }, %d))</script>" % (bank, delay)))
            wait_for(lambda: False, 1.2)
            got = value()
            check(got in ("", "secret") and not (
                got == "secret" and asked and asked[-1] == bank),
                "after %d ms the page got the login of %s" % (delay, asked))
        # The answer for one site must not reach the next page
        page._WebViewHelpers__on_get_password_by(
            {"userform": "user", "passform": "pw", "login": "ada",
             "hostname": "https://bank.example"}, "secret-of-bank",
            None, 0, 1)
        wait_for(lambda: False, 0.5)
        check(value() != "secret-of-bank",
              "a late answer was filled in on another site")
    finally:
        helper.__dict__.pop("get", None)
        server.shutdown()


def s_passwords_fill():
    # A quote in a password broke the script that fills it in
    view = current()
    password = "a\"b\\c</script>'@USERNAME@"
    for user, body in (
            ("ada", "<form><input name='user'>"
             "<input name='pw' type='password'></form>"),
            ("", "<form><input name='pw' type='password'></form>")):
        check(load(_write_page("fill.html", body)), "page did not load")
        view._WebViewHelpers__on_get_password_by(
            {"hostname": BASE, "userform": "user" if user else "", "passform": "pw",
             "login": user}, password, None, 0, 1)
        got = []

        def done(source, result):
            data = source.run_javascript_finish(result)
            got.append(json.loads(data.get_js_value().to_string()))
        view.run_javascript(
            "JSON.stringify(Array.from(document.querySelectorAll('input'))"
            ".map(i => i.value))", None, done)
        check(wait_for(lambda: got, 5), "no answer from the page")
        check(got[0] == ([user] if user else []) + [password],
              "filled in %r" % got[0])


def s_stats_suggestions():
    # Stats: Search suggestions. History can still show. A suggestion from
    # the search engine shows only while the setting is on, and the test
    # does not ask the real search engine.
    search = App().search
    real = search.search_suggestions
    calls = []

    def fake(value, cancellable, callback):
        calls.append(value)
        body = '["typed",["qa suggestion one","qa suggestion two"]]'
        callback("http://suggestions.invalid/", True,
                 body.encode("utf-8"), "utf-8", value)
    entry = window().toolbar.title.entry
    popover = entry.popover
    search.search_suggestions = fake
    try:
        load(BASE + "/index.html")
        App().settings.set_value("enable-suggestions",
                                 GLib.Variant("b", False))
        widget = entry.widget
        widget.grab_focus()
        wait_for(lambda: False, 0.2)
        widget.set_text("")
        widget.set_text("zzqqfeature")
        widget.set_position(-1)
        wait_for(lambda: False, 0.6)
        check(not calls, "search suggestions ran while the setting is off")
        check(not _suggestion_titles(),
              "a search suggestion was shown while the setting is off")
        popover.popdown()
        calls.clear()
        App().settings.set_value("enable-suggestions",
                                 GLib.Variant("b", True))
        widget.set_text("")
        widget.set_text("zzqqfeature")
        widget.set_position(-1)
        shown = wait_for(lambda: "qa suggestion one" in _suggestion_titles(),
                         5)
        check(shown, "search suggestions did not appear (%s)" %
              _suggestion_titles())
        check(calls, "the search engine was not asked")
    finally:
        search.search_suggestions = real
        popover.popdown()
        entry.widget.set_text("")
        App().settings.reset("enable-suggestions")
        wait_for(lambda: False, 0.3)


def s_stats_spell():
    # Stats: Spell checking is on for every ping. The WebKit context
    # follows the setting, including when Settings writes the key and
    # nothing else tells WebKit. A dictionary is selected while it is on,
    # including when the process locale is not a Hunspell code (CI uses C).
    from eolie.menu_languages import (
        default_spell_languages, get_dictionary_codes)
    installed = set(get_dictionary_codes())
    chosen = default_spell_languages()
    check(chosen and set(chosen) <= installed,
          "default spell language is not an installed dictionary (%r)" %
          (chosen,))
    check(load(BASE + "/index.html"), "page did not load")
    context = current().get_context()
    try:
        check(context.get_spell_checking_enabled(),
              "spell checking is off while the setting is on")
        languages = list(context.get_spell_checking_languages() or [])
        check(languages and set(languages) <= installed,
              "spell checking is on with no language (%r)" % (languages,))
        App().settings.set_value("enable-spell-check",
                                 GLib.Variant("b", False))
        check(not context.get_spell_checking_enabled(),
              "turning spell checking off left WebKit checking")
        App().settings.set_value("enable-spell-check",
                                 GLib.Variant("b", True))
        check(context.get_spell_checking_enabled(),
              "turning spell checking on left WebKit unchecked")
    finally:
        App().settings.reset("enable-spell-check")


def s_stats_spaces():
    # Stats: More than one space. The ping flag is that count, and the
    # spaces scenarios already open, switch, pin and restore one.
    from eolie.telemetry import feature_flags
    from eolie.spaces import PALETTE
    check(feature_flags()["spaces"] is False,
          "the ping says more than one space on a fresh profile")
    space = App().spaces.add("Stats", PALETTE[3])
    try:
        check(feature_flags()["spaces"] is True,
              "a second space did not flip the ping flag")
    finally:
        App().spaces.remove(space.id)
    check(feature_flags()["spaces"] is False,
          "removing the space left the ping flag on")


def s_fullscreen():
    # The address bar fills the header bar's middle when maximized and in
    # fullscreen (it stayed at its natural ~270 px)
    def bar_width(toolbar):
        # Poll: on a real compositor (COSMIC) the resize lands later than
        # under headless mutter, and a fixed 0.8 s wait read 0%
        def ratio():
            return toolbar.title.entry.get_width() / window().get_width()
        wait_for(lambda: ratio() > 0.45, 3)
        return ratio()
    window().maximize()
    try:
        if wait_for(lambda: window().is_maximized(), 3):
            # The window reports the new size before the header is
            # allocated again.
            check(redraw(window()), "window did not come back maximized")
            ratio = bar_width(window().toolbar)
            check(ratio > 0.45, "maximized: address bar is %d%% of the "
                  "window" % (ratio * 100))
    finally:
        window().unmaximize()
        wait_for(lambda: not window().is_maximized(), 3)
    window().fullscreen()
    check(wait_for(lambda: window().is_fullscreen, 5), "no fullscreen")
    window()._Window__fullscreen_revealer.set_reveal_child(True)
    check(redraw(window()), "window did not come back fullscreen")
    ratio = bar_width(window()._Window__fullscreen_toolbar)
    check(ratio > 0.45, "fullscreen: address bar is %d%% of the screen" %
          (ratio * 100))
    window().unfullscreen()
    check(wait_for(lambda: not window().is_fullscreen, 5),
          "did not leave fullscreen")


def s_totp_codes():
    # RFC 6238, appendix B
    from eolie.totp import (
        TotpKey, TotpError, parse_key, to_uri, get_code, seconds_left)
    ascii_key = b"1234567890" * 7
    for algorithm, size, now, code in (
            ("SHA1", 20, 59, "94287082"),
            ("SHA1", 20, 1111111109, "07081804"),
            ("SHA1", 20, 1234567890, "89005924"),
            ("SHA256", 32, 59, "46119246"),
            ("SHA512", 64, 59, "90693936")):
        key = TotpKey(ascii_key[:size], algorithm, 8)
        check(get_code(key, now) == code, "%s at %d" % (algorithm, now))
    plain = parse_key("JBSWY3DPEHPK3PXP")
    check(plain == TotpKey(b"Hello!\xde\xad\xbe\xef"), "plain key")
    for text in ("jbsw y3dp ehpk 3pxp", " JBSW-Y3DP-EHPK-3PXP\n"):
        check(parse_key(text) == plain, "a key as sites show it")
    # 26 letters: sites leave the padding out
    check(parse_key("GEZDGNBVGY3TQOJQGEZDGNBVGY").secret ==
          b"1234567890123456", "key without padding")
    key = parse_key("otpauth://totp/Big%20Bank:ada%40b.c?secret=JBSWY3DPEHPK3PXP"
                    "&issuer=Big%20Bank&algorithm=SHA256&digits=8&period=60")
    check(key[1:] == ("SHA256", 8, 60, "Big Bank", "ada@b.c"), "address")
    check(parse_key(to_uri(key)) == key, "there and back")
    check((seconds_left(plain, 0), seconds_left(plain, 59)) == (30, 1),
          "seconds left")
    for bad in ("", "hello world 1", "JBSW", "otpauth://totp/a?digits=6",
                "otpauth://hotp/a?secret=JBSWY3DPEHPK3PXP&counter=1",
                "otpauth://totp/a?secret=JBSWY3DPEHPK3PXP&digits=99",
                "otpauth://totp/a?secret=JBSWY3DPEHPK3PXP&period=0",
                "otpauth://totp/a?secret=JBSWY3DPEHPK3PXP&algorithm=MD5",
                "https://example.com/"):
        try:
            parse_key(bad)
            check(False, "accepted %r" % bad)
        except TotpError as e:
            check("JBSW" not in str(e), "the key is in the error text")


def s_totp_keyring():
    # 2FA keys are their own keyring items. The secret is the otpauth
    # address. Passwords live beside them and a password wipe leaves the keys.
    import base64
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    from eolie.helper_totp import TotpHelper, TotpItem
    from eolie.helper_passwords import PasswordsHelper
    from eolie.totp import TotpKey, to_uri

    class Result:
        """One in-memory async result"""
        def __init__(self, kind, attributes, label=None, secret=None,
                     flags=None):
            self.kind = kind
            self.attributes = dict(attributes)
            self.label = label
            self.secret = secret
            self.flags = flags

    class Value:
        """What Item.get_secret() returns when the secret was loaded"""
        def __init__(self, text):
            self.__text = text

        def get_text(self):
            return self.__text

    class Item:
        """A stored item. get_secret() is empty unless the search loaded it."""
        def __init__(self, attributes, secret, label, loaded=True):
            self.attributes = dict(attributes)
            self.secret = secret
            self.label = label
            self.loaded = loaded

        def get_attributes(self):
            return dict(self.attributes)

        def get_label(self):
            return self.label

        def get_secret(self):
            if not self.loaded:
                return None
            return Value(self.secret)

    state = {"items": [], "calls": [], "fail_store": False,
             "fail_search": False}

    def matches(attributes, query):
        return all(attributes.get(key) == value for key, value in query.items())

    def password_store(schema, attributes, collection, label, password,
                       cancellable, callback, *user_data):
        state["calls"].append(("store", schema, dict(attributes), collection,
                                label, password))
        result = Result("store", attributes, label, password)
        if callback is not None:
            callback(None, result, *user_data)

    def password_store_finish(result):
        if state["fail_store"]:
            state["fail_store"] = False
            raise RuntimeError("could not store")
        # Same attributes: the new item replaces every match, as libsecret does
        kept = [item for item in state["items"]
                if not matches(item.attributes, result.attributes)]
        kept.append(Item(result.attributes, result.secret, result.label))
        state["items"] = kept
        return True

    def password_search(schema, attributes, flags, cancellable, callback,
                        *user_data):
        state["calls"].append(("search", schema, dict(attributes), flags))
        result = Result("search", attributes, flags=flags)
        if callback is not None:
            callback(None, result, *user_data)

    def password_search_finish(result):
        if state["fail_search"]:
            state["fail_search"] = False
            raise RuntimeError("could not search")
        loaded = Secret.SearchFlags.LOAD_SECRETS in result.flags
        found = []
        for item in state["items"]:
            if matches(item.attributes, result.attributes):
                found.append(item if loaded else
                             Item(item.attributes, item.secret, item.label,
                                  loaded=False))
        return found

    def password_clear(schema, attributes, cancellable, callback, *user_data):
        state["calls"].append(("clear", schema, dict(attributes)))
        result = Result("clear", attributes)
        if callback is not None:
            callback(None, result, *user_data)

    def password_clear_finish(result):
        kept = []
        removed = False
        for item in state["items"]:
            if matches(item.attributes, result.attributes):
                removed = True
            else:
                kept.append(item)
        state["items"] = kept
        return removed

    def plant(attributes, secret, label="planted"):
        state["items"].append(Item(attributes, secret, label))

    def take(box, key):
        # A stub may call back now. A helper that idle-adds still gets one turn.
        context = GLib.MainContext.default()
        for _ in range(10):
            if key in box:
                return box[key]
            if not context.pending():
                break
            context.iteration(False)
        check(key in box, "no callback")
        return box[key]

    def saved(call, item):
        kind, schema, attributes, collection, label, password = call
        check(kind == "store", "expected a store")
        check(schema.name == "org.gnome.Eolie", "schema name")
        check(schema.flags == Secret.SchemaFlags.NONE, "schema flags")
        check(attributes == {"type": "eolie totp",
                             "hostname": item.hostname,
                             "login": item.login},
              "attributes are not type, hostname, login")
        check(collection == Secret.COLLECTION_DEFAULT, "collection")
        check(label == "Eolie 2FA: %s > %s" % (item.login, item.hostname),
              "label")
        check(password == to_uri(item.key), "secret is not the otpauth address")
        token = base64.b32encode(item.key.secret).decode("ascii").rstrip("=")
        shown = " ".join(list(attributes.values()) + [label])
        check(token not in shown and "otpauth:" not in shown,
              "the setup key is in an attribute or the label")

    bank = "https://bank.example"
    other = "https://other.example"
    key = TotpKey(b"Hello!\xde\xad\xbe\xef", "SHA256", 8, 60,
                  "Big Bank", "ada@b.c")
    replaced = TotpKey(b"1234567890123456", "SHA1", 6, 30, "Other", "zoe")
    ada = TotpItem(bank, "ada", key)
    ada_new = TotpItem(bank, "ada", replaced)
    zoe = TotpItem(bank, "zoe", key)
    mina = TotpItem(other, "mina", key)
    helper = TotpHelper()
    flags = (Secret.SearchFlags.ALL | Secret.SearchFlags.UNLOCK |
             Secret.SearchFlags.LOAD_SECRETS)
    saved_fns = (Secret.password_store, Secret.password_store_finish,
                 Secret.password_search, Secret.password_search_finish,
                 Secret.password_clear, Secret.password_clear_finish)
    try:
        Secret.password_store = password_store
        Secret.password_store_finish = password_store_finish
        Secret.password_search = password_search
        Secret.password_search_finish = password_search_finish
        Secret.password_clear = password_clear
        Secret.password_clear_finish = password_clear_finish

        box = {}
        helper.store(ada, lambda ok: box.setdefault("ok", ok))
        check(take(box, "ok") is True, "store did not report success")
        check([call[0] for call in state["calls"]] == ["store"],
              "store cleared or searched first")
        saved(state["calls"][-1], ada)

        box = {}
        helper.get(bank, lambda items, mark: box.update(items=items, mark=mark),
                   "from-get")
        check(take(box, "items") == [ada], "get did not return the stored key")
        check(box["mark"] == "from-get", "get did not pass arguments")
        check(state["calls"][-1][0] == "search", "get did not search")
        check(state["calls"][-1][2] == {"type": "eolie totp", "hostname": bank},
              "get searched the wrong attributes")
        check(state["calls"][-1][3] == flags, "search flags")

        box = {}
        helper.get(other, lambda items: box.setdefault("items", items))
        check(take(box, "items") == [], "another site returned a key")

        before = len(state["calls"])
        box = {}
        helper.store(ada_new, lambda ok: box.setdefault("ok", ok))
        check(take(box, "ok") is True, "replace did not report success")
        check([call[0] for call in state["calls"][before:]] == ["store"],
              "replace cleared first")
        saved(state["calls"][-1], ada_new)
        box = {}
        helper.get(bank, lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new], "the old key was kept")

        helper.store(zoe, lambda ok: box.setdefault("zoe", ok))
        helper.store(mina, lambda ok: box.setdefault("mina", ok))
        check(box.get("zoe") is True and box.get("mina") is True,
              "another login was not stored")
        box = {}
        helper.get(bank, lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new, zoe], "logins are not sorted")
        box = {}
        helper.get_all(lambda items, mark: box.update(items=items, mark=mark),
                       "from-all")
        check(take(box, "items") == [ada_new, zoe, mina],
              "get_all is not sorted by site then login")
        check(box["mark"] == "from-all", "get_all did not pass arguments")
        check(state["calls"][-1][2] == {"type": "eolie totp"},
              "get_all searched the wrong attributes")

        plant({"type": "eolie web login", "hostname": bank, "login": "ada"},
              "not-a-setup-key")
        PasswordsHelper().clear_all()
        check(not any(item.attributes.get("type") == "eolie web login"
                      for item in state["items"]),
              "clear_all left a password")
        box = {}
        helper.get_all(lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new, zoe, mina],
              "clear_all removed a 2FA key")

        plant({"type": "eolie totp", "hostname": bank, "login": "broken"},
              "otpauth://totp/broken?digits=6")
        box = {}
        helper.get(bank, lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new, zoe],
              "a bad secret was returned or a good one was dropped")
        box = {}
        helper.get_all(lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new, zoe, mina],
              "a bad secret changed get_all")

        state["fail_store"] = True
        box = {}
        helper.store(TotpItem(bank, "nope", key),
                     lambda ok: box.setdefault("ok", ok))
        check(take(box, "ok") is False, "a failed store reported success")
        box = {}
        helper.get_all(lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new, zoe, mina],
              "a failed store changed the keys")

        state["fail_search"] = True
        box = {}
        helper.get(bank, lambda items: box.setdefault("items", items))
        got = take(box, "items")
        check(got is None, "a failed search was %r" % (got,))
        state["fail_search"] = True
        box = {}
        helper.get_all(lambda items: box.setdefault("items", items))
        got = take(box, "items")
        check(got is None, "a failed get_all was %r" % (got,))

        box = {}
        helper.clear(bank, "zoe", lambda ok: box.setdefault("ok", ok))
        check(take(box, "ok") is True, "clear did not report success")
        check(state["calls"][-1][2] == {"type": "eolie totp",
                                        "hostname": bank, "login": "zoe"},
              "clear used the wrong attributes")
        box = {}
        helper.get(bank, lambda items: box.setdefault("items", items))
        check(take(box, "items") == [ada_new], "clear left the login")
        box = {}
        helper.clear(bank, "zoe", lambda ok: box.setdefault("ok", ok))
        check(take(box, "ok") is False, "clearing a missing key reported success")

        def fail(ok):
            raise RuntimeError("callback failed")

        try:
            helper.store(ada, fail)
            check(False, "a callback error was swallowed")
        except RuntimeError as error:
            check(str(error) == "callback failed",
                  "a callback error was replaced")
    finally:
        (Secret.password_store, Secret.password_store_finish,
         Secret.password_search, Secret.password_search_finish,
         Secret.password_clear, Secret.password_clear_finish) = saved_fns


def _totp_listener():
    # CodeMenu.js sets this once, the same idea as window.eolie_submit
    return _js("window.eolie_code") == "true"


def _totp_value(element_id):
    return _js("var e = document.getElementById('%s');"
               "e ? e.value : ''" % element_id)


def _code_menu_entries(menu):
    entries = []
    for i in range(menu.get_n_items()):
        label = menu.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_LABEL)
        action = menu.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_ACTION)
        if label is not None:
            act = action.get_string() if action is not None else ""
            entries.append((label.get_string(), act))
        section = menu.get_item_link(i, Gio.MENU_LINK_SECTION)
        if section is not None:
            entries.extend(_code_menu_entries(section))
    return entries


def _code_popover():
    for popover in window()._Window__popovers:
        if not isinstance(popover, Gtk.PopoverMenu) or not popover.is_visible():
            continue
        model = popover.get_menu_model()
        if model is None:
            continue
        labels = [text for text, action in _code_menu_entries(model)]
        if "2FA code" in labels:
            return popover
    return None


def _code_action(label):
    popover = _code_popover()
    if popover is None:
        return None
    for text, action in _code_menu_entries(popover.get_menu_model()):
        if text == label and action.startswith("app."):
            return action[4:]
    return None


def _press_menu_row(popover, label):
    """
        Press a menu row the way a click does. GTK closes the menu before
        it runs the row's action, so running the action alone hides a menu
        that drops its actions too early.
    """
    rows = [w for w in walk_widgets(popover)
            if w.get_css_name() == "modelbutton" and w.get_mapped() and
            w.get_property("text") == label]
    check(rows, "no menu row %r to press" % label)
    rows[0].emit("clicked")


def s_totp_field():
    # A click on a code field asks for this page's codes. A search box, a
    # coupon, a card security code and an ordinary password do not.
    page = current()
    helper = page._WebViewCodes__helper
    asked = []

    def fake_get(hostname, callback, *args):
        asked.append(hostname)

    helper.get = fake_get
    html = (
        "<form>"
        "<input id='ac' autocomplete='one-time-code'>"
        "<input id='sect' autocomplete='section-login one-time-code'>"
        "<input id='otp' name='otp'>"
        "<input id='totpPin' type='tel'>"
        "<input id='mfa' name='mfa'>"
        "<input id='tf' name='two_factor'>"
        "<input id='auth' name='authenticator'>"
        "<input id='ot' name='one-time'>"
        "<input id='num' type='number' name='otp'>"
        "<input id='pwcode' type='password' autocomplete='one-time-code'>"
        "<input id='q' name='q'>"
        "<input id='coupon' name='coupon_code'>"
        "<input id='csc' name='security_code' autocomplete='cc-csc'>"
        "<input id='pw' type='password' name='pw'>"
        "<input id='otpcc' name='otp' autocomplete='cc-csc'>"
        "<input id='otppw' name='otp' autocomplete='new-password'>"
        "<input id='hid' name='otp' style='display:none'>"
        "<input id='off' name='otp' disabled>"
        "</form>"
        "<form id='boxes'>"
        "<input id='b0' maxlength='1'><input id='b1' maxlength='1'>"
        "<input id='b2' maxlength='1'><input id='b3' maxlength='1'>"
        "<input id='b4' maxlength='1'><input id='b5' maxlength='1'>"
        "</form>"
        "<form id='few'>"
        "<input id='f0' maxlength='1'><input id='f1' maxlength='1'>"
        "<input id='f2' maxlength='1'><input id='f3' maxlength='1'>"
        "<input id='f4' maxlength='1'>"
        "</form>"
        "<div id='loose'>"
        "<input id='p0' maxlength='1'><input id='p1' maxlength='1'>"
        "<input id='p2' maxlength='1'><input id='p3' maxlength='1'>"
        "<input id='p4' maxlength='1'><input id='p5' maxlength='1'>"
        "</div>")

    def click(element_id, script=None):
        before = len(asked)
        origin = _js("location.origin")
        if script is None:
            script = ("var el = document.getElementById('%s');"
                      "if (!el) 'missing'; else { el.click(); 'clicked'; }"
                      % element_id)
        result = _js(script)
        return result, asked[before:], origin

    def expect(element_id, wanted, script=None):
        result, got, origin = click(element_id, script)
        check(result == "clicked",
              "%s did not click (%r)" % (element_id, result))
        check(got == ([origin] if wanted else []),
              "%s asked %r (origin %s)" % (element_id, got, origin))
    try:
        check(load(_write_page("totp-field.html", html)),
              "code fields did not load")
        check(wait_for(_totp_listener, 5),
              "the code listener was not added")
        check(not asked, "loading the page asked for a code")
        for element_id in ("ac", "sect", "otp", "totpPin", "mfa", "tf",
                           "auth", "ot", "num", "pwcode"):
            expect(element_id, True)
        for element_id in ("q", "coupon", "csc", "pw", "otpcc", "otppw",
                           "hid"):
            expect(element_id, False)
        # A disabled field does not receive click(), so the event is sent
        # straight at it. The listener still has to ignore it.
        expect("off", False,
               "var el = document.getElementById('off');"
               "el.dispatchEvent(new MouseEvent('click', {bubbles: true}));"
               "'clicked'")
        expect("b0", True)
        expect("p0", True)
        expect("f0", False)
        added = _js("var input = document.createElement('input');"
                    "input.id = 'late'; input.name = 'otp';"
                    "document.body.appendChild(input); 'ok'")
        check(added == "ok", "could not add a field after load")
        expect("late", True)
    finally:
        helper.__dict__.pop("get", None)
        window().close_popovers()


def s_totp_fill():
    # The menu lists the saved logins. The code is made when that row is
    # chosen, and the form is not submitted. Six one-digit boxes share it.
    from eolie.helper_totp import TotpItem
    from eolie.totp import TotpKey, get_code
    import eolie.webview_codes as codes
    page = current()
    helper = page._WebViewCodes__helper
    ada_key = TotpKey(b"ada-setup-key!!")
    bob_key = TotpKey(b"bob-setup-key!!")
    asked = []
    supplied = {}

    def fake_get(hostname, callback, *args):
        asked.append(hostname)
        items = supplied.get("items", [])
        callback(items, *args)

    seen = []
    real_get_code = codes.get_code

    def wrapped_get_code(key, now):
        seen.append(now)
        return real_get_code(key, now)

    html = (
        "<form id='f' action='should-not.html'>"
        "<input id='otp' name='otp'>"
        "<input id='num' type='number' name='otp'>"
        "<button type='submit'>Go</button></form>"
        "<form id='boxes' action='should-not.html'>"
        "<input id='b0' maxlength='1'><input id='b1' maxlength='1'>"
        "<input id='b2' maxlength='1'><input id='b3' maxlength='1'>"
        "<input id='b4' maxlength='1'><input id='b5' maxlength='1'>"
        "</form>"
        "<div id='loose'>"
        "<input id='p0' maxlength='1'><input id='p1' maxlength='1'>"
        "<input id='p2' maxlength='1'><input id='p3' maxlength='1'>"
        "<input id='p4' maxlength='1'><input id='p5' maxlength='1'>"
        "</div>"
        "<script>"
        "window.submitted = false; window.boxSubmitted = false;"
        "window.events = []; window.digitEvents = [];"
        "document.getElementById('f').addEventListener('submit', function() {"
        " window.submitted = true; });"
        "document.getElementById('boxes').addEventListener('submit',"
        " function() { window.boxSubmitted = true; });"
        "document.getElementById('otp').addEventListener('input', function() {"
        " window.events.push('input'); });"
        "document.getElementById('otp').addEventListener('change', function() {"
        " window.events.push('change'); });"
        "Array.from(document.querySelectorAll('#boxes input')).forEach("
        "function(input) {"
        " input.addEventListener('input', function() {"
        "  window.digitEvents.push('input'); });"
        " input.addEventListener('change', function() {"
        "  window.digitEvents.push('change'); });"
        "});"
        "</script>")
    try:
        helper.get = fake_get
        codes.get_code = wrapped_get_code
        check(load(_write_page("totp-fill.html", html)),
              "the code form did not load")
        check(wait_for(_totp_listener, 5),
              "the code listener was not added")
        origin = _js("location.origin")
        ada = TotpItem(origin, "ada", ada_key)
        bob = TotpItem(origin, "bob", bob_key)
        supplied["items"] = [ada, bob]
        seen.clear()
        asked.clear()
        page._WebViewCodes__on_codes(None, origin)
        check(_code_popover() is None, "a failed search opened a code menu")
        check(_totp_value("otp") == "",
              "a failed search filled %r" % _totp_value("otp"))
        check(_js("document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not click the code field")
        check(asked == [origin], "the menu asked for %r" % asked)
        popover = wait_for(_code_popover, 5)
        check(popover, "no 2FA menu")
        check(not popover.get_property("autohide"),
              "the code menu would take the keyboard")
        check(popover.get_parent() is page, "the code menu is not on the page")
        entries = _code_menu_entries(popover.get_menu_model())
        check([text for text, action in entries] == ["2FA code", "ada", "bob"],
              "menu entries %r" % entries)
        check(not seen, "the code was made when the menu opened")
        # A second click, and a page that sends the message itself, must
        # not ask again while that menu is open.
        asked.clear()
        check(_js("document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not click the code field again")
        page.show_code_menu()
        check(not asked, "asked again while the menu was open (%r)" % asked)
        bob_action = _code_action("bob")
        check(bob_action, "no menu row for bob")
        before = time.time()
        App().lookup_action(bob_action).activate(None)
        after = time.time()
        bob_codes = {get_code(bob_key, before), get_code(bob_key, after)}
        ada_codes = {get_code(ada_key, before), get_code(ada_key, after)}
        check(wait_for(lambda: _totp_value("otp") in bob_codes, 5),
              "bob filled %r, wanted one of %r" %
              (_totp_value("otp"), bob_codes))
        check(_totp_value("otp") not in ada_codes,
              "the field got ada's code")
        check(seen, "the code was not made when the row was chosen")
        check(_js("window.events.join(',')") == "input,change",
              "the page saw %r" % _js("window.events.join(',')"))
        check(_js("window.submitted") == "false", "the form was submitted")
        check("should-not" not in (page.get_uri() or ""),
              "the form navigated to %s" % page.get_uri())
        window().close_popovers()
        check(wait_for(lambda: _code_popover() is None, 3),
              "the code menu stayed open")
        check(wait_for(lambda: App().lookup_action(bob_action) is None, 3),
              "the code action stayed after the menu closed")
        # A real press on the row. The menu closes first, then fills.
        check(_js("document.getElementById('otp').value = '';"
                  "document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not click the code field for a press")
        popover = wait_for(_code_popover, 5)
        check(popover, "no menu to press a row in")
        ada_action = _code_action("ada")
        before = time.time()
        _press_menu_row(popover, "ada")
        check(wait_for(lambda: _totp_value("otp") in {
            get_code(ada_key, before), get_code(ada_key, time.time())}, 5),
              "pressing the row filled %r" % _totp_value("otp"))
        check(wait_for(lambda: _code_popover() is None and
                       App().lookup_action(ada_action) is None, 3),
              "the code action stayed after its row was pressed")
        # Six boxes in one form, then six with no form at all.
        for element_id, root in (("b0", "#boxes"), ("p0", "#loose")):
            asked.clear()
            seen.clear()
            check(_js("document.getElementById('%s').click(); 'clicked'"
                      % element_id) == "clicked",
                  "could not click %s" % element_id)
            check(wait_for(_code_popover, 5), "no menu for %s" % element_id)
            action = _code_action("bob")
            check(action, "no bob row for %s" % element_id)
            before = time.time()
            App().lookup_action(action).activate(None)
            after = time.time()
            wanted = [list(get_code(bob_key, before)),
                      list(get_code(bob_key, after))]
            raw = _js("JSON.stringify(Array.from(document.querySelectorAll("
                      "'%s input')).map(function(i) { return i.value; }))"
                      % root)
            check(raw and json.loads(raw) in wanted,
                  "%s got %r, wanted %r" % (root, raw, wanted))
            window().close_popovers()
            check(wait_for(lambda: _code_popover() is None, 3),
                  "the menu stayed open after %s" % element_id)
        check(_js("window.boxSubmitted") == "false",
              "the one-digit form was submitted")
        check(_js("window.digitEvents.join(',')") ==
              ",".join(["input", "change"] * 6),
              "one-digit events %r" % _js("window.digitEvents.join(',')"))
        # A number field must keep a leading zero. Six one-digit boxes
        # are unchanged: each of those values is a single character.
        def leading_zero(key, now):
            return "012345"
        codes.get_code = leading_zero
        asked.clear()
        check(_js("document.getElementById('num').click(); 'clicked'") ==
              "clicked", "could not click the number field")
        check(asked == [origin], "the number field asked for %r" % asked)
        check(wait_for(_code_popover, 5), "no menu for the number field")
        action = _code_action("bob")
        check(action, "no bob row for the number field")
        App().lookup_action(action).activate(None)
        check(wait_for(lambda: _totp_value("num") == "012345", 5),
              "number field got %r" % _totp_value("num"))
        window().close_popovers()
        check(wait_for(lambda: _code_popover() is None, 3),
              "the number-field menu stayed open")
        codes.get_code = wrapped_get_code
        # No login name: the row says what it will do. A "_" is not a shortcut.
        supplied["items"] = [TotpItem(origin, "", ada_key),
                             TotpItem(origin, "a_b", bob_key)]
        check(_js("document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not open the nameless menu")
        popover = wait_for(_code_popover, 5)
        check(popover, "no menu for an empty login")
        labels = [text for text, action in
                  _code_menu_entries(popover.get_menu_model())]
        check(labels == ["2FA code", "Fill in the code", "a__b"],
              "empty login was labelled %r" % labels)
        # Two pages, one login. The second menu must not retarget the first,
        # and closing each menu must drop its action.
        from eolie.menu_code import CodeMenu
        filled = []

        class _View:
            def fill_code(self, got):
                filled.append(self)

        views = (_View(), _View())
        menus = [CodeMenu(view, window()) for view in views]
        found = []
        try:
            for menu in menus:
                menu.add_item(ada)
            for menu in menus:
                actions = [act[4:] for text, act in _code_menu_entries(menu)
                           if act.startswith("app.")]
                check(len(actions) == 1, "a page menu has no row (%r)" %
                      actions)
                found.append(actions[0])
            check(found[0] != found[1], "two pages share one code action")
            check(all(App().lookup_action(name) is not None for name in found),
                  "the second page removed the first page's action")
            App().lookup_action(found[0]).activate(None)
            check(filled == [views[0]], "the row filled the wrong page")
            for menu in menus:
                menu.dismiss()
            check(all(App().lookup_action(name) is None for name in found),
                  "the code action stayed after dismiss")
        finally:
            for menu in menus:
                menu.dismiss()
    finally:
        codes.get_code = real_get_code
        helper.__dict__.pop("get", None)
        window().close_popovers()


def s_totp_right_site():
    # A code for one site must not be typed into another. The menu can
    # still be on screen when the page has already left. http only asks
    # for localhost and 127.0.0.1 (a port is fine: this test site has one).
    from eolie.helper_totp import TotpItem
    from eolie.totp import TotpKey

    class Bank(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<input id='otp' name='otp' value='stay'>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    page = current()
    helper = page._WebViewCodes__helper
    # localhost and 127.0.0.1 are different origins. The bank is allowed
    # to ask for its own codes; it must not receive the previous site's.
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Bank)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bank = "http://localhost:%d" % server.server_address[1]
    key = TotpKey(b"site-setup-key!")
    asked = []
    pending = []
    live = {"items": None}

    def fake_get(hostname, callback, *args):
        asked.append(hostname)
        if live["items"] is None:
            pending.append((hostname, callback, args))
            return
        callback(live["items"](hostname), *args)

    helper.get = fake_get
    html = "<form><input id='otp' name='otp' value=''></form>"
    try:
        check(load(_write_page("totp-site.html", html)),
              "the code page did not load")
        check(wait_for(_totp_listener, 5),
              "the code listener was not added")
        check(not asked, "loading a code field asked for a code")
        check(_totp_value("otp") == "", "loading filled %r" % _totp_value("otp"))
        _js("document.getElementById('otp').value = 'typed'")
        page.fill_code(TotpItem("https://bank.example", "ada", key))
        changed = wait_for(lambda: _totp_value("otp") != "typed", 0.8)
        check(not changed, "filled a code from https://bank.example (%r)" %
              _totp_value("otp"))
        origin = _js("location.origin")
        live["items"] = lambda hostname: [TotpItem(hostname, "bob", key)]
        asked.clear()
        check(_js("document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not open the menu")
        check(asked == [origin], "menu lookup was %r" % asked)
        popover = wait_for(_code_popover, 5)
        check(popover, "no menu before leaving")
        action_name = _code_action("bob")
        check(action_name, "no bob row before leaving")
        asked.clear()
        _js("location = '%s/'" % bank)
        check(wait_for(lambda: _js("location.origin") == bank, 8),
              "did not leave for %s (at %r)" % (bank, _js("location.origin")))
        check(wait_for(lambda: _totp_value("otp") == "stay", 5),
              "the other site's field is %r" % _totp_value("otp"))
        check(bank not in asked, "leaving asked the helper for %r" % asked)
        # Navigation closes the menu, which removes the action. If it is
        # still there, choosing it must not fill the page we landed on.
        left = App().lookup_action(action_name)
        if left is not None:
            left.activate(None)
        changed = wait_for(lambda: _totp_value("otp") != "stay", 0.8)
        check(not changed and _js("location.origin") == bank,
              "after leaving, the page got %r at %r" %
              (_totp_value("otp"), _js("location.origin")))
        # The helper answers only once the other site is open.
        check(load(_write_page("totp-site.html", html)),
              "could not come back")
        check(wait_for(_totp_listener, 5), "the listener did not come back")
        origin = _js("location.origin")
        live["items"] = None
        pending.clear()
        asked.clear()
        check(_js("document.getElementById('otp').click(); 'clicked'") ==
              "clicked", "could not click before the late answer")
        check(pending and pending[-1][0] == origin,
              "the late lookup was not for this page (%r)" % asked)
        late = pending[-1]
        current().load_html("<input id='otp' name='otp' value='stay'>",
                            "https://other.example/login")
        check(wait_for(lambda: _js("location.origin") == "https://other.example",
                       8), "did not open the other site")
        check(wait_for(lambda: _totp_value("otp") == "stay", 5),
              "the other field is %r" % _totp_value("otp"))
        late[1]([TotpItem(late[0], "bob", key)], *late[2])
        changed = wait_for(lambda: _totp_value("otp") != "stay", 0.8)
        check(not changed, "a late menu filled %r" % _totp_value("otp"))
        if _code_popover() is not None:
            name = _code_action("bob")
            check(name, "the late menu has no bob row")
            App().lookup_action(name).activate(None)
            changed = wait_for(lambda: _totp_value("otp") != "stay", 0.8)
            check(not changed, "choosing the late row filled %r" %
                  _totp_value("otp"))
        page.fill_code(TotpItem(origin, "bob", key))
        changed = wait_for(lambda: _totp_value("otp") != "stay", 0.8)
        check(not changed, "fill_code used the previous site on this one")
        # https may ask. http may ask only for localhost and 127.0.0.1.
        # The refused page's origin is checked before the helper is.
        for uri, allow in (
                ("https://bank.example/login", True),
                ("http://localhost/login", True),
                ("http://127.0.0.1/login", True),
                ("http://bank.example/login", False)):
            live["items"] = None
            pending.clear()
            current().load_html("<input id='otp' name='otp'>", uri)
            parsed = urlparse(uri)
            want = "%s://%s" % (parsed.scheme, parsed.netloc)
            check(wait_for(lambda: _js("location.origin") == want, 8),
                  "%s origin is %r" % (uri, _js("location.origin")))
            check(_js("location.origin") == want, "%s origin changed" % uri)
            check(wait_for(_totp_listener, 5),
                  "%s did not install the code listener" % uri)
            before = len(asked)
            check(_js("document.getElementById('otp').click(); 'clicked'") ==
                  "clicked", "could not click on %s" % uri)
            got = asked[before:]
            if allow:
                check(got == [want], "%s asked %r" % (uri, got))
            else:
                check(got == [], "helper was asked for %s (%r)" % (uri, got))
        from eolie.define import LoadingType
        bg = window().container.add_webview_for_uri(
            _write_page("totp-bg.html", html), LoadingType.BACKGROUND)
        try:
            bg._WebViewCodes__helper.get = fake_get
            before = len(asked)
            bg.show_code_menu()
            bumped = wait_for(lambda: len(asked) > before, 0.6)
            check(not bumped, "a background page asked for a code (%r)" %
                  asked[before:])
            check(window().container.webview is page,
                  "the background page took the screen")
        finally:
            window().container.close_webview(bg)
    finally:
        helper.__dict__.pop("get", None)
        window().close_popovers()
        server.shutdown()


def _totp_grouped(code):
    """One space in the middle, as the list and the dialog show a code."""
    half = len(code) // 2
    return code[:half] + " " + code[half:]


def _totp_rows(listing):
    return [w for w in walk_widgets(listing) if isinstance(w, Adw.ActionRow)]


def _totp_code(row):
    for widget in walk_widgets(row):
        if isinstance(widget, Gtk.Label) and \
                re.fullmatch(r"\d+ \d+", widget.get_text() or ""):
            return widget
    return None


def _totp_icon(row, icon):
    for widget in walk_widgets(row):
        if isinstance(widget, Gtk.Button) and widget.get_icon_name() == icon:
            return widget
    return None


def _totp_entry(dialog, title):
    for widget in walk_widgets(dialog):
        if isinstance(widget, Adw.EntryRow) and widget.get_title() == title:
            return widget
    return None


def _totp_button(dialog, label):
    for widget in walk_widgets(dialog):
        if isinstance(widget, Gtk.Button) and widget.get_label() == label:
            return widget
    return None


def _totp_clipboard(widget):
    """Read the widget display's clipboard once it answers."""
    clipboard = widget.get_display().get_clipboard()
    got = []
    clipboard.read_text_async(
        None, lambda source, result: got.append(
            source.read_text_finish(result)))
    wait_for(lambda: got, 5)
    return got[0] if got else None


class _TotpHelper:
    """In-memory stand-in. It never talks to the keyring."""

    def __init__(self, items):
        self.items = list(items)
        self.stored = []
        self.cleared = []
        self.ok = True

    def get_all(self, callback, *args):
        callback(list(self.items), *args)

    def store(self, item, callback):
        self.stored.append(item)
        if not self.ok:
            callback(False)
            return
        self.items = [old for old in self.items
                      if (old.hostname, old.login) !=
                      (item.hostname, item.login)]
        self.items.append(item)
        callback(True)

    def clear(self, hostname, login, callback):
        self.cleared.append((hostname, login))
        self.items = [old for old in self.items
                      if (old.hostname, old.login) != (hostname, login)]
        callback(True)


def _totp_guard_keyring():
    """Fail if this scenario asks the real keyring for a 2FA key."""
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    saved = (Secret.password_store, Secret.password_search,
             Secret.password_clear)

    def wrap(real, kind):
        def wrapped(schema, attributes, *args, **kwargs):
            if isinstance(attributes, dict) and \
                    attributes.get("type") == "eolie totp":
                raise AssertionError(
                    "the scenario used the real 2FA keyring (%s)" % kind)
            return real(schema, attributes, *args, **kwargs)
        return wrapped

    Secret.password_store = wrap(saved[0], "store")
    Secret.password_search = wrap(saved[1], "search")
    Secret.password_clear = wrap(saved[2], "clear")
    return Secret, saved


def _totp_show(listing):
    """Map the list on the browser window so a shot and the timer can run."""
    page = Adw.PreferencesPage.new()
    page.add(listing)
    shell = Adw.Dialog.new()
    shell.set_content_width(520)
    shell.set_content_height(420)
    shell.set_presentation_mode(Adw.DialogPresentationMode.FLOATING)
    shell.set_child(page)
    shell.present(window())
    check(wait_for(lambda: listing.get_mapped() and listing.get_width() > 80,
                   5), "the 2FA list is not on screen")
    return shell, page


def _totp_add_dialog():
    import eolie.dialog_totp as dialog_totp
    found = [w for w in walk_widgets(window())
             if isinstance(w, dialog_totp.TotpAddDialog) and w.get_mapped()]
    return found[-1] if found else None


def s_totp_list():
    # One row per saved key. The code is grouped, follows the clock, and
    # stops changing once the list is unmapped. Copy drops the space.
    # Delete asks first.
    import eolie.dialog_totp as dialog_totp
    from eolie.helper_totp import TotpItem
    from eolie.totp import TotpKey, get_code
    ada_key = TotpKey(b"Hello!\xde\xad\xbe\xef")
    bob_key = TotpKey(b"1234567890123456", "SHA1", 8)
    empty_key = TotpKey(b"site-setup-key!")
    check(get_code(ada_key, 1000) != get_code(ada_key, 1030) !=
          get_code(ada_key, 1060), "fixture clock does not change the code")
    helper = _TotpHelper([
        TotpItem("https://bank.example", "ada", ada_key),
        TotpItem("https://other.example", "bob", bob_key),
        TotpItem("https://empty.example", "", empty_key),
    ])
    clock = {"now": 1000.0}
    real_time = dialog_totp.time
    secret, saved_secret = _totp_guard_keyring()
    shell = page = None
    try:
        dialog_totp.time = lambda: clock["now"]
        listing = dialog_totp.TotpList(helper)
        check(listing.get_title() == "2FA codes", "group title")
        shell, page = _totp_show(listing)
        rows = _totp_rows(listing)
        check(len(rows) == 3, "%d rows for 3 keys" % len(rows))
        by_login = {row.get_subtitle(): row for row in rows}
        check(set(by_login) == {"ada", "bob", ""},
              "subtitles are %r" % sorted(by_login))
        check(by_login["ada"].get_title() == "https://bank.example",
              "ada's row title")
        check(by_login["bob"].get_title() == "https://other.example",
              "bob's row title")
        check(by_login[""].get_title() == "https://empty.example",
              "empty login row title")
        ada_shown = _totp_grouped(get_code(ada_key, clock["now"]))
        bob_shown = _totp_grouped(get_code(bob_key, clock["now"]))
        check(_totp_code(by_login["ada"]).get_text() == ada_shown,
              "ada shows %r, wanted %s" %
              (_totp_code(by_login["ada"]) and
               _totp_code(by_login["ada"]).get_text(), ada_shown))
        check(len(bob_shown) == 9 and bob_shown[4] == " ",
              "eight digits are not split in the middle (%r)" % bob_shown)
        check(_totp_code(by_login["bob"]).get_text() == bob_shown,
              "bob shows %r, wanted %s" %
              (_totp_code(by_login["bob"]).get_text(), bob_shown))
        # The group's own paintable leaves the rows blank. The dialog shows them.
        shot(shell, "totp_list")
        # The list polls the clock. Two seconds is enough to see a tick
        # that was left running after unmap.
        clock["now"] = 1030.0
        ada_next = _totp_grouped(get_code(ada_key, 1030))
        bob_next = _totp_grouped(get_code(bob_key, 1030))
        check(wait_for(lambda: _totp_code(by_login["ada"]).get_text() ==
                       ada_next and
                       _totp_code(by_login["bob"]).get_text() == bob_next, 3),
              "the code did not follow the period (ada %r bob %r)" %
              (_totp_code(by_login["ada"]).get_text(),
               _totp_code(by_login["bob"]).get_text()))
        copy = _totp_icon(by_login["ada"], "edit-copy-symbolic")
        check(copy, "ada's row has no copy button")
        check(not _totp_code(by_login["ada"]).get_selectable(),
              "selecting the code would copy the space")
        copy.emit("clicked")
        copied = _totp_clipboard(listing)
        check(copied == get_code(ada_key, 1030) and " " not in (copied or ""),
              "copy put %r on the clipboard" % copied)
        delete = _totp_icon(by_login["ada"], "user-trash-symbolic")
        check(delete, "ada's row has no delete button")
        delete.emit("clicked")
        alert = wait_for(lambda: _alert(listing), 3)
        check(alert, "delete did not ask")
        check(alert.get_heading() == "Delete the 2FA key for ada?",
              "delete heading %r" % alert.get_heading())
        check(alert.get_body() ==
              "You may not be able to sign in there without it.",
              "delete body %r" % alert.get_body())
        _answer(alert, "cancel")
        check(not helper.cleared, "Cancel called clear %r" % helper.cleared)
        check(by_login["ada"] in _totp_rows(listing),
              "Cancel removed the row")
        delete.emit("clicked")
        alert = wait_for(lambda: _alert(listing), 3)
        check(alert, "delete did not ask again")
        _answer(alert, "delete")
        check(helper.cleared == [("https://bank.example", "ada")],
              "clear was called with %r" % helper.cleared)
        check(wait_for(lambda: by_login["ada"] not in _totp_rows(listing), 3),
              "Delete left the row")
        check(len(_totp_rows(listing)) == 2, "delete removed another row")
        empty = by_login[""]
        _totp_icon(empty, "user-trash-symbolic").emit("clicked")
        alert = wait_for(lambda: _alert(listing), 3)
        check(alert and alert.get_heading() ==
              "Delete the 2FA key for https://empty.example?",
              "empty login was named %r" %
              (alert.get_heading() if alert else None,))
        _answer(alert, "delete")
        check(("https://empty.example", "") in helper.cleared,
              "empty login was not cleared %r" % helper.cleared)
        bob_label = _totp_code(by_login["bob"])
        frozen = bob_label.get_text()
        page.remove(listing)
        check(wait_for(lambda: not listing.get_mapped(), 3),
              "removing the list left it mapped")
        clock["now"] = 1060.0
        changed = wait_for(lambda: bob_label.get_text() != frozen, 2)
        check(not changed, "the code changed after the list was unmapped")
    finally:
        dialog_totp.time = real_time
        secret.password_store, secret.password_search, \
            secret.password_clear = saved_secret
        if shell is not None and shell.get_mapped():
            close_dialog(shell)


def s_totp_many():
    # Many keys scroll on the Passwords page. They must not push the saved
    # passwords away or make the page taller than the settings window.
    import eolie.dialog_credentials as credentials
    from eolie.helper_passwords import PasswordsHelper
    from eolie.helper_totp import TotpItem
    from eolie.totp import TotpKey
    items = [TotpItem("https://site%02d.example" % i, "ada",
                      TotpKey(b"many-keys-%02d" % i)) for i in range(20)]

    class Helper:
        def get_all(self, callback, *args):
            callback(items, *args)

    real_list = credentials.TotpList
    real_get_all = PasswordsHelper.get_all
    win = Gtk.Window(default_width=650, default_height=600)
    try:
        credentials.TotpList = lambda: real_list(Helper())
        PasswordsHelper.get_all = lambda self, callback, *args: None
        page = credentials.CredentialsDialog()
        win.set_child(page)
        win.present()
        check(wait_for(page.get_mapped, 5), "the Passwords page did not open")
        listing = [w for w in walk_widgets(page) if isinstance(w, real_list)]
        check(len(listing) == 1, "no list of 2FA keys")
        height = page.measure(Gtk.Orientation.VERTICAL, 650)[0]
        check(height <= 500, "20 keys make the page at least %d px" % height)
        check(listing[0].get_ancestor(Gtk.ScrolledWindow) is not None,
              "the list of 2FA keys does not scroll")
        shot(page, "totp_many")
    finally:
        credentials.TotpList = real_list
        PasswordsHelper.get_all = real_get_all
        win.destroy()


def s_totp_add():
    # The add dialog prefills an allowed origin, refuses other http sites,
    # and saves only after a valid site and key. A failed store stays open.
    # An existing login is replaced only after a question.
    import eolie.dialog_totp as dialog_totp
    from eolie.helper_totp import TotpItem
    from eolie.totp import TotpKey, get_code, parse_key
    # Not ada's secret (JBSWY3DPEHPK3PXP is Hello!), so a replace changes the code.
    secret_text = "GEZDGNBVGY3TQOJQGEZDGNBVGY"
    otpauth = ("otpauth://totp/Big%20Bank:ada%40b.c?secret=JBSWY3DPEHPK3PXP"
               "&issuer=Big%20Bank")
    ada_key = TotpKey(b"Hello!\xde\xad\xbe\xef")
    typed = parse_key(secret_text)
    check(get_code(ada_key, 1000) != get_code(typed, 1000),
          "fixture keys share a code")
    note = ("Keep the recovery codes of the site in a safe place. "
            "Eolie can't bring back a lost key.")
    helper = _TotpHelper([
        TotpItem("https://bank.example", "ada", ada_key),
    ])
    clock = {"now": 1000.0}
    real_time = dialog_totp.time
    secret, saved_secret = _totp_guard_keyring()
    shell = None

    def origin_of(dialog):
        row = _totp_entry(dialog, "Site")
        return "" if row is None else row.get_text()

    def open_add():
        button = _totp_button(shell, "Add 2FA key…")
        check(button, "no Add 2FA key… button")
        seen = {widget for widget in walk_widgets(window())
                if isinstance(widget, dialog_totp.TotpAddDialog)}
        button.emit("clicked")

        def opened():
            for widget in walk_widgets(window()):
                if isinstance(widget, dialog_totp.TotpAddDialog) and \
                        widget.get_mapped() and widget not in seen:
                    return widget
            return None

        dialog = wait_for(opened, 3)
        check(dialog, "the add dialog did not open")
        check(wait_for(lambda: _totp_button(dialog, "Save") and
                       _totp_button(dialog, "Save").get_mapped(), 3),
              "Save is not on screen")
        return dialog

    try:
        dialog_totp.time = lambda: clock["now"]
        # Prefill uses the uri the dialog is given, not only the button.
        # The rows are built when the dialog opens, so read them mapped.
        for uri, wanted in (
                ("https://bank.example/login?x=1", "https://bank.example"),
                ("http://127.0.0.1:9/login", "http://127.0.0.1:9"),
                ("http://localhost:8080/a", "http://localhost:8080"),
                ("http://bank.example/login", "")):
            dialog = dialog_totp.TotpAddDialog(helper, uri, lambda item: None)
            dialog.present(window())

            def site_text(dialog=dialog):
                if not dialog.get_mapped():
                    return None
                row = _totp_entry(dialog, "Site")
                if row is None:
                    return None
                return (row.get_text(),)

            got = wait_for(site_text, 3)
            check(got is not None and got[0] == wanted,
                  "opened for %s, site is %r" %
                  (uri, None if got is None else got[0]))
            close_dialog(dialog)
        listing = dialog_totp.TotpList(helper)
        shell, page = _totp_show(listing)
        check(wait_for(lambda: any(row.get_subtitle() == "ada"
                                   for row in _totp_rows(listing)), 3),
              "the existing key is not listed")
        current().load_html("<p>bank</p>", "https://bank.example/login?x=1")
        check(wait_for(lambda: (current().uri or "").startswith(
            "https://bank.example"), 8),
              "visible page is %r" % (current().uri,))
        dialog = open_add()
        check(origin_of(dialog) == "https://bank.example",
              "the button prefilled %r from %r" %
              (origin_of(dialog), current().uri))
        site = _totp_entry(dialog, "Site")
        user = _totp_entry(dialog, "User name")
        key = _totp_entry(dialog, "Setup key")
        save = _totp_button(dialog, "Save")
        check(isinstance(site, Adw.EntryRow) and
              not isinstance(site, Adw.PasswordEntryRow), "Site row")
        check(isinstance(user, Adw.EntryRow) and
              not isinstance(user, Adw.PasswordEntryRow), "User name row")
        check(isinstance(key, Adw.PasswordEntryRow),
              "Setup key is not a password row")
        groups = [w for w in walk_widgets(dialog)
                  if isinstance(w, Adw.PreferencesGroup)]
        check(any(group.get_description() == note for group in groups),
              "the recovery note is missing")
        check(not save.get_sensitive(), "Save is on with no key")

        def shown_codes():
            return [w.get_text() for w in walk_widgets(dialog)
                    if isinstance(w, Gtk.Label) and w.get_visible() and
                    re.fullmatch(r"\d+ \d+", w.get_text() or "")]

        key.set_text("hello")
        check(not save.get_sensitive() and not shown_codes(),
              "an invalid key enabled Save or showed a code")
        key.set_text(secret_text)
        wanted = _totp_grouped(get_code(typed, clock["now"]))
        check(wait_for(lambda: shown_codes() == [wanted], 3),
              "valid key shows %r, wanted %s" % (shown_codes(), wanted))
        check(save.get_sensitive(), "Save stayed off for a valid key")
        shot(dialog, "totp_add")
        site.set_text("")
        check(not save.get_sensitive(), "Save is on with no site")
        site.set_text("http://bank.example")
        before = len(helper.stored)
        save.emit("clicked")
        check(not save.get_sensitive() and len(helper.stored) == before,
              "http://bank.example was accepted")
        for allowed in ("http://localhost", "http://localhost:8080",
                        "http://127.0.0.1", "http://127.0.0.1:9"):
            site.set_text(allowed)
            check(save.get_sensitive(), "%s kept Save off" % allowed)
        site.set_text("https://bank.example")
        user.set_text("kept")
        key.set_text(otpauth)
        check(user.get_text() == "kept",
              "a pasted address replaced the user name")
        user.set_text("")
        key.set_text(secret_text)
        key.set_text(otpauth)
        check(user.get_text() == "ada@b.c",
              "an empty user name was not filled (%r)" % user.get_text())
        user.set_text("zoe")
        key.set_text(secret_text)
        site.set_text("https://bank.example")
        taken = len(helper.stored)
        helper.get_all = lambda callback, *args: callback(None, *args)
        save.emit("clicked")
        check(len(helper.stored) == taken, "a failed read called store")
        check(dialog.get_mapped(), "a failed read closed the dialog")
        check(key.get_text() == secret_text, "a failed read cleared the key")
        check(wait_for(lambda: any(
            isinstance(w, Gtk.Label) and w.get_visible() and w.get_mapped() and
            w.get_text() == "The keyring did not save the key."
            for w in walk_widgets(dialog)), 3),
              "a failed read did not say the key was not saved")
        del helper.get_all
        helper.ok = False
        save.emit("clicked")
        check(dialog.get_mapped(), "a failed save closed the dialog")
        check(key.get_text() == secret_text, "a failed save cleared the key")
        check(wait_for(lambda: any(
            isinstance(w, Gtk.Label) and w.get_visible() and w.get_mapped() and
            w.get_text() == "The keyring did not save the key."
            for w in walk_widgets(dialog)), 3),
              "the keyring error is not visible")
        check(not any(row.get_subtitle() == "zoe" for row in _totp_rows(listing)),
              "a failed save added a row")
        helper.ok = True
        save.emit("clicked")
        check(wait_for(lambda: not dialog.get_mapped(), 3),
              "a saved key left the dialog open")
        check(wait_for(lambda: any(row.get_title() == "https://bank.example" and
                                   row.get_subtitle() == "zoe"
                                   for row in _totp_rows(listing)), 3),
              "the list has no row for the new key")
        check(helper.stored[-1].hostname == "https://bank.example" and
              helper.stored[-1].login == "zoe",
              "stored %r" % (helper.stored[-1:],))
        # Same site and login: ask, and Cancel must not store.
        dialog = open_add()
        _totp_entry(dialog, "User name").set_text("ada")
        _totp_entry(dialog, "Setup key").set_text(secret_text)
        save = _totp_button(dialog, "Save")
        check(wait_for(lambda: save.get_sensitive(), 3),
              "Save stayed off for the replacement")
        taken = len(helper.stored)
        old_code = _totp_code(
            [row for row in _totp_rows(listing)
             if row.get_subtitle() == "ada"][0]).get_text()
        save.emit("clicked")
        alert = wait_for(lambda: _alert(dialog), 3)
        check(alert, "replacing a key did not ask")
        check(alert.get_heading() == "Replace the 2FA key for ada?",
              "replace heading %r" % alert.get_heading())
        check(alert.get_body() ==
              "The key already saved for this user name will be overwritten.",
              "replace body %r" % alert.get_body())
        _answer(alert, "cancel")
        check(len(helper.stored) == taken, "Cancel stored the new key")
        check(dialog.get_mapped(), "Cancel closed the add dialog")
        check(_totp_code([row for row in _totp_rows(listing)
                          if row.get_subtitle() == "ada"][0]).get_text() ==
              old_code, "Cancel changed the listed code")
        save.emit("clicked")
        alert = wait_for(lambda: _alert(dialog), 3)
        check(alert, "replace did not ask again")
        _answer(alert, "replace")
        check(wait_for(lambda: not dialog.get_mapped(), 3),
              "Replace left the dialog open")
        check(len(helper.stored) == taken + 1, "Replace did not store")
        new_code = _totp_grouped(get_code(typed, clock["now"]))
        ada_rows = [row for row in _totp_rows(listing)
                    if row.get_subtitle() == "ada"]
        check(len(ada_rows) == 1, "%d rows for ada" % len(ada_rows))
        check(wait_for(lambda: _totp_code(ada_rows[0]).get_text() == new_code,
                       3),
              "the list still shows %r" % _totp_code(ada_rows[0]).get_text())
        # The button passes nothing when the visible page is not https,
        # including the test site's own http origin.
        current().load_html("<p>plain</p>", "http://bank.example/login")
        check(wait_for(lambda: (current().uri or "").startswith(
            "http://bank.example"), 8),
              "http page is %r" % (current().uri,))
        dialog = open_add()
        check(origin_of(dialog) == "",
              "an http page prefilled %r" % origin_of(dialog))
        close_dialog(dialog)
        current().load_html("<p>local</p>", BASE + "/")
        check(wait_for(lambda: (current().uri or "").startswith("http://"), 8),
              "local page is %r" % (current().uri,))
        dialog = open_add()
        check(origin_of(dialog) == "",
              "http://127.0.0.1 was prefilled as %r" % origin_of(dialog))
        close_dialog(dialog)
    finally:
        dialog_totp.time = real_time
        secret.password_store, secret.password_search, \
            secret.password_clear = saved_secret
        if shell is not None and shell.get_mapped():
            close_dialog(shell)


def s_totp_qr():
    # The add dialog reads a QR code from a picture of the visible page.
    # The page is not told. A setup address fills the key, and an empty
    # user name. No code, or a web address, is shown and never opened.
    import eolie.dialog_totp as dialog_totp
    from eolie.totp import TotpError, parse_key
    wanted = ("otpauth://totp/Example:ada?secret=JBSWY3DPEHPK3PXP"
              "&issuer=Example")
    no_code = ("No QR code found on the page. Scroll "
               "until all of it is visible.")
    try:
        parse_key("https://example.com/")
        check(False, "a web address parsed as a setup key")
    except TotpError as err:
        refused = str(err)
    helper = _TotpHelper([])
    secret, saved_secret = _totp_guard_keyring()
    fixtures = os.path.join(ROOT, "tools", "fixtures")
    dialog = None

    def picture(name, filename):
        shutil.copy(os.path.join(fixtures, filename),
                    os.path.join(SITE, filename))
        html = ("<!doctype html><body style='margin:0;background:#fff'>"
                "<img src='%s' width='246' height='246' alt=''></body>"
                % filename)
        check(load(_write_page(name, html)), "%s did not load" % name)
        check(wait_for(lambda: _js(
            "var image = document.querySelector('img');"
            "image && image.complete && image.naturalWidth === 246"
            " ? 'yes' : ''") == "yes", 5),
              "%s picture is not on the page" % name)
        # The snapshot is of what is drawn, so wait out the next paint.
        wait_for(lambda: False, 0.3)

    def open_dialog():
        opened = dialog_totp.TotpAddDialog(helper, "", lambda item: None)
        opened.present(window())
        check(wait_for(lambda: opened.get_mapped(), 3),
              "the add dialog did not open")

        def ready():
            found = _totp_button(opened, "Read the QR code on the page")
            if found is not None and found.get_mapped():
                return found
            return None

        button = wait_for(ready, 3)
        check(button, "Read the QR code on the page is not on screen")
        return opened, button

    def shown(opened, text):
        for widget in walk_widgets(opened):
            if isinstance(widget, Gtk.Label) and widget.get_visible() and \
                    widget.get_text() == text:
                return True
        return False

    def unchanged(uri, launched, files):
        check(current().get_uri() == uri, "the page moved to %r" %
              current().get_uri())
        check(LAUNCHED == launched and FILE_LAUNCHED == files,
              "reading opened %s %s" % (LAUNCHED, FILE_LAUNCHED))

    try:
        picture("totp-qr.html", "totp-qr.png")
        dialog, button = open_dialog()
        uri, launched, files = (current().get_uri(), list(LAUNCHED),
                                list(FILE_LAUNCHED))
        button.emit("clicked")
        key = _totp_entry(dialog, "Setup key")
        user = _totp_entry(dialog, "User name")
        check(wait_for(lambda: key.get_text() == wanted, 15),
              "setup key is %r" % key.get_text())
        check(user.get_text() == "ada", "user name is %r" % user.get_text())
        unchanged(uri, launched, files)
        # A name the person already typed is left alone.
        user.set_text("zoe")
        key.set_text("")
        button.emit("clicked")
        check(wait_for(lambda: key.get_text() == wanted, 15),
              "the second read left the key as %r" % key.get_text())
        check(user.get_text() == "zoe",
              "a typed user name became %r" % user.get_text())
        unchanged(uri, launched, files)
        close_dialog(dialog)
        dialog = None

        check(load(_write_page(
            "totp-no-qr.html",
            "<!doctype html><body><p>No code here.</p></body>")),
            "the plain page did not load")
        wait_for(lambda: False, 0.3)
        dialog, button = open_dialog()
        uri, launched, files = (current().get_uri(), list(LAUNCHED),
                                list(FILE_LAUNCHED))
        button.emit("clicked")
        check(wait_for(lambda: shown(dialog, no_code), 15),
              "no-code page shows nothing about a missing code")
        check(_totp_entry(dialog, "Setup key").get_text() == "",
              "a missing code filled the key")
        unchanged(uri, launched, files)
        close_dialog(dialog)
        dialog = None

        picture("totp-url.html", "totp-url.png")
        dialog, button = open_dialog()
        uri, launched, files = (current().get_uri(), list(LAUNCHED),
                                list(FILE_LAUNCHED))
        button.emit("clicked")
        check(wait_for(lambda: shown(dialog, refused), 15),
              "a web address was not refused")
        check(_totp_entry(dialog, "Setup key").get_text() == "",
              "the web address was kept as a key")
        check(_totp_entry(dialog, "User name").get_text() == "",
              "a web address filled the user name")
        unchanged(uri, launched, files)
        check("example.com" not in (current().get_uri() or ""),
              "the web address was opened")
        close_dialog(dialog)
        dialog = None
    finally:
        secret.password_store, secret.password_search, \
            secret.password_clear = saved_secret
        if dialog is not None and dialog.get_mapped():
            close_dialog(dialog)


def _settings_view_of(win):
    from eolie.settings_view import SettingsView
    return next((w for w in walk_widgets(win)
                 if isinstance(w, SettingsView) and w.get_mapped()), None)


def _settings_stack_pages(root):
    return [w for w in walk_widgets(root)
            if isinstance(w, Adw.PreferencesPage) and
            isinstance(w.get_parent(), Gtk.Stack)]


def _stack_page_name(page):
    parent = page.get_parent()
    if not isinstance(parent, Gtk.Stack):
        return ""
    return parent.get_page(page).get_name() or ""


def _category_heading(split):
    """The content page's header title, not a row title (those use .title too)."""
    page = split.get_content()
    if page is None:
        return ""
    for bar in walk_widgets(page):
        if not isinstance(bar, Adw.HeaderBar) or not bar.get_mapped():
            continue
        labels = [w for w in walk_widgets(bar)
                  if isinstance(w, Gtk.Label) and w.get_mapped() and
                  w.has_css_class("title")]
        if labels:
            return labels[0].get_text()
    return ""


def _mapped_dialogs():
    found = []
    seen = set()
    tops = [window()] + list(Gtk.Window.list_toplevels())
    for top in tops:
        if top is None:
            continue
        for widget in walk_widgets(top):
            if isinstance(widget, Adw.Dialog) and widget.get_mapped() and \
                    widget not in seen:
                seen.add(widget)
                found.append(widget)
    return found


def s_settings_categories():
    # Nine categories. Every id from the two-page file is still there once,
    # in the category it belongs to. The last category is not remembered.
    # Below 600 px the list is its own page, with a back button.
    from gettext import gettext as _
    import eolie.update_check as update_check
    from eolie.define import REVIVAL_URL
    from eolie.spaces import PALETTE

    ui = open(os.path.join(ROOT, "data", "SettingsView.ui")).read()
    # Ids of the two-page SettingsView. Adjustments and the stack are not
    # inside one category; every other id is a widget that moves.
    file_ids = (
        "adjustment1", "adjustment2", "adjustment3", "settings_pages",
        "night-mode_boolean", "show-bookmarks-bar_boolean",
        "use-system-fonts_boolean", "sans-serif_row", "font-sans-serif_button",
        "serif_row", "font-serif_button", "monospace_row",
        "font-monospace_button", "min-font-size_range",
        "remember-session_boolean", "confirm-quit_boolean", "start-page_combo",
        "start-page-custom_entry", "max-popular-items_range",
        "download_chooser", "open-finished-downloads_boolean",
        "search_engines_button", "enable-suggestions_boolean",
        "default_zoom_level", "developer-extras_boolean",
        "notifications_button", "user_scripts_button",
        "phishing-protection_row", "phishing-protection_boolean",
        "do-not-track_boolean", "autoplay-videos_boolean",
        "cookie-storage_combo", "open-downloads_button3",
        "remember-passwords_boolean", "history-storage_combo",
        "open-downloads_button4", "telemetry_group", "telemetry_boolean")
    placed = {
        "general": ("remember-session_boolean", "confirm-quit_boolean",
                    "download_chooser", "open-finished-downloads_boolean"),
        "appearance": ("night-mode_boolean", "default_zoom_level",
                       "use-system-fonts_boolean", "sans-serif_row",
                       "font-sans-serif_button", "serif_row",
                       "font-serif_button", "monospace_row",
                       "font-monospace_button", "min-font-size_range"),
        "start": ("start-page_combo", "start-page-custom_entry",
                  "max-popular-items_range"),
        "tabs": ("show-bookmarks-bar_boolean",),
        "search": ("search_engines_button", "enable-suggestions_boolean"),
        "privacy": ("do-not-track_boolean", "cookie-storage_combo",
                    "phishing-protection_row", "phishing-protection_boolean",
                    "history-storage_combo", "open-downloads_button4",
                    "telemetry_group", "telemetry_boolean"),
        "passwords": ("remember-passwords_boolean", "open-downloads_button3"),
        "websites": ("autoplay-videos_boolean", "notifications_button",
                     "user_scripts_button", "developer-extras_boolean"),
    }
    categories = (
        ("general", _("General")),
        ("appearance", _("Appearance")),
        ("start", _("Start page")),
        ("tabs", _("Tabs & Sidebar")),
        ("search", _("Search")),
        ("privacy", _("Privacy")),
        ("passwords", _("Passwords")),
        ("websites", _("Websites")),
        ("about", _("About")),
    )
    groups = {
        "general": (_("Startup"), _("Downloads")),
        "appearance": (_("Pages"), _("Fonts")),
        "start": (_("New pages"),),
        "tabs": (_("Sidebar"), _("Toolbar"), _("Spaces")),
        "search": (_("Search"),),
        "privacy": (_("Tracking"), _("Stored data"), _("Help improve Eolie")),
        "passwords": (_("Passwords"),),
        "websites": (_("Pages"), _("For the curious")),
        "about": (_("About"),),
    }
    for oid in file_ids:
        count = ui.count('id="%s"' % oid)
        check(count == 1, "%s is in SettingsView.ui %d times" % (oid, count))
    cred = open(os.path.join(ROOT, "data", "DialogCredentials.ui")).read()
    for oid in ("listbox", "remove_button", "back_button", "search_button",
                "widget"):
        check('id="%s"' % oid in cred,
              "DialogCredentials.ui lost %s" % oid)
    schema = set(App().settings.props.settings_schema.list_keys())
    for banned in ("settings-category", "last-category", "settings-page",
                   "show-site-names"):
        check(banned not in schema, "settings grew a %s key" % banned)
    check("show-sidebar" in schema and "sidebar-position" in schema,
          "sidebar keys are gone")

    App().settings.reset("sidebar-position")
    App().settings.reset("show-sidebar")
    extra = None
    real_notice = update_check.notice
    try:
        view, root = _open_settings()
        check(hasattr(window().container, "set_sidebar_wide"),
              "Container.set_sidebar_wide is missing")
        pages = _settings_stack_pages(root)
        check(len(pages) == 9,
              "%d category pages in a Gtk.Stack, not 9" % len(pages))
        names = sorted(_stack_page_name(page) for page in pages)
        check(names == sorted(cid for cid, _title in categories),
              "category pages are %s" % names)
        boxes = [w for w in walk_widgets(root)
                 if isinstance(w, Gtk.ListBox) and
                 w.has_css_class("navigation-sidebar")]
        check(len(boxes) == 1, "%d category lists" % len(boxes))
        splits = [w for w in walk_widgets(root)
                  if isinstance(w, Adw.NavigationSplitView)]
        check(len(splits) == 1, "%d navigation split views" % len(splits))
        bins = [w for w in walk_widgets(root)
                if isinstance(w, Adw.BreakpointBin)]
        check(len(bins) == 1, "%d breakpoint bins" % len(bins))
        box, split, breakpoint_bin = boxes[0], splits[0], bins[0]
        # A just-opened page stays 0 px wide until the window is shown again.
        check(redraw(window()), "window did not come back to show settings")
        check(wait_for(lambda: window().get_width() > 700 and
                       breakpoint_bin.get_width() > 600 and
                       not split.get_collapsed(), 3),
              "settings started collapsed (window %s, bin %s, collapsed %s)" %
              (window().get_width(), breakpoint_bin.get_width(),
               split.get_collapsed()))

        def page_named(cid):
            return next(page for page in pages
                        if _stack_page_name(page) == cid)

        def show(cid, title):
            row = next(item for item in _rows(box) if item.get_name() == cid)
            box.emit("row-activated", row)
            stack = page_named("general").get_parent()

            def ready():
                child = stack.get_visible_child()
                return (child is not None and
                        _stack_page_name(child) == cid and
                        child.get_mapped() and
                        _category_heading(split) == title)
            check(wait_for(ready, 3),
                  "%s did not show (heading %r)" %
                  (cid, _category_heading(split)))
            check(any(isinstance(w, Gtk.Label) and w.get_text() == title
                      for w in walk_widgets(row)),
                  "category row %s is not labelled %s" % (cid, title))

        for cid, title in categories:
            show(cid, title)
            _shoot_themes(root, "settings-" + cid)
            page = page_named(cid)
            got = [w.get_title() for w in walk_widgets(page)
                   if isinstance(w, Adw.PreferencesGroup)]
            for title_wanted in groups[cid]:
                check(title_wanted in got,
                      "%s is missing the %s group (%s)" %
                      (cid, title_wanted, got))
        for cid, ids in placed.items():
            page = page_named(cid)
            for oid in ids:
                widgets = [w for w in walk_widgets(page)
                           if w.get_buildable_id() == oid]
                check(len(widgets) == 1,
                      "%s is not in %s (%d)" % (oid, cid, len(widgets)))
        phishing = next(w for w in walk_widgets(root)
                        if w.get_buildable_id() == "phishing-protection_row")
        group = phishing.get_ancestor(Adw.PreferencesGroup)
        check(group is not None and group.get_title() == _("Tracking"),
              "phishing is not under Tracking")
        titles = []
        for widget in walk_widgets(root):
            if isinstance(widget, (Adw.PreferencesRow, Adw.PreferencesGroup,
                                   Adw.PreferencesPage, Gtk.Label)):
                text = widget.get_title() if not isinstance(
                    widget, Gtk.Label) else widget.get_text()
                if text:
                    titles.append(text)
        check(not any(text == "Sync" or text.startswith("Sync ")
                      for text in titles),
              "a Sync row is shown")
        sidebar = next(w for w in walk_widgets(page_named("tabs"))
                       if isinstance(w, Gtk.Switch) and
                       w.get_name() == "show-sidebar")
        names_switch = next(w for w in walk_widgets(page_named("tabs"))
                            if isinstance(w, Gtk.Switch) and
                            w.get_name() == "show-site-names")
        check(sidebar.get_active() == App().settings.get_boolean(
            "show-sidebar"), "show the sidebar does not follow its setting")
        check(names_switch.get_active() is False,
              "show site names is on at the icon width")

        writes = []
        settings = App().settings
        real_value = settings.set_value

        def counting(key, variant):
            writes.append(key)
            return real_value(key, variant)
        settings.set_value = counting
        try:
            settings.set_value("sidebar-position", GLib.Variant("i", 220))
            check(wait_for(lambda: names_switch.get_active() and
                           window().container.get_position() == 220, 3),
                  "a wider sidebar did not turn on site names")
            check(writes == ["sidebar-position"],
                  "sidebar-position written %s" % writes)
            writes.clear()
            names_switch.set_active(False)
            check(wait_for(lambda: settings.get_int("sidebar-position") == 50
                           and window().container.get_position() == 50 and
                           not names_switch.get_active(), 3),
                  "site names off did not return the sidebar to 50")
            check(writes == ["sidebar-position"],
                  "turning site names off wrote %s" % writes)
        finally:
            del settings.set_value

        tabs = page_named("tabs")
        default_row = next(w for w in walk_widgets(tabs)
                           if isinstance(w, Adw.ActionRow) and
                           w.get_title() == _("Default"))
        default_row.emit("activated")
        dialog = wait_for(lambda: [w for w in _mapped_dialogs()
                                   if w.get_title() == _("Edit space")], 3)
        check(dialog, "a space row did not open Edit space")
        close_dialog(dialog[0])
        new_row = next(w for w in walk_widgets(tabs)
                       if isinstance(w, Adw.ActionRow) and
                       w.get_title() == _("New space…"))
        new_row.emit("activated")
        dialog = wait_for(lambda: [w for w in _mapped_dialogs()
                                   if w.get_title() == _("New space")], 3)
        check(dialog, "New space… did not open")
        close_dialog(dialog[0])
        check(window().space == "default",
              "opening New space switched the window")
        extra = App().spaces.add("Work", PALETTE[1])
        check(wait_for(lambda: any(
            isinstance(w, Adw.ActionRow) and w.get_title() == "Work"
            for w in walk_widgets(tabs)), 3),
              "a new space did not appear")
        App().spaces.remove(extra.id)
        extra = None
        check(wait_for(lambda: not any(
            isinstance(w, Adw.ActionRow) and w.get_title() == "Work"
            for w in walk_widgets(tabs)), 3),
              "a removed space stayed in the list")

        button = next(w for w in walk_widgets(page_named("passwords"))
                      if w.get_buildable_id() == "open-downloads_button3")
        button.emit("clicked")
        passwords = wait_for(lambda: [
            w for w in walk_widgets(root)
            if w.get_buildable_id() == "listbox" and w.get_mapped()], 5)
        check(passwords, "saved passwords did not open")
        totp = wait_for(lambda: [
            w for w in walk_widgets(root)
            if isinstance(w, Adw.PreferencesGroup) and w.get_mapped() and
            w.get_title() == _("2FA codes")], 3)
        check(totp, "saved passwords have no 2FA codes")
        back = [w for w in walk_widgets(root)
                if w.get_buildable_id() == "back_button" and w.get_mapped()]
        check(back, "passwords page has no back button")
        back[0].emit("clicked")
        check(wait_for(lambda: not back[0].get_mapped(), 5),
              "passwords back button did not return")

        show("about", _("About"))
        about = page_named("about")

        def about_row(title):
            return next(w for w in walk_widgets(about)
                        if isinstance(w, Adw.ActionRow) and
                        w.get_title() == title)
        version = about_row(_("Version"))
        check(version.get_subtitle() == App().version,
              "version says %r" % version.get_subtitle())
        check(not any(isinstance(w, Adw.ActionRow) and
                      "is available" in (w.get_title() or "")
                      for w in walk_widgets(about)),
              "an update notice with nothing to update")
        LAUNCHED.clear()
        about_row(_("Release notes")).emit("activated")
        check(wait_for(lambda: REVIVAL_URL + "/releases" in LAUNCHED, 3),
              "release notes opened %s" % LAUNCHED)
        LAUNCHED.clear()
        about_row(_("Report a problem")).emit("activated")
        check(wait_for(lambda: REVIVAL_URL + "/issues" in LAUNCHED, 3),
              "report a problem opened %s" % LAUNCHED)

        view.show_category("privacy")
        check(wait_for(lambda: page_named("privacy").get_mapped() and
                       _category_heading(split) == _("Privacy"), 3),
              "show_category('privacy') did not open Privacy")
        _leave_settings()
        view, root = _open_settings()
        pages = _settings_stack_pages(root)
        splits = [w for w in walk_widgets(root)
                  if isinstance(w, Adw.NavigationSplitView)]
        bins = [w for w in walk_widgets(root)
                if isinstance(w, Adw.BreakpointBin)]
        split, breakpoint_bin = splits[0], bins[0]
        boxes = [w for w in walk_widgets(root)
                 if isinstance(w, Gtk.ListBox) and
                 w.has_css_class("navigation-sidebar")]
        general = next(page for page in pages
                       if _stack_page_name(page) == "general")
        check(general.get_mapped() and
              _category_heading(split) == _("General"),
              "settings remembered the last category")

        # The page area, not the window: raise the sites column until the
        # settings bin is under 600 px. set_default_size on a window that
        # is already open does not resize it.
        target = max(50, window().get_width() - 480)
        window().container.set_position(target)
        check(redraw(window()), "window did not come back narrow")
        check(wait_for(lambda: breakpoint_bin.get_width() < 600 and
                       split.get_collapsed(), 3),
              "under 600 px the list stayed beside the page "
              "(bin %s, collapsed %s)" %
              (breakpoint_bin.get_width(), split.get_collapsed()))

        def back_buttons():
            content = split.get_content()
            if content is None:
                return []
            return [w for w in walk_widgets(content)
                    if isinstance(w, Gtk.Button) and w.get_mapped() and
                    w.get_icon_name() == "go-previous-symbolic"]
        check(split.get_show_content() and back_buttons(),
              "the narrow category page has no back button")
        back_buttons()[0].emit("clicked")
        sidebar_page = split.get_sidebar()
        check(wait_for(lambda: sidebar_page.get_mapped() and
                       not split.get_show_content() and
                       not split.get_content().get_mapped(), 3),
              "back did not show the category list on its own page")
        # The same row is still selected. A click has to open it again.
        again = next(item for item in _rows(boxes[0])
                     if item.get_name() == "general")
        boxes[0].emit("row-activated", again)
        check(wait_for(lambda: split.get_show_content() and
                       general.get_mapped() and back_buttons() and
                       _category_heading(split) == _("General"), 3),
              "choosing the selected category did not return to it")

        _leave_settings()
        # A disposed view must not follow a later space change.
        extra = App().spaces.add("After", PALETTE[3])
        App().spaces.remove(extra.id)
        extra = None

        update_check.notice = lambda current=None: (
            _("Version %s is available") % "9.9.9",
            REVIVAL_URL + "/releases/tag/v9.9.9")
        view, root = _open_settings()
        pages = _settings_stack_pages(root)
        about = next(page for page in pages
                     if _stack_page_name(page) == "about")
        splits = [w for w in walk_widgets(root)
                  if isinstance(w, Adw.NavigationSplitView)]
        boxes = [w for w in walk_widgets(root)
                 if isinstance(w, Gtk.ListBox) and
                 w.has_css_class("navigation-sidebar")]
        row = next(item for item in _rows(boxes[0])
                   if item.get_name() == "about")
        boxes[0].emit("row-activated", row)
        notice = _("Version %s is available") % "9.9.9"
        row = wait_for(lambda: [
            w for w in walk_widgets(about)
            if isinstance(w, Adw.ActionRow) and w.get_title() == notice], 3)
        check(row, "the update notice is missing")
        LAUNCHED.clear()
        row[0].emit("activated")
        check(wait_for(lambda: REVIVAL_URL + "/releases/tag/v9.9.9"
                       in LAUNCHED, 3),
              "the update notice opened %s" % LAUNCHED)
    finally:
        update_check.notice = real_notice
        try:
            del App().settings.set_value
        except Exception:
            pass
        if extra is not None and App().spaces.get(extra.id) is not None:
            App().spaces.remove(extra.id)
        for dialog in list(_mapped_dialogs()):
            if dialog.get_title() in (_("Edit space"), _("New space")):
                close_dialog(dialog)
        if getattr(window().container, "in_settings", False):
            _leave_settings()
        App().settings.reset("sidebar-position")
        App().settings.reset("show-sidebar")
        window().present()


def s_settings_live():
    # Two windows with settings open. The menu, F9 and the other window
    # move the switch once, in both, and a closed view does not write again.
    first = window()
    second = None
    settings = App().settings
    writes = []
    real_value = settings.set_value
    real_bool = settings.set_boolean

    def counting_value(key, variant):
        writes.append(key)
        return real_value(key, variant)

    def counting_bool(key, value):
        writes.append(key)
        return real_bool(key, value)

    def switch(view, name):
        found = [w for w in walk_widgets(view)
                 if isinstance(w, Gtk.Switch) and w.get_name() == name]
        check(len(found) == 1, "%s switch missing" % name)
        return found[0]

    def zoom(view):
        found = [w for w in walk_widgets(view)
                 if isinstance(w, Gtk.SpinButton) and
                 w.get_name() == "default-zoom-level"]
        check(len(found) == 1, "default zoom missing")
        return found[0]

    def once(key):
        check(writes.count(key) == 1,
              "%s was written %d times (%s)" % (key, writes.count(key),
                                                writes))

    try:
        for key in ("night-mode", "show-bookmarks-bar", "show-sidebar"):
            settings.reset(key)
        settings.reset("sidebar-position")
        settings.reset("default-zoom-level")
        first.present()
        first.lookup_action("shortcut").activate(
            GLib.Variant("s", "settings"))
        view1 = wait_for(lambda: _settings_view_of(first), 5)
        check(view1 is not None, "settings did not open")
        second = App().get_new_window()
        second.present()
        second.lookup_action("shortcut").activate(
            GLib.Variant("s", "settings"))
        view2 = wait_for(lambda: _settings_view_of(second), 5)
        check(view2 is not None, "the second window's settings did not open")
        # The menu builds these actions when it opens. A second menu
        # would add the same actions again.
        if App().lookup_action("night-mode") is None:
            from eolie.menu_application import ApplicationMenu
            ApplicationMenu(first)
        for name in ("night-mode", "show-bookmarks-bar", "show-sidebar",
                     "show-site-names"):
            switch(view1, name)
            switch(view2, name)
        settings.set_value = counting_value
        settings.set_boolean = counting_bool

        action = App().lookup_action("night-mode")
        wanted = not action.get_state().get_boolean()
        writes.clear()
        action.change_state(GLib.Variant.new_boolean(wanted))
        once("night-mode")
        check(switch(view1, "night-mode").get_active() is wanted and
              switch(view2, "night-mode").get_active() is wanted,
              "night mode did not follow the menu in both windows")

        wanted = not switch(view2, "show-bookmarks-bar").get_active()
        writes.clear()
        switch(view2, "show-bookmarks-bar").set_active(wanted)
        once("show-bookmarks-bar")
        check(switch(view1, "show-bookmarks-bar").get_active() is wanted,
              "the bookmarks toolbar did not follow the other window")

        action = App().lookup_action("sidebar")
        wanted = not action.get_state().get_boolean()
        writes.clear()
        action.change_state(GLib.Variant.new_boolean(wanted))
        once("show-sidebar")
        check(switch(view1, "show-sidebar").get_active() is wanted and
              switch(view2, "show-sidebar").get_active() is wanted,
              "the sidebar switch did not follow the menu")

        wanted = not settings.get_boolean("show-sidebar")
        writes.clear()
        first._Window__sidebar_keys.emit(
            "key-released", Gdk.KEY_F9, 0, 0)
        once("show-sidebar")
        check(settings.get_boolean("show-sidebar") is wanted and
              switch(view1, "show-sidebar").get_active() is wanted and
              switch(view2, "show-sidebar").get_active() is wanted,
              "F9 did not move the sidebar switch in both windows")

        spin = zoom(view2)
        target = 150 if int(spin.get_value()) != 150 else 125
        writes.clear()
        spin.set_value(target)
        once("default-zoom-level")
        check(int(zoom(view1).get_value()) == target and
              int(zoom(view2).get_value()) == target,
              "default zoom did not follow the other window")

        wanted = not settings.get_int("sidebar-position") > 60
        writes.clear()
        switch(view2, "show-site-names").set_active(wanted)
        once("sidebar-position")
        check(switch(view1, "show-site-names").get_active() is wanted and
              (settings.get_int("sidebar-position") > 60) is wanted,
              "site names did not follow the other window")

        first.container.leave_settings()
        check(wait_for(lambda: not first.container.in_settings, 3),
              "the first settings view stayed open")
        action = App().lookup_action("night-mode")
        wanted = not action.get_state().get_boolean()
        writes.clear()
        action.change_state(GLib.Variant.new_boolean(wanted))
        once("night-mode")
        check(switch(view2, "night-mode").get_active() is wanted,
              "the window that stayed open missed the change")
    finally:
        try:
            del settings.set_value
        except Exception:
            pass
        try:
            del settings.set_boolean
        except Exception:
            pass
        if second is not None:
            if getattr(second.container, "in_settings", False):
                second.container.leave_settings()
            second.destroy()
            wait_for(lambda: second not in App().get_windows(), 3)
        wins = App().get_windows()
        if wins:
            if getattr(wins[0].container, "in_settings", False):
                wins[0].container.leave_settings()
            wins[0].present()
        for key in ("night-mode", "show-bookmarks-bar", "show-sidebar",
                    "sidebar-position", "default-zoom-level"):
            App().settings.reset(key)
        for name, key in (("night-mode", "night-mode"),
                          ("bookmarks-bar", "show-bookmarks-bar"),
                          ("sidebar", "show-sidebar")):
            action = App().lookup_action(name)
            if action is not None:
                action.set_state(GLib.Variant.new_boolean(
                    App().settings.get_boolean(key)))


def s_settings_search():
    # The match itself, with no settings window. Every word has to match,
    # in any order, in the title, subtitle, group, category or extra words.
    # Capitals and accents do not count. A title match is listed first.
    from eolie.settings_search import SettingEntry, find_settings

    def entry(title, subtitle="", category="", group="", words="", key=""):
        return SettingEntry(title, subtitle, category, group, words, key)

    night = entry("Auto switch to night mode", "Follow system settings",
                  "Appearance", "Pages", "dark theme", "night-mode")
    zoom = entry("Default zoom level", "Zoom level for current screen",
                 "Appearance", "Pages", "bigger text size",
                 "default-zoom-level")
    start = entry("Start page", "", "Start page", "New pages",
                  "homepage new tab", "start-page")
    cookies = entry("Accept cookies", "", "Privacy", "Tracking",
                    "cookies", "cookie-storage")
    folder = entry("Folder", "", "General", "Downloads", "", "download-uri")
    accented = entry("Dossier", "", "Général", "Téléchargements",
                     "download folder", "download-uri")
    rows = [night, zoom, start, cookies, folder]

    check(find_settings(rows, "") == [], "empty text returned results")
    check(find_settings(rows, "   ") == [], "blank text returned results")
    check([item.key for item in find_settings(rows, "mode night")] ==
          ["night-mode"], "words out of order did not find night mode")
    check([item.key for item in find_settings(rows, "NIGHT")] ==
          ["night-mode"], "capitals hid night mode")
    check([item.key for item in find_settings(rows, "tab new")] ==
          ["start-page"], "extra words out of order did not find the start page")
    check([item.key for item in find_settings([accented], "telechargements")]
          == ["download-uri"], "accents in the group were not ignored")
    check([item.key for item in find_settings([accented], "TÉLÉCHARGEMENTS")]
          == ["download-uri"], "accents and capitals were not ignored")
    check([item.key for item in find_settings(rows, "dark")] == ["night-mode"],
          "an extra word did not match")
    check([item.key for item in find_settings(rows, "screen")] ==
          ["default-zoom-level"], "a subtitle did not match")
    check([item.key for item in find_settings([zoom], "pages")] ==
          ["default-zoom-level"], "a group did not match")
    check([item.key for item in find_settings([cookies], "privacy")] ==
          ["cookie-storage"], "a category did not match")
    check([item.key for item in find_settings([folder], "download folder")] ==
          ["download-uri"], "words spread across the title and the group")
    check(find_settings(rows, "night zoom") == [],
          "a word from another setting still matched")
    hidden = entry("Remember passwords", "", "Passwords", "Passwords", "",
                   "history-secret")
    check(find_settings([hidden], "history") == [],
          "the key was searched")
    # The title match is listed after the other row and must move first.
    other = entry("Something else", "", "Privacy", "Stored data",
                  "history", "other")
    titled = entry("History storage", "", "Privacy", "Stored data",
                   "", "history-storage")
    found = find_settings([other, titled], "history")
    check([item.key for item in found] == ["history-storage", "other"],
          "a title match did not come first (%s)" %
          [item.key for item in found])


def s_settings_search_page():
    # Typing in the settings search lists the rows, with their category.
    # A click, or arrow down and Enter, opens that category and marks the
    # row. The page behind is left alone. French text finds the same row.
    from gettext import gettext as _
    from eolie.spaces import PALETTE
    view = None
    extra = None
    added = None
    group = None
    try:
        check(load(BASE + "/index.html"), "index did not load")
        page = current()
        uri = page.get_uri()
        started = []

        def note(_webview, event):
            if event == WebKit.LoadEvent.STARTED:
                started.append(event)
        page.connect("load-changed", note)
        windows = set(App().get_windows())
        view, root = _open_settings()
        entry = view.search_entry
        check(entry is not None, "settings have no search")
        entry.grab_focus()
        check(wait_for(lambda: _holds_focus(entry), 2),
              "the search did not take the keyboard")

        def result_rows():
            boxes = [w for w in walk_widgets(view)
                     if isinstance(w, Gtk.ListBox) and w.get_mapped() and
                     w.has_css_class("settings-results")]
            if not boxes:
                return []
            found = []
            for row in _rows(boxes[0]):
                labels = [w.get_text() for w in walk_widgets(row)
                          if isinstance(w, Gtk.Label) and w.get_text()]
                found.append((row, labels))
            return found

        def nothing():
            return any(isinstance(w, Gtk.Label) and w.get_mapped() and
                       w.get_text() == _("Nothing found")
                       for w in walk_widgets(view))

        def titles():
            return [labels[0] for _row, labels in result_rows() if labels]

        # The list changes under the cursor. Typing has to keep going.
        entry.set_text("h")
        check(entry.get_text() == "h" and entry is view.search_entry,
              "the first letter did not stay in the field")
        check(_holds_focus(entry), "the field lost focus after one letter")
        check(wait_for(lambda: result_rows() and not nothing(), 2),
              "'h' did not list settings")
        entry.set_text(entry.get_text() + "istory")
        check(wait_for(lambda: sorted(titles()) == [
            "Clear personal data", "Navigation data"], 2),
              "'history' listed %s" % titles())
        for _row, labels in result_rows():
            check(any("Privacy" in text for text in labels),
                  "a history result has no category (%s)" % labels)
        check(entry.get_text() == "history" and _holds_focus(entry),
              "typing did not continue in the field")
        entry.set_text("zzz")
        check(wait_for(lambda: nothing() and not result_rows(), 2),
              "'zzz' did not say Nothing found")
        check(entry.get_text() == "zzz" and _holds_focus(entry),
              "Nothing found took the keyboard")
        entry.set_text("zzzx")
        check(entry.get_text() == "zzzx" and _holds_focus(entry),
              "typing stopped while Nothing found was up")

        def marked():
            return [w for w in walk_widgets(view)
                    if isinstance(w, Adw.ActionRow) and w.get_mapped() and
                    w.has_css_class("setting-found")]

        def in_view(row):
            scrolled = row.get_ancestor(Gtk.ScrolledWindow)
            if scrolled is None or not row.get_mapped():
                return False
            ok, rect = row.compute_bounds(scrolled)
            if not ok or rect.get_height() <= 0:
                return False
            return rect.get_y() < scrolled.get_height() and \
                rect.get_y() + rect.get_height() > 0

        def still_here():
            check(window().container.in_settings, "settings closed")
            check(current() is page and page.get_uri() == uri,
                  "the page behind moved (%s)" % page.get_uri())
            check(not started, "the page behind loaded again")
            check(set(App().get_windows()) == windows,
                  "a result opened a window")

        def opened(title):
            def ready():
                rows = marked()
                return len(rows) == 1 and rows[0].get_title() == title and \
                    in_view(rows[0]) and _category_heading(
                        next(w for w in walk_widgets(view)
                             if isinstance(w, Adw.NavigationSplitView))) == \
                    _("Privacy")
            check(wait_for(ready, 3),
                  "%s was not opened and marked (%s)" %
                  (title, [w.get_title() for w in marked()]))
            still_here()
            check(wait_for(lambda: not marked(), 3),
                  "the mark on %s stayed" % title)

        entry.set_text("history")
        check(wait_for(lambda: titles()[:1] == ["Navigation data"], 2),
              "history did not list Navigation data first (%s)" % titles())
        controller = key_controller(entry)
        check(controller is not None, "the search has no key controller")
        controller.emit("key-pressed", Gdk.KEY_Down, 0, 0)
        controller.emit("key-pressed", Gdk.KEY_Return, 0, 0)
        opened("Navigation data")

        entry.set_text("history")
        check(wait_for(lambda: any(
            labels and labels[0] == "Clear personal data"
            for _row, labels in result_rows()), 2),
              "history did not list Clear personal data again")
        clear = next(row for row, labels in result_rows()
                     if labels and labels[0] == "Clear personal data")
        clear.get_parent().emit("row-activated", clear)
        opened("Clear personal data")

        # A sub-page stays pushed while results cover it. Opening a result
        # shows that row. Escape clears the search and leaves the hidden
        # page where it was.
        sub = Adw.NavigationPage.new(Gtk.Label(label="Hidden sub"), "Hidden")
        view.push_subpage(sub)
        check(wait_for(lambda: sub.get_mapped(), 3),
              "the sub-page did not open")
        entry.set_text("history")
        check(wait_for(lambda: titles()[:1] == ["Navigation data"] and
                       not sub.get_mapped(), 2),
              "results did not cover the sub-page (%s)" % titles())
        nav_row = next(row for row, labels in result_rows()
                       if labels and labels[0] == "Navigation data")
        nav_row.get_parent().emit("row-activated", nav_row)
        opened("Navigation data")
        check(not sub.get_mapped(),
              "opening a result left the sub-page on top")

        view.push_subpage(sub)
        check(wait_for(lambda: sub.get_mapped(), 3),
              "the sub-page did not open again")
        entry.set_text("history")
        check(wait_for(lambda: result_rows() and not sub.get_mapped(), 2),
              "results did not cover the sub-page again")
        window()._Window__escape_keys.emit(
            "key-pressed", Gdk.KEY_Escape, 0, 0)
        check(wait_for(lambda: entry.get_text() == "" and sub.get_mapped() and
                       window().container.in_settings, 3),
              "Escape cleared nothing, or it closed the hidden page")
        check(not result_rows(), "Escape left the result list up")
        view.pop_subpage()
        check(wait_for(lambda: not sub.get_mapped(), 3),
              "the sub-page stayed after the search was cleared")

        # A row added to the built page is found, with no extra table entry.
        # A space name and the download path are contents, not settings.
        navigation = next(w for w in walk_widgets(view)
                          if isinstance(w, Adw.ActionRow) and
                          w.get_title() == _("Navigation data"))
        group = navigation.get_ancestor(Adw.PreferencesGroup)
        added = Adw.ActionRow()
        added.set_title("Cache size")
        group.add(added)
        entry.set_text("cache size")
        check(wait_for(lambda: titles() == ["Cache size"], 2),
              "a new row was not found (%s)" % titles())
        group.remove(added)
        added = None
        extra = App().spaces.add("Zephyrlogin", PALETTE[2])
        entry.set_text("Zephyrlogin")
        check(wait_for(lambda: nothing() and not result_rows(), 2),
              "a space name was listed as a setting")
        folder = next(w for w in walk_widgets(view)
                      if isinstance(w, Adw.ActionRow) and
                      w.get_title() == _("Folder"))
        subtitle = folder.get_subtitle() or ""
        check("/" in subtitle, "the download row's subtitle is not a path")
        # "Downloads" is the group name, and "home" is inside "homepage".
        # A directory in between is the path, which is not a setting.
        skip = {"home", "downloads", "tmp", "users", "var", "run"}
        parts = [piece for piece in subtitle.split("/")
                 if piece and piece.lower() not in skip]
        check(parts, "the download path has no private directory")
        entry.set_text(parts[0])
        check(wait_for(lambda: nothing() and not result_rows(), 2),
              "the download path was searched (%s)" % titles())

        _french_setting_search()
        still_here()
    finally:
        if added is not None and group is not None:
            group.remove(added)
        if extra is not None and App().spaces.get(extra.id) is not None:
            App().spaces.remove(extra.id)
        if getattr(window().container, "in_settings", False):
            _leave_settings()
        window().present()


def _french_setting_search():
    # French catalogs, the way s_translations loads them. A word that
    # exists only in the translation, with or without its accent, finds
    # the same navigation-data setting.
    import gettext
    import subprocess
    from eolie.translations import compile_catalogs
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dest = tempfile.mkdtemp()
    try:
        compile_catalogs(os.path.join(root, "po"), dest)
        catalog = gettext.translation("eolie", dest, languages=["fr"])
        french = catalog.gettext("Navigation data")
        check(french != "Navigation data" and "Donn" in french,
              "French catalog did not translate Navigation data (%s)" %
              french)
        from eolie.settings_search import SettingEntry, find_settings
        entry = SettingEntry(
            french, catalog.gettext("How much time we keep it?"),
            catalog.gettext("Privacy"), "Stored data",
            "history delete", "history-storage")
        for word in ("donnees", "DONNÉES"):
            found = find_settings([entry], word)
            check([item.key for item in found] == ["history-storage"],
                  "%s did not find the French navigation setting" % word)
        names = subprocess.run(["locale", "-a"], capture_output=True,
                               text=True).stdout.split()
        name = next((item for item in names
                     if item.lower() in ("fr_fr.utf8", "fr_fr.utf-8")), None)
        if name is None:
            return
        code = (
            "import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from eolie.translations import bind_translations\n"
            "bind_translations(sys.argv[2])\n"
            "import gi\n"
            "gi.require_version('Gtk', '4.0')\n"
            "gi.require_version('Adw', '1')\n"
            "from gi.repository import Gtk, Adw, GLib\n"
            "Adw.init()\n"
            "builder = Gtk.Builder()\n"
            "builder.add_from_file(sys.argv[1] + '/data/SettingsView.ui')\n"
            "stack = builder.get_object('settings_pages')\n"
            "win = Gtk.Window()\n"
            "win.set_child(stack)\n"
            "win.present()\n"
            "ctx = GLib.MainContext.default()\n"
            "for _i in range(30):\n"
            "    while ctx.pending():\n"
            "        ctx.iteration(False)\n"
            "from eolie.settings_view import collect_setting_entries\n"
            "from eolie.settings_search import find_settings\n"
            "entries = [item[0] for item in collect_setting_entries(stack)]\n"
            "for word in ('donnees', 'DONNÉES'):\n"
            "    for entry in find_settings(entries, word):\n"
            "        print('FOUND\\t%s\\t%s\\t%s\\t%s' % (\n"
            "            word, entry.key, entry.title, entry.category))\n"
            "win.close()\n")
        env = dict(os.environ, LC_ALL=name, LANGUAGE="fr", LANG=name)
        result = subprocess.run(
            [sys.executable, "-c", code, root, dest], env=env,
            capture_output=True, text=True, timeout=60)
        check(result.returncode == 0,
              "French settings did not build: %s" % result.stderr[-400:])
        lines = [line.split("\t") for line in result.stdout.splitlines()
                 if line.startswith("FOUND\t")]
        for word in ("donnees", "DONNÉES"):
            hits = [line for line in lines if line[1] == word]
            check(any(line[2] == "history-storage" and "Donn" in line[3]
                      for line in hits),
                  "%s on the French page found %s" % (word, hits))
    finally:
        import shutil
        shutil.rmtree(dest)


SCENARIOS = [s_startup, s_spaces_store, s_spaces_logins, s_spaces_old_session, s_spaces_restore, s_session_crash, s_spaces_switch, s_spaces_last_page, s_quit_question, s_space_card, s_spaces_ui, s_spaces_move_pin, s_load_page, s_newest_address_wins, s_no_busy_loops, s_favicon, s_tabs, s_sites_sidebar, s_hide_sidebar, s_sidebar_reorder, s_tab_mute_tearoff, s_sidebar_menu, s_sidebar_rows, s_sidebar_footer, s_sidebar_downloads, s_history_popover, s_new_tab_link, s_context_menu, s_security_icon, s_tls_certificate_info, s_accept_tls, s_accept_tls_one_certificate, s_accept_tls_not_by_page, s_accept_tls_after_another, s_internal_icon_builtin, s_page_clipboard, s_save_as_image, s_no_font_dpi, s_save_page, s_close_typing_page, s_page_not_responding, s_js_dialogs, s_user_agent, s_import_bookmarks, s_page_popover, s_back_forward, s_download, s_download_stays_closed,
             s_downloads_popover, s_redownload, s_private_download, s_download_no_folder, s_download_flatpak_folder, s_external_link, s_external_app, s_file_upload, s_spell_languages, s_bundled_dictionary, s_translations, s_history, s_populars, s_history_calendar, s_address_bar_typing, s_address_bar_click, s_address_bar_no_page, s_address_bar_enter, s_uribar_layout, s_link_label, s_address_bar_open_row, s_inline_completion, s_bookmarks, s_bookmark_star, s_bookmark_star_toolbar, s_bookmark_export, s_bookmark_xbel, s_bookmark_xbel_same_address, s_bookmark_xbel_limits, s_bookmark_library, s_bookmark_library_line, s_bookmark_library_edit, s_bookmark_library_menu, s_bookmark_toolbar_menu, s_bookmark_tags, s_bookmark_shortcuts, s_bookmark_folders_db, s_bookmark_folders, s_bookmark_drag, s_bookmark_import_tree, s_bookmark_toolbar, s_cookies,
             s_find_in_page, s_find_keys, s_overview_keys, s_reader_mode, s_night_mode, s_many_languages_page, s_night_mode_keeps_text, s_night_mode_shared_css, s_toolbar_menu, s_zoom, s_settings_in_page, s_settings_dialog,
             s_settings_fonts, s_settings_dropdowns, s_settings_subpages, s_settings_page, s_settings_categories, s_settings_live, s_settings_search, s_settings_search_page, s_telemetry, s_flatpak_spawn_retry, s_crash_report, s_crash_report_delivery, s_settings_choosers, s_user_script_header, s_user_scripts_run, s_user_scripts_values, s_user_scripts_page_world, s_user_scripts_private, s_user_scripts_old_setting, s_user_scripts_link, s_user_scripts_settings, s_user_scripts_menu, s_user_scripts_errors, s_search_engines, s_about, s_update_check, s_update_notice, s_donation, s_fullscreen, s_clear_data, s_content_blockers, s_old_phishing_list, s_phishing_builder, s_phishing_list, s_phishing_update, s_phishing_warning, s_phishing_setting,
             s_stats_ads, s_stats_popups, s_stats_scripts, s_stats_night, s_stats_session, s_session_history, s_stats_passwords, s_passwords_offer, s_passwords_right_site, s_passwords_fill, s_stats_suggestions, s_stats_spell, s_stats_spaces, s_totp_codes, s_totp_keyring, s_totp_field, s_totp_fill, s_totp_right_site, s_totp_list, s_totp_many, s_totp_add, s_totp_qr,
             s_copy_without_tracking, s_paste_links, s_escape_empty_tab]


# --- runner ------------------------------------------------------------------
RESULTS = []


def run_all(app):
    wanted = sys.argv[1:]
    # No animations: dialogs, popovers and pages open and close at once, so
    # scenarios race them less (dialog contents still map a little after
    # the dialog: wait for the button to be mapped before clicking)
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    for scenario in SCENARIOS:
        name = scenario.__name__[2:]
        if wanted and name != "startup" and \
                not any(name == w[1:] if w.startswith("=") else w in name
                        for w in wanted):
            continue
        seen = len(PROBLEMS)
        print("[exercise] -> %s" % name, flush=True)
        try:
            scenario()
            status = "PASS"
            detail = ""
        except Fail as e:
            status, detail = "FAIL", str(e)
        except Skip as e:
            status, detail = "SKIP", str(e)
        except Exception as e:
            status, detail = "ERROR", "%s: %s" % (type(e).__name__, e)
            traceback.print_exc()
        new = PROBLEMS[seen:]
        if status == "PASS" and new:
            status, detail = "WARN", "passed but logged: " + new[0]
        RESULTS.append((name, status, detail))
        print("[exercise] %-16s %s %s" % (name, status, detail), flush=True)
    app.quit()
    return False


def main():
    app = Application(run_local.VERSION + "+exercise", run_local.pkgdatadir,
                      "org.gnome.Eolie.Exercise")
    # The app HANDLES_COMMAND_LINE, so "activate" never fires: just queue
    # the scenarios on the main loop; s_startup waits for the window.
    GLib.timeout_add(500, run_all, app)
    app.run([sys.argv[0]])
    print("\n==== exercise summary (profile: %s) ====" % TMP)
    for name, status, detail in RESULTS:
        print("%-6s %-16s %s" % (status, name, detail))
    stray = [p for p in PROBLEMS]
    if stray:
        print("\nAll errors/exceptions seen (%d):" % len(stray))
        for p in dict.fromkeys(stray):
            print("  -", p)
    failed = any(s not in ("PASS", "SKIP") for _, s, _ in RESULTS) or stray
    write_summary(stray)
    sys.exit(1 if failed else 0)


def write_summary(stray):
    """
        Short Markdown report for GitHub's job page ($GITHUB_STEP_SUMMARY)
        or $EXERCISE_SUMMARY: counts, then only what did not pass
        @param stray as [str], errors/exceptions seen
    """
    path = os.environ.get("EXERCISE_SUMMARY") or \
        os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    counts = collections.Counter(s for _, s, _ in RESULTS)
    lines = ["### Feature scenarios: %s" % ", ".join(
        "%d %s" % (n, s) for s, n in sorted(counts.items())), ""]
    bad = [r for r in RESULTS if r[1] != "PASS"]
    if bad:
        lines += ["| Scenario | Result | Detail |", "|---|---|---|"]
        lines += ["| `%s` | %s | %s |" % (name, status,
                                           detail.replace("|", "\\|")[:300])
                  for name, status, detail in bad]
    if stray:
        lines += ["", "Errors and exceptions seen:", ""]
        lines += ["- `%s`" % p[:300] for p in dict.fromkeys(stray)]
    with open(path, "a") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
