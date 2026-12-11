"""LinkedIn / Indeed (and others) through JobSpy: https://github.com/speedyapply/JobSpy"""
from __future__ import annotations

import time

from ..models import Listing
from .common import iso_date


def _val(row, key, default=""):
    v = row.get(key, default)
    try:
        import pandas as pd
        if v is None or (not isinstance(v, (list, dict)) and pd.isna(v)):
            return default
    except (TypeError, ValueError):
        pass
    return v


def rows_to_listings(rows: list[dict]) -> list[Listing]:
    out = []
    for r in rows:
        site = str(_val(r, "site", "jobspy"))
        out.append(Listing(
            source=site.capitalize() if site.islower() else site,
            title=str(_val(r, "title")),
            company=str(_val(r, "company")),
            location=str(_val(r, "location")),
            url=str(_val(r, "job_url_direct") or _val(r, "job_url")),
            posted=iso_date(_val(r, "date_posted")),
            description=str(_val(r, "description")),
            job_type=str(_val(r, "job_type")),
        ))
    return out


def fetch_term(cfg: dict, term: str, hours_old: int) -> list[Listing]:
    from jobspy import scrape_jobs  # imported lazily so tests don't need it

    df = scrape_jobs(
        site_name=cfg.get("sites", ["linkedin", "indeed"]),
        search_term=term,
        location=cfg.get("location", "Berlin, Germany"),
        distance=cfg.get("distance_km", 40),
        results_wanted=cfg.get("results_per_term", 30),
        hours_old=hours_old,
        country_indeed=cfg.get("country_indeed", "germany"),
        linkedin_fetch_description=cfg.get("linkedin_fetch_description", True),
        description_format="markdown",
        verbose=0,
    )
    time.sleep(2)  # be gentle with rate limits
    if df is None or df.empty:
        return []
    return rows_to_listings(df.to_dict("records"))


def fetch_google(cfg: dict, term: str) -> list[Listing]:
    """Google Jobs indexes company career sites too, so this catches roles that never reach LinkedIn."""
    from jobspy import scrape_jobs

    df = scrape_jobs(
        site_name=["google"],
        google_search_term=term,
        results_wanted=cfg.get("results_per_term", 20),
        description_format="markdown",
        verbose=0,
    )
    time.sleep(3)
    if df is None or df.empty:
        return []
    out = rows_to_listings(df.to_dict("records"))
    for l in out:
        l.source = l.sources[0] = "Google Jobs"
    return out
