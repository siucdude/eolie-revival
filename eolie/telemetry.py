# Copyright (c) 2026 ExColo <hello@eolie.io>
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
import time
import uuid
from datetime import datetime, timezone
from gettext import gettext as _
from urllib import error, request

from gi.repository import GLib

from eolie.define import App, EOLIE_DATA_PATH
from eolie.logger import Logger


# Contract: TELEMETRY-CONTRACT.md, kept with the server (2026-12-20).
# Nothing is sent until the person turns statistics on. A crash report is
# saved in the profile and shown on the next start. It is uploaded only
# when the person submits it. The exercise app never asks and never sends.
PING_URL = "https://stats.eolie.io/v1/ping"
DSN = "https://a786b22e504943ffad718a18cd8e6341@errors.eolie.io/1"
HELP_TEXT = (
    "Help improve Eolie. Once a day, Eolie sends its version, your Linux "
    "distribution and desktop, the GTK and WebKitGTK versions, and which "
    "main features are switched on. If Eolie hits an error, it saves what "
    "went wrong and where in Eolie's code, and asks before sending that. "
    "Never sent: the pages you visit, page titles, searches, or any ID. "
    "Your IP address is never stored. Off until you turn it on.")
REPORT_INTRO = (
    "Eolie saved this from the last time it ran. "
    "Nothing is sent unless you submit it.")

# (ping name, org.gnome.Eolie key). "spaces" is not a setting.
_FLAGS = (
    ("block_ads", "block-ads"),
    ("block_popups", "block-popups"),
    ("block_scripts", "block-scripts"),
    ("night_mode", "night-mode"),
    ("remember_session", "remember-session"),
    ("remember_passwords", "remember-passwords"),
    ("suggestions", "enable-suggestions"),
    ("spell_check", "enable-spell-check"),
)
# Marks the one event a person agreed to send
_SUBMITTED = "eolie_submitted"
_SEND_TIMEOUT = 10
_VERSION = re.compile(
    r"^\d{1,3}\.\d{1,3}\.\d{1,3}(?:\+[0-9A-Za-z.\-]{1,40})?$")
_HOME = re.compile(r"/(?:var/)?home/[^/\s'\"]+|/root(?=/)")
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*:(?://|[^\s'\"]*@)[^\s'\"]*")

_reports = False
_sentry_ready = False
_send_lock = threading.Lock()
_dialog = None
_report_dialog = None
_sending_paths = set()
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
        # Its own count of events it dropped, sent without asking
        "send_client_reports": False,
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
    # The name the stats server knows
    flags["block_phishing"] = settings.get_boolean("phishing-protection")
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
        GLib.idle_add(lambda: offer_saved_report(window) and False)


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


def report_text(event):
    """
        The saved crash, short enough to read in a dialog
        @param event as dict
        @return str
    """
    lines = []
    values = (event.get("exception") or {}).get("values") or []
    for exc in values:
        if not isinstance(exc, dict):
            continue
        lines.append("%s: %s" % (exc.get("type") or "Error",
                                 exc.get("value") or ""))
        frames = (exc.get("stacktrace") or {}).get("frames") or []
        shown = [frame for frame in frames
                 if isinstance(frame, dict) and frame.get("in_app")]
        if not shown:
            shown = [frame for frame in frames if isinstance(frame, dict)]
        for frame in shown[-8:]:
            lineno = frame.get("lineno")
            lines.append("%s, line %s, in %s" % (
                frame.get("filename") or "?",
                "?" if lineno is None else lineno,
                frame.get("function") or "?"))
    if not lines:
        message = event.get("message")
        lines.append(message if isinstance(message, str) and message
                     else "Eolie hit an error.")
    return "\n".join(lines)


def offer_saved_report(window, send=None):
    """
        Show one saved crash report. Send submits it. Don't send leaves
        the file in the profile and does not ask about it again
        @param window as Gtk.Window
        @param send as function or None
        @return Adw.AlertDialog or None
    """
    global _report_dialog
    if _report_dialog is not None:
        return _report_dialog
    if not App().settings.get_boolean("telemetry"):
        return None
    if send is None and _is_exercise():
        return None
    pending = [path for path in _pending_reports()
               if path not in _sending_paths]
    if not pending:
        return None
    path = pending[-1]
    data = _load_report(path)
    if data is None:
        return None
    from gi.repository import Adw
    dialog = Adw.AlertDialog.new(
        _("Send this error report?"),
        _(REPORT_INTRO) + "\n\n" + report_text(data["event"]))
    dialog.add_response("off", _("_Don't send"))
    dialog.add_response("on", _("_Send"))
    dialog.set_default_response("off")
    dialog.set_close_response("off")
    dialog.connect("response", _on_report_response, path, send)
    _report_dialog = dialog
    dialog.present(window)
    return dialog


def _crash_dir():
    """
        Profile directory for saved crash reports
        @return str
    """
    return os.path.join(EOLIE_DATA_PATH, "crash-reports")


def _report_path(event_id):
    """
        @param event_id as str
        @return str
    """
    safe = re.sub(r"[^0-9A-Za-z-]", "", event_id or "")[:80]
    if not safe:
        safe = uuid.uuid4().hex
    return os.path.join(_crash_dir(), safe + ".json")


def _store(path, data):
    """
        Replace path with data. A crash mid-write keeps the previous file
        @param path as str
        @param data as dict
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=True, separators=(",", ":"))
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _load_report(path):
    """
        @param path as str
        @return dict or None
    """
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("event"), dict):
        return None
    return data


def _save_pending(event):
    """
        Write a scrubbed event as a pending report
        @param event as dict
        @return str
    """
    event_id = event.get("event_id")
    if not isinstance(event_id, str) or not event_id:
        event_id = uuid.uuid4().hex
        event["event_id"] = event_id
    path = _report_path(event_id)
    _store(path, {"status": "pending", "event": event})
    return path


def _pending_reports():
    """
        Pending report paths, oldest first
        @return [str]
    """
    directory = _crash_dir()
    if not os.path.isdir(directory):
        return []
    found = []
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        data = _load_report(path)
        if data is None or data.get("status") != "pending":
            continue
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            stamp = 0
        found.append((stamp, name, path))
    found.sort()
    return [path for stamp, name, path in found]


def _mark_report(path, status):
    """
        @param path as str
        @param status as str
    """
    data = _load_report(path)
    if data is None:
        return
    data["status"] = status
    _store(path, data)


def _send_saved_event(event):
    """
        Upload one saved event through sentry-sdk. Its flush() waits but does
        not say how it went, so ask the part that talks to the server
        @param event as dict
        @return bool, True when the server took it
    """
    if _is_exercise():
        return False
    if not _sentry_ready:
        enable_reports()
    if not _sentry_ready:
        return False
    import sentry_sdk
    # 1.x (Ubuntu 24.04) has no get_client()
    if hasattr(sentry_sdk, "get_client"):
        client = sentry_sdk.get_client()
    else:
        client = sentry_sdk.Hub.current.client
    transport = getattr(client, "transport", None)
    if transport is None:
        return False
    with _send_lock:
        dropped = []
        # No connection, or an answer other than "OK"
        transport.on_dropped_event = dropped.append
        try:
            started = time.monotonic()
            if sentry_sdk.capture_event(event, {_SUBMITTED: True}) is None:
                return False
            sentry_sdk.flush(timeout=_SEND_TIMEOUT)
            waited = time.monotonic() - started
        finally:
            del transport.on_dropped_event
    if dropped:
        Logger.info("Telemetry: report not sent: %s", dropped[0])
    return not dropped and waited < _SEND_TIMEOUT


def _on_report_response(dialog, response, path, send):
    """
        Send stores the report as sent. Anything else stores it as refused
        @param dialog as Adw.AlertDialog
        @param response as str
        @param path as str
        @param send as function or None
    """
    global _report_dialog
    if dialog is not _report_dialog:
        return
    _report_dialog = None
    data = _load_report(path)
    if data is None:
        return
    if response != "on":
        data["status"] = "refused"
        try:
            _store(path, data)
        except Exception as exc:
            Logger.info("Telemetry::keep report: %s", exc)
        return
    if send is not None:
        ok = False
        try:
            ok = bool(send(data["event"]))
        except Exception as exc:
            Logger.info("Telemetry::send report: %s", exc)
        if ok:
            data["status"] = "sent"
            try:
                _store(path, data)
            except Exception as exc:
                Logger.info("Telemetry::keep report: %s", exc)
        return
    _sending_paths.add(path)

    def work():
        ok = False
        try:
            ok = bool(_send_saved_event(data["event"]))
        except Exception as exc:
            Logger.info("Telemetry::send report: %s", exc)

        def finish():
            _sending_paths.discard(path)
            if ok:
                try:
                    _mark_report(path, "sent")
                except Exception as exc:
                    Logger.info("Telemetry::keep report: %s", exc)
            return False
        GLib.idle_add(finish)
    threading.Thread(target=work, daemon=True).start()


def _before_send(event, hint):
    """
        sentry-sdk hook. A report is saved and not uploaded. None drops
        the upload. Only the report a person is submitting is returned,
        so the SDK can send that one
        @return dict or None
    """
    if not _reports:
        return None
    scrubbed = scrub_event(event, hint)
    if (hint or {}).get(_SUBMITTED):
        return scrubbed
    try:
        _save_pending(scrubbed)
    except Exception as exc:
        Logger.info("Telemetry::save report: %s", exc)
    return None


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
        active = App().active_window
        if active is not None:
            offer_saved_report(active)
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
