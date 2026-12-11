"""Add listings found outside the scrapers (e.g. Claude's morning web search) to today's run.

    python -m scout.add found.json        # or: ... | python -m scout.add -

found.json is a list of objects: {"title", "company", "url", "location"?, "description"?, "posted"?, "source"?}.
Each one goes through the same filters, de-duplication, seen-store and scoring as scraped listings,
and today's briefing is re-rendered. Prints what was added and what was skipped (and why).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from .__main__ import ROOT
from .briefing import render
from .models import Listing
from .scoring import Scorer
from .store import SeenStore


def main(path: str, root: Path = ROOT) -> dict:
    raw = json.loads(sys.stdin.read() if path == "-" else Path(path).read_text())
    cfg = yaml.safe_load((root / "config" / "search.yaml").read_text())
    now = datetime.now(ZoneInfo("Europe/Berlin"))
    today = now.date().isoformat()
    scorer = Scorer(cfg)
    store = SeenStore(root / "data" / "seen.json")

    run_path = root / "data" / "runs" / f"{today}.json"
    run = json.loads(run_path.read_text()) if run_path.exists() else {
        "date": today, "generated_at": now.isoformat(timespec="seconds"), "hours_old": 0,
        "counts": {"raw": 0, "kept": 0, "merged": 0, "new": 0}, "health": [], "new": []}
    existing = []
    for d in run["new"]:
        d = dict(d)
        d.pop("key", None)
        existing.append(Listing(**d))

    added, skipped = [], []
    for item in raw:
        l = Listing(source=item.get("source", "Web search"), title=item.get("title", ""),
                    company=item.get("company", ""), location=item.get("location", ""),
                    url=item.get("url", ""), posted=item.get("posted", ""),
                    description=item.get("description", ""))
        ok, why = scorer.keep(l)
        if not ok:
            skipped.append((l.title, l.company, why))
            continue
        if not store.is_new(l):
            skipped.append((l.title, l.company, "already reported"))
            continue
        scorer.score(l)
        store.add(l, today)
        added.append(l)

    listings = sorted(existing + added, key=lambda l: -l.score)
    run["new"] = [l.to_dict(max_desc=4000) for l in listings]
    run["counts"]["new"] = len(listings)
    run["counts"]["web_search_added"] = run["counts"].get("web_search_added", 0) + len(added)
    run["health"] = [h for h in run["health"] if h["source"] != "Web search (Claude)"] + [
        {"source": "Web search (Claude)", "ok": True, "count": len(raw), "error": ""}]
    (root / "data" / "runs").mkdir(parents=True, exist_ok=True)
    run_path.write_text(json.dumps(run, indent=1, ensure_ascii=False))
    store.save(now.date())
    (root / "briefings").mkdir(parents=True, exist_ok=True)
    (root / "briefings" / f"{today}.md").write_text(
        render(today, listings, run["health"], run["counts"]["raw"], len(store.data)))
    (root / "data" / "latest.json").write_text(json.dumps(
        {"date": today, "briefing": f"briefings/{today}.md", "run": f"data/runs/{today}.json",
         "counts": run["counts"]}, indent=1))

    for l in added:
        print(f"ADDED  {l.score:>4}/10 {l.tier:5} | {l.title} | {l.company} | {l.url}")
    for t, c, why in skipped:
        print(f"SKIP   {why} | {t} | {c}")
    return {"added": len(added), "skipped": len(skipped)}


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "-")
