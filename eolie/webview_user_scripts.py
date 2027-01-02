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


import base64
import json
from urllib.parse import urlparse

from gi.repository import Gdk, Gio, GLib, WebKit

from eolie.define import App, LoadingType
from eolie.logger import Logger
from eolie.user_script import SUPPORTED, VALUES
from eolie.user_script_install import host_name
from eolie.user_scripts import dumps
from eolie.utils import get_resource_path

# What a page may ask for, and the @grant it takes
GRANTS = {"set": {"GM_setValue"},
          "delete": {"GM_deleteValue"},
          "watch": VALUES,
          "command": {"GM_registerMenuCommand"},
          "uncommand": {"GM_unregisterMenuCommand"},
          "open": {"GM_openInTab"},
          "clipboard": {"GM_setClipboard"},
          "notify": {"GM_notification"},
          "close": {"window.close"},
          "focus": {"window.focus"}}
# What comes with it. A script next to the page's code may only say the first
# two, and there the page can say them too.
SHAPES = {"running": (),
          "error": (str,),
          "set": (str, str),
          "delete": (str,),
          "watch": (int,),
          "command": (str, str),
          "uncommand": (str,),
          "open": (str, bool),
          "clipboard": (str,),
          "notify": (str, str),
          "close": (),
          "focus": ()}
MAX_COMMANDS = 50
# Sites a script is remembered for
MAX_HOSTS = 1000
# Frames of one page that wait for news
MAX_WATCHING = 200
# The check for scripts that are not JavaScript. Function() reads the code and
# does not run it, whatever brackets are in it. In a world of its own: a page
# can forbid it in the page's.
CHECK_WORLD = "eolie-check"
CHECK_JS = """(function (names, code) {
    try {
        new Function(...names, code);
    } catch (e) {
        if (e instanceof SyntaxError)
            return "" + e;
    }
    return "";
})(%s, %s);"""

# A style whose sites WebKit cannot check by itself
STYLE_JS = """(function (rules, css, files) {
    if (!(files ? /^(https?|file):/ : /^https?:/).test(location.href) ||
            !rules.some(rule => {
            try {
                return new RegExp(rule, "i").test(location.href.split("#")[0]);
            } catch (e) {
                return false;
            }
        }))
        return;
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
})(%s, %s, %s);"""


class WebViewUserScripts:
    """
        User scripts and styles for a webview
    """

    __TEMPLATE = None

    def __init__(self):
        """
            Init user scripts
        """
        # script id -> what is on the content manager
        self.__applied = {}
        # Answers a page waits for
        self.__watching = {}
        self.__commands = {}
        self.__running = set()
        # script id -> its first error on the page
        self.__errors = {}
        self.__values_id = App().user_scripts.connect(
            "values-changed", self.__on_values_changed)
        self.connect("destroy", self.__on_destroy)

    def apply_user_scripts(self):
        """
            Give the next page the scripts as they are now
        """
        wanted = {stored.id: stored for stored in App().user_scripts.scripts
                  if stored.enabled and stored.script.has_header and
                  stored.script.patterns and
                  not stored.missing_files and
                  (stored.private or not self.is_ephemeral)}
        for script_id in list(self.__applied):
            if script_id not in wanted:
                self.__take_off(script_id)
        for script_id, stored in wanted.items():
            applied = self.__applied.get(script_id)
            if applied is None or applied["revision"] != stored.revision:
                self.__put_on(stored)

    def run_user_script_command(self, command_id):
        """
            Run a menu command of a script
            @param command_id as str
        """
        command = self.__commands.pop(command_id, None)
        if command is not None and self.__may_work(
                App().user_scripts.get(command["script"])):
            self.__answer(command["reply"], "run")

    def user_script_error(self, stored):
        """
            What went wrong with a script on the page
            @param stored as StoredScript
            @return str, empty if nothing did
        """
        return self.__errors.get(stored.id, "") if stored.enabled else ""

    @property
    def user_script_commands(self):
        """
            Menu commands of the scripts on the page
            @return [(script id, command id, name)]
        """
        return [(command["script"], command_id, command["name"])
                for (command_id, command) in self.__commands.items()
                if self.__may_work(App().user_scripts.get(command["script"]))]

    @property
    def running_user_scripts(self):
        """
            Scripts that run on the page
            @return {str}
        """
        return set(self.__running)

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Forget what the last page asked
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        # A new page's scripts ask after this
        if event == WebKit.LoadEvent.COMMITTED:
            self.__watching.clear()
            self.__commands.clear()
            self.__running.clear()
            self.__errors.clear()
        elif event == WebKit.LoadEvent.FINISHED:
            self.__check_silent_scripts()

#######################
# PRIVATE             #
#######################
    def __may_work(self, stored):
        """
            True if a script may do something here. It can be on the page
            and have been switched off since.
            @param stored as StoredScript or None
            @return bool
        """
        return stored is not None and stored.enabled and (
            stored.private or not self.is_ephemeral)

    def __check_silent_scripts(self):
        """
            Find the scripts that are not JavaScript: they never start, and
            cannot say so. WebKit reads them without running them. Not
            JavaScriptCore.Context.check_syntax(): a context made here before
            the first page stops all pages from loading.
        """
        # Not self.uri: it has no last slash, and a pattern needs it
        uri = self.get_uri() or ""
        for (script_id, applied) in self.__applied.items():
            stored = App().user_scripts.get(script_id)
            if stored is None or applied["handler"] is None or \
                    script_id in self.__running or \
                    not stored.script.matches(uri):
                continue
            self.evaluate_javascript(
                CHECK_JS % (dumps(self.__names(stored.script)),
                            dumps(self.__code(stored))), -1,
                CHECK_WORLD, None, None, self.__on_checked, script_id)

    def __on_checked(self, webview, result, script_id):
        """
            Keep the error of a script that is not JavaScript
            @param webview as WebView
            @param result as Gio.AsyncResult
            @param script_id as str
        """
        try:
            error = webview.evaluate_javascript_finish(result).to_string()
        except GLib.Error:
            # The page is gone
            return
        stored = App().user_scripts.get(script_id)
        if error and stored is not None:
            self.__set_error(stored, error)

    def __set_error(self, stored, error):
        """
            Keep the first error of a script on this page
            @param stored as StoredScript
            @param error as str
        """
        if stored.id not in self.__errors:
            self.__errors[stored.id] = error[:500]
            Logger.warning("User script %s: %s", stored.script.name,
                           error[:500])

    def __put_on(self, stored):
        """
            Add a script to the content manager
            @param stored as StoredScript
        """
        applied = self.__applied.setdefault(
            stored.id, {"scripts": [], "sheets": [], "world": None,
                        "handler": None, "signal": None})
        applied["revision"] = stored.revision
        manager = self.get_user_content_manager()
        self.__remove_code(applied, manager)
        try:
            if stored.script.is_style:
                self.__put_style_on(stored, applied, manager)
            else:
                self.__put_script_on(stored, applied, manager)
        except Exception as e:
            Logger.warning("User script %s: %s", stored.script.name, e)

    def __put_style_on(self, stored, applied, manager):
        """
            Add a style to the content manager
            @param stored as StoredScript
            @param applied as {}
            @param manager as WebKit.UserContentManager
        """
        for (rules, css, allow_list) in stored.script.sections():
            if allow_list is not None:
                # A page cannot take this one away
                sheet = WebKit.UserStyleSheet.new(
                    css, WebKit.UserContentInjectedFrames.ALL_FRAMES,
                    WebKit.UserStyleLevel.AUTHOR, allow_list, None)
                applied["sheets"].append(sheet)
                manager.add_style_sheet(sheet)
                continue
            script = WebKit.UserScript.new_for_world(
                STYLE_JS % (dumps([rule for (rule, _own) in rules]),
                            dumps(css), dumps(stored.script.local_files)),
                WebKit.UserContentInjectedFrames.ALL_FRAMES,
                WebKit.UserScriptInjectionTime.START,
                "eolie-" + stored.id, None, None)
            applied["scripts"].append(script)
            manager.add_script(script)

    def __put_script_on(self, stored, applied, manager):
        """
            Add a script to the content manager
            @param stored as StoredScript
            @param applied as {}
            @param manager as WebKit.UserContentManager
        """
        script = stored.script
        world = None if script.page_world else "eolie-" + stored.id
        # This is also called when only a frame loads: the script that runs
        # on the page keeps its handler
        if applied["handler"] is not None and applied["world"] != world:
            self.__remove_handler(applied, manager)
        if applied["handler"] is None:
            applied["world"] = world
            applied["handler"] = "eolie_" + stored.id
            applied["signal"] = manager.connect(
                "script-message-with-reply-received::" + applied["handler"],
                self.__on_message, stored.id, world is None)
            manager.register_script_message_handler_with_reply(
                applied["handler"], world)
        source = self.__source(stored, applied["handler"])
        frames = WebKit.UserContentInjectedFrames.TOP_FRAME \
            if script.noframes \
            else WebKit.UserContentInjectedFrames.ALL_FRAMES
        args = (source, frames, WebKit.UserScriptInjectionTime.START)
        allow_list = script.allow_list()
        if world is None:
            user_script = WebKit.UserScript.new(*args, allow_list, None)
        else:
            user_script = WebKit.UserScript.new_for_world(
                *args, world, allow_list, None)
        applied["scripts"].append(user_script)
        manager.add_script(user_script)

    def __take_off(self, script_id):
        """
            Remove a script from the content manager
            @param script_id as str
        """
        applied = self.__applied.pop(script_id)
        manager = self.get_user_content_manager()
        self.__remove_code(applied, manager)
        self.__remove_handler(applied, manager)

    @staticmethod
    def __remove_code(applied, manager):
        """
            Remove what the next page would be given
            @param applied as {}
            @param manager as WebKit.UserContentManager
        """
        for script in applied["scripts"]:
            manager.remove_script(script)
        for sheet in applied["sheets"]:
            manager.remove_style_sheet(sheet)
        applied["scripts"] = []
        applied["sheets"] = []

    @staticmethod
    def __remove_handler(applied, manager):
        """
            Stop listening to a script
            @param applied as {}
            @param manager as WebKit.UserContentManager
        """
        if applied["handler"] is None:
            return
        manager.disconnect(applied["signal"])
        manager.unregister_script_message_handler(applied["handler"],
                                                  applied["world"])
        applied["handler"] = None

    @classmethod
    def __source(cls, stored, handler):
        """
            The script inside its wrapper
            @param stored as StoredScript
            @param handler as str
            @return str
        """
        if cls.__TEMPLATE is None:
            path = get_resource_path(
                "/org/gnome/Eolie/javascript/UserScript.js")
            with open(path, encoding="utf-8") as f:
                cls.__TEMPLATE = f.read()
        script = stored.script
        grants = sorted(script.grants & SUPPORTED)
        names = cls.__names(script)
        resources = {}
        if script.grants & {"GM_getResourceText", "GM_getResourceURL"}:
            for (name, uri) in script.resources.items():
                (mime, content) = stored.files[uri]
                resources[name] = {
                    "text": content.decode("utf-8", "replace"),
                    "url": "data:%s;base64,%s" % (
                        mime, base64.b64encode(content).decode())}
        data = {
            "handler": handler,
            "includes": script.includes,
            "excludes": script.excludes,
            "noframes": script.noframes,
            "run_at": script.run_at,
            "grants": grants,
            "names": names,
            "page_world": script.page_world,
            "watch": bool(script.grants & VALUES),
            "values": stored.values if script.grants & VALUES else {},
            "revision": stored.values_revision,
            "resources": resources,
            "info": {
                "scriptHandler": "Eolie",
                "version": App().version,
                "scriptMetaStr": script.header,
                "scriptWillUpdate": False,
                "script": {"name": script.name,
                           "namespace": script.namespace,
                           "version": script.version,
                           "description": script.description,
                           "author": script.author,
                           "grant": sorted(script.grants),
                           "matches": script.patterns,
                           "resources": [],
                           "runAt": script.run_at}}}
        # The parts in one go: the code can hold these marks too
        (start, rest) = cls.__TEMPLATE.split("@DATA@", 1)
        (after_data, rest) = rest.split("@NAMES@", 1)
        (after_names, end) = rest.split("@CODE@", 1)
        return "".join([start, dumps(json.dumps(data)), after_data,
                        ", ".join(names), after_names, cls.__code(stored),
                        end])

    @staticmethod
    def __names(script):
        """
            What the code of a script is given
            @param script as UserScript
            @return [str]
        """
        return ["GM", "GM_info", "unsafeWindow"] + sorted(
            g for g in script.grants & SUPPORTED
            if g.startswith("GM_") and g != "GM_info")

    @staticmethod
    def __code(stored):
        """
            The code of a script, after the files it needs
            @param stored as StoredScript
            @return str
        """
        return "\n;\n".join(
            [stored.files[uri][1].decode("utf-8", "replace")
             for uri in stored.script.requires] + [stored.script.text])

    @staticmethod
    def __answer(waiting, text):
        """
            Answer a script
            @param waiting as (JavaScriptCore.Value,
                               WebKit.ScriptMessageReply)
            @param text as str
        """
        (value, reply) = waiting
        reply.return_value(type(value).new_string(value.get_context(), text))

    @staticmethod
    def __read_message(value):
        """
            What a script asks for
            @param value as JavaScriptCore.Value
            @return (str, [object]), None for anything else
        """
        if not value.is_string():
            return None
        try:
            message = json.loads(value.to_string())
            if not isinstance(message, list):
                return None
            # Half of an emoji is no text here, and cannot be stored or shown
            (what, *args) = [
                part.encode("utf-8", "replace").decode("utf-8")
                if isinstance(part, str) else part for part in message]
            # Not isinstance(): True is an int too
            if tuple(type(arg) for arg in args) == SHAPES[what]:
                return (what, args)
        except (KeyError, TypeError, ValueError, RecursionError):
            pass
        return None

    def __on_message(self, manager, value, reply, script_id, in_page):
        """
            A script asks for something
            @param manager as WebKit.UserContentManager
            @param value as JavaScriptCore.Value
            @param reply as WebKit.ScriptMessageReply
            @param script_id as str
            @param in_page as bool, the page itself can write here
            @return bool
        """
        stored = App().user_scripts.get(script_id)
        message = self.__read_message(value)
        if stored is None or message is None:
            return False
        (what, args) = message
        if in_page and what not in ("running", "error"):
            return False
        if what in GRANTS and not GRANTS[what] & stored.script.grants:
            return False
        waiting = (value, reply)
        answer = ""
        if not self.__may_work(stored):
            self.__answer(waiting, "off" if what in ("set", "delete") else "")
            return True
        if what == "running":
            self.__running.add(script_id)
            if not self.is_ephemeral and len(stored.hosts) < MAX_HOSTS:
                stored.hosts.add(host_name(self.get_uri() or ""))
        elif what == "error":
            self.__set_error(stored, args[0])
        elif what == "watch":
            changes = App().user_scripts.changes_since(script_id, args[0])
            if changes is not None:
                answer = json.dumps(changes)
            else:
                pages = self.__watching.setdefault(script_id, [])
                if len(pages) < MAX_WATCHING:
                    pages.append((args[0], waiting))
                    return True
        elif what in ("set", "delete"):
            # A private page leaves nothing behind
            if not self.is_ephemeral and not App().user_scripts.set_value(
                    script_id, args[0], args[1] if what == "set" else None,
                    self):
                answer = "refused"
        elif what == "command":
            if args[0] not in self.__commands and len(
                    [c for c in self.__commands.values()
                     if c["script"] == script_id]) < MAX_COMMANDS:
                self.__commands[args[0]] = {"script": script_id,
                                            "name": args[1][:500],
                                            "reply": waiting}
                return True
        elif what == "uncommand":
            command = self.__commands.get(args[0])
            if command is not None and command["script"] == script_id:
                del self.__commands[args[0]]
                self.__answer(command["reply"], "")
        elif what == "open":
            if not args[0].startswith(("http://", "https://")):
                pass
            elif App().user_scripts.may_open(script_id):
                self.new_page(args[0], LoadingType.FOREGROUND if args[1]
                              else LoadingType.BACKGROUND)
            else:
                self.__set_error(stored, "It opened too many pages")
        elif what == "clipboard":
            Gdk.Display.get_default().get_clipboard().set(args[0])
        elif what == "notify":
            notification = Gio.Notification.new(args[0][:500])
            notification.set_body(args[1][:2000])
            App().send_notification(None, notification)
        self.__answer(waiting, answer)
        # Last: the page can be gone after this
        if what == "close":
            self.window.container.try_close_webview(self)
        elif what == "focus":
            self.window.container.set_visible_webview(self)
        return True

    def __on_destroy(self, webview):
        """
            Let go of everything that points here
            @param webview as WebView
        """
        if self.__values_id is None:
            return
        App().user_scripts.disconnect(self.__values_id)
        self.__values_id = None
        self.__watching.clear()
        self.__commands.clear()
        for script_id in list(self.__applied):
            self.__take_off(script_id)

    def __on_values_changed(self, scripts, script_id, source):
        """
            Another page saved something: tell this one
            @param scripts as UserScripts
            @param script_id as str
            @param source as WebView
        """
        # The page that saved knows, but its other frames may not: it is
        # told too, and drops what it has already
        if not self.__may_work(App().user_scripts.get(script_id)):
            for (_revision, waiting) in self.__watching.pop(script_id, []):
                self.__answer(waiting, "")
        for (revision, waiting) in self.__watching.pop(script_id, []):
            changes = App().user_scripts.changes_since(script_id, revision)
            if changes is not None:
                self.__answer(waiting, json.dumps(changes))
