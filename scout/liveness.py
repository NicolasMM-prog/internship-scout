"""Is a job posting still open? Used for listings found by web search, which can come from stale caches.

check(url, title) returns (status, reason) with status one of:
  "live"        the posting answered and still shows the job
  "dead"        404/410, a known "closed" message, or the job is gone from the company's own job feed
  "unverified"  the site blocks automatic checks or builds the page with JavaScript, so we can't tell

Known job systems (Personio, Ashby, Greenhouse, Lever) are checked through their public job feeds, which list
only open jobs. Everything else gets a plain page fetch plus a scan for "closed" wording.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import requests

from .models import norm_title
from .sources.common import _session, strip_html

TIMEOUT = 25

CLOSED_PATTERNS = [
    r"no longer accepting applications", r"no longer available", r"no longer active", r"job (has )?expired",
    r"vacancy has (now )?expired", r"posting has expired", r"position has been filled", r"this position is closed",
    r"this job is closed", r"job not found", r"stelle ist (bereits )?besetzt", r"nicht mehr verfügbar",
    r"nicht mehr aktiv", r"stellenanzeige ist (leider )?abgelaufen", r"ausschreibung ist (leider )?abgelaufen",
    r"diese stelle (ist|wurde) (leider )?(nicht mehr|bereits)", r"job offer is no longer",
]
_CLOSED = re.compile("|".join(CLOSED_PATTERNS), re.I)
_STOP = {"m", "w", "d", "f", "x", "gn", "all", "genders", "and", "und", "the", "of", "for", "in", "im", "der", "die",
         "das", "mit", "de", "to", "a", "an"}


def _title_words(title: str) -> list[str]:
    return [w for w in norm_title(title).split() if len(w) > 2 and w not in _STOP]


def _fetch(url: str) -> requests.Response:
    return _session.get(url, timeout=TIMEOUT, allow_redirects=True)


def _ats(url: str) -> tuple[str, str] | None:
    """Check through the job system's open-jobs feed. None if the URL isn't a known job system."""
    u = urlparse(url)
    host, path = u.netloc.lower(), u.path

    m = re.match(r"([\w-]+)\.jobs\.personio\.(de|com)$", host)
    if m and (jm := re.search(r"/job/(\d+)", path)):
        r = _fetch(f"https://{m.group(1)}.jobs.personio.{m.group(2)}/xml?language=en")
        if r.status_code != 200:
            return None
        ids = set(re.findall(rb"<id>\s*(\d+)\s*</id>", r.content))
        return ("live", "listed in Personio feed") if jm.group(1).encode() in ids else (
            "dead", "no longer in the company's Personio feed")

    if host == "jobs.ashbyhq.com":
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            r = _fetch(f"https://api.ashbyhq.com/posting-api/job-board/{parts[0]}")
            if r.status_code != 200:
                return None
            ids = {j.get("id") for j in r.json().get("jobs", [])}
            return ("live", "listed in Ashby feed") if parts[1] in ids else ("dead", "no longer in the Ashby feed")

    if "greenhouse.io" in host and (jm := re.search(r"/([\w-]+)/jobs/(\d+)", path)):
        r = _fetch(f"https://boards-api.greenhouse.io/v1/boards/{jm.group(1)}/jobs/{jm.group(2)}")
        if r.status_code == 404:
            return "dead", "Greenhouse says the job no longer exists"
        if r.status_code == 200:
            return "live", "open on Greenhouse"
        return None

    if host in ("jobs.lever.co", "jobs.eu.lever.co"):
        parts = [p for p in path.split("/") if p]
        api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
        if len(parts) >= 2:
            r = _fetch(f"https://{api}/v0/postings/{parts[0]}/{parts[1]}")
            if r.status_code == 404:
                return "dead", "Lever says the job no longer exists"
            if r.status_code == 200:
                return "live", "open on Lever"
    return None


def check(url: str, title: str = "") -> tuple[str, str]:
    if not url:
        return "unverified", "no link"
    try:
        via_ats = _ats(url)
        if via_ats:
            return via_ats
        r = _fetch(url)
    except requests.RequestException as e:
        return "unverified", f"could not open the page ({type(e).__name__})"

    if r.status_code in (404, 410):
        return "dead", f"page returns {r.status_code}"
    if r.status_code != 200:
        return "unverified", f"site answered {r.status_code} (probably blocks automatic checks)"

    text = strip_html(r.text)
    if _CLOSED.search(text):
        return "dead", f"page says: '{_CLOSED.search(text).group(0)}'"

    # A redirect that drops the job's id usually lands on a search or home page: the job is gone.
    orig_ids = set(re.findall(r"\d{5,}", url))
    if r.url.rstrip("/") != url.rstrip("/") and orig_ids and not any(i in r.url for i in orig_ids):
        return "dead", f"redirects to {r.url[:80]}"

    words = _title_words(title)
    low = text.lower()
    if words:
        found = sum(1 for w in words if w in low)
        if found / len(words) >= 0.6:
            return "live", "page is up and shows the job title"
    if len(text) < 600:
        return "unverified", "page is built with JavaScript, can't read it automatically"
    return "unverified", "page is up but doesn't show the job title"
