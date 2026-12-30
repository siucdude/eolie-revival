#!/usr/bin/env python3
"""
Find GTK3 leftovers in eolie/ that only fail at run time.

    python3 tools/gtk4_audit.py

1. Method calls (`.name(`) whose name exists in no class/interface of the
   libraries Eolie uses (GTK 4, Gdk 4, Adw 1, WebKit 6, Soup 3, ...) and is
   not defined anywhere in eolie/ or Python's stdlib types used here.
2. connect("signal") names that no GObject class in those libraries has.
3. Every data/*.ui file loaded with Gtk.Builder (GTK3 widgets/properties
   raise here).
4. Calls into APIs deprecated in GTK 4 (removed in GTK 5): every library
   function with that name is deprecated, or the class is.
5. Places that hide failures: hasattr() on library objects, bare
   `except:` and `except Exception: pass`.
10. Text fields that can never take the keyboard: a .ui container with
   can-focus=False (Glade's GTK3 default) blocks every child in GTK4.
Exit code 1 if 1-3 or 6-10 find anything.
"""
import ast
import os
import re
import sys

import gi
for ns, ver in [("Gtk", "4.0"), ("Gdk", "4.0"), ("Gsk", "4.0"),
                ("Adw", "1"), ("WebKit", "6.0"), ("Soup", "3.0"),
                ("Secret", "1"), ("Graphene", "1.0"),
                ("GdkPixbuf", "2.0"), ("Pango", "1.0"), ("PangoCairo", "1.0"),
                ("JavaScriptCore", "6.0")]:
    gi.require_version(ns, ver)
from gi.repository import (GLib, GObject, Gio, Gtk, Gdk, Gsk, Adw,  # noqa
                           WebKit, Soup, Secret, Graphene, GdkPixbuf, Pango,
                           PangoCairo, JavaScriptCore)
import cairo  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "eolie")
MODULES = [GLib, GObject, Gio, Gtk, Gdk, Gsk, Adw, WebKit, Soup, Secret,
           Graphene, GdkPixbuf, Pango, PangoCairo, JavaScriptCore]

# --- known names -------------------------------------------------------------
known = set()
gtypes = []
import importlib.util, logging as _logging, gi as _gi, unicodedata  # noqa
for mod in MODULES + [cairo, _logging, importlib.util, _gi, unicodedata]:
    known.update(dir(mod))      # constructors and module functions
for mod in MODULES:
    for name in dir(mod):
        try:
            obj = getattr(mod, name)
        except Exception:
            continue
        if isinstance(obj, type):
            known.update(dir(obj))
            # Newer PyGObject makes enums Python Enums, whose dir() hides
            # methods such as UserContentFilterError.quark()
            for klass in obj.__mro__:
                known.update(vars(klass))
            gtype = getattr(obj, "__gtype__", None)
            if gtype is not None and gtype.is_a(GObject.Object) or \
                    gtype is not None and gtype.is_interface():
                gtypes.append(gtype)
for obj in (cairo.Context, cairo.ImageSurface, cairo.Surface, cairo.Matrix,
            cairo.LinearGradient, cairo.RadialGradient):
    known.update(dir(obj))
for obj in (str, bytes, list, dict, set, tuple, int, float, object):
    known.update(dir(obj))

# Python stdlib/third-party objects used in eolie (sqlite, threads, json...)
import sqlite3, threading, json, re as _re, hashlib, urllib.parse, time  # noqa
import datetime, collections, pickle, io, os.path, itertools, functools  # noqa
import logging, socket, base64, http.client, ssl, queue, random, shutil  # noqa
import math  # noqa
for obj in (sqlite3.Connection, sqlite3.Cursor, threading.Thread,
            threading.Lock, threading.Event, _re.Pattern, _re.Match,
            hashlib.sha256(), urllib.parse.ParseResult, datetime.datetime,
            datetime.date, datetime.timedelta, collections.Counter,
            collections.OrderedDict, collections.deque, io.TextIOWrapper,
            io.BytesIO, logging.Logger, socket.socket, queue.Queue, threading,
            random.Random, json, os, os.path, time, shutil, base64, _re,
            pickle, itertools, functools, urllib.parse, math):
    known.update(dir(obj))

# Non-GObject libraries Eolie calls (formerly pyOpenSSL, ElementTree,
# BeautifulSoup, logging, gc, Unity launcher): not GTK, so not GTK3
# leftovers.
known.update({
    "load_certificate", "get_subject", "get_notAfter", "get_notBefore",
    "get_serial_number", "fromstring", "iter", "findAll", "find_all",
    "find_parent", "capture_event", "get_client", "setFormatter",
    "set_debug", "collect", "get_for_desktop_id", "raise_for_status", "json",
    "HTTPError", "check_session_status", "fetch_keys", "totp_verify",
    "get_identity_assertion", "encrypt", "decrypt"})

# Python standard library modules Eolie uses
import configparser as _cp, glob as _glob, platform as _platform, \
    shutil as _shutil, tempfile as _tempfile, gettext as _gettext, \
    locale as _locale, urllib.request as _request, uuid as _uuid  # noqa: E401
for _mod in (_cp, _cp.ConfigParser, _glob, _platform, _shutil, _tempfile,
             _gettext, _locale, _request, _uuid):
    known.update(dir(_mod))

# names defined in eolie itself (methods, functions, attributes)
sources = {}
for dirpath, _, files in os.walk(SRC):
    for f in files:
        if f.endswith(".py"):
            path = os.path.join(dirpath, f)
            with open(path) as fh:
                sources[path] = fh.read()
for path, text in sources.items():
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            known.add(node.name)
            # name-mangled private methods: __foo -> _Class__foo
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            known.add(node.attr)

# --- 1. unknown method calls -------------------------------------------------
problems = 0
print("== 1. method calls unknown to GTK4 & co. (likely GTK3) ==")
for path, text in sorted(sources.items()):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and \
                isinstance(node.func, ast.Attribute):
            name = node.func.attr
            if name.startswith("__") or name in known:
                continue
            print("%s:%d  .%s()" % (os.path.relpath(path, ROOT),
                                    node.lineno, name))
            problems += 1

# --- 2. unknown signals ------------------------------------------------------
print("\n== 2. connect() to signals no GTK4/WebKit6 class has ==")
signals = set()
for gtype in gtypes:
    try:
        if not gtype.is_interface():
            GObject.type_class_ref(gtype)   # signals exist once class inits
        signals.update(GObject.signal_list_names(gtype))
    except Exception:
        pass
eolie_signals = set()
for text in sources.values():
    eolie_signals.update(re.findall(r'["\']([a-z0-9-]+)["\']\s*:\s*\(', text))
for path, text in sorted(sources.items()):
    for m in re.finditer(r'\.connect(?:_after)?\(\s*["\']([a-z0-9:_-]+)["\']',
                         text):
        sig = m.group(1).replace("_", "-")   # GObject treats them alike
        base = sig.split("::")[0]
        if sig in signals or base in signals or sig in eolie_signals or \
                (base == "notify"):
            continue
        line = text.count("\n", 0, m.start()) + 1
        print("%s:%d  \"%s\"" % (os.path.relpath(path, ROOT), line, sig))
        problems += 1

# --- 3. ui files -------------------------------------------------------------
print("\n== 3. data/*.ui loaded with GTK4 Gtk.Builder ==")
os.environ.setdefault("GSETTINGS_BACKEND", "memory")
Adw.init()
# SitesManagerChild.ui names EolieSiteName. Defining that class registers
# the GType; Builder cannot load the file until the module is imported.
# This script lives in tools/, so the package root is not on sys.path.
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import eolie.sites_manager_child  # noqa: E402,F401
data = os.path.join(ROOT, "data")
for f in sorted(os.listdir(data)):
    if not f.endswith(".ui"):
        continue
    builder = Gtk.Builder()
    try:
        builder.add_from_file(os.path.join(data, f))
    except GLib.Error as e:
        print("data/%s  %s" % (f, e.message))
        problems += 1

# --- 4. deprecated -----------------------------------------------------------
print("\n== 4. deprecated in GTK 4 (works now, removed in GTK 5) ==")
by_name = {}
deprecated_classes = set()
for mod in (Gtk, Gdk, Gsk, Adw, WebKit):
    for cname in dir(mod):
        try:
            cls = getattr(mod, cname)
        except Exception:
            continue
        info = getattr(cls, "__info__", None)
        if not isinstance(cls, type) or info is None:
            continue
        if info.is_deprecated():
            deprecated_classes.add(cname)
        for method in getattr(info, "get_methods", lambda: [])():
            by_name.setdefault(method.get_name(), []).append(
                method.is_deprecated())
# Non-GTK libraries with the same method names (Gio.ActionMap.add_action,
# sqlite commit...) make a name not GTK-specific: count them as not deprecated
for mod in (GLib, GObject, Gio, Pango, GdkPixbuf, Soup, Secret, Graphene,
            JavaScriptCore):
    for cname in dir(mod):
        try:
            info = getattr(getattr(mod, cname), "__info__", None)
        except Exception:
            continue
        for method in getattr(info, "get_methods", lambda: [])():
            by_name.setdefault(method.get_name(), []).append(False)
for obj in (sqlite3.Connection, sqlite3.Cursor):
    for attr in dir(obj):
        by_name.setdefault(attr, []).append(False)
dep_counts = {}
for path, text in sorted(sources.items()):
    tree = ast.parse(text)
    # Gtk.StyleContext.add_provider_for_display() is the one non-deprecated
    # use of the (deprecated) class: not a leftover
    fine = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in (
                "add_provider_for_display", "remove_provider_for_display"):
            fine.add(id(node.value))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or id(node) in fine:
            continue
        name = node.attr
        value = node.value
        # Gtk.TreeView / Gtk.TreeView.new / Gtk.StyleContext...
        if isinstance(value, ast.Name) and value.id in ("Gtk", "Gdk") and \
                name in deprecated_classes:
            key = "%s.%s" % (value.id, name)
        elif name in by_name and all(by_name[name]) and \
                name not in ("show", "hide"):
            key = "." + name + "()"
        else:
            continue
        dep_counts.setdefault(key, []).append(
            "%s:%d" % (os.path.relpath(path, ROOT), node.lineno))
for f in sorted(os.listdir(os.path.join(ROOT, "data"))):
    if f.endswith(".ui"):
        with open(os.path.join(ROOT, "data", f)) as fh:
            ui = fh.read()
        for cname in re.findall(r'class="Gtk([A-Za-z]+)"', ui):
            if cname in deprecated_classes:
                dep_counts.setdefault("Gtk%s (.ui)" % cname, []).append(
                    "data/" + f)
for key, where in sorted(dep_counts.items(), key=lambda kv: -len(kv[1])):
    print("%4d  %-34s %s" % (len(where), key, " ".join(where[:3]) +
                             (" ..." if len(where) > 3 else "")))

# --- 5. hidden failures ------------------------------------------------------
print("\n== 5. code that can hide failures (review) ==")
counts = {"hasattr(": 0, "except:": 0, "except Exception": 0}
for path, text in sorted(sources.items()):
    for key in counts:
        counts[key] += text.count(key)
    for m in re.finditer(r"hasattr\([^)]*\)", text):
        line = text.count("\n", 0, m.start()) + 1
        print("%s:%d  %s" % (os.path.relpath(path, ROOT), line, m.group(0)))
print("totals: %s" % counts)
print("\nexcept handlers that only `pass` (errors vanish silently):")
for path, text in sorted(sources.items()):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ExceptHandler) and \
                all(isinstance(n, ast.Pass) for n in node.body):
            print("%s:%d" % (os.path.relpath(path, ROOT), node.lineno))

# --- 6. disconnected handlers -------------------------------------------------
print("\n== 6. event handlers never referenced (the port unhooked them) ==")
all_text = "\n".join(sources.values())
for path, text in sorted(sources.items()):
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.FunctionDef):
            continue
        name = node.name
        if not (name.startswith("_on_") or name.startswith("__on_")):
            continue
        # references: self.__on_x / self._on_x / "_on_x" (builder/getattr)
        refs = len(re.findall(r"\b%s\b" % re.escape(name), all_text))
        if refs <= 1:
            args = [a.arg for a in node.args.args]
            gtk3 = " (GTK3 event signature)" if "event" in args else ""
            print("%s:%d  %s(%s)%s" % (os.path.relpath(path, ROOT),
                                       node.lineno, name,
                                       ", ".join(args[1:]), gtk3))
            problems += 1

# --- 7. builder ids --------------------------------------------------------------
print("\n== 7. builder.get_object(\"id\") with no such id in the .ui it loads ==")
for path, text in sorted(sources.items()):
    uis = re.findall(r'/org/gnome/Eolie/([A-Za-z]+\.ui)', text)
    if not uis:
        continue
    ids = set()
    for ui in uis:
        ui_path = os.path.join(ROOT, "data", ui)
        if os.path.exists(ui_path):
            with open(ui_path) as fh:
                ids.update(re.findall(r'id="([^"]+)"', fh.read()))
    for m in re.finditer(r'get_object\(\s*["\']([^"\']+)["\']\s*\)', text):
        if m.group(1) not in ids:
            line = text.count("\n", 0, m.start()) + 1
            print("%s:%d  \"%s\" not in %s" % (os.path.relpath(path, ROOT),
                                             line, m.group(1), ", ".join(uis)))
            problems += 1

# --- 8. handler arity --------------------------------------------------------
print("\n== 8. handlers whose arguments do not match the GTK4 signal ==")
n_params = {}
for gtype in gtypes:
    try:
        for name in GObject.signal_list_names(gtype):
            q = GObject.signal_query(name, gtype)
            if q is not None:
                n_params.setdefault(name, set()).add(len(q.param_types))
    except Exception:
        pass
own_signals = set(eolie_signals)
for path, text in sorted(sources.items()):
    tree = ast.parse(text)
    defs = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            defs.setdefault(node.name, []).append(node)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and
                isinstance(node.func, ast.Attribute) and
                node.func.attr in ("connect", "connect_after") and
                len(node.args) >= 2 and
                isinstance(node.args[0], ast.Constant) and
                isinstance(node.args[0].value, str)):
            continue
        sig = node.args[0].value.replace("_", "-").split("::")[0]
        handler = node.args[1]
        if sig in own_signals or sig not in n_params or \
                len(n_params[sig]) != 1:
            continue
        if not (isinstance(handler, ast.Attribute) and
                isinstance(handler.value, ast.Name) and
                handler.value.id == "self"):
            continue
        name = handler.attr
        if name.startswith("__"):
            pass   # mangled privates are defined with the same name here
        candidates = defs.get(name, [])
        if len(candidates) != 1:
            continue
        fn = candidates[0]
        if fn.args.vararg is not None:
            continue
        given = 1 + list(n_params[sig])[0] + len(node.args) - 2
        params = [a.arg for a in fn.args.args][1:]      # minus self
        required = len(params) - len(fn.args.defaults)
        if not (required <= given <= len(params)):
            print("%s:%d  \"%s\" passes %d args, %s(%s) takes %s" % (
                os.path.relpath(path, ROOT), node.lineno, sig, given, name,
                ", ".join(params),
                required if required == len(params) else
                "%d-%d" % (required, len(params))))
            problems += 1

# --- 9. .ui files vs the GTK3 originals ----------------------------------------
# Compares with upstream's data/*.ui (skipped without the archive):
#  - translatable text the GTK3 file had and ours lost (the port dropped all
#    "title" properties: Settings, Shortcuts showed blank rows)
#  - widgets GTK3 started hidden (no "visible" = hidden in GTK3, shown in
#    GTK4) that now start shown, while the code shows them when needed
print("\n== 9. .ui files vs the GTK3 originals")
UPSTREAM_ZIP = os.environ.get("EOLIE_UPSTREAM_ZIP", os.path.expanduser(
    "~/code/eolie-archive/eolie-master.zip"))
if not os.path.exists(UPSTREAM_ZIP):
    print("skipped: no %s (set EOLIE_UPSTREAM_ZIP)" % UPSTREAM_ZIP)
else:
    import re
    import zipfile
    import xml.etree.ElementTree as ET
    # Rebuilt in code (Gio.Menu / Adw dialogs), or hidden widgets the
    # GTK4 code sets visibility for explicitly
    REBUILT = {"ToolbarMenu.ui", "ScriptsMenu.ui", "LanguagesMenu.ui",
               "QuitDialog.ui", "DialogModifyUA.ui",
               "DialogImportBookmarks.ui", "AboutDialog.ui"}
    SHOWN_IN_CODE = {"label", "combobox"}
    NOT_WIDGETS = ("Popover", "Window", "Dialog", "Adjustment", "Menu",
                   "ListStore", "SizeGroup", "EntryCompletion", "FileFilter",
                   "Image", "AtkObject")
    import glob
    import html
    PY_STRINGS = set()
    for py in glob.glob(os.path.join(ROOT, "eolie", "*.py")):
        PY_STRINGS |= set(re.findall(r'_\("([^"]+)"\)', open(py).read()))
    with zipfile.ZipFile(UPSTREAM_ZIP) as archive:
        for member in sorted(archive.namelist()):
            name = os.path.basename(member)
            if not re.match(r"[^/]+/data/[^/]+\.ui$", member) or \
                    name in REBUILT:
                continue
            ours = os.path.join(ROOT, "data", name)
            if not os.path.exists(ours):
                continue
            up_text = archive.read(member).decode()
            our_text = open(ours).read()
            # (text now set from Python counts: file dialog titles...)
            texts = {html.unescape(t) for t in
                     re.findall(r">([^<]+)<", our_text)} | PY_STRINGS
            for prop, text in re.findall(
                    r'<property name="([\w-]+)" translatable="yes"[^>]*>'
                    r'([^<]*)<', up_text):
                if text not in texts:
                    print("data/%s: lost %s %r" % (name, prop, text))
                    problems += 1
            up_root = ET.fromstring(up_text)
            ours_by_id = {o.get("id"): o for o in
                          ET.fromstring(our_text).iter("object")
                          if o.get("id")}
            tops = {id(o) for o in up_root.findall("object")}
            for obj in up_root.iter("object"):
                oid = obj.get("id")
                if id(obj) in tops or not oid or oid in SHOWN_IN_CODE or \
                        obj.get("class").endswith(NOT_WIDGETS):
                    continue
                vis = obj.find("property[@name='visible']")
                if vis is not None and vis.text.lower() not in \
                        ("false", "0", "no"):
                    continue
                now = ours_by_id.get(oid)
                if now is None:
                    continue
                vis = now.find("property[@name='visible']")
                if vis is None or vis.text.lower() not in ("false", "0",
                                                           "no"):
                    print("data/%s: %s starts shown (GTK3: hidden)" %
                          (name, oid))
                    problems += 1

# --- 10. text fields under can-focus=False -----------------------------------
# GTK3: can-focus=False on a container meant only that container. GTK4:
# neither it nor anything inside can take the keyboard. Glade set it on
# every container, so the bookmark editor's fields ignored typing.
print("\n== 10. text fields blocked by a can-focus=False container ==")
TEXT_INPUTS = (Gtk.Editable, Gtk.TextView)
for f in sorted(os.listdir(data)):
    if not f.endswith(".ui"):
        continue
    builder = Gtk.Builder()
    try:
        builder.add_from_file(os.path.join(data, f))
    except GLib.Error:
        continue   # reported in section 3
    for obj in builder.get_objects():
        # Gtk.Text sits inside each Gtk.Entry and is checked through it
        if not isinstance(obj, TEXT_INPUTS) or isinstance(obj, Gtk.Text):
            continue
        widget = obj
        while widget is not None:
            if not widget.get_can_focus():
                print("data/%s: %s %s is inside %s with can-focus=False" %
                      (f, type(obj).__name__, obj.get_buildable_id(),
                       widget.get_buildable_id() or type(widget).__name__))
                problems += 1
                break
            widget = widget.get_parent()

print("\n%d problem(s) in sections 1-3 and 6-10" % problems)
sys.exit(1 if problems else 0)
