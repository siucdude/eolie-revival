#!/usr/bin/env python3
"""
Drive the real Eolie app through its features and report what breaks.

    python3 tools/exercise.py            # all scenarios
    python3 tools/exercise.py favicon    # only scenarios whose name contains "favicon"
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
import os
from urllib.parse import urlparse
import sys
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
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Adw, GObject, Graphene  # noqa: E402
LAUNCHED = []
Gtk.UriLauncher.launch = lambda self, parent, cancellable, callback, *a: \
    LAUNCHED.append(self.get_uri())

from eolie.application import Application  # noqa: E402
from eolie.define import App, LoadingType  # noqa: E402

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
        self.send_header("Set-Cookie", "exercise=1; Path=/; Max-Age=3600")
        super().end_headers()

    def log_message(self, *args):
        pass


build_site()
SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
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
    # load even started, and the late focus grab hit the next steps
    done = []
    webview = current()
    handler = webview.connect(
        "load-changed",
        lambda w, event: done.append(1)
        if event == WebKit.LoadEvent.FINISHED else None)
    window().container.load_uri(uri)
    ok = wait_for(lambda: done and current().get_uri() == uri, 15)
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


def check(cond, msg):
    if not cond:
        raise Fail(msg)


# --- scenarios ---------------------------------------------------------------
def shot(widget, name):
    """Save widget as PNG in $EXERCISE_SHOTS (for looking at layout)"""
    folder = os.environ.get("EXERCISE_SHOTS")
    if not folder or not widget.get_mapped():
        return None
    width, height = widget.get_width(), widget.get_height()
    snapshot = Gtk.Snapshot.new()
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, width, height)
    node = snapshot.to_node()
    if node is None:
        return None
    texture = widget.get_native().get_renderer().render_texture(node, None)
    path = os.path.join(folder, name + ".png")
    texture.save_to_png(path)
    return path


def s_uribar_layout():
    # A long address must not run under the bookmark/reader icons at the
    # end of the entry: GTK3 set padding from size-allocate; the port used
    # notify::width, which GTK4 widgets do not have, so it never ran.
    long = BASE + "/index.html?" + "q=" * 80
    load(long)
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    icons = uri_entry._UriEntry__icons
    wait_for(lambda: False, 0.5)
    shot(window().toolbar.headerbar, "uribar")
    text = [w for w in walk_widgets(entry) if isinstance(w, Gtk.Text)][0]
    # where the visible text area ends vs. where the icons start (entry
    # coordinates)
    ok, text_end = text.compute_point(entry, Graphene.Point().init(
        text.get_width(), 0))
    ok2, icons_start = icons.compute_point(entry, Graphene.Point().init(0, 0))
    check(ok and ok2, "could not map coordinates")
    check(text_end.x <= icons_start.x + 1,
          "address text area (ends at %d) runs under the icons (start at %d)"
          % (text_end.x, icons_start.x))
    # The page title shown in the bar starts where typed text starts, not
    # over the padlock (its margin was set in the entry's coordinates, but
    # it lives in the overlay, which starts 9 px further left)
    placeholder = uri_entry._UriEntry__placeholder
    text = [w for w in walk_widgets(entry) if isinstance(w, Gtk.Text)][0]
    ok, title_at = placeholder.compute_point(entry, Graphene.Point().init(0, 0))
    ok2, text_at = text.compute_point(entry, Graphene.Point().init(0, 0))
    check(ok and ok2 and abs(title_at.x - text_at.x) <= 1,
          "page title starts at x %d, typed text at %d (over the padlock)"
          % (title_at.x, text_at.x))


def close_dialog(dialog):
    """Close an Adw.Dialog and wait until it is gone: it gives keyboard
    focus back when its close animation ends, which must not land in the
    next scenario"""
    done = []
    dialog.connect("closed", lambda d: done.append(1))
    dialog.close()
    wait_for(lambda: done, 3)
    wait_for(lambda: False, 0.1)


def s_startup():
    check(wait_for(lambda: window() and current(), 20), "no window/webview")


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


def s_sidebar_reorder():
    # Drag a site in the sidebar above another (GTK3 drag_source_set and
    # drag-data-received were never ported; upstream also never handled
    # the "moved" signal). Drives the row's DragSource/DropTarget signals.
    from eolie.sites_manager_child import SitesManagerChild
    other = BASE.replace("127.0.0.1", "localhost") + "/page2.html"
    load(BASE + "/index.html")
    window().container.add_webview_for_uri(other, LoadingType.FOREGROUND)
    box = window().container.sites_manager._SitesManager__box

    def netlocs():
        rows, row = [], box.get_first_child()
        while row is not None:
            if isinstance(row, SitesManagerChild):
                rows.append(row)
            row = row.get_next_sibling()
        return rows
    check(wait_for(lambda: any(r.netloc.startswith("localhost")
                               for r in netlocs()), 10),
          "second site did not get a sidebar row")
    rows = netlocs()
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
    order = netlocs()
    check(order[0] is last and order[1] is first,
          "dropped row not moved above the target (order %s)" %
          [r.netloc for r in order])
    check(not first.has_css_class("drag-down"), "drop indicator left behind")
    check(window().container.sites_manager.sort[0] == last.netloc,
          "saved sort does not follow the new order")
    window().container.close_webview(current())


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
    # Open the downloads popover, start a download while it is open (GTK3
    # 'size-allocate' hookup crashed here), use "open download folder".
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(DOWNLOAD_DIR, None)))
    from eolie.popover_downloads import DownloadsPopover
    load(BASE + "/index.html")
    button = window().toolbar.end._ToolbarEnd__download_button
    button.set_active(True)
    popover = wait_for(lambda: [w for w in walk_widgets(button)
                                if isinstance(w, DownloadsPopover) and
                                w.get_mapped()], 5)
    check(popover, "downloads popover did not open (popovers: %s)" % [
        (type(w).__name__, w.get_mapped()) for w in walk_widgets(window())
        if isinstance(w, Gtk.Popover)])
    popover = popover[0]
    try:
        rows_before = len([w for w in walk_widgets(popover)
                           if isinstance(w, Gtk.ListBoxRow)])
        current().get_network_session().download_uri(BASE + "/file.bin")
        check(wait_for(lambda: len([w for w in walk_widgets(popover)
                                    if isinstance(w, Gtk.ListBoxRow)]) >
                       rows_before, 15),
              "running download not listed in the open popover")
        open_button = [w for w in walk_widgets(popover)
                       if isinstance(w, Gtk.Button) and
                       w.get_buildable_id() == "open_button"]
        check(open_button, "open-folder button missing")
        LAUNCHED.clear()
        open_button[0].emit("clicked")
        check(wait_for(lambda: any(u.rstrip("/").endswith("downloads")
                                   for u in LAUNCHED), 5),
              "open-folder button launched nothing (%s)" % LAUNCHED)
    finally:
        popover.popdown()
        button.set_active(False)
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
    # Ask WebKit again: the data itself must be gone, not just the rows
    manager = WebKit.NetworkSession.get_default().get_website_data_manager()
    fetched = []
    manager.fetch(WebKit.WebsiteDataTypes.ALL, None,
                  lambda m, r: fetched.append(m.fetch_finish(r)))
    check(wait_for(lambda: fetched, 10), "website data fetch never returned")
    left = [d.get_name() for d in fetched[0] if "127.0.0.1" in d.get_name()]
    check(not left, "data still stored after clear: %s" % left)


def s_content_blockers():
    names = ["block-ads", "block-phishing"]
    blockers = [App().get_content_blocker(n) for n in names]
    enabled = [b for b in blockers if b is not None and b.enabled]
    check(enabled, "no enabled content blockers found")
    # block-ads downloads EasyList (~9 MB) 20 s after startup, then compiles
    ok = wait_for(lambda: all(b.filter is not None for b in enabled), 150)
    missing = [b.name for b in enabled if b.filter is None]
    check(ok, "filters never compiled for: %s" % missing)


def s_no_busy_loops():
    load(BASE + "/page3.html")
    before = CALLBACK_RUNS.copy()
    wait_for(lambda: False, 2)
    delta = {k: v - before[k] for k, v in CALLBACK_RUNS.items()
             if v - before[k] > 0}
    if os.environ.get("EXERCISE_VERBOSE"):
        print("[exercise] callbacks during idle 2 s: %s" % delta, flush=True)
    busy = {k: v for k, v in delta.items() if v > 50}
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
    # A real click on the address bar must reach the entry. GTK3 let clicks
    # through the title/placeholder overlay (set_overlay_pass_through); the
    # GTK4 port dropped it, so clicking where the title shows hit a label
    # and the address bar could not be clicked into. Uses GTK's own picking,
    # as a pointer click does; the icons at the end must stay clickable.
    load(BASE + "/index.html")
    uri_entry = window().toolbar.title.entry
    entry = uri_entry.widget
    icons = uri_entry._UriEntry__icons
    wait_for(lambda: False, 0.3)
    width, height = entry.get_width(), entry.get_height()
    ok, icons_at = icons.compute_point(entry, Graphene.Point().init(0, 0))
    for fraction in (0.1, 0.3, 0.5):
        x = width * fraction
        if x >= icons_at.x:
            continue
        ok, point = entry.compute_point(window(), Graphene.Point().init(
            x, height / 2))
        picked = window().pick(point.x, point.y, Gtk.PickFlags.DEFAULT)
        check(picked is not None and (picked is entry or
                                      picked.is_ancestor(entry)),
              "a click at %d%% of the address bar hits %s, not the entry" %
              (fraction * 100, type(picked).__name__))
    buttons = [w for w in walk_widgets(icons)
               if isinstance(w, Gtk.Button) and w.get_mapped()]
    check(buttons, "no address bar icon shown")
    ok, point = buttons[0].compute_point(window(), Graphene.Point().init(
        buttons[0].get_width() / 2, buttons[0].get_height() / 2))
    picked = window().pick(point.x, point.y, Gtk.PickFlags.DEFAULT)
    check(picked is buttons[0] or picked.is_ancestor(buttons[0]),
          "address bar icon not clickable (hits %s)" % type(picked).__name__)
    # Letters typed must reach the text (key handler must not eat them)
    controller = [c for c in [entry.observe_controllers().get_item(i)
                              for i in range(entry.observe_controllers()
                                             .get_n_items())]
                  if isinstance(c, Gtk.EventControllerKey)][0]
    check(not controller.emit("key-pressed", Gdk.keyval_from_name("a"), 0,
                              0), "the address bar's key handler eats letters")
    # What a click does next: focus, then the press handler opens the
    # bookmarks popover; keyboard focus must stay in the entry
    popover = uri_entry.popover
    entry.grab_focus()
    uri_entry._UriEntry__on_entry_press(width / 2, height / 2, None)
    try:
        check(wait_for(lambda: popover.get_visible(), 5),
              "clicking the address bar did not open its popover")
        wait_for(lambda: False, 1)
        check(popover.get_visible(), "address bar popover closed by itself")
        focus = window().get_focus()
        check(focus is not None and focus.is_ancestor(entry),
              "after a click, keyboard focus is on %s, not the address bar"
              % type(focus).__name__)
    finally:
        popover.popdown()
        wait_for(lambda: False, 0.3)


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
    host = BASE.split("://")[1]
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
    load(BASE + "/index.html")
    LAUNCHED.clear()
    current()._WebViewMenuSignals__on_save_as_image_activate(None, None)
    shots = wait_for(lambda: [u for u in LAUNCHED
                              if "eolie-snapshot-" in (u or "")], 10)
    check(shots, "no snapshot image opened (launched %s)" % LAUNCHED)
    path = GLib.filename_from_uri(shots[0])[0]
    with open(path, "rb") as f:
        check(f.read(8) == b"\x89PNG\r\n\x1a\n", "snapshot is not a PNG")
    os.unlink(path)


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
        # Click the button, as the user does
        label = "_Cancel" if answer == "cancel" else "_Close"
        # wait until the user could see it (a click before does nothing)
        button = wait_for(lambda: [w for w in walk_widgets(dialogs[0])
                                   if isinstance(w, Gtk.Button) and
                                   w.get_label() == label and
                                   w.get_mapped()], 5)
        check(button, "dialog button %s never shown" % label)
        closed = []
        dialogs[0].connect("closed", lambda d: closed.append(1))
        button[0].emit("clicked")
        check(wait_for(lambda: closed, 3), "dialog did not close on %s" %
              label)
        if answer == "cancel":
            check(page in webviews(), "Cancel closed the page anyway")
    check(wait_for(lambda: page not in webviews(), 5),
          "confirmed close did not close the page")


def _js(script):
    out = []
    current().evaluate_javascript(
        script, -1, None, None, None,
        lambda w, r: out.append(w.evaluate_javascript_finish(r).to_string()))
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
    # choose the Firefox preset, save, and the page sees it after reload
    from eolie.dialog_modify_ua import ModifyUADialog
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
        want = ("Mozilla/5.0 (X11; Ubuntu; Linux x86_64) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/60.5 "
                "Eolie/%s Safari/605.1.15" % run_local.VERSION)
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
    # Clicking the address bar's security icon opens the TLS popover
    # (GTK3 handler signature took an extra event: TypeError on click).
    from eolie.popover_tls import TLSPopover
    load(BASE + "/index.html")
    entry = window().toolbar.title.entry.widget
    entry.emit("icon-release", Gtk.EntryIconPosition.PRIMARY)
    popover = wait_for(lambda: [w for w in walk_widgets(entry)
                                if isinstance(w, TLSPopover)], 5)
    check(popover, "security icon click opened no popover")
    popover[0].popdown()
    popover[0].unparent()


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
            "https://library.example/b"], 2),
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
        alert.emit("response", "delete")
        check(wait_for(lambda: App().bookmarks.get_exact_id(uri) is None, 3),
              "bookmark not deleted")
    finally:
        close_dialog(dialog.dialog)
        for row_id in (bookmark_id, taken_id):
            if App().bookmarks.get_uri(row_id):
                App().bookmarks.remove(row_id)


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
        check(editor[0]._folder_guids[
            editor[0].folder_dropdown.get_selected()] == "unfiled",
              "dropdown does not show Other Bookmarks")
        editor[0].folder_dropdown.set_selected(
            editor[0]._folder_guids.index("toolbar"))
        check(App().bookmarks.get_parent_guid(created) == "toolbar",
              "dropdown did not move the bookmark")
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
        alert[0].emit("response", "delete")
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


def s_settings_dialog():
    from eolie.dialog_settings import SettingsDialog
    dialog = SettingsDialog(window())
    dialog.show()
    wait_for(lambda: False, 1)
    dialog._SettingsDialog__settings_dialog.close()


def s_settings_fonts():
    # Font buttons (GTK4 FontDialogButton) save a family name and apply it
    # to open pages. GTK3 FontButton.get_font_name() is gone, and it gave
    # "Family Size", which WebKit cannot use as a family.
    from gi.repository import Pango
    from eolie.dialog_settings import SettingsDialog
    App().settings.set_value("use-system-fonts", GLib.Variant("b", False))
    App().settings.set_value("font-serif", GLib.Variant("s", "Sans"))
    dialog = SettingsDialog(window())
    dialog.show()
    wait_for(lambda: False, 0.5)
    root = dialog._SettingsDialog__settings_dialog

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
        root.close()
        wait_for(lambda: False, 0.5)


def s_settings_choosers():
    # Download folder and user script choosers (GTK3 FileChooserDialog ->
    # Gtk.FileDialog). The dialog is a desktop portal, so stubs pick for the
    # user; then the chosen user script must run on page load.
    from eolie.dialog_settings import SettingsDialog
    folder = os.path.join(TMP, "dl-choice")
    os.makedirs(folder, exist_ok=True)
    script = os.path.join(TMP, "user.js")
    with open(script, "w") as f:
        f.write("document.title = 'user script ran';")
    stubs = {}
    for name, path in (("select_folder", folder), ("open", script)):
        stubs[name] = getattr(Gtk.FileDialog, name)
        stubs[name + "_finish"] = getattr(Gtk.FileDialog, name + "_finish")

        def fake(dialog, parent, cancellable, callback, *args):
            GLib.idle_add(lambda: callback(dialog, None, *args) and False)
        setattr(Gtk.FileDialog, name, fake)
        setattr(Gtk.FileDialog, name + "_finish",
                lambda dialog, result, p=path: Gio.File.new_for_path(p))
    settings = SettingsDialog(window())
    root = settings._SettingsDialog__settings_dialog
    try:
        settings._on_download_chooser_clicked(None)
        settings._on_user_script_chooser_clicked(None)
        check(wait_for(lambda: App().settings.get_value(
            "download-uri").get_string().endswith("/dl-choice"), 5),
              "download folder not saved")
        check(wait_for(lambda: App().settings.get_value(
            "user-script-uri").get_string().endswith("/user.js"), 5),
              "user script not saved")
        script_row = settings._SettingsDialog__user_script_chooser_button\
            .get_ancestor(Adw.ActionRow)
        check(script_row.get_subtitle() == script,
              "user script row does not show the path")
        load(BASE + "/index.html")
        check(wait_for(lambda: current().get_title() == "user script ran",
                       5), "user script did not run (title %r)" %
              current().get_title())
    finally:
        for name, func in stubs.items():
            setattr(Gtk.FileDialog, name, func)
        App().settings.reset("user-script-uri")
        App().settings.reset("download-uri")
        root.close()
        wait_for(lambda: False, 0.5)


def s_search_engines():
    # Settings > search engines: a bang is saved when leaving the page
    # (GTK3 saved on "destroy", which GTK4 does not emit on removal), and a
    # bang another engine uses is refused (GTK3 key-press-event handler).
    import json
    from eolie.define import EOLIE_DATA_PATH
    from eolie.dialog_settings import SettingsDialog
    from eolie.dialog_search_engine import SearchEngineDialog
    path = os.path.join(EOLIE_DATA_PATH, "search_engines.json")
    settings = SettingsDialog(window())
    settings.show()
    wait_for(lambda: False, 0.5)
    root = settings._SettingsDialog__settings_dialog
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
        root.close()
        wait_for(lambda: False, 0.5)


def s_settings_dropdowns():
    # Start page / cookies / history drop downs (GTK3 ComboBoxText) show
    # and save the GSettings enums; "Custom" start page shows its entry
    from eolie.dialog_settings import SettingsDialog
    settings = SettingsDialog(window())
    root = settings._SettingsDialog__settings_dialog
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
        entry = settings._SettingsDialog__start_page_custom_entry
        widgets["start-page"].set_selected(4)
        check(entry.get_visible(), "custom start page entry not shown")
        widgets["start-page"].set_selected(0)
        check(not entry.get_visible(), "custom start page entry still shown")
    finally:
        for key in ("start-page", "history-storage"):
            App().settings.reset(key)
        root.close()
        wait_for(lambda: False, 0.3)


def s_settings_subpages():
    # Every Settings sub-page opens and its Back button returns (they used a
    # GTK3 Gtk.Stack that the libadwaita window does not have: crashed).
    from eolie.dialog_settings import SettingsDialog
    # A chosen download folder, as real users have, with a long path (a
    # cloud-synced folder): the button showed the whole path, could not
    # shrink, and squeezed the "Folder" title to one letter per line
    downloads = os.path.join(GLib.get_home_dir(), "CloudSync",
                             "a.rather.long.account.name@example.com",
                             "OneDrive", "Shared", "Downloads")
    App().settings.set_value("download-uri", GLib.Variant(
        "s", GLib.filename_to_uri(downloads, None)))
    settings = SettingsDialog(window())
    settings.show()
    wait_for(lambda: False, 0.5)
    root = settings._SettingsDialog__settings_dialog
    shot(root, "settings_general")
    try:
        button = settings._SettingsDialog__download_chooser_button
        row = button.get_ancestor(Adw.ActionRow)
        check(row and button.get_width() < 0.6 * row.get_width(),
              "download folder button takes %d of %d px of its row" %
              (button.get_width(), row.get_width() if row else 0))
        check(row.get_subtitle() == downloads,
              "Folder row does not show the full path as subtitle")
        # Click the buttons on the page (they were connected by guessed ids
        # that did not exist: the buttons did nothing)
        for method in ("Search engines", "Notifications",
                       "Navigation data", "Remember passwords"):
            rows = [w for w in walk_widgets(root)
                    if isinstance(w, Adw.ActionRow) and
                    w.get_title() == method]
            check(rows, "no %r row in Settings" % method)
            buttons = [w for w in walk_widgets(rows[0])
                       if isinstance(w, Gtk.Button) and
                       not isinstance(w, (Gtk.Switch, Gtk.ToggleButton)) and
                       w.get_buildable_id()]
            check(buttons, "%r row has no button" % method)
            buttons[0].emit("clicked")

            def back_buttons():
                return [w for w in walk_widgets(root)
                        if isinstance(w, Gtk.Button) and w.get_mapped() and
                        w.get_buildable_id() == "back_button"]
            back = wait_for(back_buttons, 5)
            check(back, "%s: no sub-page with a back button shown" % method)
            wait_for(lambda: False, 0.5)   # let the slide-in finish
            shot(root, "settings_" + method.replace(" ", "_").lower())
            # One back button (libadwaita adds its own to an AdwHeaderBar
            # in a sub-page; Eolie's does the saving) ...
            bars = [w for w in walk_widgets(root)
                    if isinstance(w, Adw.HeaderBar) and w.get_mapped() and
                    w.get_ancestor(Adw.NavigationPage) is not None]
            arrows = [w for bar in bars[-1:] for w in walk_widgets(bar)
                      if isinstance(w, Gtk.Button) and w.get_mapped() and
                      w.get_icon_name() == "go-previous-symbolic"]
            check(len(arrows) == 1, "%s: %d back buttons" %
                  (method, len(arrows)))
            # ... and the header spans the page: GTK4 grids without
            # <layout> rows put header, list and button side by side
            check(bars and bars[-1].get_width() > 0.8 * root.get_width(),
                  "%s: header bar squeezed (sub-page not stacked)" % method)
            back[0].emit("clicked")
            check(wait_for(lambda: not back[0].get_mapped(), 5),
                  "%s: back button did not return" % method)
    finally:
        root.close()
        wait_for(lambda: False, 0.5)


def s_settings_page():
    # Every section and row is labelled (the GTK4 .ui lost all titles) and
    # every switch shows its setting: GTK4 switches have "active" (knob)
    # and "state" (lit track); setting only state lit "off" switches
    from eolie.dialog_settings import SettingsDialog
    settings_on = ("open-downloads", "enable-suggestions", "remember-passwords")
    for key in settings_on:
        App().settings.set_value(key, GLib.Variant("b", True))
    App().settings.set_value("autoplay-videos", GLib.Variant("b", False))
    settings = SettingsDialog(window())
    settings.show()
    root = settings._SettingsDialog__settings_dialog
    try:
        wait_for(lambda: False, 0.5)
        pages = [w for w in walk_widgets(root)
                 if isinstance(w, Adw.PreferencesPage) and
                 isinstance(w.get_parent(), Adw.ViewStack)]
        # General, Web (the Firefox Sync page was removed)
        check(len(pages) == 2, "%d Settings pages, not 2" % len(pages))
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
                  and w.get_name() == "open-downloads"][0]
        switch.set_active(False)
        check(not App().settings.get_value("open-downloads").get_boolean(),
              "switching off did not save")
    finally:
        root.close()
        for key in settings_on:
            App().settings.reset(key)
        App().settings.reset("autoplay-videos")
        wait_for(lambda: False, 0.5)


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
              and "Excolo LLC" in about.get_comments(),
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
            ratio = bar_width(window().toolbar)
            check(ratio > 0.45, "maximized: address bar is %d%% of the "
                  "window" % (ratio * 100))
    finally:
        window().unmaximize()
        wait_for(lambda: not window().is_maximized(), 3)
    window().fullscreen()
    check(wait_for(lambda: window().is_fullscreen, 5), "no fullscreen")
    window()._Window__fullscreen_revealer.set_reveal_child(True)
    ratio = bar_width(window()._Window__fullscreen_toolbar)
    check(ratio > 0.45, "fullscreen: address bar is %d%% of the screen" %
          (ratio * 100))
    window().unfullscreen()
    check(wait_for(lambda: not window().is_fullscreen, 5),
          "did not leave fullscreen")


SCENARIOS = [s_startup, s_load_page, s_no_busy_loops, s_favicon, s_tabs, s_sites_sidebar, s_sidebar_reorder, s_new_tab_link, s_context_menu, s_security_icon, s_tls_certificate_info, s_save_as_image, s_save_page, s_close_typing_page, s_js_dialogs, s_user_agent, s_import_bookmarks, s_page_popover, s_back_forward, s_download,
             s_downloads_popover, s_redownload, s_private_download, s_external_link, s_file_upload, s_spell_languages, s_history, s_populars, s_history_calendar, s_address_bar_typing, s_address_bar_click, s_address_bar_enter, s_uribar_layout, s_address_bar_open_row, s_inline_completion, s_bookmarks, s_bookmark_export, s_bookmark_library, s_bookmark_library_edit, s_bookmark_tags, s_bookmark_shortcuts, s_bookmark_folders_db, s_bookmark_folders, s_bookmark_drag, s_bookmark_import_tree, s_cookies,
             s_find_in_page, s_find_keys, s_overview_keys, s_reader_mode, s_night_mode, s_toolbar_menu, s_settings_dialog,
             s_settings_fonts, s_settings_dropdowns, s_settings_subpages, s_settings_page, s_settings_choosers, s_search_engines, s_about, s_donation, s_fullscreen, s_clear_data, s_content_blockers]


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
                not any(w in name for w in wanted):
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
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
