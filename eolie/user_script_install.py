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

from gettext import gettext as _
from gettext import ngettext
from ipaddress import ip_address
from urllib.parse import unquote, urlparse

import gi
gi.require_version("Soup", "3.0")
from gi.repository import Adw, Gio, GLib, Soup

from eolie.define import App, default_user_agent
from eolie.logger import Logger
from eolie.user_script import LOCAL_FILES, UserScript, clean, clean_host

# One file a script needs, or the script itself
MAX_FILE = 5 * 1024 * 1024
# All the files of one script
MAX_ALL_FILES = 20 * 1024 * 1024
# More than anybody reads: such a script is said to be for every site
SITES_SHOWN = 100
# Add works after this, in ms: a page that asks for a double click would have
# the second one land on the button
ADD_DELAY = 1000


def is_local(host):
    """
        True if host is this computer or its own network
        @param host as str
        @return bool
    """
    host = (host or "").rstrip(".").lower()
    try:
        return not ip_address(host.partition("%")[0]).is_global
    except ValueError:
        return host == "localhost" or host.endswith((".localhost", ".local"))


def host_name(uri):
    """
        The host of an address
        @param uri as str
        @return str, empty when it has none
    """
    try:
        return urlparse(uri).hostname or ""
    except ValueError:
        return ""


def source_of(script):
    """
        Where a script came from, without what can change from one download
        to the next
        @param script as UserScript
        @return str, empty for a file or a text
    """
    return script.uri.split("#")[0].split("?")[0]


def read_file(f):
    """
        What is in a file. Not of a device or a pipe, which have no end.
        @param f as Gio.File
        @return bytes
        @raise ValueError, GLib.Error
    """
    info = f.query_info("standard::type", Gio.FileQueryInfoFlags.NONE, None)
    if info.get_file_type() != Gio.FileType.REGULAR:
        raise ValueError("not a file")
    stream = f.read(None)
    content = bytearray()
    while len(content) <= MAX_FILE:
        part = stream.read_bytes(65536, None).get_data()
        if not part:
            return bytes(content)
        content += part
    raise ValueError("too large")


def may_fetch(uri, script_uri):
    """
        True if a script may be given the file. One from the web could read
        what other programs on this computer, or a router, say to it.
        @param uri as str
        @param script_uri as str, where the script came from, empty for a file
        @return bool
    """
    return is_safe(uri) and (
        not script_uri or is_local(host_name(script_uri)) or
        not is_local(host_name(uri)))


def is_safe(uri):
    """
        True if nobody on the way can change what is downloaded
        @param uri as str
        @return bool
    """
    try:
        parsed = urlparse(uri)
        return parsed.scheme == "https" and bool(parsed.hostname) or \
            parsed.scheme == "http" and parsed.hostname in (
                "127.0.0.1", "localhost", "::1")
    except ValueError:
        return False


class Downloader:
    """
        Downloads files one after the other. No cookies are sent.
    """

    def __init__(self, uris, callback, script_uri):
        """
            Start
            @param uris as [str]
            @param callback as function(files, failed), with
                   {uri: (mime type, bytes)} and the uri that failed or None
            @param script_uri as str, where the script came from, empty for
                   a file
        """
        self.__script_uri = script_uri
        self.__size = 0
        # Where the last file really came from
        self.address = None
        self.__uris = list(uris)
        self.__callback = callback
        self.__files = {}
        self.__content = bytearray()
        self.__session = Soup.Session.new()
        self.__session.set_property("user-agent",
                                    default_user_agent(App().version))
        self.__session.set_property("timeout", 30)
        self.__next()

#######################
# PRIVATE             #
#######################
    def __next(self):
        """
            Download the next file
        """
        if not self.__uris:
            self.__callback(self.__files, None)
            return
        uri = self.__uris[0]
        message = Soup.Message.new("GET", uri) if may_fetch(
            uri, self.__script_uri) else None
        if message is None:
            self.__fail("not a safe address")
            return
        # Before it is followed: a safe address can lead to another one
        message.connect("restarted", self.__on_restarted)
        if self.__script_uri and not is_local(host_name(self.__script_uri)):
            message.connect("network-event", self.__on_network_event, {})
        self.__content = bytearray()
        self.__cancellable = Gio.Cancellable.new()
        self.__session.send_async(message, GLib.PRIORITY_DEFAULT,
                                  self.__cancellable, self.__on_sent, message)

    def __fail(self, error):
        """
            Give up
            @param error as str
        """
        Logger.warning("User script file %s: %s", self.__uris[0], error)
        self.__callback(self.__files, self.__uris[0])

    def __on_restarted(self, message):
        """
            Stop at an address that is not safe
            @param message as Soup.Message
        """
        if not may_fetch(message.get_uri().to_string(), self.__script_uri):
            self.__cancellable.cancel()

    def __on_network_event(self, message, event, connection, state):
        """
            Stop at a server on this computer or its network: its name does
            not have to say so. Before anything is asked of it.
            @param message as Soup.Message
            @param event as Gio.SocketClientEvent
            @param connection as Gio.IOStream
            @param state as {}
        """
        if event == Gio.SocketClientEvent.RESOLVING:
            state.clear()
        elif event == Gio.SocketClientEvent.CONNECTED:
            state["connection"] = connection
        elif event == Gio.SocketClientEvent.PROXY_NEGOTIATING:
            # The person's own proxy can be here. It finds the server.
            state["proxy"] = True
        elif event == Gio.SocketClientEvent.COMPLETE and \
                "proxy" not in state:
            connection = state.get("connection")
            if connection is None:
                self.__cancellable.cancel()
                return
            address = connection.get_remote_address()
            if isinstance(address, Gio.InetSocketAddress) and \
                    is_local(address.get_address().to_string()):
                self.__cancellable.cancel()

    def __on_sent(self, session, result, message):
        """
            Read the answer
            @param session as Soup.Session
            @param result as Gio.AsyncResult
            @param message as Soup.Message
        """
        try:
            stream = session.send_finish(result)
        except GLib.Error as e:
            self.__fail(e.message)
            return
        if message.get_status() != Soup.Status.OK:
            self.__fail("status %s" % message.props.status_code)
            return
        self.address = message.get_uri().to_string()
        mime = message.get_response_headers().get_content_type()[0]
        self.__read(stream, mime or "application/octet-stream")

    def __read(self, stream, mime):
        """
            Read on
            @param stream as Gio.InputStream
            @param mime as str
        """
        stream.read_bytes_async(65536, GLib.PRIORITY_DEFAULT,
                                self.__cancellable, self.__on_read, mime)

    def __on_read(self, stream, result, mime):
        """
            Keep a part
            @param stream as Gio.InputStream
            @param result as Gio.AsyncResult
            @param mime as str
        """
        try:
            part = stream.read_bytes_finish(result).get_data()
        except GLib.Error as e:
            self.__fail(e.message)
            return
        if part:
            self.__content += part
            self.__size += len(part)
            if len(self.__content) > MAX_FILE or self.__size > MAX_ALL_FILES:
                self.__cancellable.cancel()
                self.__fail("too large")
            else:
                self.__read(stream, mime)
            return
        self.__files[self.__uris.pop(0)] = (mime, bytes(self.__content))
        self.__next()


def tell(window, heading, body):
    """
        Say something that needs no answer
        @param window as Gtk.Widget
        @param heading as str
        @param body as str
        @return Adw.AlertDialog
    """
    dialog = Adw.AlertDialog.new(heading, body)
    dialog.add_response("close", _("_Close"))
    dialog.present(window)
    return dialog


def _shown(sites):
    """
        The sites for the person
        @param sites as [str]
        @return [str]
    """
    return [_("files on this computer") if site == LOCAL_FILES else site
            for site in sites]


def _source_shown(script):
    """
        Where a script is from, for the person
        @param script as UserScript
        @return str
    """
    source = source_of(script)
    host = host_name(source)
    return clean_host(host) if len(host) > 80 else clean(source, 200)


def sites_text(script, every_name=False):
    """
        The sites of a script, for one line of a list
        @param script as UserScript
        @param every_name as bool, name them all
        @return str
    """
    if script.every_site:
        return ", ".join([_("Every site")] + _shown(script.sites()[1:]))
    sites = _shown(script.sites())
    if not sites:
        return _("No sites")
    if len(sites) > 2 and not every_name:
        return ngettext("%d site", "%d sites", len(sites)) % len(sites)
    return ", ".join(sites)


def question(script, replaced):
    """
        What the person is asked before a script is added
        @param script as UserScript
        @param replaced as StoredScript or None
        @return (str, str)
    """
    if replaced is None:
        heading = _("Add “%s”?") % script.name
    else:
        heading = _("Replace “%s”?") % script.name
    # Apart from what the script says about itself
    source = _("From %s") % _source_shown(script) if script.uri else \
        _("From a file on this computer")
    about = []
    if script.author:
        about.append(_("By %s") % script.author)
    if replaced is not None and script.version and replaced.script.version:
        about.append(_("version %s, now %s") % (
            script.version, replaced.script.version))
    elif script.version:
        about.append(_("version %s") % script.version)
    lines = ["\n".join([source, ", ".join(about)]) if about else source]
    if replaced is None:
        for stored in App().user_scripts.find_named(script):
            lines.append(_("You already have a script with this name, from "
                           "%s. It stays, and this one is added beside it.") %
                         (_source_shown(stored.script) or
                          _("a file")))
    names = _shown(script.sites())
    if script.every_site or len(names) > SITES_SHOWN:
        sites = _("every site you visit, including your bank and mail")
        if script.local_files:
            sites = _("%s, and files on this computer") % sites
    else:
        sites = ", ".join(names)
    if script.is_style:
        lines.append(_("It changes how these look: %s") % sites)
    else:
        lines.append(_("It can read and change everything on: %s") % sites)
    if script.files:
        names = [_("%s from %s") % (
            clean(unquote(uri.split("?")[0].split("/")[-1]) or uri, 40),
            clean_host(host_name(uri) or uri, 60))
            for uri in script.files]
        lines.append(_("Also downloads: %s") % ", ".join(names))
    if script.kept_apart:
        lines.append(_("It wants to use the code of the page itself. Eolie "
                       "keeps it apart, so that no page can read what it "
                       "saves. Parts may not work."))
    if script.unsupported:
        lines.append(_("Eolie does not have what it asks for here, so parts "
                       "may not work: %s") % clean(
                           ", ".join(script.unsupported), 200))
    return (heading, "\n\n".join(lines))


def install(window, text, is_style, uri=None, callback=None):
    """
        Ask, get the files it needs, and add a script
        @param window as Gtk.Widget
        @param text as str
        @param is_style as bool
        @param uri as str, where it came from
        @param callback as function(StoredScript)
        @return Adw.AlertDialog
    """
    script = UserScript(text, is_style, uri)
    if script.too_much:
        return tell(window, _("This script cannot be added"),
                    _("It asks for too many sites or files."))
    if not script.name or not script.patterns:
        return tell(window, _("This script cannot be added"),
                    _("It does not say its name, or which sites it is for."))
    replaced = App().user_scripts.find(script)
    (heading, body) = question(script, replaced)
    dialog = Adw.AlertDialog.new(heading, body)
    dialog.add_response("cancel", _("_Cancel"))
    dialog.add_response("add", _("_Add") if replaced is None
                        else _("_Replace"))
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def on_files(files, failed):
        if failed is not None:
            tell(window, _("“%s” was not added") % script.name,
                 _("A file it needs could not be downloaded: %s") %
                 clean(failed, 200))
            return
        stored = App().user_scripts.add(text, is_style, files, uri)
        if callback is not None:
            callback(stored)

    def on_response(_dialog, response):
        if response == "add":
            Downloader(script.files, on_files, uri or "")

    def on_delay():
        dialog.set_response_enabled("add", True)
        return GLib.SOURCE_REMOVE
    dialog.set_response_enabled("add", False)
    dialog.connect("response", on_response)
    GLib.timeout_add(ADD_DELAY, on_delay)
    dialog.present(window)
    return dialog
