"""Entry point: python -m scout [--hours 72] [--dry-run]"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from .briefing import render
from .models import Listing
from .scoring import Scorer
from .sources import arbeitsagentur, ats, html_links, jobspy_source, rss, sitemap
from .store import SeenStore, merge_duplicates

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("scout")


def collect(cfg: dict, hours: int, only: set[str] | None = None) -> tuple[list[Listing], list[dict]]:
    listings: list[Listing] = []
    health: list[dict] = []

    def run(name: str, fn):
        if only and not any(o.lower() in name.lower() for o in only):
            return
        try:
            got = fn()
            listings.extend(got)
            health.append({"source": name, "ok": True, "count": len(got), "error": ""})
            log.info("%-45s %4d", name, len(got))
        except Exception as e:  # one broken source must never kill the run
            health.append({"source": name, "ok": False, "count": 0, "error": f"{type(e).__name__}: {e}"})
            log.warning("%-45s FAILED %s", name, e)
            log.debug(traceback.format_exc())

    js = cfg.get("jobspy", {})
    if js.get("enabled"):
        for term in js["search_terms"]:
            run(f"JobSpy ({'/'.join(js['sites'])}): {term}", lambda t=term: jobspy_source.fetch_term(js, t, hours))
    gj = cfg.get("google_jobs", {})
    if gj.get("enabled"):
        for term in gj["search_terms"]:
            run(f"Google Jobs: {term}", lambda t=term: jobspy_source.fetch_google(gj, t))
    ba = cfg.get("arbeitsagentur", {})
    if ba.get("enabled"):
        run("Arbeitsagentur", lambda: arbeitsagentur.fetch(ba, hours))
    rs = cfg.get("rss", {})
    if rs.get("enabled"):
        for feed in rs["feeds"]:
            run(feed["name"], lambda f=feed: rss.fetch(f))
    for page in cfg.get("career_pages", []):
        run(f"{page['name']} (career site)", lambda c=page: html_links.fetch(c))
    for sm in cfg.get("sitemaps", []):
        run(f"{sm['name']} (sitemap)", lambda c=sm: sitemap.fetch(c))
    for comp in cfg.get("companies", []):
        run(f"{comp['name']} ({comp['kind']})", lambda c=comp: ats.FETCHERS[c["kind"]](c))
    return listings, health


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=int, default=None, help="look-back window for job boards")
    p.add_argument("--config", default=str(ROOT / "config" / "search.yaml"))
    p.add_argument("--data", default=str(ROOT / "data"))
    p.add_argument("--briefings", default=str(ROOT / "briefings"))
    p.add_argument("--results", type=int, default=None,
                   help="results per JobSpy search term (default from config; raise it for a backlog sweep)")
    p.add_argument("--only", nargs="*", help="only run sources whose name contains one of these")
    p.add_argument("--dry-run", action="store_true", help="do not update the seen-store")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(message)s")

    cfg = yaml.safe_load(Path(a.config).read_text())
    if a.results:
        cfg.setdefault("jobspy", {})["results_per_term"] = a.results
    hours = a.hours or cfg.get("default_hours_old", 72)
    now = datetime.now(ZoneInfo("Europe/Berlin"))
    today = now.date().isoformat()

    raw, health = collect(cfg, hours, set(a.only) if a.only else None)
    scorer = Scorer(cfg)
    kept = []
    for l in raw:
        ok, _why = scorer.keep(l)
        if ok:
            kept.append(l)
    merged = merge_duplicates(kept)

    data_dir = Path(a.data)
    store = SeenStore(data_dir / "seen.json")
    new = [scorer.score(l) for l in merged if store.is_new(l)]
    new.sort(key=lambda l: -l.score)
    if not a.dry_run:
        for l in new:
            store.add(l, today)
        store.save(now.date())

    # A second run on the same day adds to that day's briefing instead of replacing it.
    run_path = data_dir / "runs" / f"{today}.json"
    if run_path.exists() and not a.dry_run:
        earlier = json.loads(run_path.read_text()).get("new", [])
        have = {l.key for l in new}
        for d in earlier:
            if d.get("key") not in have:
                d.pop("key", None)
                new.append(Listing(**d))
        new.sort(key=lambda l: -l.score)

    md = render(today, new, health, len(raw) - len(new), len(store.data))
    bdir = Path(a.briefings)
    (data_dir / "runs").mkdir(parents=True, exist_ok=True)
    payload = {
        "date": today,
        "generated_at": now.isoformat(timespec="seconds"),
        "hours_old": hours,
        "counts": {"raw": len(raw), "kept": len(kept), "merged": len(merged), "new": len(new)},
        "health": health,
        "new": [l.to_dict(max_desc=4000 if l.tier != "other" else 0) for l in new],
    }
    if a.dry_run:
        print(md)
        return 0
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / f"{today}.md").write_text(md)
    run_path.write_text(json.dumps(payload, indent=1, ensure_ascii=False))
    (data_dir / "latest.json").write_text(json.dumps({"date": today, "briefing": f"briefings/{today}.md",
                                                      "run": f"data/runs/{today}.json",
                                                      "counts": payload["counts"]}, indent=1))
    log.info("raw=%d kept=%d merged=%d new=%d", len(raw), len(kept), len(merged), len(new))
    for h in health:
        if not h["ok"]:
            log.info("FAILED %s: %s", h["source"], h["error"])
    failed = [h for h in health if not h["ok"]]
    return 1 if health and len(failed) == len(health) else 0


if __name__ == "__main__":
    sys.exit(main())
