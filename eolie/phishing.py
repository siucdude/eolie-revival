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

"""
Known phishing sites, checked on this computer.

The list comes once a day from packages.eolie.io, where tools/phishing_list.py
makes it. Nobody is told which sites are opened: the whole list is
downloaded, and it has only the start of the SHA-256 of each name.
"""

from gi.repository import Gio, GLib

import json
import os
import tempfile
import threading
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from hashlib import sha256
from time import time
from urllib import error, request
from urllib.parse import urlsplit

from eolie.define import App
from eolie.logger import Logger


LIST_URL = "https://packages.eolie.io/phishing/phishing-1.list"
_MAGIC = b"EOLIE-PHISHING 1\n"
_BIGGEST = 20 * 1024 * 1024
_DAY = 24 * 3600
_OLD = timedelta(days=7)


def host_of(uri):
    """
        The site of a web address, in the form the list uses
        @param uri as str
        @return str or None
    """
    try:
        parsed = urlsplit(uri or "")
        host = parsed.hostname
        if parsed.scheme not in ("http", "https") or not host:
            return None
        host = host.rstrip(".").lower()
        if not host.isascii():
            host = host.encode("idna").decode("ascii")
        return host
    except ValueError:
        return None


class PhishingList:
    """
        One list: a line that names it, a line of JSON, then the sorted keys
    """

    def __init__(self, raw):
        """
            Raise ValueError when raw is not a whole list
            @param raw as bytes
        """
        head, separator, keys = raw[len(_MAGIC):].partition(b"\n")
        if not raw.startswith(_MAGIC) or not separator:
            raise ValueError("not a phishing list")
        try:
            values = json.loads(head)
            self.made = datetime.strptime(
                values["made"], "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=timezone.utc)
            self.__size = int(values["key"])
            self.__count = int(values["count"])
            digest = values["sha256"]
        except (KeyError, TypeError, ValueError):
            raise ValueError("the head of the phishing list is broken")
        if not 4 <= self.__size <= 32 or self.__count < 1 or \
                len(keys) != self.__size * self.__count or \
                sha256(keys).hexdigest() != digest:
            raise ValueError("the phishing list is not complete")
        self.__keys = keys

    def __len__(self):
        """
            @return int
        """
        return self.__count

    def __getitem__(self, index):
        """
            One key, for bisect
            @param index as int
            @return bytes
        """
        return self.__keys[index * self.__size:(index + 1) * self.__size]

    def match(self, uri):
        """
            True when the site of uri, or one it is a part of, is listed
            @param uri as str
            @return bool
        """
        host = host_of(uri)
        if host is None:
            return False
        labels = host.split(".")
        names = [host]
        # A number has no parts, and "com" alone is nobody's site
        if not labels[-1].isdigit() and ":" not in host:
            names += [".".join(labels[i:]) for i in range(1, len(labels) - 1)]
        for name in names:
            key = sha256(name.encode("utf-8")).digest()[:self.__size]
            index = bisect_left(self, key)
            if index < len(self) and self[index] == key:
                return True
        return False


class PhishingProtection:
    """
        The list in use, its daily download, and the sites opened anyway
    """

    def __init__(self, path):
        """
            Read the list of the last time
            @param path as str
        """
        self.__path = path
        self.__allowed = set()
        self.__running = False
        self.list = None
        try:
            with open(path, "rb") as f:
                self.list = PhishingList(f.read())
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            Logger.warning("PhishingProtection: %s", e)

    @property
    def enabled(self):
        """
            @return bool
        """
        return App().settings.get_boolean("phishing-protection")

    @property
    def made(self):
        """
            When the server made the list
            @return datetime or None
        """
        return None if self.list is None else self.list.made

    @property
    def stale(self):
        """
            True without a list, or when it misses a week of new sites
            @return bool
        """
        return self.list is None or \
            datetime.now(timezone.utc) - self.list.made > _OLD

    def is_listed(self, uri):
        """
            True when a warning has to be shown before uri
            @param uri as str
            @return bool
        """
        return self.list is not None and self.enabled and \
            self.list.match(uri) and host_of(uri) not in self.__allowed

    def allow(self, uri):
        """
            The person wants this site anyway. Until Eolie is closed.
            @param uri as str
        """
        self.__allowed.add(host_of(uri))

    def forget(self):
        """
            Warn again about every listed site
        """
        self.__allowed.clear()

    def due(self):
        """
            True when it is time to ask the server
            @return bool
        """
        if not self.enabled:
            return False
        if self.list is None:
            return True
        try:
            # The time of the file is when the server last answered
            age = time() - os.stat(self.__path).st_mtime
        except OSError:
            return True
        return not 0 <= age < _DAY

    def update(self, get=None):
        """
            Ask the server for a newer list
            @param get as function(made) returning (int, bytes)
            @return bool, the server answered with a list, or has no newer
        """
        try:
            return self.__take(*(get or _http_get)(self.made))
        except (OSError, ValueError) as e:
            Logger.info("PhishingProtection::update(): %s", e)
            return False

    def start(self):
        """
            Look every hour if a day has passed. The test app never asks.
        """
        if App().get_application_id() == "org.gnome.Eolie.Exercise":
            return
        App().settings.connect("changed::phishing-protection",
                               lambda *args: self.__tick())
        GLib.timeout_add_seconds(10, lambda: self.__tick() and False)
        GLib.timeout_add_seconds(3600, self.__tick)

#######################
# PRIVATE             #
#######################
    def __tick(self):
        """
            Download in a thread when it is time
            @return True, to be called again
        """
        monitor = Gio.NetworkMonitor.get_default()
        if self.__running or not self.due() or \
                not monitor.get_network_available():
            return True
        # Three megabytes: on a paid connection only when it matters
        if monitor.get_network_metered() and not self.stale:
            return True
        self.__running = True
        made = self.made

        def work():
            try:
                answer = _http_get(made)
            except Exception as e:
                Logger.info("PhishingProtection: %s", e)
                answer = (0, b"")
            GLib.idle_add(done, answer)

        def done(answer):
            self.__running = False
            self.update(lambda made: answer)
            return False

        threading.Thread(target=work, daemon=True).start()
        return True

    def __take(self, status, raw):
        """
            Use and keep what the server sent
            @param status as int
            @param raw as bytes
            @return bool
        """
        if status == 304 and self.list is not None:
            os.utime(self.__path)
            return True
        if status != 200:
            return False
        new = PhishingList(raw)
        if self.list is not None and new.made < self.list.made:
            raise ValueError("the server has an older list")
        folder = os.path.dirname(self.__path)
        os.makedirs(folder, mode=0o750, exist_ok=True)
        (handle, path) = tempfile.mkstemp(dir=folder)
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(raw)
            os.replace(path, self.__path)
        except OSError:
            os.unlink(path)
            raise
        self.list = new
        return True


class _NoRedirect(request.HTTPRedirectHandler):
    """
        The list comes from our own server or not at all
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_get(made):
    """
        @param made as datetime or None, the list we have
        @return (int, bytes)
    """
    headers = {"User-Agent": "Eolie"}
    if made is not None:
        headers["If-Modified-Since"] = format_datetime(made, usegmt=True)
    opener = request.build_opener(_NoRedirect)
    try:
        with opener.open(request.Request(LIST_URL, headers=headers),
                         timeout=30) as response:
            return response.status, response.read(_BIGGEST)
    except error.HTTPError as e:
        return e.code, b""
