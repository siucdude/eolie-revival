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

from gi.repository import WebKit, Gio, GLib

from time import time

from eolie.define import App, HELPER_WORLD
from eolie.css_stylesheets import StyleSheets

# www.wikipedia.org links to hundreds of languages, each with its own lang.
# WebKitGTK 2.54 searches every font again for each one, so the page took 10
# seconds or more (https://bugs.webkit.org/show_bug.cgi?id=315135). There,
# fonts are chosen without the language, except where one character is
# drawn differently in each (Chinese, Japanese, Korean). The page's lang
# attributes do not change, so a screen reader still gets them.
FONT_LANGUAGE_CSS = """
    [lang]:not(html):not(:lang(zh, ja, ko, yue, wuu, gan, hak, nan, lzh,
                               cdo)) {
        -webkit-locale: auto !important;
    }"""
FONT_LANGUAGE_PAGES = ["https://www.wikipedia.org/*"]


class WebViewNightMode:
    """
        Night mode for webview
    """

    def __init__(self):
        """
            Init night mode
        """
        self.__night_mode = False
        self.__started_time = 0
        self.__css_uri = None
        self.__cancellable = Gio.Cancellable.new()
        self.__stylesheets = StyleSheets()
        self.__stylesheets.set_cancellable(self.__cancellable)
        self.__stylesheets.connect("not-cached",
                                   self.__on_stylesheets_not_cached)
        self.__stylesheets.connect("populated",
                                   self.__on_stylesheets_populated)
        self.add_css_class("night-mode")
        self.__default_stylesheet = WebKit.UserStyleSheet(
                     "body, table, figure {\
                        color: #EAEAEA !important;\
                        background-color: #353535 !important\
                      }\
                      a {\
                        color: #F0FFFE !important;\
                      }\
                      a:hover {\
                        color: white !important;\
                      }\
                      p[style] {\
                           background-color: #303030 !important\
                      }\
                      input, select, button{\
                        color: #EAEAEA !important;\
                        background-color: #353535 !important;\
                        border: 1px solid grey;\
                      }",
                     WebKit.UserContentInjectedFrames.ALL_FRAMES,
                     WebKit.UserStyleLevel.USER,
                     None,
                     None)

        self.__night_sheets = []
        # Not a night mode sheet: it stays when those are removed
        self.get_user_content_manager().add_style_sheet(
            WebKit.UserStyleSheet(
                FONT_LANGUAGE_CSS,
                WebKit.UserContentInjectedFrames.TOP_FRAME,
                WebKit.UserStyleLevel.USER,
                FONT_LANGUAGE_PAGES,
                None))

    def load_css_uri(self, message):
        """
            Load CSS URI as user style
            @param message as str
        """
        self.__css_uri = self.uri
        self.__stylesheets.load_css_uri(message, self.__started_time)

    def load_css_text(self, message):
        """
            Load CSS text as user style
            @param message as str
        """
        self.__css_uri = self.uri
        self.__stylesheets.load_css_text(message,
                                         self.uri,
                                         self.__started_time)

    def night_mode(self):
        """
            Handle night mode
        """
        self.__stylesheets.reset()
        self.__css_uri = None
        if self.__should_apply_night_mode():
            # WebKit restyles the page on screen, so it is not reloaded:
            # that threw away typed text, and this can run at sunset.
            # A page with no stylesheet never reaches "populated", so the
            # dark background stayed off. Apply it now. A later rewrite
            # removes every sheet and adds this one back with the page's CSS.
            self.__set_night_sheets(self.__default_stylesheet)
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/GetCSS.js", None, None,
                world=HELPER_WORLD)
        else:
            self.__set_night_sheets()

    def night_style_for_new_page(self, uri=None):
        """
            Put the dark background on the next page, or take it off.
            A stylesheet added earlier is gone by the time the next
            page is created, so this runs just before that page loads.
            @param uri as str
        """
        self.__set_night_sheets()
        check_uri = uri if uri is not None else self.uri
        if self._night_mode_applies(check_uri):
            self.__set_night_sheets(self.__default_stylesheet)

    def _night_mode_applies(self, uri):
        """
            True if night mode should colour this address
            @param uri as str
            @return bool
        """
        night_mode = App().settings.get_value("night-mode")
        per_site = App().websettings.get("night_mode", uri)
        return night_mode and per_site in [1, None]

    def remove_night_mode_cache(self):
        """
            Remove cache for current stylesheets
        """
        self.__stylesheets.remove_cache()

    @property
    def stylesheets(self):
        """
            Get stylesheets object
            @return StyleSheets
        """
        return self.__stylesheets

#######################
# PROTECTED           #
#######################
    def _on_load_changed(self, webview, event):
        """
            Run JS helpers
            @param webview as WebView
            @param event as WebKit.LoadEvent
        """
        if not self.__should_apply_night_mode():
            self.__set_night_sheets()
            return
        if event == WebKit.LoadEvent.STARTED:
            self.__css_uri = None
            self.__started_time = time()
            self.__cancellable.cancel()
            self.__cancellable = Gio.Cancellable.new()
            self.__stylesheets.set_cancellable(self.__cancellable)
        elif event == WebKit.LoadEvent.REDIRECTED:
            self.__css_uri = None
        else:
            if event == WebKit.LoadEvent.COMMITTED:
                # The previous page keeps reporting its stylesheets until
                # this one replaces it. They are not this page's: a new
                # time drops them, and the ones already added go too.
                self.__css_uri = None
                self.__started_time = time()
                self.__stylesheets.reset()
                self.__set_night_sheets(self.__default_stylesheet)
            if webview.uri == self.__css_uri:
                return
            self.run_javascript_from_gresource(
                "/org/gnome/Eolie/javascript/GetCSS.js", None, None,
                world=HELPER_WORLD)

#######################
# PRIVATE             #
#######################
    def __set_night_sheets(self, *sheets):
        """
            Replace the night mode sheets on the view. Other sheets stay.
            @param sheets as WebKit.UserStyleSheet, none to remove them
        """
        manager = self.get_user_content_manager()
        for sheet in self.__night_sheets:
            manager.remove_style_sheet(sheet)
        self.__night_sheets = list(sheets)
        for sheet in sheets:
            manager.add_style_sheet(sheet)

    def __should_apply_night_mode(self):
        """
            True if night mode should be applied
            @return bool
        """
        return self._night_mode_applies(self.uri)

    def __on_stylesheets_not_cached(self, stylesheets):
        """
            Apply stylesheets
            @param stylesheets as StyleSheets
        """
        self.run_javascript("""
                    html = document.querySelector("html");
                    if (html !== null) {
                        html.style.opacity = 0;
                    }""", None, None)

    def __on_stylesheets_populated(self, stylesheets):
        """
            Apply stylesheets
            @param stylesheets as StyleSheets
        """
        # GetCSS.js keeps watching a page after night mode is turned off.
        # A stylesheet it finds later must not bring the dark one back.
        if self.__should_apply_night_mode():
            user_style_sheet = WebKit.UserStyleSheet(
                     stylesheets.get_css_text(self.__started_time),
                     WebKit.UserContentInjectedFrames.ALL_FRAMES,
                     WebKit.UserStyleLevel.USER,
                     None,
                     None)
            self.__set_night_sheets(self.__default_stylesheet,
                                    user_style_sheet)
        GLib.timeout_add(250, self.run_javascript, """
            html = document.querySelector("html");
            if (html !== null) {
                html.style.opacity = 1;
            }""", None, None)
