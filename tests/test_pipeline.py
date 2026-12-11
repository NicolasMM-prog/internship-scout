import json
from datetime import date
from pathlib import Path

import yaml

from scout.models import Listing
from scout.scoring import Scorer
from scout.sources import arbeitsagentur, ats, jobspy_source, rss
from scout.store import SeenStore, merge_duplicates

ROOT = Path(__file__).resolve().parent.parent
FX = Path(__file__).parent / "fixtures"
CFG = yaml.safe_load((ROOT / "config" / "search.yaml").read_text())


def test_teamtailor_parse_and_ml6_location_exception():
    ls = ats.parse_teamtailor_rss((FX / "teamtailor.rss").read_text(), "ML6")
    assert len(ls) == 2
    assert "Ghent" in ls[0].location and ls[0].posted == "2026-12-07"
    s = Scorer(CFG)
    assert s.keep(ls[0])[0]               # Ghent allowed for ML6
    assert not s.keep(ls[1])[0]           # senior, not an internship
    scored = s.score(ls[0])
    assert scored.tier == "top", scored


def test_personio_parse_and_flags():
    ls = ats.parse_personio_xml((FX / "personio.xml").read_text(), "1KOMMA5°", "1komma5grad")
    assert ls[0].url == "https://1komma5grad.jobs.personio.de/job/2247969"
    assert "Hamburg" in ls[0].location
    s = Scorer(CFG)
    assert s.keep(ls[0])[0]
    assert not s.keep(ls[1])[0]  # Munich
    sc = s.score(ls[0])
    assert any("Pflichtpraktikum" in f for f in sc.flags)
    assert "priority company" in sc.reasons


def test_arbeitsagentur_parse():
    ls = arbeitsagentur.parse(json.loads((FX / "ba.json").read_text()))
    assert ls[0].url.endswith("10000-1234-S") and ls[0].location.startswith("Berlin")
    sc = Scorer(CFG).score(ls[0])
    assert "energy x AI crossover" in sc.reasons


def test_rss_title_split():
    xml = """<rss><channel><item><title>Data Science Intern // Tibber</title><link>https://x/1</link>
    <pubDate>Wed, 09 Dec 2026 10:00:00 +0000</pubDate><description>python</description></item></channel></rss>"""
    l = rss.parse(xml, "Berlin Startup Jobs")[0]
    assert (l.title, l.company) == ("Data Science Intern", "Tibber")


def test_off_target_penalty_and_internal_not_intern():
    s = Scorer(CFG)
    assert not s.keep(Listing("x", "Internal Audit Manager", "Foo", "Berlin"))[0]
    sales = s.score(Listing("x", "Sales Intern Solar", "Foo", "Berlin"))
    data = s.score(Listing("x", "Data Science Intern Solar", "Foo", "Berlin"))
    assert data.score > sales.score


def test_dedup_and_seen_store(tmp_path):
    a = Listing("Linkedin", "Working Student Data Science (m/w/d)", "Tibber GmbH", "Berlin", "https://li/1")
    b = Listing("career page (Tibber)", "Working Student Data Science (f/m/d)", "Tibber", "Berlin", "https://tt/1",
                description="long description")
    merged = merge_duplicates([a, b])
    assert len(merged) == 1 and merged[0].url == "https://tt/1" and len(merged[0].sources) == 2
    store = SeenStore(tmp_path / "seen.json")
    assert store.is_new(merged[0])
    store.add(merged[0], "2026-12-11")
    store.save(date(2026, 12, 11))
    store2 = SeenStore(tmp_path / "seen.json")
    assert not store2.is_new(a)


def test_jobspy_rows_handle_nan():
    import math
    rows = [{"site": "linkedin", "title": "AI Intern", "company": "X", "location": "Berlin, Germany",
             "job_url": "https://l/1", "job_url_direct": math.nan, "date_posted": None, "description": math.nan}]
    l = jobspy_source.rows_to_listings(rows)[0]
    assert l.url == "https://l/1" and l.description == "" and l.source == "Linkedin"
