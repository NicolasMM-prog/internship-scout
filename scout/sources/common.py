from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) internship-scout/1.0"
TIMEOUT = 30

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en,de;q=0.8"})


def get(url: str, **kw) -> requests.Response:
    r = _session.get(url, timeout=kw.pop("timeout", TIMEOUT), **kw)
    r.raise_for_status()
    return r


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    t = html.unescape(text)
    t = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", t, flags=re.I)
    t = _TAG.sub(" ", t)
    t = html.unescape(t)
    t = _WS.sub(" ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def iso_date(value) -> str:
    """Best-effort conversion of many date shapes to YYYY-MM-DD."""
    if value is None or value == "":
        return ""
    try:
        if isinstance(value, (int, float)):
            ts = value / 1000 if value > 1e11 else value
            return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
        if hasattr(value, "isoformat"):
            return value.isoformat()[:10]
        s = str(value).strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            return s[:10]
        return parsedate_to_datetime(s).date().isoformat()
    except Exception:
        return ""
