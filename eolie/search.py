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

from gi.repository import Gio, GLib

from gettext import gettext as _
from urllib.parse import urlparse
import json

from eolie.helper_task import TaskHelper
from eolie.define import App, EOLIE_DATA_PATH
from eolie.logger import Logger


def engine_from_xml(content):
    """
        A search engine as a site describes it
        @param content as bytes or str
        @return (name, search, suggest, encoding) as (str, str, str, str),
                None if it has no name or no web address to search at
    """
    DESCRIPTION = "{http://a9.com/-/spec/opensearch/1.1/}"
    HTML = "text/html"
    JSON = "application/x-suggestions+json"
    import xml.etree.ElementTree as xml
    if isinstance(content, bytes):
        content = content.decode("utf-8", "replace")
    # An entity can be made of others, and fill the memory
    if "<!ENTITY" in content:
        return None
    name = None
    search = None
    suggest = ""
    encoding = "utf-8"
    for child in xml.fromstring(content).iter():
        if child.tag == DESCRIPTION + "ShortName":
            name = child.text
        elif child.tag == DESCRIPTION + "Url":
            template = child.attrib["template"]
            # It is opened for every search: "javascript:" would run in the
            # page on screen
            if not template.startswith(("http://", "https://")):
                continue
            if child.attrib["type"] == HTML:
                if child.attrib.get("method", "get").lower() == "get":
                    search = template
            elif child.attrib["type"] == JSON:
                suggest = template
        elif child.tag == DESCRIPTION + "InputEncoding":
            encoding = child.text
    if name is None or search is None:
        return None
    return (name, search, suggest, encoding)


class Search:
    """
        Eolie search engines
    """

    def __init__(self, user_agent=None):
        """
            Init search
            @param user_agent as str
        """
        self.__user_agent = user_agent
        # Gettext does not work outside init
        self.__ENGINES = {
            'Brave': [
                'https://search.brave.com',
                'https://search.brave.com/search?q=%s',
                'https://search.brave.com/api/suggest?q=%s',
                'utf-8',
                'r'
            ],
            'Google': [
                # Translators: Google url for your country
                _("https://www.google.com"),
                _("https://www.google.com") + '/search?q=%s&ie=utf-8&oe=utf-8',
                'https://www.google.com/complete/search?client=firefox&q=%s',
                'utf-8',
                'g'
            ],
            'DuckDuckGo': [
                'https://duckduckgo.com',
                'https://duckduckgo.com/?q=%s',
                'https://ac.duckduckgo.com/ac/?q=%s&type=list',
                'utf-8',
                'd'
            ],
            'Qwant': [
                'https://www.qwant.com',
                'https://www.qwant.com/?q=%s',
                'https://api.qwant.com/api/suggest/?q=%s&client=opensearch',
                'utf-8',
                'q'
            ],
            'Yahoo': [
                # Translators: Yahoo url for your country
                _("https://www.yahoo.com"),
                # Translators: Yahoo url for your country
                _("https://us.search.yahoo.com") + "/search?p=%s&ei=UTF-8",
                'https://ca.search.yahoo.com/sugg/ff?'
                'command=%s&output=fxjson&appid=fd',
                'utf-8',
                'y'
            ],
            'Bing': [
                'https://www.bing.com',
                'https://www.bing.com/search?q=%s',
                'https://www.bing.com/osjson.aspx?query=%s&form=OSDJAS',
                'utf-8',
                'b'
            ]
        }

        self.__engines = {}
        self.__uri = ""
        self.__search = ""
        self.__suggest = ""
        self.__encoding = ""
        self.update_default_engine()

    def save_engines(self, engines):
        """
            Save engines
            @param engines as {}
        """
        self.__engines = engines
        try:
            content = json.dumps(engines)
            f = Gio.File.new_for_path(EOLIE_DATA_PATH + "/search_engines.json")
            f.replace_contents(content.encode("utf-8"),
                               None,
                               False,
                               Gio.FileCreateFlags.REPLACE_DESTINATION,
                               None)
        except Exception as e:
            Logger.error("Search::save_engines(): %s", e)

    def update_default_engine(self):
        """
            Update default engine based on user settings
        """
        engines = self.engines
        wanted = App().settings.get_value('search-engine').get_string()
        if wanted not in engines and engines:
            wanted = next(iter(engines))
        if wanted in engines:
            self.__uri = engines[wanted][0]
            self.__search = engines[wanted][1]
            self.__suggest = engines[wanted][2]
            self.__encoding = engines[wanted][3]

    def get_search_uri(self, words):
        """
            Return search uri for words
            @param words as str
            @return str
        """
        if len(words) > 2 and words[1] == ":":
            for engine in self.engines:
                if words.startswith("%s:" % self.engines[engine][4]):
                    return self.engines[engine][1] % words[2:]
        try:
            return self.__search % words
        except Exception:
            for spec in self.engines.values():
                if "%s" in spec[1]:
                    return spec[1] % words
            return ""

    def search_suggestions(self, value, cancellable, callback):
        """
            Search suggestions for value
            @param value as str
            @param cancellable as Gio.Cancellable
            @param callback as str
        """
        try:
            if not value.strip(" "):
                return
            uri = self.__suggest % GLib.uri_escape_string(value,
                                                          None,
                                                          True)
            task_helper = TaskHelper(self.__user_agent)
            task_helper.load_uri_content(uri, cancellable,
                                         callback, self.__encoding, value)
        except Exception as e:
            Logger.error("Search::search_suggestions(): %s", e)

    def install_engine(self, uri, window):
        """
            Install new search engine
            @param uri as str
            @param window as Window
        """
        self.__install_engine(uri, window)

    def is_search(self, string):
        """
            Return True is string is a search string
            @param string as str
            @return bool
        """
        # String contains space, not an uri
        search = string.find(" ") != -1 or\
            (len(string) > 2 and string[1] == ":")
        if not search:
            # String contains dot, is an uri
            search = string.find(".") == -1 and\
                string.find(":") == -1
        return search

    @property
    def engines(self):
        """
            Get engines
            return {}
        """
        if not self.__engines:
            # Load user engines, then add any built-in engine the file
            # does not have yet (a new default must show up on old profiles)
            loaded = {}
            try:
                f = Gio.File.new_for_path(EOLIE_DATA_PATH +
                                          "/search_engines.json")
                if f.query_exists():
                    (status, contents, tag) = f.load_contents(None)
                    loaded = json.loads(contents.decode("utf-8"))
            except Exception as e:
                Logger.error("Search::engines(): %s", e)
            if not loaded:
                loaded = dict(self.__ENGINES)
            else:
                for name, spec in self.__ENGINES.items():
                    loaded.setdefault(name, spec)
            self.__engines = loaded
        return self.__engines

    @property
    def uri(self):
        """
            Search engine uri
            @return str
        """
        return self.__uri

#######################
# PRIVATE             #
#######################
    def __install_engine(self, uri, window):
        """
            Install engine from uri
            @param uri as str
            @param window as Window
        """
        task_helper = TaskHelper(self.__user_agent, page_asked=True)
        task_helper.load_uri_content(uri, None,
                                     self.__on_engine_loaded,
                                     window)

    def __on_engine_loaded(self, uri, status, content, window):
        """
            Ask user to add engine
            @param uri as str
            @param content as bytes
            @param window as Window
        """
        try:
            from eolie.popover_message import MessagePopover
            (name, search, suggest, encoding) = engine_from_xml(content) or \
                (None, None, None, None)
            if name is not None and search is not None:
                message = _("Do you want to install\n"
                            "the %s search engine?") % name
                callback = self.__on_message_popover_ok
            else:
                message = _("Unsupported search engine")
                callback = None
            popover = MessagePopover(message, window,
                                     callback,
                                     name,
                                     search,
                                     suggest,
                                     encoding)
            popover.set_parent(window.toolbar.title)
            popover.popup()
        except Exception as e:
            Logger.error("Search::__on_engine_loaded(): %s", e)

    def __on_message_popover_ok(self, name, search, suggest, encoding):
        """
            Save engine
            @param name as str
            @param uri as str
            @param suggest_uri as str
            @param encoding as str
        """
        # Save engines
        engines = App().search.engines
        parsed = urlparse(search)
        uri = "%s://%s" % (parsed.scheme, parsed.netloc)
        engines[name] = [uri,
                         search.replace("{searchTerms}", "%s"),
                         suggest.replace("{searchTerms}", "%s"),
                         encoding,
                         ""]
        App().search.save_engines(engines)
