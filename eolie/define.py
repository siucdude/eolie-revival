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

import os
import re

from gi.repository import Gio, GLib

App = Gio.Application.get_default

PROXY_BUS = 'org.gnome.Eolie.Proxy.Page%s'
PROXY_PATH = '/org/gnome/EolieProxy'
PROXY_INTERFACE = 'org.gnome.Eolie.Proxy'

# Setup common paths. The profile dir name is "eolie" for the installed
# app; run_local.py sets EOLIE_PROFILE=eolie-dev so development runs never
# touch the real profile (history, bookmarks, cookies, session).
PROFILE = os.environ.get("EOLIE_PROFILE", "eolie")
REVIVAL_URL = "https://github.com/siucdude/eolie-revival"
WEBSITE_URL = "https://eolie.io"
DONATE_URL = "https://www.linuxfoundation.org/about/donate"


# Debian and Ubuntu build WebKitGTK with USER_AGENT_BRANDING=Ubuntu, so a
# native install on that family (ID or ID_LIKE is ubuntu or debian) keeps
# the token those sites already see. Fedora dropped its own branding in
# 2022. The Flatpak links the GNOME runtime's WebKit, which is unbranded,
# and /.flatpak-info means /etc/os-release is the runtime, not the host.
_DEBIAN_FAMILY = ("ubuntu", "debian")
_ua_platform = None


def _os_release_ids(text):
    """
        ID and ID_LIKE values from an os-release file, lower case
        @param text as str
        @return list of str
    """
    ids = []
    for line in (text or "").splitlines():
        if line.startswith("ID="):
            ids.append(line[3:].strip().strip('"').strip("'").lower())
        elif line.startswith("ID_LIKE="):
            raw = line[8:].strip().strip('"').strip("'")
            ids.extend(part.lower() for part in raw.split() if part)
    return ids


def ua_distributor(os_release_text, in_flatpak):
    """
        "Ubuntu" on a native Debian-family install, else "" (generic Linux).
        A Flatpak stays generic even when the host is Ubuntu: the string
        should match the WebKit it is linked to, and the host distro is
        already in the opt-in stats ping.
        @param os_release_text as str
        @param in_flatpak as bool
        @return str
    """
    if in_flatpak:
        return ""
    for value in _os_release_ids(os_release_text):
        if value in _DEBIAN_FAMILY:
            return "Ubuntu"
    return ""


def ua_cpu(machine):
    """
        CPU token. 32-bit x86 and anything unknown report x86_64, the
        freeze Firefox and Chrome use, so a new architecture cannot put a
        token sites have never seen into the string. aarch64 stays, which
        is what WebKitGTK's uname reports.
        @param machine as str
        @return str
    """
    if (machine or "").lower() in ("aarch64", "arm64"):
        return "aarch64"
    return "x86_64"


def user_agent_platform(os_release_text=None, in_flatpak=None, machine=None):
    """
        Platform comment of the default user agent
        @param os_release_text as str or None, read /etc/os-release
        @param in_flatpak as bool or None, /.flatpak-info
        @param machine as str or None, os.uname().machine
        @return str, "X11; Ubuntu; Linux x86_64" or "X11; Linux x86_64"
    """
    if in_flatpak is None:
        in_flatpak = os.path.exists("/.flatpak-info")
    if os_release_text is None:
        os_release_text = ""
        if not in_flatpak:
            try:
                with open("/etc/os-release", encoding="utf-8") as handle:
                    os_release_text = handle.read()
            except OSError:
                os_release_text = ""
    if machine is None:
        machine = os.uname().machine
    parts = ["X11"]
    distributor = ua_distributor(os_release_text, bool(in_flatpak))
    if distributor:
        parts.append(distributor)
    parts.append("Linux %s" % ua_cpu(machine))
    return "; ".join(parts)


def default_user_agent(version):
    """
        Eolie's default user agent: Safari's format plus an Eolie token,
        so Eolie shows up in site statistics. The platform token follows
        the WebKit this install is linked to (see user_agent_platform).
        @param version as str, App().version ("0.10.0+v0.10.0-3-gabc")
        @return str
    """
    global _ua_platform
    if _ua_platform is None:
        _ua_platform = user_agent_platform()
    match = re.match(r"\d+(\.\d+)*", version or "")
    return ("Mozilla/5.0 (%s) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/60.5 Eolie/%s Safari/605.1.15" %
            (_ua_platform, match.group(0) if match else "0"))


EOLIE_DATA_PATH = GLib.get_user_data_dir() + "/" + PROFILE
EOLIE_CACHE_PATH = GLib.get_user_cache_dir() + "/" + PROFILE

COOKIES_PATH = "%s/cookies_%s.db"

ADBLOCK_URIS = [
 "https://easylist-downloads.adblockplus.org/easylist_content_blocker.json"
]
# better.fyi/blockerList.json was dropped: it now redirects to an archive.org
# HTML page, and its JSON parse error aborted saving EasyList too.

PHISHING_URI = "https://raw.githubusercontent.com/bellegarde-c/" +\
    "webkit-blocker-phishing/master/phishing.json"

MARGIN = 15
MARGIN_SMALL = 5


class TimeSpan:
    HOUR = "0"
    DAY = "1"
    WEEK = "2"
    FOUR_WEEK = "3"
    YEAR = "4"
    FOREVER = "5"
    NEVER = "6"
    CUSTOM = "7"


TimeSpanValues = {
    TimeSpan.HOUR: GLib.TIME_SPAN_HOUR,
    TimeSpan.DAY: GLib.TIME_SPAN_DAY,
    TimeSpan.WEEK: GLib.TIME_SPAN_DAY * 7,
    TimeSpan.FOUR_WEEK: GLib.TIME_SPAN_DAY * 7 * 4,
    TimeSpan.YEAR: GLib.TIME_SPAN_DAY * 365,
    TimeSpan.FOREVER: 0
}


class ArtSize:
    FAVICON_MIN = 16
    FAVICON = 22
    PREVIEW_WIDTH = 192
    PREVIEW_HEIGHT = 60
    START_WIDTH = 300
    START_HEIGHT = 200


class Indicator:
    NONE = 0
    GEOLOCATION = 1


class LoadingType:
    FOREGROUND = 0
    BACKGROUND = 1
    OFFLOAD = 2
    POPOVER = 3


class Type:
    NONE = -1
    POPULARS = -2
    RECENTS = -3
    BOOKMARK = -4
    SUGGESTION = -5
    HISTORY = -6
    SEARCH = -7
    TAG = -8
    UNCLASSIFIED = -9
    WEBVIEW = -10
    SEPARATOR = -11
    SETTINGS = -12


class LoadingState:
    NONE = 0
    LOADING = 1
    STOPPED = 2
    ERROR = 3


class Score:
    SUGGESTION = 1000
    WEBVIEW = 500


class StartPage:
    SEARCH = 0
    POPULARITY_HISTORY = 1
    POPULARITY_BOOKMARKS = 2
    BLANK = 3
    CUSTOM = 4


COLORS = {
    "aliceblue": (240, 248, 255),
    "antiquewhite": (250, 235, 215),
    "aqua": (0, 255, 255),
    "aquamarine": (127, 255, 212),
    "azure": (240, 255, 255),
    "beige": (245, 245, 220),
    "bisque": (255, 228, 196),
    "black": (0, 0, 0),
    "blanchedalmond": (255, 235, 205),
    "blue": (0, 0, 255),
    "blueviolet": (138, 43, 226),
    "brown": (165, 42, 42),
    "burlywood": (222, 184, 135),
    "cadetblue": (95, 158, 160),
    "chartreuse": (127, 255, 0),
    "chocolate": (210, 105, 30),
    "coral": (255, 127, 80),
    "cornflowerblue": (100, 149, 237),
    "cornsilk": (255, 248, 220),
    "crimson": (220, 20, 60),
    "cyan": (0, 255, 255),
    "darkblue": (0, 0, 139),
    "darkcyan": (0, 139, 139),
    "darkgoldenrod": (184, 134, 11),
    "darkgray": (169, 169, 169),
    "darkgreen": (0, 100, 0),
    "darkgrey": (169, 169, 169),
    "darkkhaki": (189, 183, 107),
    "darkmagenta": (139, 0, 139),
    "darkolivegreen": (85, 107, 47),
    "darkorange": (255, 140, 0),
    "darkorchid": (153, 50, 204),
    "darkred": (139, 0, 0),
    "darksalmon": (233, 150, 122),
    "darkseagreen": (143, 188, 143),
    "darkslateblue": (72, 61, 139),
    "darkslategray": (47, 79, 79),
    "darkslategrey": (47, 79, 79),
    "darkturquoise": (0, 206, 209),
    "darkviolet": (148, 0, 211),
    "deeppink": (255, 20, 147),
    "deepskyblue": (0, 191, 255),
    "dimgray": (105, 105, 105),
    "dimgrey": (105, 105, 105),
    "dodgerblue": (30, 144, 255),
    "firebrick": (178, 34, 34),
    "floralwhite": (255, 250, 240),
    "forestgreen": (34, 139, 34),
    "fuchsia": (255, 0, 255),
    "gainsboro": (220, 220, 220),
    "ghostwhite": (248, 248, 255),
    "gold": (255, 215, 0),
    "goldenrod": (218, 165, 32),
    "gray": (128, 128, 128),
    "green": (0, 128, 0),
    "greenyellow": (173, 255, 47),
    "grey": (128, 128, 128),
    "honeydew": (240, 255, 240),
    "hotpink": (255, 105, 180),
    "indianred": (205, 92, 92),
    "indigo": (75, 0, 130),
    "ivory": (255, 255, 240),
    "khaki": (240, 230, 140),
    "lavender": (230, 230, 250),
    "lavenderblush": (255, 240, 245),
    "lawngreen": (124, 252, 0),
    "lemonchiffon": (255, 250, 205),
    "lightblue": (173, 216, 230),
    "lightcoral": (240, 128, 128),
    "lightcyan": (224, 255, 255),
    "lightgoldenrodyellow": (250, 250, 210),
    "lightgray": (211, 211, 211),
    "lightgreen": (144, 238, 144),
    "lightgrey": (211, 211, 211),
    "lightpink": (255, 182, 193),
    "lightsalmon": (255, 160, 122),
    "lightseagreen": (32, 178, 170),
    "lightskyblue": (135, 206, 250),
    "lightslategray": (119, 136, 153),
    "lightslategrey": (119, 136, 153),
    "lightsteelblue": (176, 196, 222),
    "lightyellow": (255, 255, 224),
    "lime": (0, 255, 0),
    "limegreen": (50, 205, 50),
    "linen": (250, 240, 230),
    "magenta": (255, 0, 255),
    "maroon": (128, 0, 0),
    "mediumaquamarine": (102, 205, 170),
    "mediumblue": (0, 0, 205),
    "mediumorchid": (186, 85, 211),
    "mediumpurple": (147, 112, 216),
    "mediumseagreen": (60, 179, 113),
    "mediumslateblue": (123, 104, 238),
    "mediumspringgreen": (0, 250, 154),
    "mediumturquoise": (72, 209, 204),
    "mediumvioletred": (199, 21, 133),
    "midnightblue": (25, 25, 112),
    "mintcream": (245, 255, 250),
    "mistyrose": (255, 228, 225),
    "moccasin": (255, 228, 181),
    "navajowhite": (255, 222, 173),
    "navy": (0, 0, 128),
    "oldlace": (253, 245, 230),
    "olive": (128, 128, 0),
    "olivedrab": (107, 142, 35),
    "orange": (255, 165, 0),
    "orangered": (255, 69, 0),
    "orchid": (218, 112, 214),
    "palegoldenrod": (238, 232, 170),
    "palegreen": (152, 251, 152),
    "paleturquoise": (175, 238, 238),
    "palevioletred": (216, 112, 147),
    "papayawhip": (255, 239, 213),
    "peachpuff": (255, 218, 185),
    "peru": (205, 133, 63),
    "pink": (255, 192, 203),
    "plum": (221, 160, 221),
    "powderblue": (176, 224, 230),
    "purple": (128, 0, 128),
    "red": (255, 0, 0),
    "rosybrown": (188, 143, 143),
    "royalblue": (65, 105, 225),
    "saddlebrown": (139, 69, 19),
    "salmon": (250, 128, 114),
    "sandybrown": (244, 164, 96),
    "seagreen": (46, 139, 87),
    "seashell": (255, 245, 238),
    "sienna": (160, 82, 45),
    "silver": (192, 192, 192),
    "skyblue": (135, 206, 235),
    "slateblue": (106, 90, 205),
    "slategray": (112, 128, 144),
    "slategrey": (112, 128, 144),
    "snow": (255, 250, 250),
    "springgreen": (0, 255, 127),
    "steelblue": (70, 130, 180),
    "tan": (210, 180, 140),
    "teal": (0, 128, 128),
    "thistle": (216, 191, 216),
    "tomato": (255, 99, 71),
    "turquoise": (64, 224, 208),
    "violet": (238, 130, 238),
    "wheat": (245, 222, 179),
    "white": (255, 255, 255),
    "whitesmoke": (245, 245, 245),
    "yellow": (255, 255, 0),
    "yellowgreen": (154, 205, 50)
}
