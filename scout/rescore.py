"""Re-score a saved run after tuning config/search.yaml: python -m scout.rescore 2026-12-11"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from .__main__ import ROOT
from .briefing import render
from .models import Listing
from .scoring import Scorer


def main(day: str) -> None:
    cfg = yaml.safe_load((ROOT / "config" / "search.yaml").read_text())
    run_path = ROOT / "data" / "runs" / f"{day}.json"
    run = json.loads(run_path.read_text())
    scorer = Scorer(cfg)
    listings = []
    for d in run["new"]:
        d.pop("key", None)
        listings.append(scorer.score(Listing(**d)))
    listings.sort(key=lambda l: -l.score)
    run["new"] = [l.to_dict() for l in listings]
    run_path.write_text(json.dumps(run, indent=1, ensure_ascii=False))
    seen = len(json.loads((ROOT / "data" / "seen.json").read_text()))
    raw = run["counts"]["raw"]
    (ROOT / "briefings" / f"{day}.md").write_text(render(day, listings, run["health"], raw - len(listings), seen))
    print(f"rescored {len(listings)} listings for {day}")


if __name__ == "__main__":
    main(sys.argv[1])
