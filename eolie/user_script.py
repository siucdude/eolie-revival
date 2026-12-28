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

import re
import unicodedata
from urllib.parse import urljoin, urlparse

SCRIPT_HEADER = re.compile(
    r"^[ \t]*//[ \t]*==UserScript==[ \t]*\r?$(.*?)"
    r"^[ \t]*//[ \t]*==/UserScript==", re.M | re.S)
STYLE_HEADER = re.compile(
    r"/\*[ \t]*==UserStyle==(.*?)==/UserStyle==[ \t]*\*/", re.S)

# What a script can ask for with @grant
VALUES = {"GM_getValue", "GM_setValue", "GM_deleteValue", "GM_listValues",
          "GM_addValueChangeListener", "GM_removeValueChangeListener"}
SUPPORTED = VALUES | {
    "GM_addStyle", "GM_addElement", "GM_openInTab", "GM_setClipboard",
    "GM_info", "GM_log", "GM_registerMenuCommand",
    "GM_unregisterMenuCommand", "GM_notification", "GM_getResourceText",
    "GM_getResourceURL", "unsafeWindow", "window.close", "window.focus",
    "window.onurlchange", "none"}
# The same function under another spelling
ALIASES = {"GM_getResourceUrl": "GM_getResourceURL",
           "GM_xmlHttpRequest": "GM_xmlhttpRequest"}

NAME_LENGTH = 80


def clean(text, length=NAME_LENGTH):
    """
        One line that is safe to show: a script chooses its own name
        @param text as str
        @param length as int
        @return str
    """
    text = "".join(" " if c.isspace() else c for c in text[:length * 4]
                   if c.isspace() or unicodedata.category(c)[0] != "C")
    text = " ".join(text.split())
    return text if len(text) <= length else text[:length - 1] + "…"


def _glob(text):
    """
        Regular expression for text, where * is anything
        @param text as str
        @return str
    """
    return ".*".join(re.escape(part).replace("/", r"\/")
                     for part in re.split(r"\*+", text))


def match_rule(pattern):
    """
        Regular expression for a @match pattern, None if it is not one
        @param pattern as str
        @return str
    """
    if pattern == "<all_urls>":
        return r"^https?:\/\/.*$"
    found = re.fullmatch(r"(\*|http\*|https?|file)://([^/]*)(/.*)", pattern)
    if found is None:
        return None
    (scheme, host, path) = found.groups()
    if scheme == "file":
        return "^file:" + _glob("//" + host + path) + "$"
    if scheme in ("*", "http*"):
        scheme = "https?"
    (name, colon, port) = host.partition(":")
    if not name or "*" in name.replace("*.", "", 1).strip("*") or \
            (colon and not re.fullmatch(r"\d+|\*", port)):
        return None
    if name == "*":
        name = r"[^\/:]+"
    elif name.startswith("*."):
        name = r"(?:[^\/:]+\.)?" + re.escape(name[2:].lower())
    elif name.endswith(".*"):
        # Not in the standard, but common: www.google.*
        name = re.escape(name[:-1].lower()) + r"[a-z.]+"
    elif "*" in name:
        return None
    else:
        name = re.escape(name.lower())
    if port in ("", "*"):
        port = r"(?::\d+)?"
    else:
        port = ":" + port
    return r"^%s:\/\/%s%s%s$" % (scheme, name, port, _glob(path))


def include_rule(pattern):
    """
        Regular expression for an @include or @exclude pattern
        @param pattern as str
        @return str
    """
    if len(pattern) > 2 and pattern[0] == "/" and pattern[-1] == "/":
        return pattern[1:-1]
    return "^" + _glob(pattern).replace(r"\.tld", r"\.[a-z.]{2,}") + "$"


def _every_site(pattern):
    """
        True if pattern leaves the site open
        @param pattern as str
        @return bool
    """
    if pattern == "<all_urls>":
        return True
    if len(pattern) > 2 and pattern[0] == "/" and pattern[-1] == "/":
        # What a regular expression covers cannot be told by looking at it.
        # One that names no site is taken as all of them.
        return re.search(r"[a-z0-9-]{2,}\\?\.[a-z(\[]{2,}",
                         pattern, re.I) is None
    rest = pattern.partition("://")[2] if "://" in pattern else pattern
    host = rest.split("/")[0].partition(":")[0]
    # *, *.com and http* say nothing about the site
    labels = [label for label in host.split(".") if label.strip("*")]
    if "://" not in pattern:
        return not labels or host.strip("*") in ("", "http", "https", "http:",
                                                 "https:")
    return len(labels) < 1 or (len(labels) == 1 and "*" in host)


def with_header(text, name, is_style):
    """
        The text with a header, for a file that has none: for every site,
        as such a file always ran in Eolie
        @param text as str
        @param name as str
        @param is_style as bool
        @return str
    """
    name = clean(name)
    if is_style:
        if STYLE_HEADER.search(text):
            return text
        return "/* ==UserStyle==\n@name %s\n@namespace eolie\n" \
               "==/UserStyle== */\n%s" % (name.replace("*/", ""), text)
    if SCRIPT_HEADER.search(text):
        return text
    return "// ==UserScript==\n// @name %s\n// @namespace eolie\n" \
           "// @match *://*/*\n// @grant none\n// ==/UserScript==\n%s" % (
               name, text)


class UserScript:
    """
        What a user script or a user style says about itself
    """

    def __init__(self, text, is_style=False, uri=None):
        """
            Read the header
            @param text as str
            @param is_style as bool
            @param uri as str, where it came from
        """
        self.text = text
        self.is_style = is_style
        self.uri = uri or ""
        found = (STYLE_HEADER if is_style else SCRIPT_HEADER).search(text)
        self.has_header = found is not None
        self.header = found.group(0) if found else ""
        self.__meta = {}
        line = r"^[ \t*]*@(\S+)[ \t]*(.*?)[ \t]*\r?$" if is_style else \
            r"^[ \t]*//[ \t]*@(\S+)[ \t]*(.*?)[ \t]*\r?$"
        for (key, value) in re.findall(line, self.header, re.M):
            self.__meta.setdefault(key, []).append(value)
        self.name = clean(self.__first("name"))
        self.namespace = self.__first("namespace")[:500]
        self.version = clean(self.__first("version"), 30)
        self.author = clean(self.__first("author"))
        self.description = clean(self.__first("description"), 300)
        self.noframes = "noframes" in self.__meta
        self.run_at = self.__first("run-at") or "document-idle"
        self.grants = {ALIASES.get(g, g) for g in (
            grant.replace("GM.", "GM_", 1)
            for grant in self.__meta.get("grant", []))}
        self.requires = [self.__absolute(r, uri)
                         for r in self.__meta.get("require", []) if r]
        self.resources = {}
        for value in self.__meta.get("resource", []):
            parts = value.split(None, 1)
            if len(parts) == 2:
                self.resources[parts[0]] = self.__absolute(parts[1], uri)
        self.__set_rules()

    @property
    def key(self):
        """
            A script with the same key is another version of this one
            @return (str, str, bool)
        """
        return (self.namespace, self.name, self.is_style)

    @property
    def files(self):
        """
            Addresses of the files the script needs
            @return [str]
        """
        return list(dict.fromkeys(
            self.requires + list(self.resources.values())))

    @property
    def page_world(self):
        """
            True if the script runs next to the page's own code
            @return bool
        """
        into = self.__first("inject-into")
        if into in ("page", "content"):
            return into == "page"
        return not self.grants - {"none"} or "unsafeWindow" in self.text

    @property
    def unsupported(self):
        """
            What the script asks for and Eolie has not
            @return [str]
        """
        if self.is_style:
            return ["@" + key for key in ("preprocessor", "var", "advanced")
                    if any(v != "default" for v in self.__meta.get(key, []))]
        return sorted(self.grants - SUPPORTED)

    @property
    def every_site(self):
        """
            True if it can run on any site
            @return bool
        """
        return any(_every_site(p) for p in self.patterns)

    def sites(self):
        """
            The sites as shown to the person, * for all of them
            @return [str]
        """
        if self.every_site:
            return ["*"]
        sites = []
        for pattern in self.patterns:
            if pattern[0] == "/" or "://" not in pattern:
                site = pattern
            else:
                site = pattern.partition("://")[2].split("/")[0] or pattern
                if site.startswith("*."):
                    site = site[2:]
            sites.append(clean(site))
        return list(dict.fromkeys(sites))

    def matches(self, uri):
        """
            True if the script is for uri. Patterns that are regular
            expressions are left to the page: one can take for ever.
            @param uri as str
            @return bool
        """
        uri = uri.partition("#")[0][:2000]
        if self.is_style:
            rules = [r for (rs, _css, _allow) in self.sections() for r in rs]
            return any(self.__test(r, uri) for r in rules)
        return any(self.__test(r, uri) for r in self.includes) and \
            not any(self.__test(r, uri) for r in self.excludes)

    def allow_list(self):
        """
            The @match patterns if WebKit can check them all by itself. It
            compares hosts without a port, and knows no other wildcards.
            @return [str] or None
        """
        if self.__meta.get("include") or not self.__meta.get("match"):
            return None
        for pattern in self.__meta["match"]:
            if match_rule(pattern) is None:
                continue
            if not re.fullmatch(r"(\*|https?)://(\*\.)?[^/*:]+/.*", pattern):
                return None
        return [p for p in self.__meta["match"] if match_rule(p) is not None]

    def sections(self):
        """
            The parts of a style, each with the rules of its sites
            @return [([(str, bool)], str, [str] or None)]: the rules, the
                    text, and WebKit's own patterns if it can check them
        """
        if self.__sections is None:
            self.__sections = self.__split_style()
        return self.__sections

#######################
# PRIVATE             #
#######################
    def __first(self, key):
        """
            First value of key
            @param key as str
            @return str
        """
        return self.__meta.get(key, [""])[0]

    @staticmethod
    def __absolute(address, uri):
        """
            Full address of a file the script needs
            @param address as str
            @param uri as str
            @return str
        """
        # A checksum can follow the address
        address = address.split("#")[0]
        return urljoin(uri, address) if uri else address

    @staticmethod
    def __test(rule, uri):
        """
            True if uri fits rule
            @param rule as (str, bool), bool: it is a regular expression
                                              of the script's own
            @param uri as str
            @return bool
        """
        (regex, own) = rule
        return not own and re.match(regex, uri, re.I) is not None

    def __set_rules(self):
        """
            Turn the patterns into regular expressions
        """
        self.__sections = None
        self.patterns = []
        self.includes = []
        self.excludes = []
        if self.is_style:
            self.sections()
            return
        for (key, make, rules) in (
                ("match", match_rule, self.includes),
                ("include", include_rule, self.includes),
                ("exclude-match", match_rule, self.excludes),
                ("exclude", include_rule, self.excludes)):
            for pattern in self.__meta.get(key, []):
                regex = make(pattern) if pattern else None
                if regex is None:
                    continue
                own = make is include_rule and pattern[0] == "/" and \
                    pattern[-1] == "/" and len(pattern) > 2
                rules.append((regex, own))
                if rules is self.includes:
                    self.patterns.append(pattern)

    def __split_style(self):
        """
            Find the @-moz-document blocks
            @return [([(str, bool)], str, [str] or None)]
        """
        css = STYLE_HEADER.sub("", self.text)
        sections = []
        outside = []
        position = 0
        start = re.compile(r"@-moz-document\b([^{]*)\{", re.I)
        # Strings and comments can hold braces
        token = re.compile(r"/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|"
                           r"'(?:\\.|[^'\\])*'|[{}]", re.S)
        while True:
            found = start.search(css, position)
            if found is None:
                break
            outside.append(css[position:found.start()])
            depth = 1
            end = len(css)
            for brace in token.finditer(css, found.end()):
                if brace.group() in "{}":
                    depth += 1 if brace.group() == "{" else -1
                    if depth == 0:
                        end = brace.start()
                        break
            (rules, allow_list) = self.__style_rules(found.group(1))
            sections.append((rules, css[found.end():end], allow_list))
            position = end + 1
        outside.append(css[position:])
        rest = "".join(outside)
        if re.sub(r"/\*.*?\*/|\s", "", rest, flags=re.S):
            self.patterns.append("<all_urls>")
            sections.insert(0, ([(match_rule("<all_urls>"), False)], rest,
                                ["http://*/*", "https://*/*"]))
        return sections

    def __style_rules(self, conditions):
        """
            The rules of one @-moz-document
            @param conditions as str
            @return ([(str, bool)], [str] or None)
        """
        rules = []
        allow_list = []
        for (kind, quoted, single, bare) in re.findall(
                r"(domain|url-prefix|url|regexp)\(\s*(?:\"((?:\\.|[^\"\\])*)\""
                r"|'((?:\\.|[^'\\])*)'|([^)\s]*))\s*\)", conditions, re.I):
            value = quoted or single or bare
            kind = kind.lower()
            if kind == "regexp":
                value = value.replace("\\\\", "\\")
                rules.append(("^(?:%s)$" % value, True))
                self.patterns.append("/%s/" % value)
                allow_list = None
            elif kind == "domain":
                pattern = "*://*.%s/*" % value
                rules.append((match_rule(pattern) or "^$", False))
                self.patterns.append(pattern)
                if allow_list is not None:
                    allow_list.append(pattern)
            else:
                rules.append(("^" + re.escape(value).replace("/", r"\/") +
                              ("" if kind == "url-prefix" else "$"), False))
                self.patterns.append(value or "*")
                # WebKit compares hosts without a port, and needs a path
                if not re.fullmatch(r"https?://[^/*:]+/[^*?#]*", value):
                    allow_list = None
                elif allow_list is not None:
                    allow_list.append(
                        value + ("*" if kind == "url-prefix" else ""))
        return (rules, allow_list or None)


def is_script_uri(uri):
    """
        What kind of script the address names
        @param uri as str
        @return "script", "style" or None
    """
    path = urlparse(uri).path.lower()
    if path.endswith(".user.js"):
        return "script"
    if path.endswith(".user.css"):
        return "style"
    return None
