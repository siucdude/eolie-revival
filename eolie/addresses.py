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

from urllib.parse import unquote_plus, urlparse, urlsplit, urlunsplit

from eolie.define import App


# Query names that exist to track a click or a campaign. Anything that
# starts with utm_ is the same kind of name. A copy of the address drops
# these. Loading the page does not.
_TRACKING = {
    "fbclid",
    "gclid",
    "gclsrc",
    "dclid",
    "gbraid",
    "wbraid",
    "gad_source",
    "gad_campaignid",
    "msclkid",
    "twclid",
    "ttclid",
    "li_fat_id",
    "igshid",
    "igsh",
    "yclid",
    "ysclid",
    "_openstat",
    "mc_eid",
    "mc_cid",
    "mkt_tok",
    "_hsenc",
    "_hsmi",
    "hsctatracking",
    "oly_anon_id",
    "oly_enc_id",
    "__s",
    "vero_id",
    "vero_conv",
    "wickedid",
    "rb_clickid",
    "s_cid",
    "s_kwcid",
    "si",
    "ref_src",
    "ref_url",
    "_branch_match_id",
    "nr_email_referer",
    "fb_action_ids",
    "fb_action_types",
    "fb_source",
    "fb_ref",
    "pk_source",
    "pk_medium",
    "pk_campaign",
    "pk_kwd",
    "pk_content",
    "pk_cid",
    "mtm_source",
    "mtm_medium",
    "mtm_campaign",
    "mtm_keyword",
    "mtm_cid",
    "mtm_content",
    "mtm_group",
    "icid",
    "ncid",
    "vmcid",
    "mkevt",
    "mkcid",
    "mkrid",
    "_kx",
}


def strip_tracking(uri):
    """
        Address with the known tracking parameters removed
        @param uri as str
        @return str
    """
    if not uri:
        return uri
    parts = urlsplit(uri)
    if parts.scheme not in ("http", "https") or not parts.query:
        return uri
    kept = []
    removed = False
    for piece in parts.query.split("&"):
        if piece == "":
            continue
        name = unquote_plus(piece.split("=", 1)[0]).lower()
        if name.startswith("utm_") or name in _TRACKING:
            removed = True
            continue
        kept.append(piece)
    if not removed:
        return uri
    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       "&".join(kept), parts.fragment))


def is_empty_new_tab(webview):
    """
        True when this tab is still the start page and has not gone anywhere
        @param webview as WebView
        @return bool
    """
    if webview is None:
        return False
    uri = (webview.uri or "").rstrip("/")
    if not uri or urlparse(uri).scheme in ("populars", "about"):
        return True
    start = (App().start_page or "").rstrip("/")
    if uri != start:
        return False
    return not webview.can_go_back()


def split_addresses(text):
    """
        Each page address in text, or None when it is one address or a search
        @param text as str
        @return [str]/None
    """
    if not text:
        return None
    tokens = text.replace("\r", "\n").split()
    if len(tokens) < 2:
        return None
    addresses = []
    for token in tokens:
        token = token.strip().strip("<>").rstrip(",")
        if not _is_address(token):
            return None
        addresses.append(_with_scheme(token))
    return addresses


def _is_address(token):
    """
        True when token is one page address
        @param token as str
        @return bool
    """
    parsed = urlparse(token)
    if parsed.scheme == "file":
        return bool(parsed.path)
    if parsed.scheme in ("http", "https"):
        return bool(parsed.netloc)
    if parsed.scheme:
        return False
    host = token.split("/")[0].split("?")[0].split("#")[0]
    if not host or "@" in host or host.startswith("."):
        return False
    return "." in host


def _with_scheme(token):
    """
        http(s) or file address, adding a scheme the way the address bar does
        @param token as str
        @return str
    """
    parsed = urlparse(token)
    if parsed.scheme in ("http", "https", "file"):
        return token
    if not token.startswith("www."):
        if App().history.get_match("www." + token) is not None:
            token = "www." + token
    if App().history.get_match(token, True) is None:
        return "http://" + token
    return "https://" + token
