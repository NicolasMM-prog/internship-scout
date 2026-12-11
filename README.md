# internship-scout

Finds new internship listings in Berlin (energy, AI, data science) every morning, so nobody has to
click through job boards by hand. It only gathers and ranks. It never applies to anything.

## How it works

```
GitHub Actions, daily 05:17 Berlin
  └─ python -m scout
       ├─ JobSpy: LinkedIn + Indeed, 13 search terms, Berlin, last 72 h
       ├─ Arbeitsagentur Jobbörse (official public API): Praktikum + Werkstudent searches
       ├─ Berlin Startup Jobs RSS, TU Berlin Stellenticket (Atom feed)
       ├─ Career sites without a feed, read from their HTML: Fraunhofer, 50Hertz
       └─ Company career pages via public ATS feeds (Teamtailor, Personio, Recruitee,
          Greenhouse, Lever, Ashby, SmartRecruiters): ML6, Tibber, 1KOMMA5°, trawa, Enpal, ...
     → keep internship / working-student titles in reachable locations
     → merge duplicates across sources
     → drop anything already reported (data/seen.json)
     → score against the profile (config/search.yaml), flag Pflichtpraktikum, C1 German, 6+ months
     → write briefings/YYYY-MM-DD.md and data/runs/YYYY-MM-DD.json, commit them

Claude, daily ~07:40 Berlin (scheduled task in the "Berlin Internship Hunt" project)
  ├─ web search for roles that only exist on company websites; confirms each one, then feeds it
  │  through `python -m scout.add found.json` (same filters, dedup, scoring, briefing)
  └─ reads the latest run, writes for each strong match what the company does and why it fits
     (using profile.md), and posts the morning briefing in the project
```

## Files

| Path | What |
|---|---|
| `profile.md` | Who the candidate is and what he wants. Read by the morning briefing. |
| `config/search.yaml` | Search terms, sources, companies, keywords, flags, thresholds. Tune here. |
| `scout/` | The scraper and scorer. |
| `briefings/` | One Markdown briefing per day. |
| `data/seen.json` | Listings already reported (kept 150 days). |
| `data/runs/` | Full run output incl. descriptions, used for the summaries. |

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest -q
python -m scout --hours 336 --dry-run          # two-week look-back, don't touch seen.json
python -m scout --only Arbeitsagentur ML6       # only some sources
```

Manual run on GitHub: Actions → Daily internship scout → Run workflow (set `hours` to 336 for a two-week sweep).

## Adding listings by hand or from a web search

```bash
python -m scout.add found.json   # [{"title", "company", "url", "location", "description"}]
python -m scout.rescore 2026-12-11   # re-score a day after editing config/search.yaml
python scripts/probe_links.py URL    # list the links on a career page (also a GitHub workflow)
```

## Tuning

- Too much noise: raise `thresholds.top` / `worth_a_look`, or add terms to `off_target_title_terms`.
- Missing a company: add it under `companies` with its ATS (the URL of their job page usually tells you which:
  `*.jobs.personio.de`, `boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`,
  `*.recruitee.com`, `jobs.smartrecruiters.com/<slug>`, Teamtailor sites end in `/jobs/<id>-<slug>`).
- A source failing: the "Sources" table at the bottom of each briefing shows it.

## Caveats

- LinkedIn and Indeed don't allow scraping in their terms and rate-limit it. JobSpy uses their public guest pages;
  expect occasional empty results or blocks from GitHub's IPs. The other sources cover most of the same roles.
- Keyword scoring is a coarse first pass. The Claude step reads the descriptions and catches what it misses.
