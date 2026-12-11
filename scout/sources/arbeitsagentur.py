"""Bundesagentur für Arbeit Jobbörse (https://github.com/bundesAPI/jobsuche-api).

The API answers on /pc/v6/jobs ("ergebnisliste") and, for some clients, /pc/v4/app/jobs ("stellenangebote").
Field names differ between versions, so the parser looks for each value under several names.
"""
from __future__ import annotations

import math

from ..models import Listing
from .common import get, iso_date

ENDPOINTS = [
    "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs",
    "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/app/jobs",
]
HEADERS = {"X-API-Key": "jobboerse-jobsuche"}


def _first(d: dict, *names, default=""):
    for n in names:
        v = d.get(n)
        if v:
            return v
    return default


def _place(j: dict) -> str:
    ort = _first(j, "arbeitsort", "arbeitsorte", "ort", default={})
    if isinstance(ort, list):
        ort = ort[0] if ort else {}
    if isinstance(ort, str):
        return ort
    return ", ".join(filter(None, [_first(ort, "ort", "stadt", "name"), _first(ort, "region", "land")]))


def parse(data: dict) -> list[Listing]:
    out = []
    for j in _first(data, "stellenangebote", "ergebnisliste", default=[]) or []:
        refnr = _first(j, "refnr", "referenznummer")
        company = _first(j, "arbeitgeber", "arbeitgeberName", "firma")
        if isinstance(company, dict):
            company = _first(company, "name", "bezeichnung")
        out.append(Listing(
            source="Arbeitsagentur",
            title=_first(j, "titel", "stellenangebotsTitel", "stellenbezeichnung", "beruf"),
            company=str(company),
            location=_place(j),
            url=_first(j, "externeUrl") or (f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}" if refnr else ""),
            posted=iso_date(_first(j, "aktuelleVeroeffentlichungsdatum", "veroeffentlichungsdatum",
                                   "ersteVeroeffentlichungsdatum", "modifikationsTimestamp")),
            description=str(_first(j, "beruf", "stellenbeschreibung")),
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
        items = _first(data, "stellenangebote", "ergebnisliste", default=[])
        if items and not any(l.title for l in got):
            raise ValueError(f"unexpected item shape, keys={sorted(items[0])[:15]}")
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
