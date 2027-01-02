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

from gi.repository import GLib, Gio, WebKit

import json
from gettext import gettext as _
from secrets import compare_digest, token_hex
from urllib.parse import urlparse

from eolie.define import App, LoadingState
from eolie.logger import Logger
from eolie.utils import get_resource_path


def script_text(text):
    """
        Text for a script in a page, quotes included. An address is chosen
        by whoever made the link: none of it may be read as code.
        @param text as str
        @return str
    """
    return json.dumps(text).replace("<", "\\u003c")


def page_text(text):
    """
        Text for a page, never read as HTML
        @param text as str
        @return str
    """
    return GLib.markup_escape_text(text or "")


class WebViewErrors:
    """
        Implement WebView erros, should be inherited by a WebView
    """

    def __init__(self):
        """
            Init errors
        """
        self.__bad_tls = None  # Keep invalid TLS certificate
        self.__bad_tls_uri = None  # The page that has it
        self.__accept_uri = None  # What the button of the warning opens
        self.__retried_tls = None  # (uri, certificate) allowed already
        self.__cancelled = (None, 0)  # (uri, loads WebKit cancelled itself)
        self.__pending_id = None  # Error page or new try, not started yet
        self.connect("load-changed", self.__on_load_started)
        self.connect("load-failed", self.__on_load_failed)
        self.connect("load-failed-with-tls-errors", self.__on_load_failed_tls)
        # WebKit6: web-process-crashed renamed to web-process-terminated
        self.connect("web-process-terminated", self.__on_web_process_crashed)

    def reset_bad_tls(self):
        """
            Another address is loading: forget the invalid certificate and
            what was still to be done for the last address
        """
        self.cancel_pending_load()
        self.__bad_tls = None
        self.__bad_tls_uri = None
        self.__accept_uri = None

    def cancel_pending_load(self):
        """
            Do not start the error page or the new try that waits
        """
        if self.__pending_id is not None:
            GLib.source_remove(self.__pending_id)
            self.__pending_id = None

    def accept_bad_tls(self, accept_uri):
        """
            The button of the certificate warning was pressed
            @param accept_uri as str, what the button opened
        """
        if self.__accept_uri is None or \
                not compare_digest(accept_uri.encode("utf-8"),
                                   self.__accept_uri.encode("utf-8")):
            Logger.warning("A page tried to accept a certificate")
            return
        (uri, certificate) = (self.__bad_tls_uri, self.__bad_tls)
        # A private page leaves nothing behind
        if not self.is_ephemeral:
            App().websettings.accept_tls(uri, certificate)
        self.__load_with_certificate(uri, certificate)

    @property
    def bad_tls(self):
        """
            Get invalid certificate
            @return Gio.TlsCertificate
        """
        return self.__bad_tls

#######################
# PROTECTED           #
#######################

#######################
# PRIVATE             #
#######################
    def __load_with_certificate(self, uri, certificate):
        """
            Load a page although its certificate is bad
            @param uri as str
            @param certificate as Gio.TlsCertificate
        """
        self.__retried_tls = (uri, certificate)
        # WebKit 6: TLS exceptions live on the page's NetworkSession.
        # WebContext no longer has this call (Bugsink EOLIE-2).
        self.get_network_session().allow_tls_certificate_for_host(
            certificate, urlparse(uri).hostname)
        self.load_uri(uri)

    def __show_error_page(self, html, uri):
        """
            Show our own page in place of the one that failed, once WebKit is
            done with the failed load. Started inside its signal, the page is
            lost if the one before it was stopped while loading, and so are
            all later ones.
            @param html as str
            @param uri as str
        """
        def show():
            self.__pending_id = None
            self.load_alternate_html(html, uri)
            return False
        self.__later(0, show)

    def __later(self, delay, callback):
        """
            Run callback after delay, unless another address is opened first
            @param delay as int, milliseconds
            @param callback as function
        """
        self.cancel_pending_load()
        self.__pending_id = GLib.timeout_add(delay, callback)

    def __on_load_started(self, view, event):
        """
            Another page, for example Back, wins over the one that failed
            @param view as WebKit.WebView
            @param event as WebKit.LoadEvent
        """
        if event == WebKit.LoadEvent.STARTED:
            self.cancel_pending_load()

    def __check_for_network(self, uri):
        """
            Load uri when network is available
        """
        if Gio.NetworkMonitor.get_default().get_network_available():
            self.load_uri(uri)
        else:
            return True

    def __on_load_failed(self, view, event, uri, error):
        """
            Show error page
            @param view as WebKit.WebView
            @param event as WebKit.LoadEvent
            @param uri as str
            @param error as GLib.Error
        """
        # WebKit reports some refused certificates as a cancelled load,
        # without load-failed-with-tls-errors: load again to get it. Stop
        # and a new navigation give WebKit.NetworkError.CANCELLED instead.
        if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
            (cancelled_uri, count) = self.__cancelled
            count = count + 1 if cancelled_uri == uri else 1
            self.__cancelled = (uri, count)
            if count <= 6:
                # At once, WebKit often cancels the next one too
                def retry():
                    self.__pending_id = None
                    self.load_uri(uri)
                    return False
                self.__later(50 * count, retry)
                return True
        self.__cancelled = (None, 0)
        self._loading_state = LoadingState.ERROR
        # Ignore HTTP errors
        if error.code > 101:
            return False
        network_available = Gio.NetworkMonitor.get_default(
        ).get_network_available()
        f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.css"))
        (status, css_content, tag) = f.load_contents(None)
        css = css_content.decode("utf-8")
        # Hide reload button if network is down
        if network_available:
            css = css.replace("@button@", "")
        else:
            css = css.replace("@button@", "display: none")
        f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.html"))
        (status, content, tag) = f.load_contents(None)
        html = content.decode("utf-8")
        if network_available:
            title = _("Failed to load this web page")
            detail = _("It may be temporarily inaccessible or moved"
                       " to a new address.<br/>"
                       "You may wish to verify that your internet"
                       " connection is working correctly.")
            icon = "dialog-information-symbolic"
        else:
            title = _("Network not available")
            detail = _("Check your network connection")
            icon = "network-offline-symbolic"
        html = html % (title,
                       css,
                       script_text(uri),
                       "internal://%s" % icon,
                       title,
                       "<b>%s</b> %s" % (page_text(uri),
                                         page_text(error.message)),
                       detail,
                       "suggested-action",
                       _("Retry"))
        self.__show_error_page(html, uri)
        if not network_available:
            GLib.timeout_add(1000, self.__check_for_network, uri)
        return True

    def __on_load_failed_tls(self, view, uri, certificate, errors):
        """
            Show TLS error page
            @param view as WebKit.WebView
            @param certificate as Gio.TlsCertificate
            @parma errors as Gio.TlsCertificateFlags
        """
        self._loading_state = LoadingState.ERROR
        self.__cancelled = (None, 0)
        # Once: if WebKit still refuses it, loading again would never end
        retried = self.__retried_tls is not None and \
            self.__retried_tls[0] == uri and \
            self.__retried_tls[1].is_same(certificate)
        self.__retried_tls = None
        if not retried and App().websettings.accepts_tls(uri, certificate):
            self.__load_with_certificate(uri, certificate)
        else:
            self.__bad_tls = certificate
            self.__bad_tls_uri = uri
            # A page cannot guess it, so it cannot press the button
            self.__accept_uri = "accept://%s/" % token_hex(16)
            f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.css"))
            (status, css_content, tag) = f.load_contents(None)
            css = css_content.decode("utf-8")
            f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.html"))
            (status, content, tag) = f.load_contents(None)
            html = content.decode("utf-8")
            if errors == Gio.TlsCertificateFlags.BAD_IDENTITY:
                error = _("The certificate does not match this website")
            elif errors == Gio.TlsCertificateFlags.EXPIRED:
                error = _("The certificate has expired")
            elif errors == Gio.TlsCertificateFlags.UNKNOWN_CA:
                error = _("The signing certificate authority is not known")
            elif errors == Gio.TlsCertificateFlags.GENERIC_ERROR:
                error = _("The certificate contains errors")
            elif errors == Gio.TlsCertificateFlags.REVOKED:
                error = _("The certificate has been revoked")
            elif errors == Gio.TlsCertificateFlags.INSECURE:
                error = _("The certificate is signed using"
                          " a weak signature algorithm")
            elif errors == Gio.TlsCertificateFlags.NOT_ACTIVATED:
                error = _(
                    "The certificate activation time is still in the future")
            else:
                error = _("The identity of this website has not been verified")
            html = html % (_("Connection is not secure"),
                           css,
                           script_text(self.__accept_uri),
                           "internal://dialog-warning-symbolic",
                           _("Connection is not secure"),
                           error,
                           _("This does not look like the real %s.<br/>"
                             "Attackers might be trying to steal or alter"
                             " information going to or from this site"
                             " (for example, private messages, credit card"
                             " information, or passwords).") % page_text(uri),
                           "destructive-action",
                           _("Accept Risk and Proceed"))
            self.__show_error_page(html, uri)
        return True

    def __on_web_process_crashed(self, webview, reason=None):
        """
            We just crashed :-(
            @param webview as WebKit.WebView
        """
        self._loading_state = LoadingState.ERROR
        f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.css"))
        (status, css_content, tag) = f.load_contents(None)
        css = css_content.decode("utf-8")
        f = Gio.File.new_for_path(get_resource_path("/org/gnome/Eolie/error.html"))
        (status, content, tag) = f.load_contents(None)
        html = content.decode("utf-8")
        if reason == WebKit.WebProcessTerminationReason.TERMINATED_BY_API:
            # Stopped from the "isn't responding" bar: not a WebKit bug
            uri = webview.uri or ""
            html = html % (_("Page stopped"),
                           css,
                           script_text(uri),
                           "internal://process-stop-symbolic",
                           _("Page stopped"),
                           "",
                           _("This page stopped responding, so Eolie"
                             " stopped it. Reload it to try again."),
                           "suggested-action",
                           _("Reload"))
            self.load_alternate_html(html, uri)
            return True
        html = html % (_("WebKit web engine crashed"),
                       css,
                       script_text("https://bugs.webkit.org/"
                                   "enter_bug.cgi?product=WebKit"),
                       "internal://help-faq-symbolic",
                       _("WebKit web engine crashed"),
                       "",
                       _("The webpage was terminated unexpectedly. "
                         "To continue, reload or go to another page.<br/><br/>"
                         "If problem persists, you can report a bug :)<br/>"
                         "Use <b>'WebKit Gtk'</b> as component.<br/>"
                         "Set <b>[GTK]</b> as subject prefix."),
                       "suggested-action",
                       _("Report a bug now"))
        self.load_html(html, webview.uri)
        return True
