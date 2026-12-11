"""Bundesagentur für Arbeit Jobbörse (https://github.com/bundesAPI/jobsuche-api)."""
from __future__ import annotations

import math

from ..models import Listing
from .common import get, iso_date

ENDPOINTS = [
    "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/app/jobs",
    "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs",
]
HEADERS = {"X-API-Key": "jobboerse-jobsuche"}


def parse(data: dict) -> list[Listing]:
    out = []
    for j in data.get("stellenangebote", []) or []:
        ort = j.get("arbeitsort") or {}
        refnr = j.get("refnr") or j.get("referenznummer", "")
        out.append(Listing(
            source="Arbeitsagentur",
            title=j.get("titel") or j.get("stellenangebotsTitel") or j.get("beruf", ""),
            company=j.get("arbeitgeber", ""),
            location=", ".join(filter(None, [ort.get("ort"), ort.get("region")])),
            url=j.get("externeUrl") or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}",
            posted=iso_date(j.get("aktuelleVeroeffentlichungsdatum") or j.get("eintrittsdatum")),
            description=j.get("beruf", ""),
        ))
    return out


def fetch(cfg: dict, hours_old: int) -> list[Listing]:
    days = max(1, min(100, math.ceil(hours_old / 24)))
    out: list[Listing] = []
    for s in cfg["searches"]:
        params = {
            "was": s["was"], "wo": cfg.get("where", "Berlin"), "umkreis": cfg.get("radius_km", 30),
            "angebotsart": s.get("angebotsart", 34), "veroeffentlichtseit": days,
            "page": 1, "size": 100, "pav": "false",
        }
        data = _search(params)
        got = parse(data)
        if not got and data.get("maxErgebnisse", 0):
            raise ValueError(f"unexpected response shape, keys={sorted(data)[:8]}")
        out += got
    return out


def _search(params: dict) -> dict:
    err: Exception | None = None
    for url in ENDPOINTS:  # the API moves between versions; try the next one on failure
        try:
            return get(url, params=params, headers=HEADERS).json()
        except Exception as e:
            err = e
    raise err  # type: ignore[misc]
