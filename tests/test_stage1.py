import pytest

from conftest import FakeDriver, listing
from jobscout import scraper as sc
from jobscout.config import RAW, RUNS
from jobscout.raw_store import RawStore
from jobscout.schema import RAW_FIELDS

URL = "https://www.linkedin.com/jobs/search/?currentJobId=1"


def no_sleep(_):
    pass


@pytest.mark.parametrize("chips,want", [
    (["Full-time", "Hybrid"], ("Full-time", "Hybrid")),
    (["Remote", "Internship"], ("Internship", "Remote")),
    (["On-site"], (None, "On-site")),
    (["Matches your profile", None, ""], (None, None)),
    ([], (None, None)),
])
def test_chips_are_classified(chips, want):
    assert sc.classify_chips(chips) == want


def test_scraper_reads_every_field_of_every_card(db):
    pages = {f"{URL}&start=0": [listing(i) for i in range(1, 26)],
             f"{URL}&start=25": [listing(i) for i in range(26, 31)]}
    s = sc.LinkedInScraper(FakeDriver(pages), RawStore(db), sleep=no_sleep)
    r = s.run(URL, pages=2, run_id="r1")
    assert r == {"run_id": "r1", "written": 30, "cards_missing": 20}  # page 2 has only 5 of 25 cards
    doc = db[RAW].find_one({"_id": "r1:0:0"})
    assert doc["Designation"] == "Software Engineer 1"
    assert doc["employment_type"] == "Full-time" and doc["work_type"] == "Hybrid"
    assert doc["applicants"] == "11 applicants"
    assert set(RAW_FIELDS) <= set(doc)
    assert db[RUNS].find_one({"_id": "r1"})["listings"] == 30


def test_alternate_layout_root_div_is_handled(db):
    pages = {f"{URL}&start=0": [listing(1)]}
    s = sc.LinkedInScraper(FakeDriver(pages, root_div=5), RawStore(db), sleep=no_sleep)
    s.run(URL, pages=1, run_id="r1")
    assert db[RAW].find_one()["Name"] == "Company 1"


def test_missing_fields_become_none_not_crashes(db):
    pages = {f"{URL}&start=0": [listing(1, applicants=None, Industry=None, chips=[])]}
    sc.LinkedInScraper(FakeDriver(pages), RawStore(db), sleep=no_sleep).run(URL, pages=1, run_id="r1")
    d = db[RAW].find_one()
    assert d["applicants"] is None and d["Industry"] is None and d["work_type"] is None


def test_resumed_run_skips_finished_pages_and_never_duplicates(db):
    pages = {f"{URL}&start={s}": [listing(s + i) for i in range(1, 26)] for s in (0, 25, 50)}
    store = RawStore(db)
    store.start_run("r1", URL, 3)
    store.save_page("r1", 0, [listing(1)] * 25)  # page 0 was finished before a crash
    drv = FakeDriver(pages)
    sc.LinkedInScraper(drv, store, sleep=no_sleep).run(URL, pages=3, run_id="r1")
    assert drv.visited == [f"{URL}&start=25", f"{URL}&start=50"]
    assert db[RAW].count_documents({}) == 75


def test_rewriting_a_page_is_idempotent(db):
    store = RawStore(db)
    store.start_run("r1", URL, 1)
    store.save_page("r1", 0, [listing(i) for i in range(5)])
    store.save_page("r1", 0, [listing(i) for i in range(5)])
    assert db[RAW].count_documents({}) == 5
    assert store.pages_done("r1") == {0}


def test_raw_stats_count_missing_values(db):
    store = RawStore(db)
    store.start_run("r1", URL, 1)
    store.save_page("r1", 0, [listing(1), listing(2, Industry=None)])
    s = store.stats()
    assert s["listings"] == 2 and s["runs"] == 1 and s["missing_by_field"]["Industry"] == 1


def test_no_bot_detection_evasion_in_the_scraper():
    import inspect

    src = inspect.getsource(sc)
    assert "addScriptToEvaluateOnNewDocument" not in src
    assert "excludeSwitches" not in src
