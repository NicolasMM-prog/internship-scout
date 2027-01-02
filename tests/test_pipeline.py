import json
from datetime import date
from pathlib import Path

import yaml

from scout.models import Listing
from scout.scoring import Scorer
from scout.sources import arbeitsagentur, ats, html_links, jobspy_source, rss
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


def test_benefit_boilerplate_is_not_energy_context():
    s = Scorer(CFG)
    boiler = "Flexible Arbeitszeiten und Flexibilität, wir leben Nachhaltigkeit und Sustainability."
    bank = s.score(Listing("x", "Praktikum Risk & Regulation Banken", "Foo", "Berlin", description=boiler))
    power = s.score(Listing("x", "Praktikum Regulation", "Foo", "Berlin",
                            description="Strommarkt, Stromnetz und erneuerbare Energien."))
    assert not any("energy business" in r for r in bank.reasons)
    assert any("energy business" in r for r in power.reasons)


def test_long_identical_titles_merge_across_company_spellings():
    a = Listing("Linkedin", "Pflichtpraktikum im Bereich KI und Semantische Technologien", "Fraunhofer IPK", "Berlin", "https://li/9")
    b = Listing("Indeed", "Pflichtpraktikum im Bereich KI und Semantische Technologien", "Produktionsanlagen und Konstruktionstechnik", "Berlin", "https://in/9")
    c = Listing("Linkedin", "Working Student Data Science", "A", "Berlin", "https://li/10")
    d = Listing("Indeed", "Working Student Data Science", "B", "Berlin", "https://in/10")
    merged = merge_duplicates([a, b, c, d])
    assert len(merged) == 3
    assert [m.company for m in merged if "Semantische" in m.title] == ["Fraunhofer IPK"]


def test_remote_abroad_is_dropped():
    s = Scorer(CFG)
    assert not s.keep(Listing("x", "ML Engineer Intern", "Doctolib", "Paris, remote"))[0]
    assert s.keep(Listing("x", "ML Engineer Intern", "Foo", "Remote"))[0]
    assert s.keep(Listing("x", "ML Engineer Intern", "Foo", "Remote, Hamburg, Berlin"))[0]
    assert s.keep(Listing("x", "ML Engineer Intern", "ML6", "Amsterdam, remote"))[0]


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


def test_html_links_parse_and_filter():
    from scout.sources import html_links
    html = """<html><a href="/about">About Fraunhofer institutes</a>
    <a href="/job/Berlin-Praktikum-KI-Energiesysteme/123/">Praktikum KI in Energiesystemen (m/w/d)</a>
    <a href="https://jobs.fraunhofer.de/job/Berlin-Werkstudent/456/">Werkstudent*in Machine Learning</a></html>"""
    ls = html_links.parse(html, "https://jobs.fraunhofer.de/search/", "Fraunhofer", "career page (Fraunhofer)",
                          "Berlin", "/job/")
    assert [l.url for l in ls] == ["https://jobs.fraunhofer.de/job/Berlin-Praktikum-KI-Energiesysteme/123/",
                                   "https://jobs.fraunhofer.de/job/Berlin-Werkstudent/456/"]
    s = Scorer(CFG)
    assert all(s.keep(l)[0] for l in ls)


def test_html_links_title_cut():
    html = '<a href="/job/2923829">Visiting Analyst (March 2027 and onwards)BerlinFull-timeIntern / Student</a>'
    out = html_links.parse(html, "https://x.jobs.personio.com/", "Merantix Capital", "career page", "Berlin",
                           r"/job/\d+", r"(Berlin|Munich|München|Hamburg|Remote)(Full-time|Part-time|,).*$")
    assert out[0].title == "Visiting Analyst (March 2027 and onwards)"


def test_add_web_search_results(tmp_path):
    import shutil
    from scout import add
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "search.yaml", tmp_path / "config" / "search.yaml")
    found = [
        {"title": "AI Engineering Intern (m/w/d)", "company": "Example Energy AI", "url": "https://ex.com/jobs/1",
         "location": "Berlin", "description": "Build LLM agents for energy trading with Python."},
        {"title": "Senior Data Scientist", "company": "X", "url": "https://ex.com/jobs/2", "location": "Berlin"},
        {"title": "Praktikum Data Science", "company": "Y", "url": "https://ex.com/jobs/3", "location": "Munich"},
        {"title": "Energy Trading Intern", "company": "Old Co", "url": "https://ex.com/jobs/4", "location": "Berlin",
         "description": "Power trading with Python and machine learning.", "posted": "2026-02-09"},
        {"title": "ML Intern", "company": "JS Co", "url": "https://ex.com/jobs/5", "location": "Berlin",
         "description": "Machine learning with PyTorch."},
    ]
    f = tmp_path / "found.json"
    f.write_text(json.dumps(found))
    # Step 1 (Claude's container): only queued, nothing reported yet.
    assert add.main(str(f), tmp_path) == {"queued": 3, "skipped": 2}
    assert add.main(str(f), tmp_path)["queued"] == 0                      # already queued
    assert not (tmp_path / "briefings").exists()
    # Step 2 (GitHub Actions): links are checked; the closed one is dropped, the unreadable one is demoted.
    fake = {"https://ex.com/jobs/1": ("live", "ok"), "https://ex.com/jobs/4": ("dead", "page says: 'expired'"),
            "https://ex.com/jobs/5": ("unverified", "JavaScript page")}
    res = add.process_pending(tmp_path, check=lambda url, title: fake[url])
    assert res == {"added": 2, "skipped": 0, "dead": 1}
    run = json.loads(next((tmp_path / "data" / "runs").glob("*.json")).read_text())
    by_title = {d["title"]: d for d in run["new"]}
    assert "Energy Trading Intern" not in by_title
    assert by_title["ML Intern"]["tier"] != "top" and add.UNVERIFIED_FLAG in by_title["ML Intern"]["flags"]
    md = next((tmp_path / "briefings").glob("*.md")).read_text()
    assert "AI Engineering Intern" in md and "Web search (Claude)" in md
    assert json.loads((tmp_path / "data" / "pending.json").read_text()) == []
    # A closed link is never queued again; a reported one counts as already reported.
    assert add.main(str(f), tmp_path) == {"queued": 0, "skipped": 5}


def test_liveness_page_checks(monkeypatch):
    from scout import liveness

    class R:
        def __init__(self, status, text, url):
            self.status_code, self.text, self.url, self.content = status, text, url, text.encode()

    pages = {
        "https://a.com/job/12345": R(200, "<h1>Energy Trading Intern</h1>" + "x " * 400, "https://a.com/job/12345"),
        "https://b.com/job/23456": R(200, "<p>This job is no longer accepting applications</p>", "https://b.com/job/23456"),
        "https://c.com/job/34567": R(200, "<h1>Search jobs</h1>" + "y " * 400, "https://c.com/search"),
        "https://d.com/job/45678": R(404, "", "https://d.com/job/45678"),
        "https://e.com/job/56789": R(200, "<div id=root></div>", "https://e.com/job/56789"),
        "https://f.com/job/67890": R(403, "", "https://f.com/job/67890"),
    }
    monkeypatch.setattr(liveness, "_fetch", lambda url: pages[url])
    assert liveness.check("https://a.com/job/12345", "Energy Trading Intern (m/w/d)")[0] == "live"
    assert liveness.check("https://b.com/job/23456", "X")[0] == "dead"
    assert liveness.check("https://c.com/job/34567", "Energy Trading Intern")[0] == "dead"
    assert liveness.check("https://d.com/job/45678", "X")[0] == "dead"
    assert liveness.check("https://e.com/job/56789", "Energy Trading Intern")[0] == "unverified"
    assert liveness.check("https://f.com/job/67890", "X")[0] == "unverified"


def test_liveness_personio_feed(monkeypatch):
    from scout import liveness

    class R:
        status_code, url, text = 200, "", ""
        content = b"<workzag-jobs><position><id>111</id></position></workzag-jobs>"
    monkeypatch.setattr(liveness, "_fetch", lambda url: R())
    assert liveness.check("https://acme.jobs.personio.de/job/111", "X")[0] == "live"
    assert liveness.check("https://acme.jobs.personio.de/job/222", "X")[0] == "dead"


def test_atom_feed():
    xml = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry>
    <link rel="alternate" href="https://stellenticket.tu-berlin.de/en/job-offers/209302"/>
    <title>Werkstudent:in (m/w/d) – Strategie &amp; Politik</title><published>2026-12-11T10:00:00+01:00</published>
    <summary type="html">&lt;p&gt;Energiepolitik&lt;/p&gt;</summary><author><name></name></author></entry></feed>"""
    l = rss.parse_atom(xml.encode(), "TU Berlin Stellenticket")[0]
    assert l.url.endswith("209302") and l.posted == "2026-12-11" and "Strategie" in l.title
    assert Scorer(CFG).keep(l)[0]


def test_sitemap_parse_keeps_recent_berlin_student_jobs():
    from datetime import datetime, timezone
    from scout.sources import sitemap
    xml = """<urlset>
  <url><loc>https://careers.vattenfall.com/global/job/working-student-data-engineer-f-m-d-in-berlin-jid-52691</loc><lastmod>2026-12-20T10:00:00Z</lastmod></url>
  <url><loc>https://careers.vattenfall.com/global/job/working-student-it-in-berlin-jid-40000</loc><lastmod>2026-03-01T10:00:00Z</lastmod></url>
  <url><loc>https://careers.vattenfall.com/global/job/working-student-analysis-f-m-d-in-hamburg-jid-52249</loc><lastmod>2026-12-20T10:00:00Z</lastmod></url>
  <url><loc>https://careers.vattenfall.com/global/job/senior-sap-architect-in-berlin-jid-48397</loc><lastmod>2026-12-21T10:00:00Z</lastmod></url>
</urlset>"""
    cfg = {"name": "Vattenfall", "url_pattern": r"-in-berlin-jid-\d+", "location": "Berlin"}
    out = sitemap.parse(xml, cfg, now=datetime(2026, 12, 27, tzinfo=timezone.utc))
    assert [l.title for l in out] == ["Working Student Data Engineer"]
    assert out[0].posted == "2026-12-20" and out[0].company == "Vattenfall"


def test_lever_location_alias(monkeypatch):
    from scout.sources import ats

    class R:
        def json(self):
            return [{"text": "AI Engineering Intern", "categories": {"allLocations": ["Europe"]},
                     "hostedUrl": "https://jobs.lever.co/x/1", "createdAt": 1767225600000, "descriptionPlain": "", "lists": []}]
    monkeypatch.setattr(ats, "get", lambda url: R())
    out = ats.lever({"name": "QuantCo", "slug": "x", "location_alias": {"Europe": "Europe (Berlin office)"}})
    assert out[0].location == "Europe (Berlin office)"
