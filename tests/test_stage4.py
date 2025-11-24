"""End to end: scraper (fake browser) -> raw -> clean -> insights -> API, the way the system runs for real."""

import json
from pathlib import Path

from conftest import FakeDriver, listing
from jobscout import cli
from jobscout import scraper as sc
from jobscout.api import create_app
from jobscout.raw_store import RawStore

URL = "https://www.linkedin.com/jobs/search/?currentJobId=1"
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def test_end_to_end_scrape_clean_insights_serve(db):
    cities = ["Bengaluru, Karnataka, India", "Pune, Maharashtra, India"]
    # 9 distinct (title, company) jobs, each posted several times across two cities
    pages = {f"{URL}&start={s}": [listing(s + i, Designation=f"Engineer {(s + i) % 9}", Name=f"Co {(s + i) % 9}",
                                          Location=cities[i % 2]) for i in range(25)] for s in (0, 25)}
    r = sc.LinkedInScraper(FakeDriver(pages), RawStore(db), sleep=lambda _: None).run(URL, pages=2, run_id="r1")
    assert r["written"] == 50

    out = cli.run("pipeline", db)
    assert out["clean"]["raw_listings"] == 50
    assert out["clean"]["jobs"] == 9 and out["clean"]["listings_merged"] == 41  # multi-city listings merged
    assert out["clean"]["multi_city_jobs"] == 9
    assert out["insights"]["insights"] == 18

    c = create_app(db).test_client()
    assert c.get("/jobs?limit=1").json["total"] == out["clean"]["jobs"]
    assert c.get("/insights").json["count"] == 18
    city = c.get("/insights/jobs_by_city").json["data"]
    assert set(city) == {"Bengaluru", "Pune"}

    s = cli.run("stats", db)
    assert s["DailyData"] == 50 and s["Insights"] == 1 and s["last_build"]["raw_listings"] == 50


def test_dashboard_lists_exactly_the_18_registered_insights():
    from jobscout.insights import REGISTRY

    src = (FRONTEND / "src" / "App.jsx").read_text()
    names = {line.split("/insights/")[1].split('"')[0] for line in src.splitlines() if 'endpoint: "/insights/' in line}
    assert names == set(REGISTRY)


def test_dashboard_uses_the_v2_api_contract():
    src = (FRONTEND / "src" / "App.jsx").read_text()
    assert "localhost:5000" not in src  # base URL from VITE_BACKEND_API_URL only
    assert "/companies/all" not in src and "/jobs/all" not in src  # no unbounded downloads
    assert "question: Prompt" in src and "data.answer" in src
    assert "marked" in json.loads((FRONTEND / "package.json").read_text())["dependencies"]
