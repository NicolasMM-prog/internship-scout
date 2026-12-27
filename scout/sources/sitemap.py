"""Career sites that publish a vacancies sitemap (e.g. careers.vattenfall.com/global/vacanciessitemap.xml).

The job title is read from the URL slug, the posting date from <lastmod>. Only URLs matching url_pattern
(e.g. Berlin student jobs) and student_pattern are kept, then each remaining page is fetched once for its
description so the scorer sees the real text. Pages that say the job has expired are skipped.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from ..liveness import _CLOSED
from ..models import Listing
from .common import get, strip_html

_URL = re.compile(r"<url>\s*<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]+)</lastmod>)?", re.S)


def title_from_slug(url: str, slug_rx: str) -> str:
    m = re.search(slug_rx, url)
    slug = m.group(1) if m else url.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"(^|-)[fmwdx]-[fmwdx]-[fmwdx](?=-|$)", "", slug)  # gender marker such as f-m-d
    words = slug.replace("-", " ").split()
    return " ".join(w if w in {"and", "in", "of", "for", "to", "the"} else w.capitalize()
                    for w in words)


def parse(xml: str, cfg: dict, now: datetime | None = None) -> list[Listing]:
    now = now or datetime.now(timezone.utc)
    url_rx = re.compile(cfg["url_pattern"], re.I)
    student_rx = re.compile(cfg.get("student_pattern", r"student|intern|praktik|werkstudent"), re.I)
    max_age = timedelta(days=cfg.get("max_age_days", 60))
    out = []
    for loc, lastmod in _URL.findall(xml):
        loc = loc.strip()
        if not url_rx.search(loc) or not student_rx.search(loc):
            continue
        posted = ""
        if lastmod:
            try:
                d = datetime.fromisoformat(lastmod.strip().replace("Z", "+00:00"))
                if now - d > max_age:
                    continue
                posted = d.date().isoformat()
            except ValueError:
                pass
        title = title_from_slug(loc, cfg.get("slug_pattern", r"/job/(.+?)-in-[a-z]+-jid-\d+"))
        out.append(Listing(source=f"career page ({cfg['name']})", title=title, company=cfg["name"],
                           location=cfg.get("location", ""), url=loc, posted=posted))
    return out


def fetch(cfg: dict) -> list[Listing]:
    listings = parse(get(cfg["url"]).text, cfg)
    out = []
    for l in listings:
        try:
            text = strip_html(get(l.url).text)
        except Exception:
            out.append(l)  # keep it; the title alone is still useful
            continue
        if _CLOSED.search(text):
            continue
        l.description = text[:4000]
        out.append(l)
    return out
