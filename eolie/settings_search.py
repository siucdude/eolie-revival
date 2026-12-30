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

from eolie.utils import noaccents


class SettingEntry:
    """
        One setting a search can open. Plain text, so the match does
        not need GTK. title, subtitle, category, group, words and key
        are all str.
    """

    def __init__(self, title, subtitle, category, group, words, key):
        """
            @param title as str
            @param subtitle as str
            @param category as str
            @param group as str
            @param words as str, extra words, already translated
            @param key as str, GSettings key, or "" when the row has none
        """
        self.title = title or ""
        self.subtitle = subtitle or ""
        self.category = category or ""
        self.group = group or ""
        self.words = words or ""
        self.key = key or ""

    def __repr__(self):
        return "SettingEntry(%s)" % self.title


def _norm(text):
    """
        Lower case, accents removed
        @param text as str
        @return str
    """
    return noaccents(text or "").casefold()


def find_settings(entries, text):
    """
        Settings where every word of text occurs, in any order, in the
        title, subtitle, group, category or extra words. Capitals and
        accents do not matter. A match in the title is listed first.
        Empty text matches nothing.
        @param entries as [SettingEntry]
        @param text as str
        @return [SettingEntry]
    """
    words = _norm(text).split()
    if not words:
        return []
    ranked = []
    for index, entry in enumerate(entries):
        title = _norm(entry.title)
        haystack = " ".join(_norm(part) for part in (
            entry.title, entry.subtitle, entry.group, entry.category,
            entry.words))
        if not all(word in haystack for word in words):
            continue
        title_hit = any(word in title for word in words)
        ranked.append((0 if title_hit else 1, index, entry))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [entry for _hit, _index, entry in ranked]
