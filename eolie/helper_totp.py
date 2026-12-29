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
2FA setup keys in the system keyring, beside saved passwords.

The secret is the otpauth address from to_uri(). Nothing in this module
logs that address, the setup key, or a code.
"""

from typing import NamedTuple

import gi
gi.require_version("Secret", "1")
from gi.repository import Secret

from eolie.logger import Logger
from eolie.totp import TotpKey, parse_key, to_uri


_TYPE = "eolie totp"
_FLAGS = (Secret.SearchFlags.ALL |
          Secret.SearchFlags.UNLOCK |
          Secret.SearchFlags.LOAD_SECRETS)


class TotpItem(NamedTuple):
    """
        One saved setup key
        @param hostname as str
        @param login as str
        @param key as TotpKey
    """
    hostname: str
    login: str
    key: TotpKey


class TotpHelper:
    """
        Store, find and delete 2FA setup keys
    """

    def store(self, item, callback):
        """
            Save a setup key. The same site and login replaces the old one.
            @param item as TotpItem
            @param callback as function, callback(ok) as bool
        """
        told = False

        def tell(ok):
            nonlocal told
            if told:
                return
            told = True
            callback(bool(ok))

        try:
            attributes = {
                "type": _TYPE,
                "hostname": item.hostname,
                "login": item.login,
            }
            secret = to_uri(item.key)
            label = "Eolie 2FA: %s > %s" % (item.login, item.hostname)
            Secret.password_store(self.__schema(attributes), attributes,
                                  Secret.COLLECTION_DEFAULT,
                                  label, secret, None,
                                  self.__on_store, tell)
        except Exception:
            # The service may call back before returning. That callback's
            # own error is not a failed save.
            if told:
                raise
            Logger.warning("TotpHelper::store(): key not saved")
            tell(False)

    def get(self, hostname, callback, *args):
        """
            Setup keys for one site, sorted by login.
            The callback runs once: the list, or None when the search fails.
            An empty list means nothing is stored.
            @param hostname as str
            @param callback as function, callback(items, *args)
            @param args
        """
        self.__search({"type": _TYPE, "hostname": hostname},
                      lambda found: found.login, callback, args)

    def get_all(self, callback, *args):
        """
            Every setup key, sorted by site then login.
            The callback runs once: the list, or None when the search fails.
            An empty list means nothing is stored.
            @param callback as function, callback(items, *args)
            @param args
        """
        self.__search({"type": _TYPE},
                      lambda found: (found.hostname, found.login),
                      callback, args)

    def clear(self, hostname, login, callback):
        """
            Remove one setup key
            @param hostname as str
            @param login as str
            @param callback as function, callback(ok) as bool
        """
        told = False

        def tell(ok):
            nonlocal told
            if told:
                return
            told = True
            callback(bool(ok))

        try:
            attributes = {
                "type": _TYPE,
                "hostname": hostname,
                "login": login,
            }
            Secret.password_clear(self.__schema(attributes), attributes, None,
                                  self.__on_clear, tell)
        except Exception:
            if told:
                raise
            Logger.warning("TotpHelper::clear(): key not removed")
            tell(False)

#######################
# PRIVATE             #
#######################
    def __schema(self, attributes):
        """
            @param attributes as dict
            @return Secret.Schema
        """
        return Secret.Schema.new(
            "org.gnome.Eolie", Secret.SchemaFlags.NONE,
            {key: Secret.SchemaAttributeType.STRING for key in attributes})

    def __search(self, attributes, sort_key, callback, args):
        """
            @param attributes as dict
            @param sort_key as function
            @param callback as function
            @param args as tuple
        """
        delivered = False

        def deliver(items):
            nonlocal delivered
            if delivered:
                return
            delivered = True
            callback(items, *args)

        try:
            Secret.password_search(self.__schema(attributes), attributes,
                                   _FLAGS, None, self.__on_search,
                                   sort_key, deliver)
        except Exception:
            if delivered:
                raise
            Logger.warning("TotpHelper::get(): keys not read")
            deliver(None)

    def __read(self, item):
        """
            One item, or None when its secret is not a setup key
            @param item as Secret.Item
            @return TotpItem or None
        """
        try:
            attributes = item.get_attributes()
            hostname = attributes["hostname"]
            login = attributes["login"]
            if not isinstance(hostname, str) or not isinstance(login, str):
                return None
            value = item.get_secret()
            if value is None:
                return None
            text = value.get_text()
            if not isinstance(text, str) or not text:
                return None
            return TotpItem(hostname, login, parse_key(text))
        except Exception:
            return None

    def __on_store(self, source, result, tell):
        """
            @param source as GObject.Object
            @param result as Gio.AsyncResult
            @param tell as function
        """
        ok = False
        try:
            ok = bool(Secret.password_store_finish(result))
        except Exception:
            Logger.warning("TotpHelper::store(): key not saved")
            ok = False
        tell(ok)

    def __on_search(self, source, result, sort_key, deliver):
        """
            @param source as GObject.Object
            @param result as Gio.AsyncResult
            @param sort_key as function
            @param deliver as function
        """
        try:
            items = Secret.password_search_finish(result)
            found = []
            for item in items or []:
                parsed = self.__read(item)
                if parsed is not None:
                    found.append(parsed)
            found.sort(key=sort_key)
        except Exception:
            Logger.warning("TotpHelper::get(): keys not read")
            deliver(None)
            return
        deliver(found)

    def __on_clear(self, source, result, tell):
        """
            @param source as GObject.Object
            @param result as Gio.AsyncResult
            @param tell as function
        """
        ok = False
        try:
            ok = bool(Secret.password_clear_finish(result))
        except Exception:
            Logger.warning("TotpHelper::clear(): key not removed")
            ok = False
        tell(ok)
