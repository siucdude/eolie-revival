#!/usr/bin/env python3
# Copyright (c) 2026 ExColo <hello@eolie.io>
# License: GPL-3.0-or-later
"""Is a package that GitHub built the same Eolie as the .deb built here?

    packaging/same-files.py DEB PACKAGE...

The RPM and Arch packages come from GitHub, and publish-repos.sh signs them.
Eolie is the same Python, pictures and texts for every system, so anything
else in there stops the release. Byte-compiled files (.pyc) can't be compared:
each one only has to belong to a file that can.
Needs bsdtar and dpkg-deb.
"""
import os
import re
import stat
import subprocess
import sys
import tempfile

# Written for one system: they may differ, and nothing runs them
TEXTS = re.compile(r"usr/share/(doc|licenses)/eolie/[^/]+$")
# What pacman reads. An .INSTALL would be a script
ARCH_INFO = {".PKGINFO", ".BUILDINFO", ".MTREE"}
PYTHON_DIR = rb"/usr/lib/python3[0-9.]*/(?:site|dist)-packages"


def unpack(package, folder):
    if package.endswith(".deb"):
        subprocess.run(["dpkg-deb", "-x", package, folder], check=True)
    else:
        subprocess.run(["bsdtar", "-xf", package, "-C", folder], check=True)


def contents(folder):
    """Path in every system's spelling -> contents, and the odd ones"""
    files, odd = {}, []
    for top, folders, names in os.walk(folder):
        for name in names + [f for f in folders
                             if os.path.islink(os.path.join(top, f))]:
            full = os.path.join(top, name)
            path = os.path.relpath(full, folder)
            mode = os.lstat(full).st_mode
            if not stat.S_ISREG(mode):
                odd.append("%s is not a plain file" % path)
                continue
            if mode & (stat.S_ISUID | stat.S_ISGID):
                odd.append("%s runs with the rights of another user" % path)
            path = re.sub(r"^usr/lib/python3[0-9.]*/(site|dist)-packages/",
                          "PYTHON/", path)
            with open(full, "rb") as f:
                data = f.read()
            # Each system has its own spelling of these two
            data = re.sub(rb"\A#! ?/(usr/)?bin/(env )?", b"#!", data)
            data = re.sub(PYTHON_DIR, b"PYTHON", data)
            files[path] = data
    return files, odd


def problems(ours, theirs, odd):
    found = list(odd)
    for path in sorted(theirs):
        compiled = re.match(r"(.*)__pycache__/([^/]+)\.cpython-\d+(\.opt-\d)?"
                            r"\.pyc$", path)
        if TEXTS.match(path) or path in ARCH_INFO:
            continue
        if compiled:
            if compiled[1] + compiled[2] + ".py" not in ours:
                found.append("%s has no source" % path)
        elif path not in ours:
            found.append("%s is not in the .deb" % path)
        elif ours[path] != theirs[path]:
            found.append("%s is not the one in the .deb" % path)
    for path in sorted(ours):
        if path not in theirs and not TEXTS.match(path):
            found.append("%s is missing" % path)
    return found


def scripts(package):
    """Commands that an RPM would run as root while it is installed"""
    if not package.endswith(".rpm"):
        return []
    text = subprocess.run(
        ["rpm", "-qp", "--nosignature", "--scripts", "--triggers",
         "--filetriggers", package],
        check=True, capture_output=True, text=True).stdout
    return ["it runs a script: %s" % text.strip()] if text.strip() else []


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    bad = False
    with tempfile.TemporaryDirectory() as work:
        folder = os.path.join(work, "deb")
        os.mkdir(folder)
        unpack(sys.argv[1], folder)
        ours, _odd = contents(folder)
        for number, package in enumerate(sys.argv[2:]):
            folder = os.path.join(work, str(number))
            os.mkdir(folder)
            unpack(package, folder)
            found = problems(ours, *contents(folder)) + scripts(package)
            for line in found:
                print("%s: %s" % (os.path.basename(package), line),
                      file=sys.stderr)
            bad = bad or bool(found)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
