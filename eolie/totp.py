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

"""
Time-based one-time passwords (RFC 6238).

Nothing in this module logs. TotpError text is a fixed sentence, so a
setup key, an otpauth address, or a code never appears in an exception.
"""

import base64
import hashlib
import hmac
import struct
from typing import NamedTuple
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse


class TotpError(ValueError):
    """
        The setup key cannot be used. The text is safe to show.
    """


class TotpKey(NamedTuple):
    """
        One setup key for a time-based code
        @param secret as bytes
        @param algorithm as str
        @param digits as int
        @param period as int
        @param issuer as str
        @param account as str
    """
    secret: bytes
    algorithm: str = "SHA1"
    digits: int = 6
    period: int = 30
    issuer: str = ""
    account: str = ""


_ALGORITHMS = {
    "SHA1": hashlib.sha1,
    "SHA256": hashlib.sha256,
    "SHA512": hashlib.sha512,
}
_BASE32 = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")


def _fail(message):
    """
        Raise a fixed error. from None drops the rejected text.
        @param message as str
    """
    raise TotpError(message) from None


def _require_key(key):
    """
        Reject a key this module would not have built
        @param key as TotpKey
    """
    if not isinstance(key, TotpKey):
        _fail("That is not a setup key.")
    if key.algorithm not in _ALGORITHMS:
        _fail("That algorithm is not supported.")
    if isinstance(key.digits, bool) or not isinstance(key.digits, int) or \
            not 6 <= key.digits <= 8:
        _fail("The code must be 6 to 8 digits.")
    if isinstance(key.period, bool) or not isinstance(key.period, int) or \
            not 10 <= key.period <= 300:
        _fail("The period must be between 10 and 300 seconds.")
    if not isinstance(key.secret, bytes) or len(key.secret) < 5:
        _fail("That setup key is too short.")


def _clean_secret(text):
    """
        Setup-key letters, without spaces, dashes, or padding
        @param text as str
        @return str
    """
    chars = []
    for char in text:
        if char.isspace() or char == "-":
            continue
        chars.append(char)
    return "".join(chars).rstrip("=").upper()


def _decode_secret(text):
    """
        Base32 secret, 5 bytes or more
        @param text as str
        @return bytes
    """
    cleaned = _clean_secret(text)
    if not cleaned or any(char not in _BASE32 for char in cleaned):
        _fail("That is not a setup key.")
    padding = (-len(cleaned)) % 8
    # A length that is not a Base32 quantum raises. That text is replaced.
    secret = None
    try:
        secret = base64.b32decode(cleaned + ("=" * padding), casefold=False)
    except Exception:
        secret = None
    if secret is None:
        _fail("That is not a setup key.")
    if len(secret) < 5:
        _fail("That setup key is too short.")
    return secret


def _first(params, name):
    """
        First query value, or None when the parameter is absent
        @param params as dict
        @param name as str
        @return str or None
    """
    values = params.get(name)
    if not values:
        return None
    return values[0]


def _integer(text):
    """
        A whole number, or None
        @param text as str
        @return int or None
    """
    try:
        return int(text.strip())
    except (TypeError, ValueError):
        return None


def _bounded(params, name, default, low, high, message):
    """
        An integer query parameter inside low..high, or the default
        @param params as dict
        @param name as str
        @param default as int
        @param low as int
        @param high as int
        @param message as str
        @return int
    """
    text = _first(params, name)
    if text is None:
        return default
    value = _integer(text)
    if value is None or not low <= value <= high:
        _fail(message)
    return value


def _label(path):
    """
        issuer and account from the address path. The colon in
        issuer:account is the first one that was not percent-encoded.
        @param path as str
        @return (str, str)
    """
    raw = path[1:] if path.startswith("/") else path
    if ":" in raw:
        issuer, account = raw.split(":", 1)
        return unquote(issuer), unquote(account)
    return "", unquote(raw)


def parse_key(text):
    """
        A setup key, or an otpauth address, as a key
        @param text as str
        @return TotpKey
    """
    if not isinstance(text, str):
        _fail("That is not a setup key.")
    stripped = text.strip()
    if not stripped:
        _fail("Enter a setup key.")
    if "://" not in stripped:
        return TotpKey(_decode_secret(stripped))
    parsed = urlparse(stripped)
    if parsed.scheme.lower() != "otpauth":
        _fail("That is not a setup key.")
    kind = parsed.netloc.lower()
    if kind == "hotp":
        _fail("Only time-based codes are supported.")
    if kind != "totp":
        _fail("That is not a setup key.")
    params = parse_qs(parsed.query)
    secret_text = _first(params, "secret")
    if secret_text is None:
        _fail("That address has no setup key.")
    secret = _decode_secret(secret_text)
    algorithm = (_first(params, "algorithm") or "SHA1").strip().upper()
    if algorithm not in _ALGORITHMS:
        _fail("That algorithm is not supported.")
    digits = _bounded(params, "digits", 6, 6, 8,
                      "The code must be 6 to 8 digits.")
    period = _bounded(params, "period", 30, 10, 300,
                      "The period must be between 10 and 300 seconds.")
    issuer, account = _label(parsed.path)
    # A named issuer parameter wins over the label's issuer.
    named = _first(params, "issuer")
    if named:
        issuer = named
    return TotpKey(secret, algorithm, digits, period, issuer, account)


def to_uri(key):
    """
        An otpauth address for this key
        @param key as TotpKey
        @return str
    """
    _require_key(key)
    secret = base64.b32encode(key.secret).decode("ascii").rstrip("=")
    account = quote(key.account, safe="")
    if key.issuer:
        label = quote(key.issuer, safe="") + ":" + account
    else:
        label = account
    params = [("secret", secret)]
    if key.issuer:
        params.append(("issuer", key.issuer))
    if key.algorithm != "SHA1":
        params.append(("algorithm", key.algorithm))
    if key.digits != 6:
        params.append(("digits", str(key.digits)))
    if key.period != 30:
        params.append(("period", str(key.period)))
    return "otpauth://totp/%s?%s" % (label, urlencode(params))


def get_code(key, now):
    """
        The code for this moment
        @param key as TotpKey
        @param now as float
        @return str
    """
    _require_key(key)
    counter = None
    try:
        counter = int(now // key.period)
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        counter = None
    if counter is None or counter < 0:
        _fail("That time is not valid.")
    packed = None
    try:
        packed = struct.pack(">Q", counter)
    except struct.error:
        packed = None
    if packed is None:
        _fail("That time is not valid.")
    digest = hmac.new(key.secret, packed, _ALGORITHMS[key.algorithm]).digest()
    offset = digest[-1] & 0x0f
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff
    code = binary % (10 ** key.digits)
    return "%0*d" % (key.digits, code)


def seconds_left(key, now):
    """
        Seconds until this code changes, from the period down to 1
        @param key as TotpKey
        @param now as float
        @return int
    """
    _require_key(key)
    try:
        step = int(now)
    except (TypeError, ValueError, OverflowError):
        step = None
    if step is None or step < 0:
        _fail("That time is not valid.")
    # A step that just started still has the whole period left. Never 0.
    return key.period - (step % key.period)
