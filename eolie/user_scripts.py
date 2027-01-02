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
import sqlite3
import time

from gi.repository import Gio, GLib, GObject

from eolie.define import App, EOLIE_DATA_PATH
from eolie.logger import Logger
from eolie.user_script import UserScript, with_header
from eolie.user_script_install import read_file, source_of

# Saved settings of one script, as JSON text in UTF-8
MAX_VALUES = 5 * 1024 * 1024
MAX_KEYS = 20000
# Deleted settings that are remembered, for the pages that still have them
MAX_DELETED = 1000
# Pages one script may open in so many seconds, from all pages together: a
# script that runs on what it opens would go on for ever
MAX_OPENED = 20
OPENED_TIME = 60


def value_size(key, value):
    """
        Bytes a setting takes
        @param key as str
        @param value as str
        @return int
    """
    return len(key.encode("utf-8", "replace")) + \
        len(value.encode("utf-8", "replace"))


class StoredScript:
    """
        A script of the list
    """

    def __init__(self, script_id, script, enabled, private):
        """
            Init script
            @param script_id as str
            @param script as UserScript
            @param enabled as bool
            @param private as bool, runs in private pages
        """
        self.id = script_id
        self.script = script
        self.enabled = enabled
        self.private = private
        # When it opened its last pages
        self.opened = []
        # Sites it ran on since Eolie started, not in private pages
        self.hosts = set()
        # Changes with everything a page is given
        self.revision = 1
        # address -> (mime type, bytes)
        self.files = {}
        # key -> JSON text
        self.values = {}
        # Bytes of keys and values
        self.size = 0
        # key -> revision of its last change, oldest first
        self.changes = {}
        self.values_revision = 0
        # Deletions up to this revision are forgotten
        self.forgotten = 0

    @property
    def missing_files(self):
        """
            Files the script needs and Eolie has not
            @return [str]
        """
        return [uri for uri in self.script.files if uri not in self.files]


class UserScripts(GObject.Object):
    """
        The user scripts and styles, and what the scripts save
    """

    __gsignals__ = {
        # A script was added, removed or changed
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # A script saved something: (script id, who saved it)
        "values-changed": (GObject.SignalFlags.RUN_FIRST, None,
                           (str, GObject.TYPE_PYOBJECT)),
    }

    __TABLES = (
        """CREATE TABLE IF NOT EXISTS scripts (
               id TEXT PRIMARY KEY,
               position REAL NOT NULL,
               is_style INT NOT NULL,
               enabled INT NOT NULL,
               private INT NOT NULL,
               uri TEXT NOT NULL,
               text TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS files (
               script TEXT NOT NULL,
               uri TEXT NOT NULL,
               mime TEXT NOT NULL,
               content BLOB NOT NULL,
               PRIMARY KEY (script, uri))""",
        """CREATE TABLE IF NOT EXISTS script_values (
               script TEXT NOT NULL,
               key TEXT NOT NULL,
               value TEXT NOT NULL,
               PRIMARY KEY (script, key))""")

    def __init__(self):
        """
            Load the scripts
        """
        GObject.Object.__init__(self)
        self.__scripts = {}
        self.__dirty = set()
        self.__flush_id = None
        GLib.mkdir_with_parents(EOLIE_DATA_PATH, 0o0750)
        self.__sql = sqlite3.connect(
            os.path.join(EOLIE_DATA_PATH, "user_scripts.db"))
        with self.__sql:
            for table in self.__TABLES:
                self.__sql.execute(table)
        self.__load()
        self.__import_old_setting()

    def add(self, text, is_style=False, files=None, uri=None):
        """
            Add a script. One with the same name and namespace, from the
            same address, is replaced: it keeps its switches and what it
            saved.
            @param text as str
            @param is_style as bool
            @param files as {address: (mime type, bytes)}
            @param uri as str, where it came from
            @return StoredScript
        """
        script = UserScript(text, is_style, uri)
        stored = self.find(script)
        if stored is None:
            stored = StoredScript(GLib.uuid_string_random().replace("-", ""),
                                  script, True, False)
            self.__scripts[stored.id] = stored
        self.__update(stored, script, files or {})
        return stored

    def set_text(self, script_id, text, files=None):
        """
            Change the text of a script
            @param script_id as str
            @param text as str
            @param files as {address: (mime type, bytes)}
        """
        stored = self.__scripts[script_id]
        self.__update(stored, UserScript(text, stored.script.is_style,
                                         stored.script.uri), files or {})

    def set_enabled(self, script_id, enabled):
        """
            Switch a script on or off
            @param script_id as str
            @param enabled as bool
        """
        self.__set_switch(script_id, "enabled", enabled)

    def set_private(self, script_id, private):
        """
            Let a script run in private pages
            @param script_id as str
            @param private as bool
        """
        self.__set_switch(script_id, "private", private)

    def remove(self, script_id):
        """
            Remove a script and everything it saved
            @param script_id as str
        """
        if self.__scripts.pop(script_id, None) is None:
            return
        self.__dirty = {d for d in self.__dirty if d[0] != script_id}
        with self.__sql:
            self.__sql.execute("DELETE FROM scripts WHERE id=?", (script_id,))
            for table in ("files", "script_values"):
                self.__sql.execute("DELETE FROM %s WHERE script=?" % table,
                                   (script_id,))
        self.emit("changed")

    def get(self, script_id):
        """
            Get a script
            @param script_id as str
            @return StoredScript or None
        """
        return self.__scripts.get(script_id)

    def find(self, script):
        """
            The script of the list that script is another version of. The
            same name from another address is another script: it must not
            get what the first one saved.
            @param script as UserScript
            @return StoredScript or None
        """
        for stored in self.find_named(script):
            if source_of(stored.script) == source_of(script):
                return stored
        return None

    def find_named(self, script):
        """
            The scripts of the list with the same name and namespace
            @param script as UserScript
            @return [StoredScript]
        """
        return [stored for stored in self.__scripts.values()
                if script.name and stored.script.key == script.key]

    def set_value(self, script_id, key, value, source=None):
        """
            Save a setting of a script
            @param script_id as str
            @param key as str
            @param value as str, JSON, or None to remove it
            @param source as object, not told about the change
            @return bool, False when there is no room for it
        """
        stored = self.__scripts.get(script_id)
        if stored is None:
            return False
        old = stored.values.get(key)
        if old == value:
            return True
        size = stored.size - (0 if old is None else value_size(key, old))
        if value is not None:
            size += value_size(key, value)
            if size > MAX_VALUES or (
                    old is None and len(stored.values) >= MAX_KEYS):
                Logger.warning("User script %s: too much to save",
                               stored.script.name)
                return False
            stored.values[key] = value
        else:
            del stored.values[key]
        stored.size = size
        stored.values_revision += 1
        stored.changes.pop(key, None)
        stored.changes[key] = stored.values_revision
        if len(stored.changes) > len(stored.values) + 2 * MAX_DELETED:
            self.__forget_deleted(stored)
        stored.revision += 1
        self.__dirty.add((script_id, key))
        # A script can save in a loop: write once
        if self.__flush_id is None:
            self.__flush_id = GLib.timeout_add(500, self.__on_flush_timeout)
        self.emit("values-changed", script_id, source)
        return True

    def may_open(self, script_id):
        """
            Count a page that a script wants to open
            @param script_id as str
            @return bool, False when it opened too many
        """
        stored = self.__scripts.get(script_id)
        if stored is None:
            return False
        now = time.monotonic()
        stored.opened = [at for at in stored.opened if now - at < OPENED_TIME]
        if len(stored.opened) >= MAX_OPENED:
            return False
        stored.opened.append(now)
        return True

    def changes_since(self, script_id, revision):
        """
            What was saved after revision
            @param script_id as str
            @param revision as int
            @return (int, [[str, str or None]], bool), None if nothing
                    was. True: these are all there are, others are deleted.
        """
        stored = self.__scripts.get(script_id)
        if stored is None or stored.values_revision <= revision:
            return None
        if revision < stored.forgotten:
            return (stored.values_revision,
                    [[key, value] for (key, value) in stored.values.items()],
                    True)
        changes = []
        for (key, at) in reversed(stored.changes.items()):
            if at <= revision:
                break
            changes.append([key, stored.values.get(key)])
        changes.reverse()
        return (stored.values_revision, changes, False)

    def flush(self):
        """
            Write what the scripts saved
        """
        if self.__flush_id is not None:
            GLib.source_remove(self.__flush_id)
            self.__flush_id = None
        dirty = self.__dirty
        self.__dirty = set()
        try:
            with self.__sql:
                for (script_id, key) in dirty:
                    value = self.__scripts[script_id].values.get(key)
                    try:
                        if value is None:
                            self.__sql.execute(
                                "DELETE FROM script_values "
                                "WHERE script=? AND key=?", (script_id, key))
                        else:
                            self.__sql.execute(
                                "INSERT OR REPLACE INTO script_values "
                                "VALUES (?, ?, ?)", (script_id, key, value))
                    except UnicodeError:
                        # Only this one is lost
                        Logger.warning("UserScripts::flush(): not text: %r",
                                       key[:80])
        except sqlite3.Error as e:
            Logger.error("UserScripts::flush(): %s", e)
            # With the next change, or when Eolie is closed
            self.__dirty |= dirty

    @property
    def scripts(self):
        """
            All scripts, oldest first
            @return [StoredScript]
        """
        return list(self.__scripts.values())

#######################
# PRIVATE             #
#######################
    def __load(self):
        """
            Read the list
        """
        for (script_id, is_style, enabled, private, uri, text) in \
                self.__sql.execute("SELECT id, is_style, enabled, private, "
                                   "uri, text FROM scripts "
                                   "ORDER BY position"):
            self.__scripts[script_id] = StoredScript(
                script_id, UserScript(text, bool(is_style), uri),
                bool(enabled), bool(private))
        for (script_id, uri, mime, content) in self.__sql.execute(
                "SELECT script, uri, mime, content FROM files"):
            if script_id in self.__scripts:
                self.__scripts[script_id].files[uri] = (mime, content)
        for (script_id, key, value) in self.__sql.execute(
                "SELECT script, key, value FROM script_values"):
            if script_id in self.__scripts:
                stored = self.__scripts[script_id]
                stored.values[key] = value
                stored.size += value_size(key, value)

    def __forget_deleted(self, stored):
        """
            Forget the oldest deletions of a script that deletes a lot
            @param stored as StoredScript
        """
        deleted = [(key, at) for (key, at) in stored.changes.items()
                   if key not in stored.values]
        for (key, at) in deleted[:-MAX_DELETED]:
            del stored.changes[key]
            stored.forgotten = at

    def __import_old_setting(self):
        """
            Up to 0.13.4 there was one script, for every site
        """
        uri = App().settings.get_value("user-script-uri").get_string()
        if not uri:
            return
        try:
            f = Gio.File.new_for_uri(uri)
            text = read_file(f).decode("utf-8", "replace")
            self.add(with_header(text, f.get_basename() or "", False))
        except ValueError as e:
            Logger.warning("User script %s: %s", uri, e)
        except GLib.Error as e:
            # The file was gone: it did not run either
            Logger.warning("User script %s: %s", uri, e.message)
            if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
                return
        App().settings.reset("user-script-uri")

    def __update(self, stored, script, files):
        """
            Give a script another text
            @param stored as StoredScript
            @param script as UserScript
            @param files as {address: (mime type, bytes)}
        """
        stored.script = script
        stored.files = {uri: content for (uri, content) in
                        {**stored.files, **files}.items()
                        if uri in script.files}
        stored.revision += 1
        with self.__sql:
            self.__sql.execute(
                "INSERT INTO scripts VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET text=excluded.text, "
                "uri=excluded.uri",
                (stored.id, time.time(), script.is_style, stored.enabled,
                 stored.private, script.uri, script.text))
            self.__sql.execute("DELETE FROM files WHERE script=?",
                               (stored.id,))
            self.__sql.executemany(
                "INSERT INTO files VALUES (?, ?, ?, ?)",
                [(stored.id, uri, mime, content)
                 for (uri, (mime, content)) in stored.files.items()])
        self.emit("changed")

    def __set_switch(self, script_id, name, value):
        """
            Change a switch
            @param script_id as str
            @param name as str, "enabled" or "private"
            @param value as bool
        """
        stored = self.__scripts.get(script_id)
        if stored is None or getattr(stored, name) == value:
            return
        setattr(stored, name, value)
        with self.__sql:
            self.__sql.execute("UPDATE scripts SET %s=? WHERE id=?" % name,
                               (value, script_id))
        self.emit("changed")

    def __on_flush_timeout(self):
        """
            Write what the scripts saved
        """
        self.__flush_id = None
        self.flush()
        return GLib.SOURCE_REMOVE


def dumps(value):
    """
        JSON that can stand in a script as it is
        @param value as object
        @return str
    """
    return json.dumps(value, ensure_ascii=True)
