"""Decide whether a listing is relevant and how well it fits the profile."""
from __future__ import annotations

import math
import re

from .models import Listing


def _rx(patterns: list[str]) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I)


def _hits(patterns: list[str], text: str) -> list[str]:
    found = []
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            found.append(m.group(0).strip().lower())
    return list(dict.fromkeys(found))


class Scorer:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.is_internship = _rx(cfg["internship_title_patterns"])
        self.excluded = _rx(cfg["exclude_title_patterns"])
        self.accepted_loc = [s.lower() for s in cfg["accepted_locations"]]
        self.loc_exceptions = {k.lower(): [s.lower() for s in v] for k, v in cfg.get("location_exceptions", {}).items()}
        self.priority = [c.lower() for c in cfg["priority_companies"]]
        self.watch = [c.lower() for c in cfg["watch_companies"]]
        self.thresholds = cfg["thresholds"]

    # -- filters -----------------------------------------------------------
    def keep(self, l: Listing) -> tuple[bool, str]:
        title = l.title.lower()
        if not title:
            return False, "no title"
        if not self.is_internship.search(title) and not re.search(r"intern|praktik|werkstud", l.job_type or "", re.I):
            return False, "not an internship/student role"
        if self.excluded.search(title):
            return False, "excluded title (thesis/senior/apprenticeship)"
        loc = (l.location or "").lower()
        if loc:
            allowed = self.accepted_loc
            for comp, locs in self.loc_exceptions.items():
                if comp in l.company.lower():
                    allowed = allowed + locs
            remote_words = ("remote", "homeoffice", "home office")
            places = [a for a in allowed if a not in remote_words]
            if not any(a in loc for a in places):
                # "Paris, remote" means remote from France: only a bare remote / remote-Germany counts.
                foreign = [f.lower() for f in self.cfg.get("foreign_locations", [])]
                if not (any(r in loc for r in remote_words) and not any(re.search(f, loc) for f in foreign)):
                    return False, f"location: {l.location}"
        return True, ""

    # -- scoring -----------------------------------------------------------
    def score(self, l: Listing) -> Listing:
        c = self.cfg
        title = l.title.lower()
        text = f"{l.title}\n{l.description}".lower()
        company = l.company.lower()
        s = 0.0
        reasons: list[str] = []
        flags: list[str] = []

        e_title, e_desc = _hits(c["energy_terms"], title), _hits(c["energy_terms"], text)
        a_title, a_desc = _hits(c["ai_data_terms"], title), _hits(c["ai_data_terms"], text)
        a_strong = _hits(c.get("ai_title_strong", []), title)
        research = _hits(c.get("research_title_terms", []), title)
        # Generic words ("flexible hours", "nachhaltig", "sustainability") appear in benefit boilerplate,
        # so they add a little to the energy score but never establish energy context on their own.
        weak = c.get("energy_weak_terms", [])
        e_desc_strong = [h for h in e_desc if h not in weak]
        e_title_strong = [h for h in e_title if h not in weak]  # "Sustainability Reporting" in a title is not energy
        energy_context = bool(e_title_strong) or len(e_desc_strong) >= 2
        biz = _hits(c.get("energy_business_title_terms", []), title) if energy_context else []
        eng_only = _hits(c.get("engineering_only_title_terms", []), title)
        energy = 3.0 if e_title_strong else min(1.5, 0.5 * len(e_desc_strong) + 0.25 * (len(e_desc) - len(e_desc_strong)))
        if biz:
            energy = max(energy, 3.0) + 2.0   # energy markets / trading / policy / finance
        # AI is scored on its own merit: a clear AI/ML title is worth more than an energy title.
        ai = max(6.5 if a_strong else 3.0 if (a_title or research) else 0.0, min(1.5, 0.5 * len(a_desc)))
        s += energy + ai
        if e_title or len(e_desc) >= 2:
            reasons.append("energy: " + ", ".join((e_title or e_desc)[:4]))
        if biz:
            reasons.append("energy business role: " + ", ".join(biz[:3]))
        if a_strong or a_title or research or len(a_desc) >= 2:
            reasons.append("AI/data: " + ", ".join((a_strong or a_title or research or a_desc)[:4]))
        if energy >= 1.5 and ai >= 1.5:
            s += 1.5
            reasons.append("energy x AI crossover")
        ai_company = any(a.lower() in company for a in c.get("ai_companies", [])) or \
            bool(_hits(c.get("ai_company_description_terms", []), text))
        if ai_company and energy_context:
            s += 2.5   # energy work at an AI company: his differentiator
            reasons.append("energy role at an AI company")
        # One company bonus (the largest that applies), full only when the role itself is on-topic,
        # so a priority company's SEO or design roles don't flood the top of the briefing.
        on_topic = bool(a_title or a_strong or research or biz or (e_title and not eng_only))
        bonus, why = 0.0, ""
        if any(p in company for p in self.priority):
            bonus, why = 3.0, "priority company"
        elif any(r.lower() in company for r in c.get("reputable_companies", [])):
            bonus, why = 2.0, "reputable employer"
        elif any(w.lower() in company for w in self.watch):
            bonus, why = 1.5, "on your watchlist"
        if bonus:
            s += bonus if on_topic else bonus / 3
            reasons.append(why)

        skills = _hits(c["skill_terms"], text)
        if skills:
            s += min(2.5, 0.5 * len(skills))
            reasons.append("skills asked: " + ", ".join(skills[:6]))

        if eng_only and not (a_strong or a_title):
            s -= 2.0
            flags.append("hands-on engineering/coordination role (" + ", ".join(eng_only[:2]) + ")")
        if _hits(c["off_target_title_terms"], title) and not a_strong:
            s -= 3.0
            flags.append("off-target function (" + ", ".join(_hits(c["off_target_title_terms"], title)[:2]) + ")")

        f = c["flags"]
        if _hits(f["mandatory_only"], text) and not _hits(f["voluntary_ok"], text):
            s -= 2.0
            flags.append("mentions mandatory internship (Pflichtpraktikum): ask if voluntary is OK")
        if _hits(f["german_c1"], text):
            s -= 0.5
            flags.append("asks for C1/fluent German (you have B2)")
        if _hits(f["long_duration"], text):
            s -= 1.0
            flags.append("may require 6+ months")
        if _hits(f["start_match"], text):
            s += 1.0
            reasons.append("start date matches spring 2027")
        if re.search(r"\bphd\b|doktorand", title):
            flags.append("aimed at PhD students: apply anyway, but expect that bar")
        if re.search(r"\bunpaid\b|unbezahlt", text):
            flags.append("unpaid")
        if re.search(r"werkstudent|working student|student assistant|studentische|hiwi", title) \
                and not re.search(r"intern|praktik", title):
            s -= 1.0   # full-time internships preferred
            flags.append("working student (part-time) role")
        off_target = any(f.startswith("off-target") for f in flags)

        # Map the open-ended sum onto 0-10: rises fast at first, then flattens, never exceeds 10.
        l.raw_score = round(s, 1)
        l.score = round(10 * (1 - math.exp(-max(s, 0) / 7)), 1)
        if off_target:   # sales, design, HR...: never shown above a real match
            l.score = min(l.score, 5.5)
        s = l.score
        l.reasons = reasons
        l.flags = flags
        # "Strong match" needs an AI/data/research role or an energy markets/policy/finance role.
        data_role = bool(a_strong or a_title or research or biz or (ai_company and energy_context))
        l.tier = ("top" if s >= self.thresholds["top"] and not off_target and data_role
                  else "worth" if s >= self.thresholds["worth_a_look"] else "other")
        return l
