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

import gi
gi.require_version("Soup", "3.0")
from gi.repository import Soup

# The first and the last line of a header. A file is read before the person is
# asked anything, so nothing here may take long, whatever is in it: no pattern
# looks for its end again and again.
SCRIPT_HEADER = (
    re.compile(r"^[ \t]*//[ \t]*==UserScript==[ \t]*\r?$", re.M),
    re.compile(r"^[ \t]*//[ \t]*==/UserScript==", re.M))
STYLE_HEADER = (
    re.compile(r"/\*[ \t]*==UserStyle=="),
    re.compile(r"==/UserStyle==[ \t]*\*/"))
MAX_HEADER = 256 * 1024
# What WebKit is told for a script that can run on any site. Not about:, which
# is what Eolie's own warnings are for a script. Files of this computer are
# only for one that names them, and the person is told.
WEB = ["http://*/*", "https://*/*"]

# What a script can ask for with @grant
VALUES = {"GM_getValue", "GM_setValue", "GM_deleteValue", "GM_listValues",
          "GM_addValueChangeListener", "GM_removeValueChangeListener"}
SUPPORTED = VALUES | {
    "GM_addStyle", "GM_addElement", "GM_openInTab", "GM_setClipboard",
    "GM_info", "GM_log", "GM_registerMenuCommand",
    "GM_unregisterMenuCommand", "GM_notification", "GM_getResourceText",
    "GM_getResourceURL", "unsafeWindow", "window.close", "window.focus",
    "window.onurlchange", "none"}
# What a script can have next to the page's own code: nothing that the page
# could not do by itself. Everything else keeps the script in a world of its
# own, because whatever is given to it there, the page can take.
HARMLESS = {"none", "unsafeWindow", "GM_info", "GM_log", "GM_addStyle",
            "GM_addElement", "window.onurlchange"}
# The same function under another spelling
ALIASES = {"GM_getResourceUrl": "GM_getResourceURL",
           "GM_xmlHttpRequest": "GM_xmlhttpRequest"}

NAME_LENGTH = 80
# More than any real script has. One with more is not added and does not run.
MAX_PATTERNS = 2000
MAX_FILES = 50
MAX_SECTIONS = 500
MAX_CONDITION = 64 * 1024
# In place of a site, for the patterns of files
LOCAL_FILES = "file://"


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


def clean_host(text, length=NAME_LENGTH):
    """
        A site that is safe to show. The end says whose it is: that stays.
        @param text as str
        @param length as int
        @return str
    """
    text = clean(text, 1000)
    return text if len(text) <= length else "…" + text[1 - length:]


def find_header(text, is_style):
    """
        Where the header is
        @param text as str
        @param is_style as bool
        @return (int, int) or None
    """
    (first, last) = STYLE_HEADER if is_style else SCRIPT_HEADER
    start = first.search(text)
    if start is None:
        return None
    end = last.search(text, start.end(), start.end() + MAX_HEADER)
    return None if end is None else (start.start(), end.end())


def _glob(text):
    """
        Regular expression for text, where * is anything
        @param text as str
        @return str
    """
    return ".*".join(re.escape(part).replace("/", r"\/")
                     for part in re.split(r"\*+", text))


def _normal(pattern):
    """
        The pattern with its site as WebKit writes it: small letters, no dot
        at the end, xn-- for letters that are not ASCII
        @param pattern as str
        @return str
    """
    found = re.fullmatch(r"([^:/]+)://([^/:]*)(:[^/]*)?(/.*)", pattern, re.S)
    if found is None:
        return pattern
    (scheme, host, port, path) = found.groups()
    scheme = scheme.lower()
    host = host.lower().rstrip(".")
    if scheme == "file" and host == "localhost":
        host = ""
    if not host.isascii():
        try:
            host = ".".join(label if label.isascii() else
                            label.encode("idna").decode()
                            for label in host.split("."))
        except UnicodeError:
            pass
    return "%s://%s%s%s" % (scheme, host, port or "", path)


def _any_ending(pattern):
    """
        The pattern with www.google.* for www.google.tld, as @include has it
        @param pattern as str
        @return str
    """
    return re.sub(r"^([^:/]+://[^/:]*\.)tld(?=[:/])", r"\1*", pattern)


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
    if not re.fullmatch(r"[a-zA-Z0-9._*-]+", name) or \
            "*" in name.replace("*.", "", 1).strip("*") or \
            (colon and not re.fullmatch(r"\d+|\*", port)):
        return None
    if name == "*":
        name = r"[^\/:]+"
    else:
        before = after = ""
        if name.startswith("*."):
            before = r"(?:[^\/:]+\.)?"
            name = name[2:]
        if name.endswith(".*"):
            # Not in the standard, but common: www.google.*
            after = r"[a-z.]+"
            name = name[:-1]
        if not name or "*" in name:
            return None
        name = before + re.escape(name.lower()) + after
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
    # Most name a site as @match does. A plain * would also fit the name
    # anywhere in the address of another site.
    return match_rule(pattern) or \
        "^" + _glob(pattern).replace(r"\.tld", r"\.[a-z.]{2,}", 1) + "$"


def _every_site(pattern):
    """
        True unless pattern says exactly which site it is for. An open
        one can fit any address: www.a.org* also is www.a.org.evil.com,
        and a regular expression cannot be judged by looking at it.
        @param pattern as str
        @return bool
    """
    if pattern == "<all_urls>" or match_rule(pattern) is None:
        return True
    if pattern.startswith("file:"):
        return False
    host = pattern.partition("://")[2].split("/")[0].partition(":")[0]
    labels = [label for label in host.split(".") if label != "*"]
    # *, *.com and *.co.uk are no site. www.a.* also is www.a.evil.com.
    return not labels or host.endswith("*") or (
        "*" in host and (len(labels) == 1 or
                         Soup.tld_domain_is_public_suffix(".".join(labels))))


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
        if find_header(text, True):
            return text
        return "/* ==UserStyle==\n@name %s\n@namespace eolie\n" \
               "==/UserStyle== */\n%s" % (name.replace("*/", ""), text)
    if find_header(text, False):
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
        self.__found = find_header(text, is_style)
        self.has_header = self.__found is not None
        self.header = text[slice(*self.__found)] if self.__found else ""
        self.__meta = {}
        line = r"^[ \t*]*@(\S+)(.*)$" if is_style else \
            r"^[ \t]*//[ \t]*@(\S+)(.*)$"
        for (key, value) in re.findall(line, self.header, re.M):
            self.__meta.setdefault(key, []).append(value.strip(" \t\r"))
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
        self.__wants_page = self.__first("inject-into") == "page" or \
            "unsafeWindow" in text
        # It asks for more than any real script does
        self.too_much = len(self.files) > MAX_FILES or any(
            len(values) > MAX_PATTERNS for values in self.__meta.values())
        self.__set_rules()
        if self.too_much:
            self.patterns = []
            self.includes = []
            self.__sections = []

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
            True if the script runs next to the page's own code: it wants
            to, and asks for nothing that the page may not have
            @return bool
        """
        if self.grants - HARMLESS or self.__first("inject-into") == "content":
            return False
        return not self.grants - {"none"} or self.__wants_page

    @property
    def kept_apart(self):
        """
            True if the script wants the page's own code and cannot have it
            @return bool
        """
        return self.__wants_page and not self.page_world and \
            self.__first("inject-into") != "content"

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

    @property
    def local_files(self):
        """
            True if it can run on files of this computer
            @return bool
        """
        return any(p.startswith("file:") for p in self.patterns)

    def sites(self):
        """
            The sites as shown to the person, * for all of them and
            LOCAL_FILES for files
            @return [str]
        """
        if self.every_site:
            return ["*"] + ([LOCAL_FILES] if self.local_files else [])
        sites = []
        for pattern in self.patterns:
            if pattern.startswith("file:"):
                sites.append(LOCAL_FILES)
                continue
            # No port: WebKit keeps a script to a site, not to a port
            site = pattern.partition("://")[2].split("/")[0]
            sites.append(clean_host(site.partition(":")[0]))
        return list(dict.fromkeys(sites))

    def matches(self, uri):
        """
            True if the script is for uri. Patterns that are regular
            expressions are left to the page: one can take for ever.
            @param uri as str
            @return bool
        """
        uri = uri.partition("#")[0][:2000]
        if not uri.startswith(("http://", "https://")) and not (
                self.local_files and uri.startswith("file://")):
            return False
        if self.is_style:
            rules = [r for (rs, _css, _allow) in self.sections() for r in rs]
            return any(self.__test(r, uri) for r in rules)
        return any(self.__test(r, uri) for r in self.includes) and \
            not any(self.__test(r, uri) for r in self.excludes)

    def allow_list(self):
        """
            The sites for WebKit. The page checks the exact rules, but only
            this holds for code that closes the brackets around it: it must
            be no wider than what the person was told.
            @return [str], empty if there are no sites
        """
        allowed = []
        for pattern in self.patterns:
            if pattern == "<all_urls>":
                allowed += WEB
            elif pattern.startswith("file:"):
                allowed.append("file:///*")
            elif _every_site(pattern):
                allowed += WEB
            elif re.fullmatch(r"(\*|https?)://(\*\.)?[^/*:]+/.*", pattern):
                allowed.append(pattern)
            else:
                # WebKit compares hosts without a port
                (scheme, rest) = pattern.split("://", 1)
                host = rest.split("/")[0].partition(":")[0]
                allowed += ["%s://%s/*" % (s, host) for s in (
                    ["http", "https"] if scheme == "http*" else [scheme])]
        return list(dict.fromkeys(allowed))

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
        try:
            return urljoin(uri, address) if uri else address
        except ValueError:
            # Nothing is downloaded from it, and the person is told
            return address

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
        if own:
            return False
        # Each star takes the first place that fits and keeps it: the answer
        # is the same, and many stars do not take for ever
        (first, *parts) = regex.split(".*")
        if parts:
            first += "".join(["(?>.*?%s)" % part for part in parts[:-1]] +
                             [".*", parts[-1]])
        return re.match(first, uri, re.I) is not None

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
            for pattern in self.__meta.get(key, [])[:MAX_PATTERNS]:
                if pattern[:1] != "/":
                    pattern = _normal(pattern)
                    if make is include_rule:
                        pattern = _any_ending(pattern)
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
        css = self.text
        if self.__found:
            css = css[:self.__found[0]] + css[self.__found[1]:]
        sections = []
        outside = []
        position = 0
        start = re.compile(r"@-moz-document\b", re.I)
        # Strings and comments can hold braces. One that is not closed ends
        # with its line, or with the text.
        token = re.compile(r"/\*.*?(?:\*/|\Z)|\"(?:\\.|[^\"\\\n])*\"?|"
                           r"'(?:\\.|[^'\\\n])*'?|[{}]", re.S)
        while True:
            found = start.search(css, position)
            opened = -1 if found is None else css.find("{", found.end())
            if opened == -1:
                break
            if len(sections) >= MAX_SECTIONS or \
                    opened - found.end() > MAX_CONDITION:
                self.too_much = True
                return []
            outside.append(css[position:found.start()])
            depth = 1
            end = len(css)
            for brace in token.finditer(css, opened + 1):
                if brace.group() in "{}":
                    depth += 1 if brace.group() == "{" else -1
                    if depth == 0:
                        end = brace.start()
                        break
            (rules, allow_list) = self.__style_rules(
                css[found.end():opened])
            sections.append((rules, css[opened + 1:end], allow_list))
            position = end + 1
        outside.append(css[position:])
        rest = "".join(outside)
        if re.sub(r"/\*.*?(?:\*/|\Z)|\s", "", rest, flags=re.S):
            self.patterns.append("<all_urls>")
            sections.insert(0, ([(match_rule("<all_urls>"), False)], rest,
                                list(WEB)))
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
                r"(domain|url-prefix|url|regexp)\(\s*"
                r"(?:\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'"
                r"|([^)(\"'\s]*))\s*\)", conditions, re.I):
            value = quoted or single or bare
            kind = kind.lower()
            if kind == "regexp":
                value = value.replace("\\\\", "\\")
                rules.append(("^(?:%s)$" % value, True))
                self.patterns.append("/%s/" % value)
                allow_list = None
            elif kind == "domain":
                pattern = _normal("*://*.%s/*" % value)
                rules.append((match_rule(pattern) or "^$", False))
                self.patterns.append(pattern)
                if allow_list is not None:
                    allow_list.append(pattern)
            else:
                rules.append(("^" + re.escape(value).replace("/", r"\/") +
                              ("" if kind == "url-prefix" else "$"), False))
                self.patterns.append(_normal(
                    value + ("*" if kind == "url-prefix" else "")))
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
    try:
        path = urlparse(uri).path.lower()
    except ValueError:
        return None
    if path.endswith(".user.js"):
        return "script"
    if path.endswith(".user.css"):
        return "style"
    return None
