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

from gi.repository import GLib

import sqlite3
import itertools
from hashlib import sha256
from urllib.parse import urlparse
from threading import Lock

from eolie.sqlcursor import SqlCursor
from eolie.define import EOLIE_DATA_PATH, Type
from eolie.logger import Logger
from eolie.database_upgrade import DatabaseUpgrade
from eolie.utils import get_resource_path, get_safe_netloc


class DatabaseSettings:
    """
        Store various settings for webpage
    """

    # Allows to return someting if not result
    __DEFAULTS = {"audio": 1}
    # SQLite documentation:
    # In SQLite, a column with type INTEGER PRIMARY KEY
    # is an alias for the ROWID.
    # Here, we define an id INT PRIMARY KEY but never feed it,
    # this make VACUUM not destroy rowids...
    __create_settings = '''CREATE TABLE settings (
                                           id INTEGER PRIMARY KEY,
                                           netloc TEXT NOT NULL,
                                           chooser_uri TEXT,
                                           languages TEXT,
                                           zoom INT,
                                           accept_tls INT NOT NULL DEFAULT 0,
                                           night_mode INT,
                                           pinned INT NOT NULL DEFAULT 0,
                                           geolocation INT,
                                           user_agent TEXT,
                                           audio INT NOT NULL DEFAULT 1
                                           )'''
    __create_pinned = '''CREATE TABLE pinned (
                                       netloc TEXT NOT NULL,
                                       space TEXT NOT NULL,
                                       PRIMARY KEY (netloc, space)
                                       )'''
    __create_tls_exceptions = '''CREATE TABLE tls_exceptions (
                                       site TEXT NOT NULL,
                                       certificate TEXT NOT NULL,
                                       PRIMARY KEY (site, certificate)
                                       )'''

    def __init__(self):
        """
            Create database tables or manage update if needed
            @param suffix as str
        """
        self.thread_lock = Lock()
        self.__DB_PATH = "%s/settings.db" % EOLIE_DATA_PATH
        upgrade = DatabaseUpgrade(Type.SETTINGS)
        if not GLib.file_test(self.__DB_PATH, GLib.FileTest.IS_REGULAR):
            try:
                if not GLib.file_test(EOLIE_DATA_PATH, GLib.FileTest.IS_DIR):
                    GLib.mkdir_with_parents(EOLIE_DATA_PATH, 0o0750)
                # Create db schema
                with SqlCursor(self, True) as sql:
                    sql.execute(self.__create_settings)
                    sql.execute(self.__create_pinned)
                    sql.execute(self.__create_tls_exceptions)
                    sql.execute("PRAGMA user_version=%s" % upgrade.version)
            except Exception as e:
                Logger.error("DatabaseSettings::__init__(): %s", e)
        else:
            upgrade.upgrade(self)

    def set(self, option, uri, status):
        """
            Set option for URI to value
            @param option as str
            @param uri as str
            @param status as object
        """
        parsed = urlparse(uri)
        if parsed.scheme not in ["http", "https"]:
            return
        try:
            netloc = get_safe_netloc(uri)
            with SqlCursor(self, True) as sql:
                result = sql.execute("SELECT rowid FROM settings\
                                      WHERE netloc=?", (netloc,))
                v = result.fetchone()
                if v is not None:
                    sql.execute("UPDATE settings\
                                 SET %s=?\
                                 WHERE netloc=?" % option,
                                (status, netloc))
                else:
                    sql.execute("INSERT INTO settings\
                                          (netloc, %s)\
                                          VALUES (?, ?)" % option,
                                (netloc, status))
        except Exception as e:
            Logger.error("DatabaseSettings::set(): %s", e)

    def get(self, option, uri):
        """
            Get option for URI
            @param option as str
            @param uri as str
            @return object
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT %s FROM settings\
                                  WHERE netloc=?" % option,
                                 (get_safe_netloc(uri),))
            v = result.fetchone()
            if v is not None:
                return v[0]
            if option in self.__DEFAULTS.keys():
                return self.__DEFAULTS[option]
            return None

    def accept_tls(self, uri, certificate):
        """
            Remember that this certificate is accepted for this site
            @param uri as str
            @param certificate as Gio.TlsCertificate
        """
        site = self.__tls_site(uri)
        if site is None:
            return
        with SqlCursor(self, True) as sql:
            sql.execute("INSERT OR IGNORE INTO tls_exceptions VALUES (?, ?)",
                        (site, self.__tls_fingerprint(certificate)))

    def accepts_tls(self, uri, certificate=None):
        """
            True if this certificate is accepted for this site
            @param uri as str
            @param certificate as Gio.TlsCertificate, None for any
            @return bool
        """
        site = self.__tls_site(uri)
        if site is None:
            return False
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT certificate FROM tls_exceptions\
                                  WHERE site=?", (site,))
            accepted = [v[0] for v in result]
        if certificate is None:
            return bool(accepted)
        return self.__tls_fingerprint(certificate) in accepted

    def forget_tls(self, uri):
        """
            Accept no bad certificate for this site any more
            @param uri as str
        """
        with SqlCursor(self, True) as sql:
            sql.execute("DELETE FROM tls_exceptions WHERE site=?",
                        (self.__tls_site(uri),))

    def get_languages(self, uri):
        """
            Get languages for uri
            @param uri as str
            @return codes as [str]
            @raise if not found
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT languages FROM settings\
                                  WHERE netloc=?", (get_safe_netloc(uri),))
            v = result.fetchone()
            if v is not None:
                languages = v[0]
                if languages:
                    return languages.split(";")
                else:
                    return []
            else:
                return None

    def get_pinned_netlocs(self):
        """
            Get pinned netlocs
            return [str]
        """
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT DISTINCT netloc FROM pinned")
            return list(itertools.chain(*result))

    def get_pins(self):
        """
            Pinned sites, one row per space
            @return [(str, str)]
        """
        try:
            with SqlCursor(self) as sql:
                result = sql.execute("SELECT netloc, space FROM pinned")
                return [(row[0], row[1]) for row in result]
        except Exception as e:
            Logger.error("DatabaseSettings::get_pins(): %s", e)
            return []

    def set_pinned(self, uri, space, pinned):
        """
            Pin or unpin a site in one space
            @param uri as str
            @param space as str
            @param pinned as bool
        """
        parsed = urlparse(uri)
        if parsed.scheme not in ["http", "https"]:
            return
        try:
            netloc = get_safe_netloc(uri)
            with SqlCursor(self, True) as sql:
                if pinned:
                    sql.execute("INSERT OR IGNORE INTO pinned\
                                 (netloc, space) VALUES (?, ?)",
                                (netloc, space))
                else:
                    sql.execute("DELETE FROM pinned\
                                 WHERE netloc=? AND space=?",
                                (netloc, space))
        except Exception as e:
            Logger.error("DatabaseSettings::set_pinned(): %s", e)

    def is_pinned(self, uri, space):
        """
            True if the site is pinned in that space
            @param uri as str
            @param space as str
            @return bool
        """
        try:
            with SqlCursor(self) as sql:
                result = sql.execute("SELECT 1 FROM pinned\
                                      WHERE netloc=? AND space=?",
                                     (get_safe_netloc(uri), space))
                return result.fetchone() is not None
        except Exception as e:
            Logger.error("DatabaseSettings::is_pinned(): %s", e)
            return False

    def delete_space_pins(self, space_id):
        """
            Drop every pin that belonged to a deleted space
            @param space_id as str
        """
        try:
            with SqlCursor(self, True) as sql:
                sql.execute("DELETE FROM pinned WHERE space=?", (space_id,))
        except Exception as e:
            Logger.error("DatabaseSettings::delete_space_pins(): %s", e)

    def add_language(self, code, uri):
        """
            Add language for uri
            @param code as str
            @param uri as str
        """
        parsed = urlparse(uri)
        if parsed.scheme not in ["http", "https"]:
            return
        try:
            with SqlCursor(self, True) as sql:
                codes = self.get_languages(uri)
                if codes is not None:
                    if code not in codes:
                        codes.append(code)
                    sql.execute("UPDATE settings\
                                 SET languages=?\
                                 WHERE netloc=?", (";".join(codes),
                                                   get_safe_netloc(uri)))
                else:
                    sql.execute("INSERT INTO settings\
                                          (netloc, languages)\
                                          VALUES (?, ?)",
                                (get_safe_netloc(uri), code))
        except Exception as e:
            Logger.error("DatabaseSettings::add_language(): %s", e)

    def remove_language(self, code, uri):
        """
            Remove language for uri
            @param code as str
            @param uri as str
        """
        codes = self.get_languages(uri)
        if codes is not None and code in codes:
            codes.remove(code)
            with SqlCursor(self, True) as sql:
                sql.execute("UPDATE settings\
                                 SET languages=?\
                                 WHERE netloc=?", (";".join(codes),
                                                   get_safe_netloc(uri)))

    def get_cursor(self):
        """
            Return a new sqlite cursor
        """
        try:
            c = sqlite3.connect(self.__DB_PATH, timeout=600.0)
            return c
        except Exception as e:
            Logger.error("DatabaseSettings::get_cursor(): %s", e)
            raise Exception("Database error")

#######################
# PRIVATE             #
#######################
    def __tls_site(self, uri):
        """
            The site a certificate is accepted for: the whole host name and
            the port. get_safe_netloc() leaves out the first part of the name.
            @param uri as str
            @return str, None if it has no certificate
        """
        parsed = urlparse(uri or "")
        if parsed.scheme != "https" or not parsed.hostname:
            return None
        return "%s:%s" % (parsed.hostname, parsed.port or 443)

    def __tls_fingerprint(self, certificate):
        """
            SHA-256 of a certificate
            @param certificate as Gio.TlsCertificate
            @return str
        """
        pem = certificate.get_property("certificate-pem")
        return sha256(pem.encode("ascii")).hexdigest()
