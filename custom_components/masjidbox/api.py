"""MasjidBox client.

The public prayer-times page (https://masjidbox.com/prayer-times/<slug>) is
server-rendered and embeds the masjid data, including a 7-day timetable, as a
serialized JavaScript object (``payload:$R[n]={...}``). We fetch the page and
parse that object; no API key is needed.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import aiohttp

from .const import MASJIDBOX_ORIGIN, PRAYER_TIMES_PATH

_LOGGER = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (compatible; HomeAssistant-MasjidBox/1.0; +https://www.home-assistant.io/)"
)

# Start of the page payload in the router state, e.g. `payload:$R[15]={name:"…"`.
_PAYLOAD_RE = re.compile(r"payload:(?=\$R\[\d+\]=\{|\{)")


class MasjidboxApiError(Exception):
    """Base API error."""


class MasjidboxConnectionError(MasjidboxApiError):
    """Network or HTTP error."""


class MasjidboxNotFoundError(MasjidboxApiError):
    """No prayer-times page for this unique ID."""


class MasjidboxParseError(MasjidboxApiError):
    """Page did not contain the expected data (site layout changed)."""


class _JsLiteralParser:
    """Parse the subset of JS object literals emitted by the page serializer.

    Supports objects, arrays, double-quoted strings, numbers, `!0`/`!1`,
    `true`/`false`/`null`/`void 0`, and seroval `$R[n]=` assignments and
    `$R[n]` back-references.
    """

    _NUM_RE = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
    _IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")
    _REF_RE = re.compile(r"\$R\[(\d+)\]")

    def __init__(self, text: str, pos: int) -> None:
        self._s = text
        self._i = pos
        self._refs: dict[int, Any] = {}

    def parse(self) -> Any:
        return self._value()

    def _error(self, msg: str) -> MasjidboxParseError:
        snippet = self._s[self._i : self._i + 40]
        return MasjidboxParseError(f"{msg} at {self._i}: {snippet!r}")

    def _value(self) -> Any:
        s, i = self._s, self._i
        m = self._REF_RE.match(s, i)
        if m:
            idx = int(m.group(1))
            self._i = m.end()
            if self._i < len(s) and s[self._i] == "=":
                self._i += 1
                val = self._value()
                self._refs[idx] = val
                return val
            if idx not in self._refs:
                raise self._error("unknown reference")
            return self._refs[idx]
        ch = s[i] if i < len(s) else ""
        if ch == "{":
            return self._object()
        if ch == "[":
            return self._array()
        if ch == '"':
            return self._string()
        if s.startswith("!0", i):
            self._i += 2
            return True
        if s.startswith("!1", i):
            self._i += 2
            return False
        if s.startswith("void 0", i):
            self._i += 6
            return None
        for word, val in (("true", True), ("false", False), ("null", None)):
            if s.startswith(word, i):
                self._i += len(word)
                return val
        m = self._NUM_RE.match(s, i)
        if m:
            self._i = m.end()
            txt = m.group(0)
            return float(txt) if any(c in txt for c in ".eE") else int(txt)
        raise self._error("unexpected token")

    def _string(self) -> str:
        s = self._s
        j = self._i + 1
        while j < len(s):
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if c == '"':
                break
            j += 1
        else:
            raise self._error("unterminated string")
        raw = s[self._i : j + 1]
        self._i = j + 1
        # JS allows \xHH (not valid JSON).
        raw = re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", raw)
        try:
            return json.loads(raw)
        except ValueError as err:
            raise self._error("bad string") from err

    def _object(self) -> dict[str, Any]:
        s = self._s
        self._i += 1
        out: dict[str, Any] = {}
        if s.startswith("}", self._i):
            self._i += 1
            return out
        while True:
            if s.startswith('"', self._i):
                key = self._string()
            else:
                m = self._IDENT_RE.match(s, self._i) or self._NUM_RE.match(s, self._i)
                if not m:
                    raise self._error("bad object key")
                key = m.group(0)
                self._i = m.end()
            if not s.startswith(":", self._i):
                raise self._error("expected ':'")
            self._i += 1
            out[key] = self._value()
            if s.startswith(",", self._i):
                self._i += 1
                continue
            if s.startswith("}", self._i):
                self._i += 1
                return out
            raise self._error("expected ',' or '}'")

    def _array(self) -> list[Any]:
        s = self._s
        self._i += 1
        out: list[Any] = []
        if s.startswith("]", self._i):
            self._i += 1
            return out
        while True:
            out.append(self._value())
            if s.startswith(",", self._i):
                self._i += 1
                continue
            if s.startswith("]", self._i):
                self._i += 1
                return out
            raise self._error("expected ',' or ']'")


def parse_page_payload(html: str) -> dict[str, Any]:
    """Extract the masjid payload (name, address, timetable, …) from page HTML.

    Raises:
        MasjidboxParseError: Payload missing or malformed.
    """
    m = _PAYLOAD_RE.search(html)
    if not m:
        raise MasjidboxParseError("payload not found in page")
    data = _JsLiteralParser(html, m.end()).parse()
    if not isinstance(data, dict) or not isinstance(data.get("timetable"), list):
        raise MasjidboxParseError("payload has no timetable")
    return data


class MasjidboxClient:
    """Fetches prayer data from the public MasjidBox prayer-times page."""

    def __init__(self, session: aiohttp.ClientSession, unique_id: str) -> None:
        self._session = session
        self._unique_id = unique_id.strip()

    @property
    def unique_id(self) -> str:
        return self._unique_id

    async def fetch_timetable(self) -> dict[str, Any]:
        """Return the page payload: name, address, timetable (7 days from today).

        Raises:
            MasjidboxNotFoundError: 404 for this unique ID.
            MasjidboxConnectionError: Other HTTP/network errors.
            MasjidboxParseError: Page layout not understood.
        """
        url = f"{MASJIDBOX_ORIGIN}{PRAYER_TIMES_PATH}/{self._unique_id}"
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        try:
            async with self._session.get(url, headers=headers) as resp:
                if resp.status == 404:
                    raise MasjidboxNotFoundError(self._unique_id)
                if resp.status >= 400:
                    raise MasjidboxConnectionError(f"HTTP {resp.status} for {url}")
                html = await resp.text()
        except aiohttp.ClientError as err:
            raise MasjidboxConnectionError(str(err)) from err

        return parse_page_payload(html)
