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

from gi.repository import GLib

from gettext import gettext as _
from time import monotonic

from eolie.define import App
from eolie.logger import Logger


class ResponsiveContainer:
    """
        Notice a page that stopped responding and offer to stop it.

        WebKit sets is-web-process-responsive only after it delivers real
        input (a click, a key), so a page that hangs while nobody touches it
        is never flagged. The container also asks the visible page (once it
        has loaded) a trivial question every few seconds, in its own script
        world, and calls the page stuck when no answer comes.
    """

    # Seconds between two questions, and without an answer before "stuck"
    __PING_EVERY = 3
    __STUCK_AFTER = 5
    __WORLD = "eolie-responsive"

    def __init__(self):
        """
            Init container
        """
        self.__ping = None  # (webview, monotonic time sent)
        self.__answer = (None, 0)  # (webview, monotonic time of answer)
        self.__stuck_bar = None
        self.__stuck_webview = None
        self.__dismissed = None  # webview whose bar the user closed
        GLib.timeout_add(1000, self.__check_visible_webview)

    def webview_stuck(self, webview):
        """
            True if webview stopped responding
            @param webview as WebView
            @return bool
        """
        if not webview.get_is_web_process_responsive():
            return True
        ping = self.__ping
        return ping is not None and ping[0] is webview and\
            monotonic() - ping[1] >= self.__STUCK_AFTER

    def stop_webview(self, webview):
        """
            Stop the web process of a page that does not respond
            @param webview as WebView
        """
        if self.__ping is not None and self.__ping[0] is webview:
            self.__ping = None
        self.__hide_stuck_bar()
        webview.terminate_web_process()

#######################
# PRIVATE             #
#######################
    def __check_visible_webview(self):
        """
            Ask the visible page if it is alive, show or hide the bar
            @return bool
        """
        if self._window not in App().get_windows():
            self.__hide_stuck_bar()
            return False
        webview = self.webview
        if webview is None or not self._window.get_visible():
            return True
        ping = self.__ping
        if ping is not None and ping[0] is not webview:
            # The page changed: forget the old question
            self.__ping = ping = None
        (answered, last) = self.__answer
        if answered is not webview:
            last = 0
        # A page still loading is busy, not stuck, and a question sent
        # while a page is being rebuilt (space move) must not touch it
        if ping is None and not webview.is_loading() and\
                monotonic() - last >= self.__PING_EVERY:
            self.__ping = ping = (webview, monotonic())
            webview.evaluate_javascript("0", -1, self.__WORLD, None, None,
                                        self.__on_answer, ping)
        if self.webview_stuck(webview):
            self.__show_stuck_bar(webview)
        else:
            self.__dismissed = None
            self.__hide_stuck_bar()
        return True

    def __show_stuck_bar(self, webview):
        """
            Show "isn't responding" for webview
            @param webview as WebView
        """
        if webview is self.__dismissed:
            return
        if self.__stuck_bar is not None:
            if self.__stuck_webview is webview:
                return
            self.__hide_stuck_bar()
        from eolie.container_notification import ContainerNotification
        Logger.info("A page is not responding")
        self.__stuck_webview = webview
        self.__stuck_bar = ContainerNotification(
            _("This page isn't responding"),
            [_("Stop page")],
            [lambda: self.stop_webview(webview)],
            on_close=self.__on_bar_closed)
        self.overlay.add_overlay(self.__stuck_bar)
        self.__stuck_bar.show()
        self.__stuck_bar.set_reveal_child(True)

    def __hide_stuck_bar(self):
        """
            Hide the "isn't responding" bar
        """
        bar = self.__stuck_bar
        self.__stuck_bar = None
        self.__stuck_webview = None
        if bar is not None:
            bar.dismiss()

    def __on_bar_closed(self, bar):
        """
            Forget the bar the user closed
            @param bar as ContainerNotification
        """
        if bar is self.__stuck_bar:
            # Closed by hand: not shown again until the page answers
            self.__dismissed = self.__stuck_webview
            self.__stuck_bar = None
            self.__stuck_webview = None

    def __on_answer(self, webview, result, ping):
        """
            The page answered (or its process went away)
            @param webview as WebView
            @param result as Gio.AsyncResult
            @param ping as (WebView, float)
        """
        try:
            webview.evaluate_javascript_finish(result)
        except Exception as e:
            # A stopped or reloaded process ends the question too
            Logger.debug("ResponsiveContainer::__on_answer(): %s", e)
        self.__answer = (webview, monotonic())
        if self.__ping is ping:
            self.__ping = None
