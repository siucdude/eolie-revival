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

from eolie.define import App
from eolie.logger import Logger


# Contract: ~/code/builer/eolie/docs/TELEMETRY-CONTRACT.md (2026-12-20).
# Nothing is sent until the person turns statistics on. The exercise app
# never asks and never sends.
PING_URL = "https://stats.eolie.io/v1/ping"
DSN = "https://a786b22e504943ffad718a18cd8e6341@errors.eolie.io/1"
HELP_TEXT = (
    "Help improve Eolie. Once a day, Eolie sends its version, your Linux "
    "distribution and desktop, the GTK and WebKitGTK versions, and which "
    "main features are switched on. If Eolie hits an error, it sends what "
    "went wrong and where in Eolie's code. Never sent: the pages you visit, "
    "page titles, searches, or any ID. Your IP address is never stored. "
    "Off until you turn it on.")

# (ping name, org.gnome.Eolie key). "spaces" is not a setting.
_FLAGS = (
    ("block_ads", "block-ads"),
    ("block_popups", "block-popups"),
    ("block_phishing", "block-phishing"),
    ("block_scripts", "block-scripts"),
    ("night_mode", "night-mode"),
    ("remember_session", "remember-session"),
    ("remember_passwords", "remember-passwords"),
    ("suggestions", "enable-suggestions"),
    ("spell_check", "enable-spell-check"),
)
_VERSION = re.compile(
    r"^\d{1,3}\.\d{1,3}\.\d{1,3}(?:\+[0-9A-Za-z.\-]{1,40})?$")
_HOME = re.compile(r"/(?:var/)?home/[^/\s'\"]+|/root(?=/)")
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*:(?://|[^\s'\"]*@)[^\s'\"]*")

_reports = False
_sentry_ready = False
_dialog = None
_connected = False
_attempted = None


def scrub(value):
    """
        Home directories become ~ and URLs become <url>
        @param value as str
        @return str, or value when it is not a str
    """
    if not isinstance(value, str):
        return value
    return _URL.sub("<url>", _HOME.sub("~", value))


def scrub_event(event, hint):
    """
        Drop everything the contract says Bugsink must not store
        @param event as dict
        @param hint as dict
        @return dict
    """
    for key in ("server_name", "user", "request", "breadcrumbs", "modules"):
        event.pop(key, None)
    (event.get("extra") or {}).pop("sys.argv", None)
    if "logentry" in event:
        event["logentry"] = {
            key: scrub(val) for key, val in event["logentry"].items()
            if key in ("message", "formatted")}
    if "message" in event:
        event["message"] = scrub(event["message"])
    for exc in (event.get("exception") or {}).get("values", []):
        exc["value"] = scrub(exc.get("value"))
        for frame in (exc.get("stacktrace") or {}).get("frames", []):
            frame.pop("vars", None)
            for key in ("abs_path", "filename", "module", "context_line"):
                if frame.get(key):
                    frame[key] = scrub(frame[key])
            for key in ("pre_context", "post_context"):
                if frame.get(key):
                    frame[key] = [scrub(line) for line in frame[key]]
    return event


def crash_options(version, sdk_major):
    """
        sentry-sdk.init keyword arguments from the contract
        @param version as str
        @param sdk_major as int
        @return dict
    """
    options = {
        "dsn": DSN,
        "release": "eolie@%s" % version,
        "environment": "production",
        "server_name": "",
        "max_breadcrumbs": 0,
        "before_breadcrumb": lambda crumb, hint: None,
        "before_send": _before_send,
    }
    # 3.x removed send_default_pii. Both still need before_send: the SDK's
    # defaults stored the computer name, home paths, URLs and page titles.
    if int(sdk_major) >= 3:
        options["data_collection"] = {
            "user_info": False, "stack_frame_variables": False}
    else:
        options["send_default_pii"] = False
        options["include_local_variables"] = False
    return options


def parse_os_release(text):
    """
        ID= value from an os-release file, or "unknown"
        @param text as str
        @return str
    """
    for line in (text or "").splitlines():
        if not line.startswith("ID="):
            continue
        value = line[3:].strip().strip('"').strip("'")
        if re.fullmatch(r"[A-Za-z0-9._-]{1,32}", value):
            return value
        return "unknown"
    return "unknown"


def distro_id():
    """
        Distribution id. Inside Flatpak this is the host, not the runtime
        @return str
    """
    if os.path.exists("/.flatpak-info"):
        path = "/run/host/os-release"
    else:
        path = "/etc/os-release"
    try:
        with open(path, encoding="utf-8") as handle:
            return parse_os_release(handle.read())
    except OSError:
        return "unknown"


def desktop_name(raw=None):
    """
        XDG_CURRENT_DESKTOP, or "unknown" when it is missing or not allowed
        @param raw as str or None
        @return str
    """
    if raw is None:
        raw = os.environ.get("XDG_CURRENT_DESKTOP") or ""
    if re.fullmatch(r"[A-Za-z0-9:._-]{1,64}", raw):
        return raw
    return "unknown"


def normalize_version(version):
    """
        Version string the server accepts, or None
        @param version as str
        @return str or None
    """
    version = version or ""
    if _VERSION.fullmatch(version):
        return version
    match = re.match(r"^(\d{1,3}\.\d{1,3}\.\d{1,3})", version)
    if match is None:
        return None
    suffix = version[match.end():]
    if suffix.startswith("+"):
        cleaned = re.sub(r"[^0-9A-Za-z.\-]", "", suffix[1:])[:40]
        if cleaned and _VERSION.fullmatch(match.group(1) + "+" + cleaned):
            return match.group(1) + "+" + cleaned
    return match.group(1)


def feature_flags():
    """
        On/off flags from the contract, plus spaces when more than one exists
        @return dict
    """
    settings = App().settings
    flags = {name: bool(settings.get_boolean(key)) for name, key in _FLAGS}
    try:
        flags["spaces"] = len(App().spaces.spaces) > 1
    except AttributeError:
        flags["spaces"] = False
    return flags


def utc_day():
    """
        Today's date in UTC
        @return str, YYYY-MM-DD
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def payload(today=None):
    """
        The daily ping object, or None when the version cannot be sent
        @param today as str
        @return dict or None
    """
    version = normalize_version(App().version)
    if version is None:
        return None
    if today is None:
        today = utc_day()
    month = App().settings.get_string("telemetry-ping-month")
    from gi.repository import Gtk, WebKit
    return {
        "schema": 1,
        "version": version,
        "distro": distro_id(),
        "desktop": desktop_name(),
        "gtk": "%d.%d.%d" % (Gtk.get_major_version(),
                             Gtk.get_minor_version(),
                             Gtk.get_micro_version()),
        "webkit": "%d.%d.%d" % (WebKit.get_major_version(),
                                WebKit.get_minor_version(),
                                WebKit.get_micro_version()),
        "first_this_month": (not month) or month != today[:7],
        "features": feature_flags(),
    }


def start(window):
    """
        Ask once, or report today if statistics are already on
        @param window as Gtk.Window
    """
    global _connected
    settings = App().settings
    if not _connected:
        settings.connect("changed::telemetry", _on_telemetry_changed)
        _connected = True
    if _is_exercise():
        return
    if not settings.get_boolean("telemetry-asked"):
        GLib.idle_add(lambda: ask(window) and False)
        return
    if settings.get_boolean("telemetry"):
        enable_reports()
        ping()


def ask(window):
    """
        The first-start question. No means off, and it is not asked again
        @param window as Gtk.Window
        @return Adw.AlertDialog or None
    """
    global _dialog
    if _dialog is not None or App().settings.get_boolean("telemetry-asked"):
        return _dialog
    from gi.repository import Adw
    dialog = Adw.AlertDialog.new(_("Help improve Eolie"), _(HELP_TEXT))
    dialog.add_response("off", _("_No thanks"))
    dialog.add_response("on", _("_Turn on"))
    dialog.set_response_appearance("on", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("off")
    dialog.set_close_response("off")
    dialog.connect("response", _on_ask_response)
    _dialog = dialog
    dialog.present(window)
    return dialog


def enable_reports():
    """
        Start crash reports. Missing sentry-sdk leaves them off
    """
    global _reports, _sentry_ready
    if _is_exercise():
        return
    _reports = True
    if _sentry_ready:
        return
    try:
        import sentry_sdk
    except ImportError:
        Logger.info(
            "Telemetry: python3-sentry-sdk is not installed, "
            "crash reports stay off")
        return
    options = crash_options(
        App().version, sentry_sdk.VERSION.split(".")[0])
    # Logger.error lines carry page addresses. They must not become events.
    # The contract still scrubs anything that does get through.
    try:
        from sentry_sdk.integrations.logging import LoggingIntegration
        options["integrations"] = [
            LoggingIntegration(event_level=None, level=None)]
    except ImportError:
        pass
    try:
        sentry_sdk.init(**options)
    except Exception as exc:
        Logger.info("Telemetry::enable_reports(): %s", exc)
        return
    _sentry_ready = True


def disable_reports():
    """
        Stop sending crash reports. Already-installed hooks drop them
    """
    global _reports
    _reports = False


def ping(post=None, today=None):
    """
        Send today's ping, at most once. post(bytes) -> HTTP status, for tests.
        A live ping does not run in the exercise app. Any HTTP answer other
        than 200 is not retried today. No answer (the connection failed) is
        not retried in this run; a later start may try again. The month is
        stored only after 200
        @param post as function or None
        @param today as str or None
        @return bool, True when a ping was handed to post
    """
    global _attempted
    live = post is None
    if live and not _live_allowed():
        return False
    settings = App().settings
    if not settings.get_boolean("telemetry"):
        return False
    if today is None:
        today = utc_day()
    if settings.get_string("telemetry-ping-day") == today or \
            _attempted == today:
        return False
    body = _body(today)
    if body is None:
        return False
    # Block a second attempt in this run before the answer comes back.
    _attempted = today
    sender = post or _http_post

    def finish(status):
        # None: no HTTP answer. Leave the day empty so a later start can try.
        if status is None:
            return False
        settings.set_string("telemetry-ping-day", today)
        if status == 200:
            settings.set_string("telemetry-ping-month", today[:7])
        return False

    if live:
        def work():
            status = _safe_post(sender, body)

            def finish_later():
                finish(status)
                return False
            GLib.idle_add(finish_later)
        threading.Thread(target=work, daemon=True).start()
        return True
    finish(_safe_post(sender, body))
    return True


#######################
# PRIVATE             #
#######################
def _is_exercise():
    """
        The test app must not ask and must not contact the servers
        @return bool
    """
    app = App()
    return app is not None and \
        app.get_application_id() == "org.gnome.Eolie.Exercise"


def _live_allowed():
    """
        A real ping: statistics on, and not the exercise app
        @return bool
    """
    return not _is_exercise() and App().settings.get_boolean("telemetry")


def _before_send(event, hint):
    """
        sentry-sdk hook. None drops the event
        @return dict or None
    """
    if not _reports:
        return None
    return scrub_event(event, hint)


def _on_telemetry_changed(settings, key):
    """
        The Settings switch. Using it counts as an answer, so the question
        does not show later and turn the switch back off
        @param settings as Gio.Settings
        @param key as str
    """
    if _is_exercise():
        return
    if not settings.get_boolean("telemetry-asked"):
        settings.set_boolean("telemetry-asked", True)
    if settings.get_boolean("telemetry"):
        enable_reports()
        ping()
    else:
        disable_reports()


def _on_ask_response(dialog, response):
    """
        Remember the answer. Turning it on starts reports from the setting
        @param dialog as Adw.AlertDialog
        @param response as str
    """
    global _dialog
    if dialog is not _dialog:
        return
    _dialog = None
    settings = App().settings
    settings.set_boolean("telemetry-asked", True)
    settings.set_boolean("telemetry", response == "on")


def _body(today):
    """
        JSON bytes, or None when they would be refused
        @param today as str
        @return bytes or None
    """
    data = payload(today)
    if data is None:
        Logger.info("Telemetry::ping(): version cannot be sent")
        return None
    body = json.dumps(
        data, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(body) > 4096:
        Logger.info("Telemetry::ping(): %d bytes, not sent", len(body))
        return None
    return body


def _safe_post(post, body):
    """
        post(body), or None. A failure is not shown to the person
        @return int or None
    """
    try:
        return post(body)
    except Exception as exc:
        Logger.info("Telemetry::ping(): %s", exc)
        return None


class _NoRedirect(request.HTTPRedirectHandler):
    """
        A redirect is not a successful ping, and the body must stay here
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_post(body):
    """
        POST the ping. No cookies, no extra headers, 10 second timeout
        @param body as bytes
        @return int, HTTP status
    """
    opener = request.build_opener(_NoRedirect)
    req = request.Request(
        PING_URL, data=body, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=10) as response:
            return response.status
    except error.HTTPError as err:
        return err.code
