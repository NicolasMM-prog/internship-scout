"""Re-check the links of listings found by web search in recent runs: python -m scout.recheck [days]

Prints one line per link and writes data/recheck.json. Runs on GitHub Actions (task: recheck), because the
Claude container can't reach most job sites.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta

from . import liveness
from .__main__ import ROOT


def main(days: int = 30) -> list[dict]:
    since = (date.today() - timedelta(days=days)).isoformat()
    out = []
    for run_path in sorted((ROOT / "data" / "runs").glob("*.json")):
        if run_path.stem < since:
            continue
        for d in json.loads(run_path.read_text())["new"]:
            if not any(s.lower().startswith("web search") for s in d.get("sources", [])):
                continue
            status, reason = liveness.check(d["url"], d["title"])
            out.append({"day": run_path.stem, "title": d["title"], "company": d["company"], "url": d["url"],
                        "status": status, "reason": reason})
            print(f"{status.upper():11} {run_path.stem} | {d['title']} | {d['company']} | {reason}")
    (ROOT / "data" / "recheck.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 30)
