# Copyright (c) 2026 Excolo LLC <hello@eolie.io>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""
Floccus XBEL bookmarks.

A bookmark is <bookmark href id> with a title, and tags live in
<info><metadata owner="https://floccus.org"><tag>. A folder is
<folder id> with a title and children. Ids are integers. A missing
id is left missing: the caller assigns one. "NaN" is not an id.

The lock file is path + ".lock". Its body is the sentence floccus
writes. A lock younger than 15 minutes means a sync is in progress.
An encrypted file is not XML and is refused here. Passphrase
decryption is a later step: writing over that file would wipe it.
"""

import os
import re
import time
from xml.etree.ElementTree import Element, SubElement, fromstring, tostring


FLOCCUS_OWNER = "https://floccus.org"
LOCK_BODY = "<html><body>I am a lock file</body></html>"
LOCK_MAX_AGE = 15 * 60

# English titles floccus writes for Firefox's three roots, in Eolie's
# guid order is decided by the caller. Mobile is a fourth top-level
# folder some syncs add; Eolie keeps it under Other Bookmarks and
# lifts it back to the top on export.
ROOT_BY_TITLE = {
    "Bookmarks Menu": "menu",
    "Bookmarks Toolbar": "toolbar",
    "Other Bookmarks": "unfiled",
}
MOBILE_TITLE = "Mobile Bookmarks"

# Characters XML 1.0 does not allow. One in a title makes a file that no
# reader opens, Eolie included.
ILLEGAL_XML = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class XbelItem:
    """
        One folder or bookmark from an XBEL file
    """

    def __init__(self, kind, title, item_id=None, href=None, tags=None):
        """
            @param kind as str, "folder" or "bookmark"
            @param title as str
            @param item_id as int or None
            @param href as str or None
            @param tags as [str] or None
        """
        self.kind = kind
        self.title = title or ""
        self.item_id = item_id
        self.href = href
        self.tags = list(tags or [])
        self.children = []


def parse_xbel(text):
    """
        Top-level items in an XBEL document
        @param text as str
        @return [XbelItem]
        @raise ValueError when the text is not an XBEL bookmark file
    """
    if not text or "<xbel" not in text.lower():
        raise ValueError("not an XBEL bookmark file")
    if re.search(r"<!ENTITY", text, re.IGNORECASE):
        raise ValueError("XBEL file declares entities")
    cleaned = text.lstrip("\ufeff")
    cleaned = re.sub(r"<\?xml[^?]*\?>", "", cleaned, count=1)
    cleaned = re.sub(r"<!DOCTYPE[^>[]*(?:\[[^\]]*\])?>", "", cleaned,
                     count=1, flags=re.IGNORECASE | re.DOTALL)
    root = fromstring(cleaned)
    if _local(root.tag) != "xbel":
        raise ValueError("not an XBEL bookmark file")
    items = []
    for child in list(root):
        item = _parse_item(child)
        if item is not None:
            items.append(item)
    return items


def render_xbel(items):
    """
        An XBEL document
        @param items as [XbelItem]
        @return str
    """
    root = Element("xbel", {"version": "1.0"})
    for item in items:
        root.append(_render_item(item))
    body = tostring(root, encoding="unicode")
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" + body + "\n"


def lock_is_held(path):
    """
        True when a fresh lock sits beside path
        @param path as str
        @return bool
    """
    lock = path + ".lock"
    if not os.path.isfile(lock):
        return False
    return (time.time() - os.path.getmtime(lock)) < LOCK_MAX_AGE


def hold_lock(path):
    """
        Write the lock floccus understands
        @param path as str
    """
    with open(path + ".lock", "w", encoding="utf-8") as handle:
        handle.write(LOCK_BODY)


def free_lock(path):
    """
        Remove the lock. A missing lock is fine
        @param path as str
    """
    try:
        os.remove(path + ".lock")
    except FileNotFoundError:
        pass


def _clean(text):
    """
        Text without the characters XML does not allow
        @param text as str or None
        @return str
    """
    return ILLEGAL_XML.sub("", text or "")


def _local(tag):
    """
        Tag name without an XML namespace
        @param tag as str
        @return str
    """
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _parse_id(value):
    """
        An integer id, or None when the attribute is missing or not
        an integer. "NaN" is not an id
        @param value as str or None
        @return int or None
    """
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_item(element):
    """
        @param element as Element
        @return XbelItem or None
    """
    name = _local(element.tag)
    if name not in ("folder", "bookmark"):
        return None
    title = ""
    tags = []
    children = []
    for child in list(element):
        child_name = _local(child.tag)
        if child_name == "title":
            title = child.text or ""
        elif child_name == "info":
            tags.extend(_parse_tags(child))
        elif name == "folder":
            nested = _parse_item(child)
            if nested is not None:
                children.append(nested)
    item = XbelItem(name, title, _parse_id(element.get("id")),
                    element.get("href") if name == "bookmark" else None,
                    tags)
    item.children = children
    return item


def _parse_tags(info):
    """
        Tags from floccus metadata. Other owners are ignored
        @param info as Element
        @return [str]
    """
    tags = []
    for meta in list(info):
        if _local(meta.tag) != "metadata":
            continue
        if meta.get("owner") != FLOCCUS_OWNER:
            continue
        for tag in list(meta):
            if _local(tag.tag) == "tag":
                tags.append(tag.text or "")
    return tags


def _render_item(item):
    """
        @param item as XbelItem
        @return Element
    """
    if item.kind == "bookmark":
        element = Element("bookmark", {
            "href": _clean(item.href),
            "id": str(item.item_id),
        })
    else:
        element = Element("folder", {"id": str(item.item_id)})
    title = SubElement(element, "title")
    title.text = _clean(item.title)
    if item.kind == "bookmark" and item.tags:
        info = SubElement(element, "info")
        meta = SubElement(
            info, "metadata", {"owner": FLOCCUS_OWNER})
        for tag in item.tags:
            node = SubElement(meta, "tag")
            node.text = _clean(tag)
    if item.kind == "folder":
        for child in item.children:
            element.append(_render_item(child))
    return element
