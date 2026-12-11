"""Generic job-board RSS feeds (e.g. Berlin Startup Jobs, a WordPress site)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..models import Listing
from .common import get, iso_date, strip_html

# Berlin Startup Jobs titles look like "Data Science Intern // Company Name"
_SPLIT = re.compile(r"\s+(?://|@|\||–| - | at )\s+")


def parse(xml_text: str | bytes, feed_name: str) -> list[Listing]:
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        raw_title = (item.findtext("title") or "").strip()
        parts = _SPLIT.split(raw_title, maxsplit=1)
        title, company = (parts[0], parts[1]) if len(parts) == 2 else (raw_title, "")
        desc = ""
        for child in item:
            if child.tag.endswith("encoded") or child.tag == "description":
                desc = max(desc, strip_html(child.text), key=len)
        out.append(Listing(
            source=feed_name,
            title=title,
            company=company,
            location="Berlin",
            url=(item.findtext("link") or "").strip(),
            posted=iso_date(item.findtext("pubDate")),
            description=desc,
        ))
    return out


def fetch(cfg: dict) -> list[Listing]:
    return parse(get(cfg["url"]).content, cfg["name"])
