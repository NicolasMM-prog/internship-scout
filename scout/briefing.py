"""Writes the daily Markdown briefing."""
from __future__ import annotations

from .models import Listing


def _line(l: Listing) -> list[str]:
    head = f"### [{l.title}]({l.url}) · {l.company or 'unknown company'}" if l.url else f"### {l.title} · {l.company}"
    meta = " · ".join(filter(None, [
        l.location or None,
        f"posted {l.posted}" if l.posted else None,
        "via " + ", ".join(l.sources),
        f"score {l.score}/10",
    ]))
    out = [head, meta]
    if l.reasons:
        out.append("- Why: " + "; ".join(l.reasons))
    for f in l.flags:
        out.append(f"- ⚠ {f}")
    out.append("")
    return out


def render(day: str, new: list[Listing], health: list[dict], filtered_count: int, total_seen: int) -> str:
    top = [l for l in new if l.tier == "top"]
    worth = [l for l in new if l.tier == "worth"]
    other = [l for l in new if l.tier == "other"]
    lines = [f"# Internship briefing, {day}", ""]
    if not new:
        lines += ["No new internship listings matched today.", ""]
    else:
        lines += [f"**{len(new)} new listings:** {len(top)} strong matches, {len(worth)} worth a look, "
                  f"{len(other)} weak matches.", ""]
    if top:
        lines += ["## Strong matches", ""]
        for l in top:
            lines += _line(l)
    if worth:
        lines += ["## Worth a look", ""]
        for l in worth:
            lines += _line(l)
    if other:
        lines += ["## Weak matches (titles only)", ""]
        lines += [f"- [{l.title}]({l.url}) · {l.company} · score {l.score}/10" for l in other]
        lines.append("")
    lines += ["## Sources", "", "| Source | Status | Raw listings |", "|---|---|---|"]
    for h in health:
        status = "ok" if h["ok"] else f"failed: {h['error'][:80]}"
        lines.append(f"| {h['source']} | {status} | {h['count']} |")
    lines += ["", f"_{filtered_count} raw listings were filtered out (not internships, wrong location, or already seen). "
                  f"{total_seen} listings remembered in total._", ""]
    return "\n".join(lines)
