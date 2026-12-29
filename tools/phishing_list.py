#!/usr/bin/env python3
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
Make the phishing list that Eolie downloads once a day.

    tools/phishing_list.py FOLDER

It joins CERT Polska's list and Phishing.Database, takes out sites that
many people use, and writes FOLDER/phishing-1.list and FOLDER/README.txt.
Python's standard library only, so any server can run it from cron.
It stops with an error, and leaves the last list as it is, when a source
does not answer or the result looks wrong. Eolie tells people when its
list gets old.
"""

import hashlib
import io
import json
import os
import sys
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from urllib import request

CERT = "https://hole.cert.pl/domains/v2/domains.txt"
DATABASE = "https://phish.co.za/latest/phishing-domains-ACTIVE.txt"
SUFFIXES = "https://publicsuffix.org/list/public_suffix_list.dat"
POPULAR = "https://tranco-list.eu/top-1m.csv.zip"

NAME = "phishing-1.list"
MAGIC = b"EOLIE-PHISHING 1\n"
KEY = 6  # Bytes kept of each SHA-256: one wrong match in 500 million sites
TOP = 100000  # A name under a site this popular needs more than one hint
HOSTS_MANY = 5  # So many listed names under one site: anybody can get one
SMALLEST = {"cert": 50000, "database": 150000, "popular": 500000,
            "suffixes": 5000}
SHRINK = 0.6  # A list this much smaller than the last one is a mistake

README = """The phishing list of the Eolie browser, https://eolie.io

phishing-1.list has the start of the SHA-256 of each site name, not the names.
It is made once a day by tools/phishing_list.py in Eolie's source from:

CERT Polska, https://cert.pl/en/warning-list/

Phishing.Database, https://github.com/Phishing-Database/Phishing.Database
%s
Sites that many people use are taken out with the Tranco list,
https://tranco-list.eu, and the Public Suffix List, https://publicsuffix.org.

A mistake in the list? Write to hello@eolie.io
"""
MIT = """
MIT License

Copyright (c) 2018-2026 Mitchell Krog - github.com/mitchellkrogza
Copyright (c) 2018-2026 Nissar Chababy - github.com/funilrys
Copyright (c) 2018-2026 Phishing.Database Contributors - github.com/Phishing-Database

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def clean(line):
    """
        A site name in the form Eolie looks up, or None
        @param line as str
        @return str or None
    """
    host = line.strip().lower().rstrip(".")
    if not host or host.startswith("#"):
        return None
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    if host.startswith("www."):
        host = host[4:]
    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or not all(
            0 < len(label) < 64 and
            all(c.isalnum() or c in "-_" for c in label)
            for label in labels):
        return None
    return host


class Suffixes:
    """
        The Public Suffix List: names under which anybody can get a name
    """

    def __init__(self, text):
        """
            @param text as str
        """
        self.__rules = set()
        self.__wildcards = set()
        self.__exceptions = set()
        for line in text.splitlines():
            rule = line.split()[0] if line.split() else ""
            if not rule or rule.startswith("//"):
                continue
            try:
                rule = rule.encode("idna").decode("ascii") \
                    if not rule.isascii() else rule
            except UnicodeError:
                continue
            if rule.startswith("!"):
                self.__exceptions.add(rule[1:])
            elif rule.startswith("*."):
                self.__wildcards.add(rule[2:])
            else:
                self.__rules.add(rule)

    def __len__(self):
        return len(self.__rules)

    def site(self, host):
        """
            The part of host that one owner has, None for a suffix itself
            @param host as str
            @return str or None
        """
        labels = host.split(".")
        for i in range(len(labels)):
            name = ".".join(labels[i:])
            if name in self.__exceptions:
                return name
            if name in self.__rules or \
                    ".".join(labels[i + 1:]) in self.__wildcards:
                return ".".join(labels[i - 1:]) if i else None
        return ".".join(labels[-2:])


def choose(cert, database, popular, suffixes):
    """
        The names to warn about. People at CERT Polska look at their names.
        Phishing.Database is made by programs, and has had amazon.ie in it.
        @param cert as {str}
        @param database as {str}
        @param popular as {str: int}, place in the list of popular sites
        @param suffixes as Suffixes
        @return {str}
    """
    many = Counter()
    for host in database:
        site = suffixes.site(host)
        if site is not None and site != host:
            many[site] += 1

    def wanted(host):
        if host.replace(".", "").isdigit():
            return True
        site = suffixes.site(host)
        if site is None:
            return False
        place = popular.get(site)
        if place is None:
            return True
        # In the million popular sites itself: mpago.la, investnews.com.br
        if host == site:
            return False
        if place > TOP:
            return True
        # weebly.com itself is fine, but somebody's page there can be a fake.
        # One or two names under a popular site are more likely a mistake.
        return many[site] >= HOSTS_MANY * (2 if place <= 100 else 1)

    chosen = {host for host in database if wanted(host)}
    # The very biggest are not taken from anybody
    chosen |= {host for host in cert if suffixes.site(host) is not None and
               popular.get(host, TOP) > TOP / 10}
    return chosen


def pack(hosts, made):
    """
        The file: a line that names it, a line of JSON, the sorted keys
        @param hosts as {str}
        @param made as datetime
        @return bytes
    """
    keys = b"".join(sorted({hashlib.sha256(host.encode("ascii")).digest()[:KEY]
                            for host in hosts}))
    head = {"made": made.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "count": len(keys) // KEY, "key": KEY,
            "sha256": hashlib.sha256(keys).hexdigest()}
    return MAGIC + json.dumps(head).encode("ascii") + b"\n" + keys


def count_of(path):
    """
        How many names the last list has, 0 without one
        @param path as str
        @return int
    """
    try:
        with open(path, "rb") as f:
            if f.readline() != MAGIC:
                return 0
            return json.loads(f.readline())["count"]
    except (OSError, ValueError, KeyError):
        return 0


def fetch(uri):
    """
        @param uri as str
        @return bytes
    """
    asked = request.Request(uri, headers={"User-Agent": "Eolie phishing list"})
    with request.urlopen(asked, timeout=120) as response:
        return response.read(100 * 1024 * 1024)


def names(raw):
    """
        @param raw as bytes
        @return {str}
    """
    found = {clean(line) for line in raw.decode("utf-8", "replace").split("\n")}
    found.discard(None)
    return found


def ranks(raw):
    """
        @param raw as bytes, a zip with "1,google.com" lines
        @return {str: int}
    """
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        text = archive.read(archive.namelist()[0]).decode("utf-8")
    popular = {}
    for line in text.split():
        (place, host) = line.split(",", 1)
        popular[host] = int(place)
    return popular


def write(folder, name, data, made):
    """
        In one step: a download never gets half a file
        @param folder as str
        @param name as str
        @param data as bytes
        @param made as datetime, the date the server gives with the file:
            Eolie asks for a list newer than the date in its own
    """
    (handle, path) = tempfile.mkstemp(dir=folder)
    with os.fdopen(handle, "wb") as f:
        f.write(data)
    os.chmod(path, 0o644)
    os.utime(path, (int(made.timestamp()),) * 2)
    os.replace(path, os.path.join(folder, name))


def main(folder, get=fetch, smallest=SMALLEST, now=None):
    """
        @param folder as str
        @param get as function
        @param smallest as {str: int}
        @param now as datetime
        @return str, what was done
    """
    sources = {"cert": names(get(CERT)), "database": names(get(DATABASE)),
               "popular": ranks(get(POPULAR)),
               "suffixes": Suffixes(get(SUFFIXES).decode("utf-8"))}
    for (name, least) in smallest.items():
        if len(sources[name]) < least:
            raise SystemExit("%s: only %d entries, nothing written" %
                             (name, len(sources[name])))
    hosts = choose(**sources)
    before = count_of(os.path.join(folder, NAME))
    if len(hosts) < before * SHRINK:
        raise SystemExit("%d names, there were %d: nothing written" %
                         (len(hosts), before))
    made = now or datetime.now(timezone.utc)
    data = pack(hosts, made)
    write(folder, "README.txt", (README % MIT).encode("utf-8"), made)
    write(folder, NAME, data, made)
    return "%d names, %d bytes" % (len(hosts), len(data))


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        sys.exit(__doc__)
    print(main(sys.argv[1]))
