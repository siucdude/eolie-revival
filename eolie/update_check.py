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

import json
import os
import re
import threading
from datetime import datetime, timezone
from gettext import gettext as _
from urllib import error, request

from gi.repository import GLib

from eolie.define import App, REVIVAL_URL
from eolie.logger import Logger


# Once a day, for a release build only. The exercise app never calls
# this URL. A failure is not shown. Nothing is downloaded or installed.
API_URL = ("https://api.github.com/repos/siucdude/eolie-revival/"
           "releases/latest")

# What the sidebar notice depends on
NOTICE_KEYS = ("update-check-version", "update-notice-closed")

_attempted = None


def parse_version(text):
    """
        X.Y.Z, or vX.Y.Z. A development suffix is not a release
        @param text as str
        @return (int, int, int) or None
    """
    if not isinstance(text, str):
        return None
    body = text[1:] if text.startswith("v") else text
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", body):
        return None
    return tuple(int(part) for part in body.split("."))


def utc_day():
    """
        Today's date in UTC
        @return str, YYYY-MM-DD
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def notice(current=None):
    """
        The About link when a newer release is known, else None
        @param current as str
        @return (str, str) or None
    """
    if store_updates():
        return None
    if current is None:
        app = App()
        current = "" if app is None else (app.version or "")
    current_version = parse_version(current)
    latest = parse_version(
        App().settings.get_string("update-check-version"))
    if (current_version is None or latest is None or
            latest <= current_version):
        return None
    version = "%d.%d.%d" % latest
    return (_("Version %s is available") % version,
            "%s/releases/tag/v%s" % (REVIVAL_URL, version))


def store_updates(environ=os.environ, info="/.flatpak-info"):
    """
        The Snap Store and Flathub update Eolie by themselves, and can get a
        version later than GitHub: say nothing about one people can't get yet.
        Flathub's builds are on the branch "stable". The Flatpak from GitHub
        and from packages.eolie.io is on "master".
        @param environ as {str: str}
        @param info as str
        @return bool
    """
    if environ.get("SNAP_NAME") == "eolie":
        return True
    try:
        with open(info) as f:
            return re.search(r"^branch=stable$", f.read(), re.M) is not None
    except OSError:
        return False


def sidebar_notice():
    """
        The notice, unless it was closed for this release
        @return (str, str) or None
    """
    settings = App().settings
    if (settings.get_string("update-notice-closed") ==
            settings.get_string("update-check-version")):
        return None
    return notice()


def close_sidebar_notice():
    """
        No notice in the sidebar until the next release
    """
    settings = App().settings
    settings.set_string("update-notice-closed",
                        settings.get_string("update-check-version"))


def check(get=None, today=None):
    """
        Ask once today. get() is the live request when omitted
        @param get as function or None
        @param today as str
        @return bool, a check was started or run
    """
    global _attempted
    live = get is None
    if live and not _live_allowed():
        return False
    # A development build does not ask. Tests pass get= and still run.
    if live and parse_version(App().version or "") is None:
        return False
    settings = App().settings
    if today is None:
        today = utc_day()
    if (settings.get_string("update-check-day") == today or
            _attempted == today):
        return False
    _attempted = today
    getter = get or _http_get

    def finish(result):
        if result is None:
            return False
        status, raw = result
        settings.set_string("update-check-day", today)
        if status == 200:
            version = _release_version(raw)
            if version is not None:
                settings.set_string("update-check-version", version)
        return False

    if live:
        def work():
            result = _safe_get(getter)

            def finish_later():
                finish(result)
                return False

            GLib.idle_add(finish_later)

        threading.Thread(target=work, daemon=True).start()
        return True
    finish(_safe_get(getter))
    return True


def start(window):
    """
        Check today, after the window exists
        @param window as Gtk.Window
    """
    if not _live_allowed():
        return
    if parse_version(App().version or "") is None:
        return
    # check() may return True, and idle_add would then repeat
    GLib.idle_add(lambda: check() and False)


def _is_exercise():
    """
        The test app must not contact GitHub
        @return bool
    """
    app = App()
    return app is not None and \
        app.get_application_id() == "org.gnome.Eolie.Exercise"


def _live_allowed():
    """
        A real check: not the exercise app
        @return bool
    """
    return not _is_exercise()


def _release_version(raw):
    """
        X.Y.Z from a latest-release document, or None
        @param raw as bytes
        @return str or None
    """
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, AttributeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("draft") or data.get("prerelease"):
        return None
    found = parse_version(data.get("tag_name"))
    if found is None:
        return None
    return "%d.%d.%d" % found


def _safe_get(get):
    """
        get(), or None. A failure is not shown to the person
        @return (int, bytes) or None
    """
    try:
        return get()
    except Exception as exc:
        Logger.info("UpdateCheck::check(): %s", exc)
        return None


class _NoRedirect(request.HTTPRedirectHandler):
    """
        A redirect is not an answer we trust
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_get():
    """
        GET the latest release. 10 second timeout
        @return (int, bytes)
    """
    opener = request.build_opener(_NoRedirect)
    req = request.Request(
        API_URL, method="GET",
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "Eolie"})
    try:
        with opener.open(req, timeout=10) as response:
            return response.status, response.read(65536)
    except error.HTTPError as err:
        return err.code, b""
