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

from gi.repository import Gtk, GLib

from gettext import gettext as _

from eolie.define import MARGIN


def dn_value(dn, key):
    """
        Get a value from a distinguished name string (RFC 4514)
        @param dn as str, like "CN=example.com,O=Foo\\, Inc"
        @param key as str, like "CN"
        @return str or None
    """
    if not dn:
        return None
    parts = []
    current = ""
    escaped = False
    for char in dn:
        if escaped:
            current += char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char in ",+":
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    for part in parts:
        (name, sep, value) = part.partition("=")
        if sep and name.strip().upper() == key:
            return value.strip()
    return None


def certificate_info(certificate):
    """
        Get what the TLS popover shows about a certificate
        @param certificate as Gio.TlsCertificate
        @return (subject CN as str/None, expiry as GLib.DateTime/None,
                 issuer organisation as str/None)
    """
    return (dn_value(certificate.get_subject_name(), "CN"),
            certificate.get_not_valid_after(),
            dn_value(certificate.get_issuer_name(), "O"))


class TLSPopover(Gtk.Popover):
    """
        Show TLS information
    """

    def __init__(self, window):
        """
            Init popover
            @param window as Window
        """
        Gtk.Popover.__init__(self)
        # Opens without a click (page/download event): must not grab focus
        # (GTK3 upstream: set_modal(False)); Window.close_popovers() hides it
        self.set_autohide(False)
        self.add_css_class("dark")
        window.register(self)
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN)
        grid.show()
        title_label = Gtk.Label.new()
        title_label.show()
        title_label.add_css_class("bold")
        title_label.add_css_class("dim-label")
        cert_label = Gtk.Label.new()
        cert_label.show()
        cert_label.set_property("halign", Gtk.Align.START)
        grid.append(title_label)
        grid.append(cert_label)
        grid.add_css_class("padding")
        webview = window.container.webview
        try:
            (valid, tls, error) = webview.get_tls_info()
            if valid:
                text = ""
                title_label.set_text(_("The connexion is secure"))
                (cn, expires, issuer) = certificate_info(tls)
                if cn is not None:
                    text += _("<b>Website identity:</b> %s\n\n") %\
                        GLib.markup_escape_text(cn)
                if expires is not None:
                    text += _("<b>Expires on:</b> %s\n\n") %\
                        expires.to_local().format("%x %X")
                if issuer is not None:
                    text += _("<b>Verified by:</b> %s\n\n") %\
                        GLib.markup_escape_text(issuer)
                cert_label.set_markup(text)
            else:
                title_label.set_text(_("The connexion is unsecure"))
        except Exception as e:
            title_label.set_text(str(e))
        self.set_child(grid)
