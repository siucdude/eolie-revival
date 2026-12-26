"""
Runs inside the snap's sandbox, started by check.sh. Each step is a new
process, like closing Eolie and opening it again.
"""
import sys

import gi
gi.require_version("Gst", "1.0")
gi.require_version("Secret", "1")
from gi.repository import Gio, GLib, Gst  # noqa: E402

SITE = "http://eolie-check.invalid"
loop = GLib.MainLoop()
failed = []


def later(ms, function):
    GLib.timeout_add(ms, lambda: function() and False)


def check(what, good):
    print("%s %s" % ("ok    " if good else "FAILED", what), flush=True)
    if not good:
        failed.append(what)


def passwords():
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    from eolie.helper_passwords import PasswordsHelper
    return PasswordsHelper()


# A place of its own: Eolie's settings are not touched
settings = Gio.Settings.new_with_path(
    "org.gnome.desktop.app-folders.folder", "/org/gnome/eolie-check/")
step = sys.argv[1]
if step == "write":
    settings.set_string("name", "kept")
    passwords().store("", "", "password", "kept", SITE, SITE, "eolie-check")
    later(2000, loop.quit)
    loop.run()
    Gio.Settings.sync()
elif step == "read":
    check("settings are kept", settings.get_string("name") == "kept")
    settings.reset("name")
    found = []
    helper = passwords()
    helper.get(SITE, "", "password",
               lambda attributes, password, *args: found.append(password))
    later(1500, lambda: helper.clear("eolie-check"))
    later(2500, loop.quit)
    loop.run()
    Gio.Settings.sync()
    check("passwords are kept", found == ["kept"])
    Gst.init(None)
    for name in ("avdec_h264", "avdec_aac", "vp9dec", "opusdec",
                 "h264parse", "vp9parse", "opusparse", "pulsesink"):
        check("video and sound: " + name,
              Gst.ElementFactory.find(name) is not None)
sys.exit(1 if failed else 0)
