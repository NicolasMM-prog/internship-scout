from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field

_GENDER = re.compile(r"\((?:[mwfdx]\s*[/|,]\s*){1,3}[mwfdx]\)|\b[mwfdx]/[mwfdx](?:/[mwfdx])?\b|\(all genders?\)|\(gn\)|\*in\b", re.I)
_NONWORD = re.compile(r"[^a-z0-9äöüß]+")
_COMPANY_SUFFIX = re.compile(r"\b(gmbh|ag|se|kg|ug|bv|nv|inc|ltd|llc|co|group|holding|deutschland|germany)\b", re.I)


def norm_title(title: str) -> str:
    t = _GENDER.sub(" ", title.lower())
    return _NONWORD.sub(" ", t).strip()


def norm_company(company: str) -> str:
    c = _COMPANY_SUFFIX.sub(" ", (company or "").lower())
    return _NONWORD.sub(" ", c).strip()


@dataclass
class Listing:
    source: str
    title: str
    company: str
    location: str = ""
    url: str = ""
    posted: str = ""          # ISO date if known
    description: str = ""
    job_type: str = ""
    sources: list[str] = field(default_factory=list)
    # filled by scoring
    score: float = 0.0        # 0-10, shown in the briefing
    raw_score: float = 0.0    # unbounded sum of the scoring rules
    tier: str = ""
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.title = (self.title or "").strip()
        self.company = (self.company or "").strip()
        self.location = (self.location or "").strip()
        if not self.sources:
            self.sources = [self.source]

    @property
    def key(self) -> str:
        raw = f"{norm_company(self.company)}|{norm_title(self.title)}"
        return hashlib.sha1(raw.encode()).hexdigest()[:16]

    def to_dict(self, max_desc: int | None = None) -> dict:
        d = asdict(self)
        d["key"] = self.key
        if max_desc is not None:
            d["description"] = (self.description or "")[:max_desc]
        return d
