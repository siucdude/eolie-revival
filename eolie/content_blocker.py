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

from gi.repository import Gio, GObject, GLib, WebKit

import json
from threading import current_thread, main_thread

from eolie.helper_task import TaskHelper
from eolie.utils import get_resource_path, emit_signal
from eolie.define import EOLIE_DATA_PATH, App
from eolie.content_blocker_exceptions import ContentBlockerExceptions
from eolie.logger import Logger


def remove_old_filter(name):
    """
        Remove what a blocker that no longer exists left on the disk
        @param name as str
    """
    def on_removed(store, result):
        try:
            store.remove_finish(result)
        except GLib.Error as e:
            Logger.warning("remove_old_filter(): %s", e.message)

    found = False
    for filename in ("%s.json" % name, "exceptions_%s.json" % name):
        f = Gio.File.new_for_path(
            "%s/%s" % (ContentBlocker._JSON_PATH, filename))
        try:
            found |= f.delete(None)
        except GLib.Error as e:
            if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
                Logger.warning("remove_old_filter(): %s", e.message)
    if found:
        store = WebKit.UserContentFilterStore.new(ContentBlocker._DB_PATH)
        store.remove(name, None, on_removed)


class ContentBlocker(GObject.Object):
    """
        A WebKit Content Blocker
    """
    _DB_PATH = "%s/content_blocker" % EOLIE_DATA_PATH
    _JSON_PATH = "%s/content_blocker_json" % EOLIE_DATA_PATH
    __gsignals__ = {
        "set-filter": (GObject.SignalFlags.RUN_FIRST, None,
                       (GObject.TYPE_PYOBJECT,)),
        "unset-filter": (GObject.SignalFlags.RUN_FIRST, None,
                         (GObject.TYPE_PYOBJECT,))
    }

    def __init__(self, name):
        """
            Init helper
            @param blocker name as str
        """
        try:
            GObject.Object.__init__(self)
            self.__filter = None
            self.__name = name
            self.__exceptions = ContentBlockerExceptions(name)
            self._cancellable = Gio.Cancellable.new()
            self._task_helper = TaskHelper()
            self.__store = WebKit.UserContentFilterStore.new(self._DB_PATH)
            if not GLib.file_test(self._JSON_PATH, GLib.FileTest.IS_DIR):
                GLib.mkdir_with_parents(self._JSON_PATH, 0o0750)
            if self.enabled:
                self.load()
            App().settings.connect("changed::%s" % name,
                                   self.__on_setting_changed)
        except Exception as e:
            Logger.error("ContentBlocker::__init__(): %s", e)

    def load(self):
        """
            Load from store
        """
        self.__store.load(self.__name, self._cancellable,
                          self.__on_store_load)

    def save(self, bytes):
        """
            Save to store
            @param bytes as bytes
        """
        # WebKit validates css-display-none selectors on the thread that
        # calls save(). Off the main thread that check aborts the process
        # (WebKitGTK 2.55 in the snap). The worker may build the JSON.
        # The cancellable is this save's own: stop() swaps in a new one, and
        # an old list must not be saved after it.
        cancellable = self._cancellable
        if current_thread() is not main_thread():
            GLib.idle_add(self.__save_on_main, bytes, cancellable)
            return
        self.__save_on_main(bytes, cancellable)

    def update(self):
        """
            Update current filters with new exceptions
        """
        try:
            f = Gio.File.new_for_path(
                "%s/%s.json" % (self._JSON_PATH, self.__name))
            if f.query_exists():
                (status, content, tag) = f.load_contents(None)
                if status:
                    rules = json.loads(content.decode("utf-8"))
                    self._task_helper.run(self._save_rules, rules)
            else:
                self._task_helper.run(self._save_rules, self.DEFAULT)
        except Exception as e:
            Logger.error("ContentBlocker::update(): %s", e)

    def stop(self):
        """
            Stop update
        """
        self._cancellable.cancel()
        self._cancellable = Gio.Cancellable.new()

    @property
    def exceptions(self):
        """
            Get exceptions
            @return ContentBlockerExceptions
        """
        return self.__exceptions

    @property
    def filter(self):
        """
            Get filters
            return WebKit.UserContentFilter
        """
        return self.__filter

    @property
    def name(self):
        """
            Get name
            return str
        """
        return self.__name

    @property
    def enabled(self):
        """
            True if enabled
            @return bool
        """
        return App().settings.get_value(self.__name)

#######################
# PROTECTED           #
#######################
    def _save_rules(self, rules):
        """
            Save rules to file
            @param uri as str
            @param rules []
        """
        try:
            new_rules = list(rules)
            if self.__exceptions is not None:
                new_rules += self.__exceptions.rules
            # WebKit refuses to compile an empty list ("Empty extension"),
            # e.g. block-ads before its first download: nothing to filter yet
            if not new_rules:
                Logger.debug("ContentBlocker: no rules yet for %s",
                             self.__name)
                return
            bytes = json.dumps(new_rules).encode("utf-8")
            self.save(bytes)
        except Exception as e:
            Logger.error("ContentBlocker::_save_rules(): %s", e)

#######################
# PRIVATE             #
#######################
    def __save_on_main(self, bytes, cancellable):
        """
            Compile rules. WebKit runs this on the calling thread.
            @param bytes as bytes
            @param cancellable as Gio.Cancellable
            @return False so an idle source does not repeat
        """
        self.__store.save(self.__name, GLib.Bytes(bytes), cancellable,
                          self.__on_store_save)
        return False

    def __on_store_load(self, store, result):
        """
            Notify for new filter
            @param store as WebKit.UserContentFilterStore
            @param result as Gio.AsyncResult
            @param encoded as str
        """
        try:
            self.__publish_filter(store.load_finish(result))
        except GLib.Error as e:
            # The caller cancelled this load to save a different list.
            # Rebuilding here would put the old rules back, and the
            # cancel itself is not a failure.
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
            # NOT_FOUND is the normal first-run case: build the filter
            if e.matches(WebKit.UserContentFilterError.quark(),
                         WebKit.UserContentFilterError.NOT_FOUND):
                Logger.info("ContentBlocker: building %s filter",
                            self.__name)
            else:
                Logger.error("ContentBlocker::__on_store_load(): %s", e)
            GLib.idle_add(self.update)

    def __publish_filter(self, content_filter):
        """
            Keep one filter on each page. A rebuild used to add another
            and leave the previous one, so turning the setting off
            removed only the newest and the old rules kept matching.
            @param content_filter as WebKit.UserContentFilter
        """
        previous = self.__filter
        self.__filter = content_filter
        if previous is not None and previous is not content_filter:
            emit_signal(self, "unset-filter", previous)
        if self.enabled and content_filter is not None:
            emit_signal(self, "set-filter", content_filter)

    def __on_store_save(self, store, result):
        """
            Notify for new filter
            @param store as WebKit.UserContentFilterStore
            @param result as Gio.AsyncResult
        """
        try:
            self.__publish_filter(store.save_finish(result))
        except GLib.Error as e:
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
            Logger.error("ContentBlocker::__on_store_save(): %s", e)
        except Exception as e:
            Logger.error("ContentBlocker::__on_store_save(): %s", e)

    def __on_setting_changed(self, settings, value):
        """
            Enable disable filtering
            @param settings as Gio.Settings
            @param value as GLib.Variant
        """
        if self.enabled:
            self.load()
        else:
            emit_signal(self, "unset-filter", self.__filter)
