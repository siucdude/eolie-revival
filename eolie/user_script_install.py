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
from urllib.parse import unquote, urlparse

import gi
gi.require_version("Soup", "3.0")
from gi.repository import Adw, Gio, GLib, Soup

from eolie.define import App, default_user_agent
from eolie.logger import Logger
from eolie.user_script import UserScript, clean

# One file a script needs, or the script itself
MAX_FILE = 5 * 1024 * 1024
SITES_SHOWN = 8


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

    def __init__(self, uris, callback):
        """
            Start
            @param uris as [str]
            @param callback as function(files, failed), with
                   {uri: (mime type, bytes)} and the uri that failed or None
        """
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
        message = Soup.Message.new("GET", uri) if is_safe(uri) else None
        if message is None:
            self.__fail("not a safe address")
            return
        # Before it is followed: a safe address can lead to another one
        message.connect("restarted", self.__on_restarted)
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
        if not is_safe(message.get_uri().to_string()):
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
            if len(self.__content) > MAX_FILE:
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


def sites_text(script):
    """
        The sites of a script, for one line of a list
        @param script as UserScript
        @return str
    """
    if script.every_site:
        return _("Every site")
    sites = script.sites()
    if not sites:
        return _("No sites")
    if len(sites) > 2:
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
    lines = []
    about = []
    if script.author:
        about.append(_("By %s") % script.author)
    if replaced is not None and script.version and replaced.script.version:
        about.append(_("version %s, now %s") % (
            script.version, replaced.script.version))
    elif script.version:
        about.append(_("version %s") % script.version)
    if about:
        lines.append(", ".join(about))
    if script.every_site:
        sites = _("every site you visit, including your bank and mail")
    else:
        names = script.sites()
        sites = ", ".join(names[:SITES_SHOWN])
        if len(names) > SITES_SHOWN:
            sites = _("%s and %d more") % (sites, len(names) - SITES_SHOWN)
    if script.is_style:
        lines.append(_("It changes how these look: %s") % sites)
    else:
        lines.append(_("It can read and change everything on: %s") % sites)
    if script.files:
        names = [_("%s from %s") % (
            clean(unquote(urlparse(uri).path.split("/")[-1]) or uri, 40),
            clean(urlparse(uri).hostname or uri, 60))
            for uri in script.files]
        lines.append(_("Also downloads: %s") % ", ".join(names))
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
            Downloader(script.files, on_files)
    dialog.connect("response", on_response)
    dialog.present(window)
    return dialog
