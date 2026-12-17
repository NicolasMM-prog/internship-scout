"""Add listings found outside the scrapers (Claude's morning web search) to today's run.

    python -m scout.add found.json         # queue the finds in data/pending.json (no network needed)
    python -m scout.add --process-pending  # GitHub Actions: check each queued link, add the live ones

found.json is a list of objects: {"title", "company", "url", "location"?, "description"?, "posted"?, "source"?}.

Web search often returns cached copies of pages, so a find can be a job that closed months ago. That is why
finds are queued first and only added after the link is checked from GitHub Actions (the Claude container
can't reach most job sites):
  live        -> added like any scraped listing
  unverified  -> added with a warning flag and never in the top tier (site blocks automatic checks)
  dead        -> dropped, and remembered so it is not queued again
Each kept listing goes through the same filters, de-duplication, seen-store and scoring as scraped listings,
and today's briefing is re-rendered.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import yaml

from . import liveness
from .__main__ import ROOT
from .briefing import render
from .models import Listing
from .scoring import Scorer
from .store import SeenStore

UNVERIFIED_FLAG = "link not verified automatically: open it and check it is still open before applying"


def _listing(item: dict) -> Listing:
    return Listing(source=item.get("source", "Web search"), title=item.get("title", ""),
                   company=item.get("company", ""), location=item.get("location", ""),
                   url=item.get("url", ""), posted=item.get("posted", ""),
                   description=item.get("description", ""))


def _read(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def queue(path: str, root: Path = ROOT) -> dict:
    """Filter the finds (so Claude sees right away what will be skipped) and put the rest in data/pending.json."""
    raw = json.loads(sys.stdin.read() if path == "-" else Path(path).read_text())
    cfg = yaml.safe_load((root / "config" / "search.yaml").read_text())
    scorer = Scorer(cfg)
    store = SeenStore(root / "data" / "seen.json")
    pending_path = root / "data" / "pending.json"
    pending = _read(pending_path, [])
    dead = _read(root / "data" / "dead_links.json", {})
    queued_urls = {p["url"] for p in pending}
    today = datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()

    queued, skipped = 0, 0
    for item in raw:
        l = _listing(item)
        ok, why = scorer.keep(l)
        if ok and not store.is_new(l):
            ok, why = False, "already reported"
        if ok and l.url in dead:
            ok, why = False, f"link checked before and found closed ({dead[l.url]['reason']})"
        if ok and l.url in queued_urls:
            ok, why = False, "already queued"
        if not ok:
            skipped += 1
            print(f"SKIP    {why} | {l.title} | {l.company}")
            continue
        pending.append({**item, "queued": today})
        queued_urls.add(l.url)
        queued += 1
        print(f"QUEUED  {l.title} | {l.company} | {l.url}")
    (root / "data").mkdir(parents=True, exist_ok=True)
    pending_path.write_text(json.dumps(pending, indent=1, ensure_ascii=False))
    return {"queued": queued, "skipped": skipped}


def process_pending(root: Path = ROOT, check: Callable[[str, str], tuple[str, str]] = liveness.check) -> dict:
    pending_path = root / "data" / "pending.json"
    pending = _read(pending_path, [])
    dead_path = root / "data" / "dead_links.json"
    dead = _read(dead_path, {})
    today = datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()
    keep_items, n_dead = [], 0
    for item in pending:
        status, reason = check(item.get("url", ""), item.get("title", ""))
        print(f"{status.upper():11} {item.get('title')} | {item.get('company')} | {reason}")
        if status == "dead":
            dead[item.get("url", "")] = {"title": item.get("title"), "company": item.get("company"),
                                         "reason": reason, "checked": today}
            n_dead += 1
        else:
            keep_items.append({**item, "_status": status, "_reason": reason})
    result = add_items(keep_items, root) if keep_items else {"added": 0, "skipped": 0}
    dead_path.write_text(json.dumps(dead, indent=1, ensure_ascii=False))
    pending_path.write_text("[]\n")
    return {**result, "dead": n_dead}


def add_items(items: list[dict], root: Path = ROOT) -> dict:
    """Score and add already-checked finds to today's run and briefing."""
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
    for item in items:
        l = _listing(item)
        ok, why = scorer.keep(l)
        if not ok:
            skipped.append((l.title, l.company, why))
            continue
        if not store.is_new(l):
            skipped.append((l.title, l.company, "already reported"))
            continue
        scorer.score(l)
        status = item.get("_status", "live")
        if status == "unverified":
            l.flags.append(UNVERIFIED_FLAG)
            if l.tier == "top":
                l.tier = "worth"
        else:
            l.reasons.append("link checked: still open")
        store.add(l, today)
        added.append(l)

    listings = sorted(existing + added, key=lambda l: -l.score)
    run["new"] = [l.to_dict(max_desc=4000) for l in listings]
    run["counts"]["new"] = len(listings)
    run["counts"]["web_search_added"] = run["counts"].get("web_search_added", 0) + len(added)
    run["health"] = [h for h in run["health"] if h["source"] != "Web search (Claude)"] + [
        {"source": "Web search (Claude)", "ok": True, "count": len(items), "error": ""}]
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


def main(path: str, root: Path = ROOT) -> dict:
    if path == "--process-pending":
        return process_pending(root)
    return queue(path, root)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "-")
