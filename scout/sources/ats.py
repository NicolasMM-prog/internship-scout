"""Company career pages through the public feeds of their applicant tracking systems."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from ..models import Listing
from .common import get, iso_date, strip_html


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_teamtailor_rss(xml_text: str | bytes, company: str) -> list[Listing]:
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        fields: dict[str, str] = {}
        locations: list[str] = []
        for child in item:
            name = _local(child.tag)
            text = (child.text or "").strip()
            if name in ("locations", "location"):
                # tt:locations/tt:location/{tt:name, tt:city, tt:country}
                for sub in child.iter():
                    if _local(sub.tag) in ("city", "name", "country") and (sub.text or "").strip():
                        locations.append(sub.text.strip())
            elif name not in fields and text:
                fields[name] = text
        out.append(Listing(
            source=f"career page ({company})",
            title=fields.get("title", ""),
            company=company,
            location=", ".join(dict.fromkeys(locations)) or fields.get("remotestatus", ""),
            url=fields.get("link", ""),
            posted=iso_date(fields.get("pubdate")),
            description=strip_html(fields.get("description")),
        ))
    return out


def teamtailor(cfg: dict) -> list[Listing]:
    base = cfg["url"].rstrip("/")
    return parse_teamtailor_rss(get(f"{base}/jobs.rss?per_page=200").content, cfg["name"])


def parse_personio_xml(xml_text: str | bytes, company: str, slug: str, domain: str = "de") -> list[Listing]:
    root = ET.fromstring(xml_text)
    out = []
    for pos in root.iter("position"):
        get_t = lambda tag: (pos.findtext(tag) or "").strip()  # noqa: E731
        offices = [get_t("office")] + [(o.text or "").strip() for o in pos.findall("additionalOffices/office")]
        desc = "\n".join(
            f"{(jd.findtext('name') or '').strip()}\n{strip_html(jd.findtext('value'))}"
            for jd in pos.findall("jobDescriptions/jobDescription")
        )
        out.append(Listing(
            source=f"career page ({company})",
            title=get_t("name"),
            company=company,
            location=", ".join(o for o in offices if o),
            url=f"https://{slug}.jobs.personio.{domain}/job/{get_t('id')}",
            posted=iso_date(get_t("createdAt")),
            description=desc,
            job_type=get_t("employmentType"),
        ))
    return out


def personio(cfg: dict) -> list[Listing]:
    slug = cfg["slug"]
    last_err: Exception | None = None
    for domain in ("de", "com"):
        try:
            r = get(f"https://{slug}.jobs.personio.{domain}/xml?language=en")
            if b"<position" in r.content or b"workzag-jobs" in r.content:
                return parse_personio_xml(r.content, cfg["name"], slug, domain)
        except Exception as e:  # try the other domain
            last_err = e
    if last_err:
        raise last_err
    return []


def recruitee(cfg: dict) -> list[Listing]:
    data = get(f"https://{cfg['slug']}.recruitee.com/api/offers/").json()
    return [Listing(
        source=f"career page ({cfg['name']})",
        title=o.get("title", ""),
        company=cfg["name"],
        location=", ".join(filter(None, [o.get("city"), o.get("country"), "remote" if o.get("remote") else ""])),
        url=o.get("careers_url", ""),
        posted=iso_date(o.get("published_at") or o.get("created_at")),
        description=strip_html((o.get("description") or "") + "\n" + (o.get("requirements") or "")),
        job_type=o.get("employment_type_code", ""),
    ) for o in data.get("offers", [])]


def greenhouse(cfg: dict) -> list[Listing]:
    data = get(f"https://boards-api.greenhouse.io/v1/boards/{cfg['slug']}/jobs?content=true").json()
    return [Listing(
        source=f"career page ({cfg['name']})",
        title=j.get("title", ""),
        company=cfg["name"],
        location=(j.get("location") or {}).get("name", ""),
        url=j.get("absolute_url", ""),
        posted=iso_date(j.get("first_published") or j.get("updated_at")),
        description=strip_html(j.get("content")),
    ) for j in data.get("jobs", [])]


def _aliased(location: str, cfg: dict) -> str:
    """location_alias maps a vague feed location to one the filters understand,
    e.g. QuantCo posts Berlin-office roles as just "Europe"."""
    return (cfg.get("location_alias") or {}).get(location, location)


def lever(cfg: dict) -> list[Listing]:
    data = get(f"https://api.lever.co/v0/postings/{cfg['slug']}?mode=json").json()
    return [Listing(
        source=f"career page ({cfg['name']})",
        title=j.get("text", ""),
        company=cfg["name"],
        location=_aliased(", ".join((j.get("categories") or {}).get("allLocations")
                                    or [(j.get("categories") or {}).get("location", "")]), cfg),
        url=j.get("hostedUrl", ""),
        posted=iso_date(j.get("createdAt")),
        description=j.get("descriptionPlain", "") + "\n" + "\n".join(
            strip_html(x.get("content")) for x in j.get("lists", [])),
        job_type=(j.get("categories") or {}).get("commitment", ""),
    ) for j in data]


def ashby(cfg: dict) -> list[Listing]:
    data = get(f"https://api.ashbyhq.com/posting-api/job-board/{cfg['slug']}").json()
    return [Listing(
        source=f"career page ({cfg['name']})",
        title=j.get("title", ""),
        company=cfg["name"],
        location=", ".join(filter(None, [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]))
        + (", remote" if j.get("isRemote") else ""),
        url=j.get("jobUrl", ""),
        posted=iso_date(j.get("publishedAt")),
        description=j.get("descriptionPlain", ""),
        job_type=j.get("employmentType", ""),
    ) for j in data.get("jobs", [])]


def smartrecruiters(cfg: dict) -> list[Listing]:
    slug = cfg["slug"]
    out, offset = [], 0
    while True:
        data = get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}").json()
        for p in data.get("content", []):
            loc = p.get("location") or {}
            out.append(Listing(
                source=f"career page ({cfg['name']})",
                title=p.get("name", ""),
                company=cfg["name"],
                location=", ".join(filter(None, [loc.get("city"), loc.get("country"), "remote" if loc.get("remote") else ""])),
                url=f"https://jobs.smartrecruiters.com/{slug}/{p.get('id')}",
                posted=iso_date(p.get("releasedDate")),
                job_type=((p.get("typeOfEmployment") or {}).get("label") or ""),
            ))
        offset += 100
        if offset >= data.get("totalFound", 0) or offset > 1000:
            return out


FETCHERS = {
    "teamtailor": teamtailor,
    "personio": personio,
    "recruitee": recruitee,
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
}
