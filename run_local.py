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

# Set XDG_DATA_DIRS for GSettings schemas
os.environ['XDG_DATA_DIRS'] = pkgdatadir + ':' + os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share')
os.environ['GSETTINGS_SCHEMA_DIR'] = os.path.join(pkgdatadir, 'glib-2.0', 'schemas')

from eolie.application import Application

def install_excepthook():
    """ Make sure we exit when an unhandled exception occurs. """
    from gi.repository import Gtk
    old_hook = sys.excepthook

    def new_hook(etype, evalue, etb):
        old_hook(etype, evalue, etb)
        while Gtk.main_level():
            Gtk.main_quit()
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
