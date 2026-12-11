"""Print the links on a page, to find job-list URLs and link patterns for config/search.yaml career_pages.

    python scripts/probe_links.py URL [URL ...]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scout.sources.common import get  # noqa: E402
from scout.sources.html_links import _Links  # noqa: E402

for url in " ".join(sys.argv[1:]).split():
    print(f"===== {url}")
    try:
        r = get(url)
    except Exception as e:
        print("ERROR", e)
        continue
    print("status", r.status_code, "final url", r.url, "bytes", len(r.text))
    if "<html" not in r.text[:2000].lower():
        print(r.text[:2500])
        continue
    p = _Links()
    p.feed(r.text)
    for href, text in p.links[:300]:
        print(f"{text[:80]!r:84} {href[:160]}")
