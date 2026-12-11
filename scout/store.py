"""Remembers which listings were already reported, so each briefing only shows new ones."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from .models import Listing

SOURCE_RANK = ("career page", "Arbeitsagentur", "Berlin Startup Jobs", "Linkedin", "Indeed")


def _rank(source: str) -> int:
    for i, s in enumerate(SOURCE_RANK):
        if source.lower().startswith(s.lower()):
            return i
    return len(SOURCE_RANK)


def merge_duplicates(listings: list[Listing]) -> list[Listing]:
    """Same company + same title from several sources becomes one listing (best source first)."""
    by_key: dict[str, Listing] = {}
    for l in sorted(listings, key=lambda x: _rank(x.source)):
        if l.key in by_key:
            kept = by_key[l.key]
            kept.sources = list(dict.fromkeys(kept.sources + l.sources))
            if len(l.description) > len(kept.description):
                kept.description = l.description
            kept.posted = kept.posted or l.posted
            kept.location = kept.location or l.location
        else:
            by_key[l.key] = l
    return list(by_key.values())


class SeenStore:
    def __init__(self, path: Path, keep_days: int = 150):
        self.path = path
        self.keep_days = keep_days
        self.data: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}

    def is_new(self, l: Listing) -> bool:
        return l.key not in self.data and (not l.url or l.url not in self._urls())

    def _urls(self) -> set[str]:
        if not hasattr(self, "_url_cache"):
            self._url_cache = {v.get("url") for v in self.data.values() if v.get("url")}
        return self._url_cache

    def add(self, l: Listing, today: str) -> None:
        self.data[l.key] = {"first_seen": today, "title": l.title, "company": l.company, "url": l.url}
        self._urls().add(l.url)

    def save(self, today: date) -> None:
        cutoff = (today - timedelta(days=self.keep_days)).isoformat()
        self.data = {k: v for k, v in self.data.items() if v.get("first_seen", "9999") >= cutoff}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1, ensure_ascii=False, sort_keys=True))
