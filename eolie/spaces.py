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
import shutil
from uuid import uuid4
from weakref import WeakSet

from gettext import gettext as _
from gi.repository import GLib, GObject, WebKit

from eolie.define import (App, COOKIES_PATH, EOLIE_CACHE_PATH,
                          EOLIE_DATA_PATH)
from eolie.logger import Logger


DEFAULT_SPACE = "default"
PALETTE = ["#3584e4", "#2ec27e", "#e5a50a", "#ff7800",
           "#e01b24", "#9141ac", "#986a44", "#5e5c64"]

# NetworkSessions that already route "download-started" to the download
# manager. One connection per session (WebKit 6 emits it on the session).
_DOWNLOAD_SESSIONS = WeakSet()


def resolve_space(space_id):
    """
        A known space id, or Default when the id is missing or gone
        @param space_id as str/None
        @return str
    """
    if space_id and App().spaces.get(space_id) is not None:
        return space_id
    return DEFAULT_SPACE


def connect_downloads(network_session):
    """
        Route this session's downloads once
        @param network_session as WebKit.NetworkSession
    """
    if network_session is None or network_session in _DOWNLOAD_SESSIONS:
        return
    _DOWNLOAD_SESSIONS.add(network_session)
    network_session.connect_after("download-started", _on_download_started)


def _on_download_started(network_session, download):
    """
        A new download started
        @param network_session as WebKit.NetworkSession
        @param download as WebKit.Download
    """
    App().download_manager.add(download)


class Space:
    """
        One named space
    """

    def __init__(self, space_id, name, color, emoji=""):
        """
            @param space_id as str
            @param name as str
            @param color as str
            @param emoji as str
        """
        self.id = space_id
        self.name = name
        self.color = color if color in PALETTE else PALETTE[0]
        self.emoji = emoji or ""


class SpacesManager(GObject.Object):
    """
        App-wide list of spaces and one login store each
    """

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "removed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self):
        """
            Load spaces.json, or start with Default
        """
        GObject.Object.__init__(self)
        self.__spaces = []
        self.__sessions = {}
        self.__removed = []  # Deleted, with a store that may still be there
        self.__load()
        # The default login store is configured here, before any page
        self.network_session(DEFAULT_SPACE)
        App().settings.connect("changed::cookie-storage",
                               self.__on_cookie_storage_changed)

    @property
    def spaces(self):
        """
            Spaces, Default first, then creation order
            @return [Space]
        """
        return list(self.__spaces)

    def get(self, space_id):
        """
            @param space_id as str
            @return Space or None
        """
        for space in self.__spaces:
            if space.id == space_id:
                return space
        return None

    def add(self, name, color, emoji=""):
        """
            @param name as str
            @param color as str
            @param emoji as str
            @return Space
        """
        space = Space(uuid4().hex[:12], name, color, emoji)
        self.__spaces.append(space)
        self.__save()
        self.emit("changed")
        return space

    def update(self, space_id, name, color, emoji):
        """
            @param space_id as str
            @param name as str
            @param color as str
            @param emoji as str
        """
        space = self.get(space_id)
        if space is None:
            return
        space.name = name
        space.color = color if color in PALETTE else space.color
        space.emoji = emoji or ""
        self.__save()
        self.emit("changed")

    def remove(self, space_id):
        """
            Delete a space and its login store. Default cannot be deleted.
            @param space_id as str
        """
        if space_id == DEFAULT_SPACE:
            raise ValueError("the Default space cannot be deleted")
        space = self.get(space_id)
        if space is None:
            return
        App().websettings.delete_space_pins(space_id)
        self.emit("removed", space_id)
        self.__spaces.remove(space)
        self.__sessions.pop(space_id, None)
        # WebKit can still write to the store after this: the next start
        # deletes what is left
        self.__removed.append(space_id)
        self.__save()
        self.__delete_store(space_id)
        self.emit("changed")

    def network_session(self, space_id):
        """
            Login store for a space. Unknown ids use Default.
            @param space_id as str
            @return WebKit.NetworkSession
        """
        if self.get(space_id) is None:
            space_id = DEFAULT_SPACE
        session = self.__sessions.get(space_id)
        if session is not None:
            return session
        if space_id == DEFAULT_SPACE:
            session = WebKit.NetworkSession.get_default()
        else:
            data = os.path.join(EOLIE_DATA_PATH, "spaces", space_id)
            cache = os.path.join(EOLIE_CACHE_PATH, "spaces", space_id)
            GLib.mkdir_with_parents(data, 0o0750)
            GLib.mkdir_with_parents(cache, 0o0750)
            session = WebKit.NetworkSession.new(data, cache)
        self.__configure_session(session, space_id)
        self.__sessions[space_id] = session
        return session

    def cycle(self, space_id, step):
        """
            Next or previous space id, wrapping
            @param space_id as str
            @param step as int
            @return str
        """
        ids = [space.id for space in self.__spaces]
        if not ids:
            return DEFAULT_SPACE
        if space_id not in ids:
            space_id = ids[0]
        index = ids.index(space_id)
        return ids[(index + step) % len(ids)]

#######################
# PRIVATE             #
#######################
    def __configure_session(self, session, space_id):
        """
            Favicons, cookies and downloads for one session
            @param session as WebKit.NetworkSession
            @param space_id as str
        """
        session.get_website_data_manager().set_favicons_enabled(True)
        cookie_manager = session.get_cookie_manager()
        cookie_manager.set_accept_policy(
            App().settings.get_enum("cookie-storage"))
        cookie_manager.set_persistent_storage(
            COOKIES_PATH % (EOLIE_DATA_PATH, space_id),
            WebKit.CookiePersistentStorage.SQLITE)
        connect_downloads(session)

    def __on_cookie_storage_changed(self, settings, key):
        """
            Re-apply the accept policy to every session already created
            @param settings as Gio.Settings
            @param key as str
        """
        policy = settings.get_enum(key)
        for session in self.__sessions.values():
            session.get_cookie_manager().set_accept_policy(policy)

    def __path(self):
        """
            @return str
        """
        return os.path.join(EOLIE_DATA_PATH, "spaces.json")

    def __load(self):
        """
            Read spaces.json. A missing file starts as Default. A file that
            cannot be read is kept aside as spaces.json.bak.
        """
        path = self.__path()
        default = Space(DEFAULT_SPACE, _("Default"), PALETTE[0], "")
        if not GLib.file_test(path, GLib.FileTest.IS_REGULAR):
            self.__spaces = [default]
            self.__save()
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            loaded = []
            for item in data["spaces"]:
                loaded.append(Space(item["id"], item["name"], item["color"],
                                    item.get("emoji", "")))
            if not loaded or loaded[0].id != DEFAULT_SPACE:
                loaded = [space for space in loaded
                          if space.id != DEFAULT_SPACE]
                loaded.insert(0, default)
            self.__spaces = loaded
        except Exception as e:
            Logger.warning("SpacesManager::__load(): %s", e)
            try:
                os.replace(path, path + ".bak")
            except OSError as error:
                Logger.warning("SpacesManager::__load(): %s", error)
            self.__spaces = [default]
            self.__save()
            return
        self.__finish_removals(data.get("removed"))

    def __save(self):
        """
            Write spaces.json atomically
        """
        if not GLib.file_test(EOLIE_DATA_PATH, GLib.FileTest.IS_DIR):
            GLib.mkdir_with_parents(EOLIE_DATA_PATH, 0o0750)
        payload = {"spaces": [{"id": space.id,
                               "name": space.name,
                               "color": space.color,
                               "emoji": space.emoji}
                              for space in self.__spaces],
                   "removed": self.__removed}
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        GLib.file_set_contents(self.__path(), text.encode("utf-8"))

    def __finish_removals(self, removed):
        """
            Delete what WebKit wrote to the stores of deleted spaces after
            that. Nothing uses them yet when Eolie starts.
            @param removed as [str], as it was in spaces.json
        """
        if not isinstance(removed, list) or not removed:
            return
        known = [space.id for space in self.__spaces]
        for space_id in removed:
            # An id is part of a path that is deleted
            if re.fullmatch("[0-9a-f]{12}", str(space_id)) and \
                    space_id not in known:
                self.__delete_store(space_id)
                if os.path.isdir(os.path.join(EOLIE_DATA_PATH, "spaces",
                                              space_id)):
                    self.__removed.append(space_id)
        self.__save()

    def __delete_store(self, space_id):
        """
            Remove a space's session folders and cookies database
            @param space_id as str
        """
        for folder in (os.path.join(EOLIE_DATA_PATH, "spaces", space_id),
                       os.path.join(EOLIE_CACHE_PATH, "spaces", space_id)):
            if os.path.isdir(folder):
                shutil.rmtree(folder, ignore_errors=True)
        cookies = COOKIES_PATH % (EOLIE_DATA_PATH, space_id)
        for path in (cookies, cookies + "-wal", cookies + "-shm"):
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as error:
                    Logger.warning("SpacesManager::__delete_store(): %s",
                                   error)
