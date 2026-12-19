"""Career pages without a public feed: read the job links straight from the HTML of a search/list page.

Works for server-rendered pages (e.g. SAP SuccessFactors career sites like jobs.fraunhofer.de). Every link
on the page becomes a candidate; the normal internship/location filters then throw away navigation links.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from ..models import Listing
from .common import get


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = re.sub(r"\s+", " ", "".join(self._text)).strip()
            self.links.append((self._href, text))
            self._href = None


def parse(html_text: str, base_url: str, company: str, source: str, location: str = "",
          link_pattern: str | None = None, title_cut: str | None = None) -> list[Listing]:
    p = _Links()
    p.feed(html_text)
    rx = re.compile(link_pattern) if link_pattern else None
    out, seen = [], set()
    for href, text in p.links:
        if not href or not text or len(text) < 8 or len(text) > 200:
            continue
        url = urljoin(base_url, href)
        if rx and not rx.search(url):
            continue
        if url in seen:
            continue
        seen.add(url)
        if title_cut:  # e.g. Personio boards glue "BerlinFull-timeIntern / Student" onto the title
            text = re.sub(title_cut, "", text).strip()
        out.append(Listing(source=source, title=text, company=company, location=location, url=url))
    return out


def fetch(cfg: dict) -> list[Listing]:
    out: list[Listing] = []
    for url in cfg["urls"]:
        r = get(url)
        out += parse(r.text, url, cfg["name"], f"career page ({cfg['name']})", cfg.get("location", ""),
                     cfg.get("link_pattern"), cfg.get("title_cut"))
    if not out:
        # A page that loads but has no job links usually means it is built with JavaScript or changed layout.
        raise ValueError("page loaded but no job links found (JavaScript-only page or layout changed)")
    return out
