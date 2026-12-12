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

from gi.repository import GLib, Gio, Gtk, Gdk, WebKit

from urllib.parse import urlparse
from weakref import WeakSet
from gettext import gettext as _
from html import escape
import json

from eolie.logger import Logger
from eolie.define import App, COOKIES_PATH, EOLIE_DATA_PATH, StartPage
from eolie.utils import get_resource_path
from eolie.helper_task import TaskHelper


# NetworkSessions that already route "download-started" to the download
# manager. Every tab builds a Context but tabs share sessions (WebKit 6 moved
# downloads from WebContext to NetworkSession): connect once per session.
_DOWNLOAD_SESSIONS = WeakSet()


class Context:
    """
        Handle context signals
    """

    def __init__(self, context, is_ephemeral=False, network_session=None):
        """
            Init context
            @param context as WebKit.WebContext
            @param is_ephemeral as bool
            @param network_session as WebKit.NetworkSession/None (default)
        """
        self.__context = context
        self.__task_helper = TaskHelper()
        if not is_ephemeral:
            context.set_cache_model(WebKit.CacheModel.WEB_BROWSER)
            # WebKit6: the favicon database lives in the network session's
            # data manager and is disabled by default
            WebKit.NetworkSession.get_default().get_website_data_manager(
                ).set_favicons_enabled(True)
            # WebKit6: the cookie manager lives on the NetworkSession
            cookie_manager = WebKit.NetworkSession.get_default(
                ).get_cookie_manager()
            cookie_manager.set_accept_policy(
                App().settings.get_enum("cookie-storage"))
            path = COOKIES_PATH % (EOLIE_DATA_PATH, "default")
            cookie_manager.set_persistent_storage(
                path,
                WebKit.CookiePersistentStorage.SQLITE)
        context.set_spell_checking_enabled(
            App().settings.get_value("enable-spell-check"))
        context.register_uri_scheme("populars", self.__on_populars_scheme)
        context.register_uri_scheme("internal", self.__on_internal_scheme)
        context.register_uri_scheme("accept", self.__on_accept_scheme)
        context.get_security_manager().register_uri_scheme_as_local("populars")
        # WebKit6: the web process sandbox is always on (no setter)
        values = App().settings.get_value("notification-domains")
        try:
            origins = []
            for value in values:
                (scheme, netloc) = value.split(";")
                origins.append(WebKit.SecurityOrigin(scheme, netloc, 0))
            context.initialize_notification_permissions(origins, [])
        except Exception as e:
            Logger.error("Context::__init__(): %s", e)
        # WebKit6: download-started moved from WebContext to NetworkSession
        if network_session is None:
            network_session = WebKit.NetworkSession.get_default()
        if network_session not in _DOWNLOAD_SESSIONS:
            _DOWNLOAD_SESSIONS.add(network_session)
            network_session.connect_after("download-started",
                                          Context.__on_download_started)

#######################
# PRIVATE             #
#######################
    def __on_populars_scheme(self, request):
        """
            Show populars web pages
            @param request as WebKit.URISchemeRequest
        """
        uri = request.get_uri()
        parsed = urlparse(uri)
        items = []
        start_page = App().settings.get_enum("start-page")
        wanted = App().settings.get_value("max-popular-items").get_int32()
        if start_page == StartPage.POPULARITY_BOOKMARKS:
            reset_function = "reset_bookmark"
            for (item_id, uri, title) in App().bookmarks.get_populars(wanted):
                items.append((title, uri, "", 1))
        else:
            reset_function = "reset_history"
            for (item_id, uri,
                 netloc, title, count) in App().history.get_populars_by_netloc(
                    parsed.netloc,
                    wanted):
                items.append((title, uri, netloc, count))
        start = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/start.html"))
        end = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/end.html"))
        (status, start_content, tag) = start.load_contents(None)
        (status, end_content, tag) = end.load_contents(None)
        # Update start
        html_start = start_content.decode("utf-8")
        html_start = html_start.replace("@TITLE@", _("Popular pages"))
        if App().settings.get_value("night-mode"):
            html_start = html_start.replace("@BACKGROUND_COLOR@",
                                            "#353535")
        else:
            # GTK4: get_style_context()/lookup_color() deprecated/removed.
            # Use a static GNOME blue accent with transparency as fallback.
            html_start = html_start.replace("@BACKGROUND_COLOR@",
                                            "rgba(74,144,217,0.2)")
        idx = 0
        for (title, uri, netloc, count) in items:
            element_id = "element_%s" % idx
            idx += 1
            if count == 1:  # No navigaiftion for one page
                netloc = uri
            if App().settings.get_value("night-mode"):
                path = App().art.get_path(uri, "start_dark")
            else:
                path = App().art.get_path(uri, "start_light")
            favicon_path = App().art.get_favicon_path(netloc)
            if favicon_path is not None:
                favicon_uri = GLib.filename_to_uri(favicon_path)
            else:
                favicon_uri = "internal://web-browser-symbolic"
            # Thumbnails are only saved for bookmarked pages: show the
            # favicon on a plain tile for the others (issue #1)
            if path is not None and\
                    GLib.file_test(path, GLib.FileTest.IS_REGULAR):
                preview = '<img src="%s">' % escape(GLib.filename_to_uri(path))
            else:
                preview = ('<div class="placeholder"><img src="%s"></div>' %
                           escape(favicon_uri))
            html_start += '<a class="child color" id="%s"\
                           title="%s" href="%s">%s\
                           <footer class="caption color">%s\
                           <img onclick="%s(event, %s, %s)"\
                                class="close_button color">\
                           <img class="favicon" src="%s">\
                           </img></img></footer></a>' % (
                element_id, escape(title or ""), escape(netloc), preview,
                escape(title or ""), reset_function,
                escape(json.dumps(netloc)),
                escape(json.dumps(element_id)), escape(favicon_uri))
        if idx == 0:
            if start_page == StartPage.POPULARITY_BOOKMARKS:
                message = _("Your most visited bookmarks will show up here.")
            else:
                message = _("The sites you visit most will show up here.")
            html_start += '<p class="empty">%s</p>' % escape(message)
        html = html_start.encode("utf-8") + end_content
        stream = Gio.MemoryInputStream.new_from_data(html)
        request.finish(stream, -1, "text/html")

    def __on_internal_scheme(self, request):
        """
            Load an internal resource
            @param request as WebKit.URISchemeRequest
        """
        # We use internal:// because resource:// is already used by WebKit
        icon_name = request.get_uri().replace("internal://", "")
        # GTK4: Gtk.IconTheme.get_default() removed; use get_for_display()
        # GTK4: lookup_icon() returns GtkIconPaintable, not GtkIconInfo
        display = Gdk.Display.get_default()
        icon_theme = Gtk.IconTheme.get_for_display(display)
        icon_paintable = icon_theme.lookup_icon(
            icon_name, None, 22, 1,
            Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0))
        if icon_paintable is None:
            return
        icon_file = icon_paintable.get_file()
        if icon_file is None:
            return
        filename = icon_file.get_path()
        if filename is None:
            return
        if filename.endswith(".png"):
            mime = "image/png"
        else:
            mime = "image/svg+xml"
        f = Gio.File.new_for_path(filename)
        request.finish(f.read(), -1, mime)

    def __on_accept_scheme(self, request):
        """
            Accept certificate for uri
            @param request as WebKit.URISchemeRequest
        """
        view = request.get_web_view()
        if view.bad_tls is None:
            return
        request_uri = request.get_uri()
        parsed = urlparse(request_uri)
        uri = request_uri.replace("accept://", "https://")
        if not App().websettings.get("accept_tls", uri):
            App().websettings.set("accept_tls", uri, True)
        self.__context.allow_tls_certificate_for_host(
            view.bad_tls,
            # Remove port
            parsed.netloc.split(":")[0])
        view.load_uri(uri)

    @staticmethod
    def __on_download_started(network_session, download):
        """
            A new download started, handle signals
            @param network_session as WebKit.NetworkSession
            @param download as WebKit.Download
        """
        App().download_manager.add(download)
