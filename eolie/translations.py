# Copyright (c) 2026 ExColo <hello@eolie.io>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Compile Eolie's gettext catalogs.

The build machine does not need the gettext tools. Meson installs the
compiled catalogs, and run_local.py compiles them into po/locale.
"""

import os
import struct
import sys


def _unescape(text):
    """
        Undo PO string escapes. The file is UTF-8, so this is not
        unicode_escape.
        @param text as str
        @return str
    """
    out = []
    index = 0
    while index < len(text):
        if text[index] == "\\" and index + 1 < len(text):
            nxt = text[index + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "t":
                out.append("\t")
            elif nxt == "r":
                out.append("\r")
            elif nxt == '"':
                out.append('"')
            elif nxt == "\\":
                out.append("\\")
            else:
                out.append(nxt)
            index += 2
            continue
        out.append(text[index])
        index += 1
    return "".join(out)


def _quoted(line):
    """
        @param line as str
        @return str or None when line is not a quoted piece
    """
    line = line.strip()
    if len(line) >= 2 and line.startswith('"') and line.endswith('"'):
        return _unescape(line[1:-1])
    return None


def parse_po(path):
    """
        msgid/msgstr pairs. Fuzzy entries are dropped. An empty msgstr
        is dropped too, so gettext falls back to the English msgid.
        The empty-msgid header is kept.
        @param path as str
        @return [(str, str)]
    """
    entries = []
    fuzzy = False
    msgid = None
    msgstr = None
    mode = None

    def flush():
        nonlocal msgid, msgstr, mode, fuzzy
        if msgid is not None and msgstr is not None and not fuzzy and \
                (msgstr or msgid == ""):
            entries.append((msgid, msgstr))
        msgid = None
        msgstr = None
        mode = None
        fuzzy = False

    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.rstrip("\n")
            if line.startswith("#,"):
                if "fuzzy" in line:
                    fuzzy = True
                continue
            if line.startswith("#"):
                continue
            if line.strip() == "":
                flush()
                continue
            if line.startswith("msgid "):
                if mode == "msgstr":
                    flush()
                mode = "msgid"
                msgid = _quoted(line[len("msgid "):]) or ""
                msgstr = None
                continue
            if line.startswith("msgstr "):
                mode = "msgstr"
                msgstr = _quoted(line[len("msgstr "):]) or ""
                continue
            piece = _quoted(line)
            if piece is None:
                continue
            if mode == "msgid" and msgid is not None:
                msgid += piece
            elif mode == "msgstr" and msgstr is not None:
                msgstr += piece
        flush()
    return entries


def write_mo(path, pairs):
    """
        Write a GNU MO catalog.
        @param path as str
        @param pairs as [(str, str)]
    """
    by_id = {}
    for msgid, msgstr in pairs:
        by_id[msgid] = msgstr
    items = sorted(by_id.items(), key=lambda item: item[0].encode("utf-8"))
    originals = [msgid.encode("utf-8") + b"\0" for msgid, _msgstr in items]
    translations = [msgstr.encode("utf-8") + b"\0" for _msgid, msgstr in items]
    count = len(items)
    key_table = 28
    value_table = key_table + 8 * count
    cursor = value_table + 8 * count
    key_index = []
    for blob in originals:
        key_index.append((len(blob) - 1, cursor))
        cursor += len(blob)
    value_index = []
    for blob in translations:
        value_index.append((len(blob) - 1, cursor))
        cursor += len(blob)
    parts = [struct.pack("<7I", 0x950412de, 0, count, key_table, value_table,
                         0, 0)]
    for length, offset in key_index:
        parts.append(struct.pack("<II", length, offset))
    for length, offset in value_index:
        parts.append(struct.pack("<II", length, offset))
    parts.extend(originals)
    parts.extend(translations)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "wb") as handle:
        handle.write(b"".join(parts))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def compile_catalog(po_path, mo_path):
    """
        @param po_path as str
        @param mo_path as str
    """
    write_mo(mo_path, parse_po(po_path))


def compile_catalogs(po_dir, locale_dir):
    """
        Compile every language in LINGUAS. A catalog newer than its
        source is left as it is.
        @param po_dir as str
        @param locale_dir as str
    """
    with open(os.path.join(po_dir, "LINGUAS"), encoding="utf-8") as handle:
        languages = handle.read().split()
    for language in languages:
        po_path = os.path.join(po_dir, language + ".po")
        mo_path = os.path.join(locale_dir, language, "LC_MESSAGES", "eolie.mo")
        if not os.path.isfile(po_path):
            raise OSError("missing catalog %s" % po_path)
        if os.path.isfile(mo_path) and \
                os.path.getmtime(mo_path) >= os.path.getmtime(po_path):
            continue
        compile_catalog(po_path, mo_path)


def bind_translations(locale_dir):
    """
        Use locale_dir for the eolie gettext domain
        @param locale_dir as str
    """
    import gettext
    gettext.bindtextdomain("eolie", locale_dir)
    gettext.textdomain("eolie")


def main(argv):
    """
        Compile argv[1] (the po directory) into argv[2]. DESTDIR is
        honoured so `meson install --destdir` lands in the package root.
        @param argv as [str]
    """
    po_dir = argv[1]
    dest = argv[2]
    destdir = os.environ.get("DESTDIR", "")
    if destdir and os.path.isabs(dest) and not os.path.abspath(
            dest).startswith(os.path.abspath(destdir)):
        dest = os.path.join(destdir, dest.lstrip(os.sep))
    compile_catalogs(po_dir, dest)


if __name__ == "__main__":
    main(sys.argv)
