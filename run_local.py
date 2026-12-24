#!/usr/bin/env python3

import sys
import os

# Add current directory to sys.path to find 'eolie' module
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gi.repository import Gio, GLib

# Mock some Meson variables
pkgdatadir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
# The version meson installs with (user agent "Eolie/<version>")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       'meson.build')) as _meson:
    VERSION = __import__('re').search(r"version: '([^']+)'",
                                      _meson.read()).group(1)
_ROOT = os.path.dirname(os.path.abspath(__file__))

# Development profile: ~/.local/share/eolie-dev (history, bookmarks, cookies)
# and, via the app id, WebKit data in ~/.local/share/org.gnome.Eolie.Local.
# The installed app keeps ~/.local/share/eolie. setdefault: tools/exercise.py
# sets its own throwaway dirs first.
os.environ.setdefault('EOLIE_PROFILE', 'eolie-dev')

# Set XDG_DATA_DIRS for GSettings schemas
os.environ['XDG_DATA_DIRS'] = pkgdatadir + ':' + os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share')
os.environ['GSETTINGS_SCHEMA_DIR'] = os.path.join(pkgdatadir, 'glib-2.0', 'schemas')


def compile_schemas():
    """ gschemas.compiled is git-ignored: build it on fresh clones and
        rebuild it whenever a .gschema.xml is newer than it. """
    import glob
    import subprocess
    schema_dir = os.environ['GSETTINGS_SCHEMA_DIR']
    compiled = os.path.join(schema_dir, 'gschemas.compiled')
    sources = glob.glob(os.path.join(schema_dir, '*.gschema.xml'))
    if not os.path.exists(compiled) or any(
            os.path.getmtime(s) > os.path.getmtime(compiled) for s in sources):
        subprocess.run(['glib-compile-schemas', schema_dir], check=True)


compile_schemas()

try:
    from eolie.translations import bind_translations, compile_catalogs
    localedir = os.path.join(_ROOT, "po", "locale")
    compile_catalogs(os.path.join(_ROOT, "po"), localedir)
    # Before the application's modules: some translate text when imported
    bind_translations(localedir)
except Exception as e:
    print(f"Translation error: {e}")

from eolie.application import Application

def install_excepthook():
    """ Make sure we exit when an unhandled exception occurs. """
    from gi.repository import Gtk
    old_hook = sys.excepthook

    def new_hook(etype, evalue, etb):
        old_hook(etype, evalue, etb)
        sys.exit()
    sys.excepthook = new_hook

if __name__ == "__main__":
    install_excepthook()

    # We are NOT loading gresource. We patched the code to load from file.
    
    # app = Application(version, data_dir, app_id)
    app = Application(VERSION + "+local-dev", pkgdatadir,
                      "org.gnome.Eolie.Local")
    
    exit_status = app.run(sys.argv)
    sys.exit(exit_status)
