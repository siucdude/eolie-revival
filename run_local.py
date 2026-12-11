#!/usr/bin/env python3

import sys
import os
import locale
import gettext

# Add current directory to sys.path to find 'eolie' module
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gi.repository import Gio, GLib

# Mock some Meson variables
pkgdatadir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
localedir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'subprojects/po')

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


def generate_about_ui():
    """ AboutDialog.ui is generated from AboutDialog.ui.in (git-ignored):
        meson does it when installing, do it here for source runs. """
    source = os.path.join(pkgdatadir, 'AboutDialog.ui.in')
    target = os.path.join(pkgdatadir, 'AboutDialog.ui')
    if os.path.exists(target) and \
            os.path.getmtime(target) >= os.path.getmtime(source):
        return
    with open(source) as f:
        content = f.read()
    content = content.replace('@REVISION@', 'local-dev').replace(
        '@PACKAGE_URL@', 'https://github.com/siucdude/eolie-revival')
    with open(target, 'w') as f:
        f.write(content)


compile_schemas()
generate_about_ui()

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
    
    try:
        gettext.bindtextdomain('eolie', localedir)
        gettext.textdomain('eolie')
    except Exception as e:
        print(f"Translation error: {e}")

    # We are NOT loading gresource. We patched the code to load from file.
    
    # app = Application(version, data_dir, app_id)
    app = Application("local-dev", pkgdatadir, "org.gnome.Eolie.Local")
    
    exit_status = app.run(sys.argv)
    sys.exit(exit_status)
