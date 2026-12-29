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

from gi.repository import GLib, Gio

import sqlite3
import os
import shutil
import tempfile
import itertools
from html import escape
from urllib.parse import urlparse
from threading import Lock

from eolie.utils import get_resource_path, noaccents, get_random_string
from eolie.define import EOLIE_DATA_PATH, Type
from eolie.bookmark_xbel import (
    MOBILE_TITLE, ROOT_BY_TITLE, XbelItem, free_lock, hold_lock,
    lock_is_held, parse_xbel, render_xbel)
from eolie.localized import LocalizedCollation
from eolie.sqlcursor import SqlCursor
from eolie.logger import Logger
from eolie.database_upgrade import DatabaseUpgrade


# Stored parent_name for these guids stays English. The dialog translates
# them when it draws the sidebar and the folder menu. Not a table: a
# folder is a bookmarks row.
FOLDER_ROOTS = (
    ("menu", "Bookmarks Menu"),
    ("toolbar", "Bookmarks Toolbar"),
    ("unfiled", "Other Bookmarks"),
)


class DatabaseBookmarks:
    """
        Eolie bookmarks db
    """

    DB_PATH = "%s/bookmarks.db" % EOLIE_DATA_PATH

    # SQLite documentation:
    # In SQLite, a column with type INTEGER PRIMARY KEY
    # is an alias for the ROWID.
    # Here, we define an id INT PRIMARY KEY but never feed it,
    # this make VACUUM not destroy rowids...
    __create_bookmarks = '''CREATE TABLE bookmarks (
                                               id INTEGER PRIMARY KEY,
                                               title TEXT NOT NULL,
                                               uri TEXT NOT NULL,
                                               popularity INT NOT NULL,
                                               atime REAL NOT NULL,
                                               guid TEXT NOT NULL,
                                               mtime REAL NOT NULL,
                                               position INT DEFAULT 0,
                                               startup INT DEFAULT 0,
                                               sync_id INT,
                                               sync_href TEXT
                                               )'''
    # Floccus ids for the three roots. Those roots are not bookmark rows.
    __create_bookmark_sync = '''CREATE TABLE bookmark_sync (
                                        guid TEXT PRIMARY KEY,
                                        sync_id INT NOT NULL)'''
    __create_tags = '''CREATE TABLE tags (id INTEGER PRIMARY KEY,
                                          title TEXT NOT NULL)'''
    __create_bookmarks_tags = '''CREATE TABLE bookmarks_tags (
                                                    id INTEGER PRIMARY KEY,
                                                    bookmark_id INT NOT NULL,
                                                    tag_id INT NOT NULL)'''
    # Only useful for Firefox compatibility
    __create_parents = '''CREATE TABLE parents (
                                        id INTEGER PRIMARY KEY,
                                        bookmark_id INT NOT NULL,
                                        parent_guid TEXT NOT NULL,
                                        parent_name TEXT NOT NULL)'''

    def __init__(self):
        """
            Create database tables or manage update if needed
        """
        upgrade = DatabaseUpgrade(Type.BOOKMARK)
        self.thread_lock = Lock()
        if not GLib.file_test(self.DB_PATH, GLib.FileTest.IS_REGULAR):
            try:
                if not GLib.file_test(EOLIE_DATA_PATH, GLib.FileTest.IS_DIR):
                    GLib.mkdir_with_parents(EOLIE_DATA_PATH, 0o0750)
                # Create db schema
                with SqlCursor(self, True) as sql:
                    sql.execute(self.__create_bookmarks)
                    sql.execute(self.__create_tags)
                    sql.execute(self.__create_bookmarks_tags)
                    sql.execute(self.__create_parents)
                    sql.execute(self.__create_bookmark_sync)
                    sql.execute("PRAGMA user_version=%s" % upgrade.version)
            except Exception as e:
                Logger.error("DatabaseBookmarks::__init__(): %s", e)
        else:
            upgrade.upgrade(self)

    def add(self, title, uri, guid, tags, atime=0):
        """
            Add a new bookmark
            @param title as str
            @param uri as str
            @param guid as str
            @param tags as [str]
            @param parent_guid as str
            @param ctime as int
            @return bookmark id as int
        """
        # Find an uniq guid
        while guid is None:
            guid = get_random_string(12)
            if self.exists_guid(guid):
                guid = None

        # Tags first: add_tag() inside the INSERT below waited for this
        # uncommitted write on another connection (deadlock, unless the
        # caller shared a cursor with SqlCursor.add)
        tag_ids = []
        for tag in tags:
            if not tag:
                continue
            tag_id = self.get_tag_id(tag)
            if tag_id is None:
                tag_id = self.add_tag(tag)
            tag_ids.append(tag_id)
        with SqlCursor(self, True) as sql:
            result = sql.execute("INSERT INTO bookmarks\
                                  (title, uri, popularity, guid, atime, mtime)\
                                  VALUES (?, ?, ?, ?, ?, ?)",
                                 (title, uri.rstrip('/'), 0, guid, atime, 0))
            bookmarks_id = result.lastrowid
            for tag_id in tag_ids:
                sql.execute("INSERT INTO bookmarks_tags\
                             (bookmark_id, tag_id) VALUES (?, ?)",
                            (bookmarks_id, tag_id))
            return bookmarks_id

    def remove(self, bookmark_id):
        """
            Remove bookmark from db
            @param bookmark id as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("DELETE FROM bookmarks\
                         WHERE rowid=?", (bookmark_id,))
            sql.execute("DELETE FROM bookmarks_tags\
                         WHERE bookmark_id=?", (bookmark_id,))
            sql.execute("DELETE FROM parents\
                         WHERE bookmark_id=?", (bookmark_id,))

    def add_tag(self, tag):
        """
            Add tag to db, return existing if exists
            @param tag as str
            @return tag id as int
        """
        with SqlCursor(self, True) as sql:
            result = sql.execute("INSERT INTO tags\
                                  (title) VALUES (?)",
                                 (tag,))
            return result.lastrowid

    def del_tag(self, tag):
        """
            Add tag to db, return existing if exists
            @param tag as str
        """
        with SqlCursor(self, True) as sql:
            tag_id = self.get_tag_id(tag)
            if tag_id is None:
                return
            sql.execute("DELETE FROM tags\
                         WHERE rowid=?", (tag_id,))
            sql.execute("DELETE FROM bookmarks_tags\
                         WHERE tag_id=?", (tag_id,))

    def rename_tag(self, old, new):
        """
            Rename tag
            @param old as str
            @param new as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE tags set title=? WHERE title=?", (new, old))

    def get_tags(self, bookmark_id):
        """
            Get tags for bookmark id
            @param bookmark id as int
            @return [str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT tags.title\
                                  FROM tags, bookmarks_tags\
                                  WHERE bookmarks_tags.bookmark_id=?\
                                  AND bookmarks_tags.tag_id=tags.rowid\
                                  ORDER BY title COLLATE LOCALIZED",
                                 (bookmark_id,))
            return list(itertools.chain(*result))

    def has_tag(self, bookmark_id, tag):
        """
            Return True if bookmark id as tag
            @param bookmark id as int
            @param tag as str
            @return bool
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT tags.rowid\
                                  FROM tags, bookmarks_tags\
                                  WHERE tags.title=? COLLATE NOCASE\
                                  AND bookmarks_tags.bookmark_id=?\
                                  AND bookmarks_tags.tag_id=tags.rowid",
                                 (tag, bookmark_id))
            v = result.fetchone()
            if v is not None:
                return True
            return False

    def get_id(self, uri):
        """
            Get id for uri
            @param uri as str
            @return id as int
        """
        if uri is None:
            return None
        with SqlCursor(self) as sql:
            parsed = urlparse(uri.rstrip('/'))
            if not parsed.netloc:
                return None
            search = "%{}{}%".format(parsed.netloc, parsed.path)
            result = sql.execute("SELECT rowid\
                                  FROM bookmarks\
                                  WHERE uri like ?", (search,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def get_id_by_guid(self, guid):
        """
            Get id for guid
            @param guid as str
            @return id as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid\
                                  FROM bookmarks\
                                  WHERE guid=?", (guid,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def get_ids_for_mtime(self, mtime):
        """
            Get ids that need to be synced related to mtime
            @param mtime as int
            @return [int]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid\
                                  FROM bookmarks\
                                  WHERE mtime > ?\
                                  AND uri != guid", (mtime,))
            return list(itertools.chain(*result))

    def get_parent_guid(self, bookmark_id):
        """
            Get parent for bookmark
            @param bookmark id as int
            @return guid as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT parent_guid\
                                  FROM parents\
                                  WHERE bookmark_id=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None and v[0] is not None:
                return v[0]
            return "unfiled"

    def get_parent_name(self, bookmark_id):
        """
            Get parent for bookmark
            @param bookmark id as int
            @return name as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT parent_name\
                                  FROM parents\
                                  WHERE bookmark_id=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None and v[0] is not None:
                return v[0]
            return ""

    def get_title(self, bookmark_id):
        """
            Get bookmark title
            @param bookmark id as int
            @return title as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT title\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return ""

    def get_uri(self, bookmark_id):
        """
            Get bookmark uri
            @param bookmark id as int
            @return uri as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT uri\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return ""

    def get_guid(self, bookmark_id):
        """
            Get bookmark guid
            @param bookmark id as int
            @return guid as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT guid\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def get_guids(self):
        """
            Get all guids
            @return guids as [str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT guid FROM bookmarks")
            return list(itertools.chain(*result))

    def get_children(self, guid):
        """
            Get guid children
            @param guid as str
            @return [str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT bookmarks.guid\
                                  FROM bookmarks, parents\
                                  WHERE parents.parent_guid=?\
                                  AND parents.bookmark_id=bookmarks.rowid\
                                  ORDER BY position ASC", (guid,))
            return list(itertools.chain(*result))

    def is_folder(self, bookmark_id):
        """
            True when this row is a folder: its uri is its guid
            @param bookmark_id as int
            @return bool
        """
        guid = self.get_guid(bookmark_id)
        if not guid:
            return False
        return self.get_uri(bookmark_id) == guid

    def add_folder(self, title, parent_guid):
        """
            Add a folder under parent_guid, after the current children
            @param title as str
            @param parent_guid as str
            @return bookmark id as int
        """
        # add() strips a trailing slash from uri, which would make
        # uri != guid and the row would not be a folder
        guid = None
        while (guid is None or guid != guid.rstrip("/") or
                self.exists_guid(guid)):
            guid = get_random_string(12)
        bookmark_id = self.add(title, guid, guid, [])
        self.set_parent(bookmark_id, parent_guid,
                        self.__parent_display_name(parent_guid))
        self.set_position(bookmark_id, len(self.get_children(parent_guid)))
        return bookmark_id

    def rename_folder(self, bookmark_id, title):
        """
            Rename a folder and the parent_name stored on its children
            @param bookmark_id as int
            @param title as str
        """
        self.set_title(bookmark_id, title)
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE parents\
                         SET parent_name=?\
                         WHERE parent_guid=?",
                        (title, self.get_guid(bookmark_id)))

    def can_move(self, bookmark_id, parent_guid):
        """
            False when parent_guid is this row or a descendant folder
            @param bookmark_id as int
            @param parent_guid as str
            @return bool
        """
        own = self.get_guid(bookmark_id)
        guid = parent_guid
        seen = set()
        while guid and guid not in seen:
            if guid == own:
                return False
            if guid in ("menu", "toolbar", "unfiled", "places"):
                break
            seen.add(guid)
            parent_id = self.get_id_by_guid(guid)
            if parent_id is None:
                break
            guid = self.get_parent_guid(parent_id)
        return True

    def move_bookmark(self, bookmark_id, parent_guid, position=None):
        """
            Move a bookmark under parent_guid
            @param bookmark_id as int
            @param parent_guid as str
            @param position as int or None to append
            @return bool
        """
        if not self.can_move(bookmark_id, parent_guid):
            return False
        self.set_parent(bookmark_id, parent_guid,
                        self.__parent_display_name(parent_guid))
        if position is None:
            position = len(self.get_children(parent_guid))
        self.set_position(bookmark_id, position)
        return True

    def reorder_children(self, parent_guid, ordered_ids):
        """
            Set position to 0..n-1 in this order. Ids are already
            children of parent_guid.
            @param parent_guid as str
            @param ordered_ids as [int]
        """
        with SqlCursor(self, True) as sql:
            position = 0
            for bookmark_id in ordered_ids:
                sql.execute("UPDATE bookmarks\
                             SET position=?\
                             WHERE rowid=?", (position, bookmark_id))
                position += 1

    def delete_folder(self, bookmark_id):
        """
            Delete a folder after moving its children to its parent.
            Root guids and ordinary links are left in place.
            @param bookmark_id as int
            @return bool
        """
        guid = self.get_guid(bookmark_id)
        if (guid in ("menu", "toolbar", "unfiled", "places") or
                not self.is_folder(bookmark_id)):
            return False
        parent_guid = self.get_parent_guid(bookmark_id)
        for child_guid in list(self.get_children(guid)):
            child_id = self.get_id_by_guid(child_guid)
            if child_id is not None:
                self.move_bookmark(child_id, parent_guid)
        self.remove(bookmark_id)
        return True

    def list_children(self, parent_guid):
        """
            Folders and links directly under parent_guid, each in
            position order. unfiled also includes rows with no parent,
            rows under places, and rows whose parent is not a root and
            not an existing folder. The menu, toolbar and unfiled guids
            themselves are never listed.
            @param parent_guid as str
            @return ([(int, str, str)], [(int, str, str)])
        """
        roots = ("menu", "toolbar", "unfiled")
        seen = set()
        ordered = []

        def take(bookmark_id):
            if bookmark_id is None or bookmark_id in seen:
                return
            guid = self.get_guid(bookmark_id)
            if not guid or guid in roots:
                return
            seen.add(bookmark_id)
            ordered.append((self.get_position(bookmark_id), len(ordered),
                            bookmark_id))

        for child_guid in self.get_children(parent_guid):
            take(self.get_id_by_guid(child_guid))
        if parent_guid == "unfiled":
            for bookmark_id, stored_parent in self.__bookmark_parents():
                if bookmark_id in seen:
                    continue
                guid = self.get_guid(bookmark_id)
                if not guid or guid in roots:
                    continue
                if stored_parent is None or stored_parent == "places":
                    take(bookmark_id)
                    continue
                if stored_parent in roots:
                    continue
                parent_id = self.get_id_by_guid(stored_parent)
                if parent_id is None or not self.is_folder(parent_id):
                    take(bookmark_id)
        ordered.sort()
        folders = []
        links = []
        for position, seq, bookmark_id in ordered:
            row = (bookmark_id, self.get_uri(bookmark_id),
                   self.get_title(bookmark_id))
            if self.is_folder(bookmark_id):
                folders.append(row)
            else:
                links.append(row)
        return folders, links

    def get_mtime(self, bookmark_id):
        """
            Get bookmark mtime
            @param bookmark id as int
            @return mtime as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT mtime\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return 0

    def get_position(self, bookmark_id):
        """
            Get bookmark position
            @param bookmark id as int
            @return position as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT position\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return 0

    def get_tag_id(self, title):
        """
            Get tag id
            @param title as str
            @return tag id as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid\
                                  FROM tags\
                                  WHERE title=? COLLATE NOCASE", (title,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def get_tag_title(self, tag_id):
        """
            Get tag id title
            @param tag id as int
            @return title as str
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT tags.title\
                                  FROM tags\
                                  WHERE id=?", (tag_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def get_all_tags(self):
        """
            Get all tags
            @return [rowid, str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid, title\
                                  FROM tags\
                                  ORDER BY title COLLATE LOCALIZED")
            return list(result)

    def get_bookmarks(self, tag_id=None):
        """
            Get all bookmarks
            @param tag id as int
            @return [(id, title, uri)]
        """
        with SqlCursor(self) as sql:
            if tag_id is None:
                result = sql.execute("\
                                SELECT bookmarks.rowid,\
                                       bookmarks.uri,\
                                       bookmarks.title\
                                FROM bookmarks\
                                ORDER BY bookmarks.popularity DESC")
            else:
                result = sql.execute("\
                                SELECT bookmarks.rowid,\
                                       bookmarks.uri,\
                                       bookmarks.title\
                                FROM bookmarks, bookmarks_tags\
                                WHERE bookmarks.rowid=\
                                      bookmarks_tags.bookmark_id\
                                      AND bookmarks_tags.tag_id=?\
                                      AND bookmarks.guid != bookmarks.uri\
                                ORDER BY bookmarks.popularity DESC", (tag_id,))
            return list(result)

    def get_populars(self, limit):
        """
            Get popular bookmarks
            @param limit as bool
            @return [(id, title, uri)]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("\
                            SELECT bookmarks.rowid,\
                                   bookmarks.uri,\
                                   bookmarks.title\
                            FROM bookmarks\
                            WHERE popularity!=0\
                            AND bookmarks.guid != bookmarks.uri\
                            ORDER BY bookmarks.popularity DESC,\
                            bookmarks.atime DESC\
                            LIMIT ?", (limit,))
            return list(result)

    def get_unclassified(self):
        """
            Get bookmarks without tag
            @return [(id, title, uri)]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("\
                            SELECT bookmarks.rowid,\
                                   bookmarks.uri,\
                                   bookmarks.title\
                            FROM bookmarks\
                            WHERE NOT EXISTS (\
                                SELECT bookmark_id FROM bookmarks_tags\
                                WHERE bookmark_id=bookmarks.rowid)\
                            AND bookmarks.guid != bookmarks.uri\
                            ORDER BY bookmarks.popularity DESC")
            return list(result)

    def get_recents(self):
        """
            Get recents bookmarks
            @return [(id, title, uri)]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT bookmarks.rowid,\
                                  bookmarks.uri,\
                                  bookmarks.title\
                                  FROM bookmarks\
                                  WHERE bookmarks.guid != bookmarks.uri\
                                  ORDER BY bookmarks.mtime DESC")
            return list(result)

    def get_popularity(self, bookmark_id):
        """
            Get popularity for bookmark id
            @param bookmark_id as int
            @return popularity as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT popularity\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return v[0]
            return 0

    def get_higher_popularity(self):
        """
            Get higher available popularity
            @return int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT popularity\
                                  FROM bookmarks\
                                  ORDER BY POPULARITY DESC LIMIT 1")
            v = result.fetchone()
            if v is not None:
                return v[0]
            return 0

    def get_avg_popularity(self):
        """
            Return avarage popularity
            @return avarage popularity as int
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT AVG(popularity)\
                                  FROM (SELECT popularity\
                                        FROM bookmarks\
                                        ORDER BY POPULARITY DESC LIMIT 100)")
            v = result.fetchone()
            if v and v[0] > 5:
                return v[0]
            return 5

    def get_startup(self, bookmark_id):
        """
            True if bookmark needs to be loaded at startup
            @param bookmark_id as int
            @return bool
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT startup\
                                  FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is not None:
                return bool(v[0])
            return False

    def get_startup_uris(self):
        """
            Get URIS to load at startup
            @param bookmark_id as int
            @return [str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT uri FROM bookmarks\
                                  WHERE startup=1")
            return list(itertools.chain(*result))

    def set_guid(self, bookmark_id, guid):
        """
            Set bookmark guid
            @param bookmark_id as int
            @param guid as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET guid=?\
                         WHERE rowid=?", (bookmark_id, guid))

    def set_title(self, bookmark_id, title):
        """
            Set bookmark title
            @param bookmark id as int
            @param title as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET title=?\
                         WHERE rowid=?", (title, bookmark_id,))

    def set_uri(self, bookmark_id, uri):
        """
            Set bookmark uri
            @param bookmark id as int
            @param uri as str
            @return bool, False when another bookmark has this uri
        """
        uri = uri.rstrip("/")
        other = self.get_exact_id(uri)
        if other is not None and other != bookmark_id:
            return False
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET uri=?\
                         WHERE rowid=?", (uri, bookmark_id,))
        return True

    def set_popularity(self, bookmark_id, popularity):
        """
            Set bookmark popularity
            @param bookmark id as int
            @param popularity as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET popularity=?\
                         WHERE rowid=?", (popularity, bookmark_id,))

    def set_startup(self, bookmark_id, startup):
        """
            Set bookmark startup value
            @param bookmark id as int
            @param startup as bool
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET startup=?\
                         WHERE rowid=?", (startup, bookmark_id,))

    def set_parent(self, bookmark_id, parent_guid, parent_name):
        """
            Set parent id for bookmark
            @param bookmark_id as int
            @param parent_guid as str
            @param parent_name as str
        """
        with SqlCursor(self, True) as sql:
            result = sql.execute("SELECT parent_guid\
                                  FROM parents\
                                  WHERE bookmark_id=?", (bookmark_id,))
            v = result.fetchone()
            if v is None or v[0] is None:
                sql.execute("INSERT INTO parents\
                             (bookmark_id, parent_guid, parent_name)\
                             VALUES (?, ?, ?)",
                            (bookmark_id, parent_guid, parent_name))
            else:
                sql.execute("UPDATE parents\
                             SET parent_guid=?, parent_name=?\
                             WHERE bookmark_id=?",
                            (parent_guid, parent_name, bookmark_id))

    def set_access_time(self, uri, atime):
        """
            Set bookmark access time
            @param uri as str
            @param atime as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET atime=? where uri=?", (atime, uri.rstrip('/')))

    def set_mtime(self, bookmark_id, mtime):
        """
            Set bookmark sync time
            @param bookmark id as int
            @param mtime as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET mtime=? where rowid=?", (mtime, bookmark_id))

    def set_position(self, bookmark_id, position):
        """
            Set bookmark position
            @param bookmark id as int
            @param mtime as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET position=? where rowid=?", (position,
                                                         bookmark_id))

    def get_match(self, uri, ssl_force=False):
        """
            Try to get best uri matching
            @parma uri as str
            @param ssl_force as bool
            @return str
        """
        with SqlCursor(self) as sql:
            if ssl_force:
                filter = ("https://%{}%".format(uri),)
            else:
                filter = ("http%://%{}%".format(uri),)
            result = sql.execute("SELECT uri\
                                  FROM bookmarks\
                                  WHERE uri like ?\
                                  ORDER BY length(uri) ASC\
                                  LIMIT 1", filter)
            v = result.fetchone()
            if v is not None:
                return v[0]
            return None

    def set_tag_title(self, tag_id, title):
        """
            Set tag id title
            @param tag id as int
            @parma title as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE tags SET title=? WHERE id=?", (title, tag_id,))

    def set_more_popular(self, uri):
        """
            Increment bookmark popularity
            @param uri as str
        """
        with SqlCursor(self, True) as sql:
            uri = uri.rstrip('/')
            result = sql.execute("SELECT popularity FROM bookmarks\
                                  WHERE uri=?", (uri,))
            v = result.fetchone()
            if v is not None:
                sql.execute("UPDATE bookmarks set popularity=?\
                             WHERE uri=?", (v[0] + 1, uri))

    def add_tag_to(self, tag_id, bookmark_id):
        """
            Add tag to bookmark
            @param tag id as int
            @param bookmark id as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("INSERT INTO bookmarks_tags\
                         (bookmark_id, tag_id) VALUES (?, ?)",
                        (bookmark_id, tag_id))

    def del_tag_from(self, tag_id, bookmark_id):
        """
            Remove tag from bookmark
            @param tag id as int
            @param bookmark id as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("DELETE from bookmarks_tags\
                         WHERE bookmark_id=? and tag_id=?",
                        (bookmark_id, tag_id))

    def clean_tags(self):
        """
            Remove orphan tags
        """
        with SqlCursor(self, True) as sql:
            sql.execute("DELETE from tags\
                         WHERE NOT EXISTS (\
                            SELECT bookmarks_tags.rowid\
                            FROM bookmarks, bookmarks_tags\
                            WHERE tags.rowid = bookmarks_tags.tag_id\
                            AND bookmarks.rowid = bookmarks_tags.bookmark_id)")

    def reset_popularity(self, uri):
        """
            Reset popularity for uri
            @param uri as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks SET popularity=0 WHERE uri=?",
                        (uri,))

    def is_empty(self):
        """
            True if db is empty
            @return bool
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid FROM bookmarks LIMIT 1")
            v = result.fetchone()
            if v is None:
                return True
            return False

    def import_html(self, path):
        """
            Import Netscape bookmark HTML, keeping nested folders.
            A file with no H3 still imports links into unfiled.
            @param path as str
        """
        try:
            from bs4 import BeautifulSoup
            f = Gio.File.new_for_path(path)
            if not f.query_exists():
                return
            (status, content, tag) = f.load_contents(None)
            if not status:
                return
            soup = BeautifulSoup(content.decode("utf-8"), "html.parser")
            SqlCursor.add(self)
            try:
                for dl in soup.find_all("dl"):
                    if dl.find_parent("dl") is None:
                        self.__import_html_block(dl, "unfiled", "")
            finally:
                SqlCursor.remove(self)
        except Exception as e:
            Logger.error("DatabaseBookmarks::import_html(): %s", e)

    def import_chromium(self, path):
        """
            Chromium-family importer (Chromium, Chrome, Brave, Vivaldi...)
            bookmark_bar goes under toolbar, other under unfiled, and
            synced becomes a folder under unfiled. Folder names are not tags.
            @param path as str, the profile's "Bookmarks" JSON file
        """
        try:
            import json
            f = Gio.File.new_for_path(path)
            if not f.query_exists():
                return
            (status, content, tag) = f.load_contents(None)
            if not status:
                return
            roots = json.loads(content.decode("utf-8")).get("roots") or {}
            SqlCursor.add(self)
            try:
                bar = roots.get("bookmark_bar") or {}
                self.__import_chromium_children(
                    bar.get("children") or [], "toolbar")
                other = roots.get("other") or {}
                self.__import_chromium_children(
                    other.get("children") or [], "unfiled")
                if "synced" in roots:
                    synced = roots.get("synced") or {}
                    name = synced.get("name") or "Mobile bookmarks"
                    folder_id = self.__existing_folder("unfiled", name)
                    if folder_id is None:
                        folder_id = self.add_folder(name, "unfiled")
                    self.__import_chromium_children(
                        synced.get("children") or [],
                        self.get_guid(folder_id))
            finally:
                SqlCursor.remove(self)
        except Exception as e:
            Logger.error("DatabaseBookmarks::import_chromium(): %s", e)

    def import_firefox(self, profile_dir):
        """
            Mozilla Firefox importer
            @param profile_dir as str, absolute path of the profile
        """
        copy_dir = None
        try:
            SqlCursor.add(self)
            path = os.path.join(profile_dir, "places.sqlite")
            if os.path.exists(path):
                # A running Firefox locks its database: read a copy
                copy_dir = tempfile.mkdtemp(prefix="eolie-import-")
                for suffix in ("", "-wal"):
                    if os.path.exists(path + suffix):
                        shutil.copy(path + suffix, os.path.join(
                            copy_dir, "places.sqlite" + suffix))
                c = sqlite3.connect(
                    os.path.join(copy_dir, "places.sqlite"),
                    timeout=600.0)
                # Add bookmarks
                bookmarks = self.__get_firefox_bookmarks(c)
                for (title, uri, parent_name, bookmark_guid,
                     parent_guid, position) in bookmarks:
                    tags = self.__get_tags_for_firefox_bookmark(c,
                                                                bookmark_guid)
                    bookmark_guid = self.__clean_guid(bookmark_guid)
                    parent_guid = self.__clean_guid(parent_guid)
                    if not uri.startswith('http') or not title:
                        continue
                    uri = uri.rstrip('/')
                    rowid = self.get_id(uri)
                    if rowid is None:
                        # Bookmarks and folder
                        bookmark_id = self.add(title, uri, bookmark_guid,
                                               tags, 0)
                        self.set_parent(bookmark_id, parent_guid,
                                        parent_name)
                        self.set_position(bookmark_id, position)
                # Add folders, we need to get them
                # as Firefox needs children order
                parents = self.__get_firefox_parents(c)
                for (title, parent_name, bookmark_guid,
                     parent_guid, position) in parents:
                    bookmark_guid = self.__clean_guid(bookmark_guid)
                    parent_guid = self.__clean_guid(parent_guid)
                    if not title or bookmark_guid == "root":
                        continue
                    uri = bookmark_guid
                    # get_id() is a LIKE on the netloc, so a guid never
                    # matches. Reuse the folder row that already has it.
                    rowid = self.get_id_by_guid(bookmark_guid)
                    if rowid is None:
                        # Bookmarks and folder
                        bookmark_id = self.add(title, uri, bookmark_guid,
                                               [], 0)
                        self.set_parent(bookmark_id, parent_guid,
                                        parent_name)
                        self.set_position(bookmark_id, position)
                c.close()
            SqlCursor.remove(self)
        except Exception as e:
            Logger.error("DatabaseBookmarks::import_firefox(): %s", e)
        finally:
            if copy_dir is not None:
                shutil.rmtree(copy_dir, ignore_errors=True)

    def exists_guid(self, guid):
        """
            Check if guid exists in db
            @return bool
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT guid FROM bookmarks\
                                  WHERE guid=?", (guid,))
            v = result.fetchone()
            return v is not None

    def search(self, search, limit):
        """
            Search string in db (uri and title)
            @param search as str
            @param limit as int
            @return [(id, title, uri)] as [(int, str, str)]
        """
        words = search.lower().split()
        items = []
        with SqlCursor(self) as sql:
            filters = ()
            for word in words:
                filters += ("%" + word + "%", "%" + word + "%")
            filters += (limit,)

            # Search items matching all words
            request = "SELECT rowid, title, uri\
                       FROM bookmarks WHERE "
            words_copy = list(words)
            while words_copy:
                word = words_copy.pop(0)
                if word:
                    request += " (title LIKE ? OR uri LIKE ?) AND"
            request += " guid != uri ORDER BY length(uri) ASC LIMIT ?"

            result = sql.execute(request, filters)
            items = list(result)
        return items

    def get_exact_id(self, uri):
        """
            Row whose uri column equals uri, slash stripped
            @param uri as str
            @return int or None
        """
        if not uri:
            return None
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid FROM bookmarks\
                                  WHERE uri=?", (uri.rstrip("/"),))
            row = result.fetchone()
            if row is None:
                return None
            return row[0]

    def get_sync_id(self, bookmark_id):
        """
            Floccus id stored for this bookmark, or None
            @param bookmark_id as int
            @return int or None
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT sync_id FROM bookmarks\
                                  WHERE rowid=?", (bookmark_id,))
            v = result.fetchone()
            if v is None or v[0] is None:
                return None
            return v[0]

    def export_xbel(self, path):
        """
            Write a floccus XBEL file. A lock younger than 15 minutes
            blocks the write and is left in place. An existing file that
            is not XBEL (an encrypted sync file, for one) is left as it is.
            @param path as str
            @return bool
        """
        if lock_is_held(path):
            Logger.warning("DatabaseBookmarks::export_xbel(): %s is locked",
                           path)
            return False
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            try:
                with open(path, encoding="utf-8") as handle:
                    head = handle.read(8192)
            except (OSError, UnicodeError) as e:
                Logger.warning(
                    "DatabaseBookmarks::export_xbel(): %s is not XBEL (%s)",
                    path, e)
                return False
            if "<xbel" not in head.lower():
                Logger.warning(
                    "DatabaseBookmarks::export_xbel(): %s is not XBEL", path)
                return False
        try:
            hold_lock(path)
            # New ids are stored before the file is written, in one commit:
            # one per bookmark froze the window for seconds
            SqlCursor.add(self)
            try:
                items = self.__xbel_tree()
            except Exception:
                self.__abort_batch()
                raise
            SqlCursor.remove(self)
            temporary = path + ".temp"
            with open(temporary, "w", encoding="utf-8") as handle:
                handle.write(render_xbel(items))
            os.replace(temporary, path)
            return True
        except Exception as e:
            Logger.error("DatabaseBookmarks::export_xbel(): %s", e)
            return False
        finally:
            free_lock(path)

    def import_xbel(self, path):
        """
            Read a floccus XBEL file. A file that is not XBEL, including
            an encrypted one, changes nothing. Bookmarks already here are
            updated. Bookmarks only here are left.
            @param path as str
            @return bool
        """
        try:
            with open(path, encoding="utf-8") as handle:
                items = parse_xbel(handle.read())
        except Exception as e:
            Logger.warning("DatabaseBookmarks::import_xbel(): %s", e)
            return False
        SqlCursor.add(self)
        try:
            self.__import_xbel_top(items)
        except Exception as e:
            Logger.error("DatabaseBookmarks::import_xbel(): %s", e)
            self.__abort_batch()
            return False
        SqlCursor.remove(self)
        return True

    def export_html(self, path):
        """
            Write a Netscape bookmark file of the folder tree.
            Root headings are the English FOLDER_ROOTS names. The dialog
            translates those; the file does not, so other browsers and the
            exercise can find them.
            @param path as str
        """
        lines = [
            "<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>",
            '<META HTTP-EQUIV="Content-Type" '
            'CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Bookmarks</TITLE>",
            "<H1>Bookmarks</H1>",
            "<DL><p>",
        ]
        for guid, title in FOLDER_ROOTS:
            lines.append("<DT><H3>%s</H3>" % escape(title))
            lines.append("<DL><p>")
            self.__export_html_children(lines, guid)
            lines.append("</DL><p>")
        lines.append("</DL><p>")
        f = Gio.File.new_for_path(path)
        f.replace_contents("\n".join(lines).encode("utf-8"),
                           None, False,
                           Gio.FileCreateFlags.NONE, None)

    def get_cursor(self):
        """
            Return a new sqlite cursor
        """
        try:
            c = sqlite3.connect(self.DB_PATH, timeout=600.0)
            c.create_collation('LOCALIZED', LocalizedCollation())
            c.create_function("noaccents", 1, noaccents)
            return c
        except Exception as e:
            Logger.error("DatabaseBookmarks::get_cursor(): %s", e)
            raise Exception("Database error")

#######################
# PRIVATE             #
#######################
    def __import_chromium_children(self, children, parent_guid):
        """
            Walk a Chromium children array under parent_guid.
            A folder is a folder row. A url is a link with no tags.
            @param children as [dict]
            @param parent_guid as str
        """
        if not isinstance(children, list):
            return
        for position, child in enumerate(children):
            if not isinstance(child, dict):
                continue
            kind = child.get("type")
            if kind == "folder":
                name = child.get("name") or ""
                folder_id = self.__existing_folder(parent_guid, name)
                if folder_id is None:
                    folder_id = self.add_folder(name, parent_guid)
                self.__import_chromium_children(
                    child.get("children") or [],
                    self.get_guid(folder_id))
            elif kind == "url":
                title = child.get("name") or ""
                uri = child.get("url") or ""
                if (not uri.startswith("http") or not title or
                        self.get_exact_id(uri) is not None):
                    continue
                bookmark_id = self.add(title, uri, None, [], 0)
                self.move_bookmark(bookmark_id, parent_guid, position)

    def __existing_folder(self, parent_guid, title, seen=()):
        """
            Folder with this title already under parent_guid.
            An empty title is not reused: two unnamed folders stay two.
            @param parent_guid as str
            @param title as str
            @param seen as set, folders not to use again
            @return bookmark id as int or None
        """
        if not title:
            return None
        folders, unused_links = self.list_children(parent_guid)
        for bookmark_id, uri, child_title in folders:
            if child_title == title and bookmark_id not in seen:
                return bookmark_id
        return None

    def __html_direct(self, node, name):
        """
            First direct child element with this tag name
            @param node as BeautifulSoup element
            @param name as str
            @return element or None
        """
        for child in getattr(node, "children", []):
            if getattr(child, "name", None) == name:
                return child
        return None

    def __html_nested_dl(self, node):
        """
            The folder list under an H3. html.parser does not close a
            Netscape DD, so that DL is often inside the DD rather than
            a sibling of the H3.
            @param node as BeautifulSoup element
            @return element or None
        """
        found = self.__html_direct(node, "dl")
        if found is not None:
            return found
        for child in getattr(node, "children", []):
            if getattr(child, "name", None) != "dd":
                continue
            found = self.__html_direct(child, "dl")
            if found is not None:
                return found
        return None

    def __import_html_block(self, node, parent_guid, heading, label=False):
        """
            Walk a DL, a P html.parser left in its place, or a DD.
            A DD is transparent: an unclosed description becomes the
            parent of every following DT. A label heading (H3 with no
            DL) stays in effect for the rest of this list: those links
            go to unfiled.
            @param node as BeautifulSoup element
            @param parent_guid as str
            @param heading as str, open H3 text, or "" when none is open
            @param label as bool
            @return (heading, label) as (str, bool)
        """
        return self.__import_html_skip(node, None, parent_guid,
                                       heading, label)

    def __import_html_skip(self, node, skip, parent_guid, heading, label):
        """
            Walk children, treating DD as transparent. skip is a DL
            already imported as this heading's folder.
            @param node as BeautifulSoup element
            @param skip as element or None
            @param parent_guid as str
            @param heading as str
            @param label as bool
            @return (heading, label) as (str, bool)
        """
        for child in getattr(node, "children", []):
            if child is skip:
                continue
            name = getattr(child, "name", None)
            if name == "dt":
                heading, label = self.__import_html_dt(
                    child, parent_guid, heading, label)
            elif name == "dd":
                heading, label = self.__import_html_skip(
                    child, skip, parent_guid, heading, label)
            elif name in ("dl", "p"):
                heading, label = self.__import_html_block(
                    child, parent_guid, heading, label)
        return heading, label

    def __import_html_dt(self, dt, parent_guid, heading, label=False):
        """
            An H3 with a nested DL opens a folder. html.parser puts that
            DL, and the next items of this list, inside the DT or inside
            an unclosed DD. Links inside that folder are not tagged with
            its title. An H3 with no DL is only a label: do not add a
            folder, and the following links land in unfiled with that
            text as a tag.
            @param dt as BeautifulSoup element
            @param parent_guid as str
            @param heading as str
            @param label as bool
            @return (heading, label) as (str, bool)
        """
        h3 = self.__html_direct(dt, "h3")
        if h3 is not None:
            title = h3.get_text(strip=True)
            nested = self.__html_nested_dl(dt)
            if nested is not None:
                folder_guid = parent_guid
                if title:
                    folder_id = self.__existing_folder(parent_guid, title)
                    if folder_id is None:
                        folder_id = self.add_folder(title, parent_guid)
                    folder_guid = self.get_guid(folder_id)
                # Empty heading: the folder name is not a tag.
                self.__import_html_block(nested, folder_guid, "", False)
                return self.__import_html_skip(dt, nested, parent_guid,
                                               heading, label)
            if title:
                heading = title
            return self.__import_html_skip(dt, None, "unfiled",
                                           heading, True)
        link_parent = "unfiled" if label else parent_guid
        anchor = self.__html_direct(dt, "a")
        if anchor is not None:
            self.__import_html_link(anchor, link_parent, heading, label)
        follow = "unfiled" if label else parent_guid
        return self.__import_html_skip(dt, None, follow, heading, label)

    def __import_html_link(self, anchor, parent_guid, heading, label=False):
        """
            Import one A. TAGS splits on commas. When TAGS is absent,
            the open heading is a tag only when label is true (an H3
            with no nested folder). A real folder's name is not a tag.
            @param anchor as BeautifulSoup element
            @param parent_guid as str
            @param heading as str
            @param label as bool
        """
        uri = anchor.get("href")
        title = anchor.get_text(strip=True)
        if not uri or not uri.startswith("http") or not title:
            return
        if self.get_exact_id(uri) is not None:
            return
        raw = anchor.get("tags")
        if raw is None:
            tags = [heading] if label and heading else []
        else:
            tags = [part.strip() for part in raw.split(",") if part.strip()]
        bookmark_id = self.add(title, uri, None, tags, 0)
        self.move_bookmark(bookmark_id, parent_guid)

    def __export_html_children(self, lines, parent_guid):
        """
            Append nested H3/DL for folders and A lines for links
            @param lines as [str]
            @param parent_guid as str
        """
        folders, links = self.list_children(parent_guid)
        for bookmark_id, uri, title in folders:
            lines.append("<DT><H3>%s</H3>" % escape(title))
            lines.append("<DL><p>")
            self.__export_html_children(lines, self.get_guid(bookmark_id))
            lines.append("</DL><p>")
        for bookmark_id, uri, title in links:
            tags = ",".join(self.get_tags(bookmark_id))
            attrs = ' HREF="%s"' % escape(uri, quote=True)
            if tags:
                attrs += ' TAGS="%s"' % escape(tags, quote=True)
            lines.append("<DT><A%s>%s</A>" % (attrs, escape(title)))

    def __abort_batch(self):
        """
            Close the shared cursor without committing
        """
        from threading import current_thread
        from eolie.define import App
        name = current_thread().getName() + self.__class__.__name__
        cursor = App().cursors.pop(name, None)
        if cursor is not None:
            cursor.close()

    def __sync_href(self, bookmark_id):
        """
            Address to write in an XBEL file. Eolie keeps addresses without
            their last slash. The one the file had is used while it is still
            this bookmark's address.
            @param bookmark_id as int
            @return str
        """
        uri = self.get_uri(bookmark_id)
        with SqlCursor(self) as sql:
            v = sql.execute("SELECT sync_href FROM bookmarks\
                             WHERE rowid=?", (bookmark_id,)).fetchone()
        if v is not None and v[0] and v[0].rstrip("/") == uri:
            return v[0]
        return uri

    def __set_sync_href(self, bookmark_id, href):
        """
            @param bookmark_id as int
            @param href as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks SET sync_href=?\
                         WHERE rowid=?", (href, bookmark_id))

    def __unseen_link(self, href, parent_guid, seen):
        """
            Bookmark with this address that the file has not named yet, the
            one in this folder first
            @param href as str
            @param parent_guid as str
            @param seen as set
            @return int or None
        """
        with SqlCursor(self) as sql:
            rows = [row[0] for row in sql.execute(
                "SELECT rowid FROM bookmarks WHERE uri=? ORDER BY rowid",
                (href,))]
        rows = [row for row in rows if row not in seen]
        for row in rows:
            if self.get_parent_guid(row) == parent_guid:
                return row
        return rows[0] if rows else None

    def __set_sync_id(self, bookmark_id, sync_id):
        """
            @param bookmark_id as int
            @param sync_id as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks SET sync_id=?\
                         WHERE rowid=?", (sync_id, bookmark_id))

    def __sync_owner(self, sync_id):
        """
            Who already stores this floccus id
            @param sync_id as int
            @return ("bookmark", int) or ("root", str) or None
        """
        if not sync_id:
            return None
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid FROM bookmarks\
                                  WHERE sync_id=?", (sync_id,))
            v = result.fetchone()
            if v is not None:
                return ("bookmark", v[0])
            result = sql.execute("SELECT guid FROM bookmark_sync\
                                  WHERE sync_id=?", (sync_id,))
            v = result.fetchone()
            if v is not None:
                return ("root", v[0])
        return None

    def __fresh_sync_id(self, used):
        """
            Next positive id, skipping ones already stored or chosen
            @param used as set
            @return int
        """
        floor = 0
        with SqlCursor(self) as sql:
            result = sql.execute(
                "SELECT MAX(n) FROM ("
                "SELECT sync_id AS n FROM bookmarks WHERE sync_id > 0 "
                "UNION ALL "
                "SELECT sync_id AS n FROM bookmark_sync WHERE sync_id > 0)")
            v = result.fetchone()
            if v is not None and v[0] is not None:
                floor = v[0]
        for taken in used:
            if isinstance(taken, int) and taken > floor:
                floor = taken
        chosen = floor + 1
        used.add(chosen)
        return chosen

    def __accept_sync_id(self, explicit, kind, key, used):
        """
            The id to store. An explicit id that another row already
            has is left there, and this row gets a new positive one.
            0 is not an id.
            @param explicit as int or None
            @param kind as str
            @param key as int or str
            @param used as set
            @return int
        """
        if not explicit:
            return self.__fresh_sync_id(used)
        owner = self.__sync_owner(explicit)
        if owner is None or owner == (kind, key):
            used.add(explicit)
            return explicit
        Logger.warning(
            "DatabaseBookmarks::import_xbel(): id %s is already used",
            explicit)
        return self.__fresh_sync_id(used)

    def __claim_sync_id(self, current, used):
        """
            An id for export. Keep a stored one, including a negative
            derived id. Never 0.
            @param current as int or None
            @param used as set
            @return int
        """
        if isinstance(current, int) and current != 0 and current not in used:
            used.add(current)
            return current
        return self.__fresh_sync_id(used)

    def __root_sync_id(self, guid):
        """
            @param guid as str
            @return int or None
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT sync_id FROM bookmark_sync\
                                  WHERE guid=?", (guid,))
            v = result.fetchone()
            if v is None:
                return None
            return v[0]

    def __set_root_sync_id(self, guid, sync_id):
        """
            @param guid as str
            @param sync_id as int
        """
        with SqlCursor(self, True) as sql:
            sql.execute("INSERT INTO bookmark_sync (guid, sync_id)\
                         VALUES (?, ?)\
                         ON CONFLICT(guid) DO UPDATE\
                         SET sync_id=excluded.sync_id", (guid, sync_id))

    def __replace_tags(self, bookmark_id, tags):
        """
            @param bookmark_id as int
            @param tags as [str]
        """
        with SqlCursor(self, True) as sql:
            sql.execute("DELETE FROM bookmarks_tags\
                         WHERE bookmark_id=?", (bookmark_id,))
        for tag in tags or []:
            if not tag:
                continue
            tag_id = self.get_tag_id(tag)
            if tag_id is None:
                tag_id = self.add_tag(tag)
            self.add_tag_to(tag_id, bookmark_id)
        self.clean_tags()

    def __xbel_tree(self):
        """
            The three roots, plus a Mobile Bookmarks folder lifted out
            of Other Bookmarks
            @return [XbelItem]
        """
        used = set()
        items = []
        lifted = []
        for guid, title in FOLDER_ROOTS:
            current = self.__root_sync_id(guid)
            sync_id = self.__claim_sync_id(current, used)
            if sync_id != current:
                self.__set_root_sync_id(guid, sync_id)
            folder = XbelItem("folder", title, sync_id)
            folder.children = self.__xbel_children(guid, used)
            if guid == "unfiled":
                stayed = []
                for child in folder.children:
                    if (child.kind == "folder" and
                            child.title == MOBILE_TITLE):
                        lifted.append(child)
                    else:
                        stayed.append(child)
                folder.children = stayed
            items.append(folder)
        items.extend(lifted)
        return items

    def __xbel_children(self, parent_guid, used):
        """
            Children in position order. Other Bookmarks also includes
            rows that have no real parent.
            @param parent_guid as str
            @param used as set
            @return [XbelItem]
        """
        rows = []
        seen = set()
        for guid in self.get_children(parent_guid):
            bookmark_id = self.get_id_by_guid(guid)
            if bookmark_id is None or bookmark_id in seen:
                continue
            seen.add(bookmark_id)
            rows.append(bookmark_id)
        if parent_guid == "unfiled":
            folders, links = self.list_children("unfiled")
            extra = []
            for bookmark_id, uri, title in folders + links:
                if bookmark_id not in seen:
                    extra.append((self.get_position(bookmark_id),
                                  bookmark_id))
            for position, bookmark_id in sorted(extra):
                rows.append(bookmark_id)
                seen.add(bookmark_id)
        children = []
        for bookmark_id in rows:
            current = self.get_sync_id(bookmark_id)
            sync_id = self.__claim_sync_id(current, used)
            if sync_id != current:
                self.__set_sync_id(bookmark_id, sync_id)
            title = self.get_title(bookmark_id) or ""
            if self.is_folder(bookmark_id):
                item = XbelItem("folder", title, sync_id)
                item.children = self.__xbel_children(
                    self.get_guid(bookmark_id), used)
            else:
                item = XbelItem("bookmark", title, sync_id,
                                self.__sync_href(bookmark_id),
                                self.get_tags(bookmark_id))
            children.append(item)
        return children

    def __bookmark_for_sync_id(self, sync_id, want_folder):
        """
            Bookmark row with this id, when it is the kind asked for.
            A folder id is not used to overwrite a link, or the reverse.
            @param sync_id as int or None
            @param want_folder as bool
            @return int or None
        """
        owner = self.__sync_owner(sync_id)
        if owner is None or owner[0] != "bookmark":
            return None
        bookmark_id = owner[1]
        if self.is_folder(bookmark_id) != want_folder:
            return None
        return bookmark_id

    def __import_xbel_top(self, items):
        """
            @param items as [XbelItem]
        """
        used = set()
        # Rows this file has already named. The same address in two folders,
        # or two folders with one title, are separate bookmarks.
        self.__import_seen = set()
        for position, item in enumerate(items):
            if item.kind == "folder" and item.title in ROOT_BY_TITLE:
                guid = ROOT_BY_TITLE[item.title]
                self.__keep_root_id(guid, item.item_id, used)
                self.__import_xbel_children(item.children, guid, used)
            elif item.kind == "folder":
                self.__import_xbel_folder(item, "unfiled", position, used)
            elif item.kind == "bookmark":
                self.__import_xbel_bookmark(item, "unfiled", position, used)

    def __keep_root_id(self, guid, explicit, used):
        """
            @param guid as str
            @param explicit as int or None
            @param used as set
        """
        if not explicit:
            current = self.__root_sync_id(guid)
            if current:
                used.add(current)
                return
            self.__set_root_sync_id(guid, self.__fresh_sync_id(used))
            return
        chosen = self.__accept_sync_id(explicit, "root", guid, used)
        self.__set_root_sync_id(guid, chosen)

    def __import_xbel_children(self, children, parent_guid, used):
        """
            @param children as [XbelItem]
            @param parent_guid as str
            @param used as set
        """
        for position, child in enumerate(children):
            if child.kind == "folder":
                self.__import_xbel_folder(child, parent_guid, position, used)
            else:
                self.__import_xbel_bookmark(child, parent_guid, position,
                                            used)

    def __import_xbel_folder(self, item, parent_guid, position, used):
        """
            @param item as XbelItem
            @param parent_guid as str
            @param position as int
            @param used as set
        """
        title = item.title or ""
        bookmark_id = self.__bookmark_for_sync_id(item.item_id, True)
        if bookmark_id in self.__import_seen:
            bookmark_id = None
        if bookmark_id is None:
            bookmark_id = self.__existing_folder(parent_guid, title,
                                                 self.__import_seen)
        if bookmark_id is None:
            bookmark_id = self.add_folder(title, parent_guid)
        else:
            if (self.get_title(bookmark_id) or "") != title:
                self.rename_folder(bookmark_id, title)
            if self.get_parent_guid(bookmark_id) != parent_guid:
                self.move_bookmark(bookmark_id, parent_guid, position)
        self.__import_seen.add(bookmark_id)
        self.set_position(bookmark_id, position)
        sync_id = self.__accept_sync_id(
            item.item_id, "bookmark", bookmark_id, used)
        self.__set_sync_id(bookmark_id, sync_id)
        self.__import_xbel_children(
            item.children, self.get_guid(bookmark_id), used)

    def __import_xbel_bookmark(self, item, parent_guid, position, used):
        """
            @param item as XbelItem
            @param parent_guid as str
            @param position as int
            @param used as set
        """
        href = (item.href or "").strip().rstrip("/")
        if not href:
            return
        bookmark_id = self.__bookmark_for_sync_id(item.item_id, False)
        if bookmark_id in self.__import_seen:
            bookmark_id = None
        if bookmark_id is None:
            bookmark_id = self.__unseen_link(href, parent_guid,
                                             self.__import_seen)
        if bookmark_id is not None and self.is_folder(bookmark_id):
            bookmark_id = None
        title = item.title or ""
        if bookmark_id is None:
            bookmark_id = self.add(title or href, href, None,
                                   [tag for tag in item.tags if tag], 0)
            self.move_bookmark(bookmark_id, parent_guid, position)
        else:
            if (self.get_title(bookmark_id) or "") != title:
                self.set_title(bookmark_id, title)
            if self.get_uri(bookmark_id) != href:
                if not self.set_uri(bookmark_id, href):
                    Logger.warning(
                        "DatabaseBookmarks::import_xbel(): kept %s",
                        self.get_uri(bookmark_id))
            if self.get_parent_guid(bookmark_id) != parent_guid:
                self.move_bookmark(bookmark_id, parent_guid, position)
            self.__replace_tags(bookmark_id, item.tags)
        self.__import_seen.add(bookmark_id)
        self.__set_sync_href(bookmark_id, item.href.strip())
        self.set_position(bookmark_id, position)
        sync_id = self.__accept_sync_id(
            item.item_id, "bookmark", bookmark_id, used)
        self.__set_sync_id(bookmark_id, sync_id)

    def __parent_display_name(self, parent_guid):
        """
            English name stored on parents.parent_name
            @param parent_guid as str
            @return str
        """
        for guid, title in FOLDER_ROOTS:
            if guid == parent_guid:
                return title
        return self.get_title(self.get_id_by_guid(parent_guid))

    def __bookmark_parents(self):
        """
            Every bookmark and the parent guid actually stored for it.
            No parents row is None, not the unfiled get_parent_guid
            fallback, so a loose bookmark is not counted twice.
            @return [(int, str or None)]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT bookmarks.rowid,\
                                         parents.parent_guid\
                                  FROM bookmarks\
                                  LEFT JOIN parents\
                                  ON parents.bookmark_id=bookmarks.rowid\
                                  ORDER BY bookmarks.position ASC,\
                                           bookmarks.rowid ASC,\
                                           parents.id ASC")
            return list(result)

    def __get_firefox_bookmarks(self, c):
        """
            Return firefox bookmarks
            @param c as Sqlite cursor
            @return (title, url, parent title, guid, parent guid, position)
             as (str, str, str, str, str, int)
        """
        result = c.execute("SELECT bookmarks.title,\
                                   moz_places.url,\
                                   parent.title,\
                                   bookmarks.guid,\
                                   parent.guid,\
                                   bookmarks.position\
                            FROM moz_bookmarks AS bookmarks,\
                                 moz_bookmarks AS parent,\
                                 moz_places\
                            WHERE bookmarks.fk=moz_places.id\
                            AND parent.id=bookmarks.parent\
                            AND bookmarks.type=1")
        return list(result)

    def __get_tags_for_firefox_bookmark(self, c, guid):
        """
            Return firefox bookmarks
            @param c as Sqlite cursor
            @param guid as str
            @return (title, url, parent title, guid, parent guid, position)
             as (str, str, str, str, str, int)
        """
        result = c.execute("SELECT parent.title\
                            FROM moz_bookmarks AS bookmarks,\
                                 moz_bookmarks AS tag,\
                                 moz_bookmarks AS parent\
                            WHERE bookmarks.fk=tag.fk\
                            AND tag.fk=bookmarks.fk\
                            AND tag.title is null\
                            AND parent.id=tag.parent\
                            AND bookmarks.guid=?", (guid,))
        return list(itertools.chain(*result))

    def __get_firefox_parents(self, c):
        """
            Return firefox parents
            @param c as Sqlite cursor
            @return (title, parent title, guid, parent guid, position)
             as (str, str, str, str, str, int)
        """
        result = c.execute("SELECT bookmarks.title,\
                                   parent.title,\
                                   bookmarks.guid,\
                                   parent.guid,\
                                   bookmarks.position\
                            FROM moz_bookmarks AS bookmarks,\
                                 moz_bookmarks AS parent\
                            WHERE parent.id=bookmarks.parent\
                            AND bookmarks.type=2")
        return list(result)

    def __clean_guid(self, guid):
        """
            Clean guid to match sync API
            @param guid as str
            @return str
        """
        if guid == "root________":
            return "places"
        elif guid == "menu________":
            return "menu"
        elif guid == "toolbar_____":
            return "toolbar"
        elif guid == "unfiled_____":
            return "unfiled"
        elif guid == "mobile______":
            return "mobile"
        else:
            return guid
