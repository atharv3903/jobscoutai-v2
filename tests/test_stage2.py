from datetime import UTC, datetime

import pytest

from jobscout import clean
from jobscout.config import RAW


@pytest.mark.parametrize("v,want", [("47 applicants", 47), ("Over 100 applicants", 100), ("1,204 applicants", 1204),
                                    (None, None), ("", None), ("Be an early applicant", None)])
def test_applicants(v, want):
    assert clean.parse_applicants(v) == want


@pytest.mark.parametrize("v,want", [("1,001-5,000 employees", (1001, 5000)), ("10,001+ employees", (10001, None)),
                                    ("11 employees", (11, 11)), (None, (None, None)), ("n/a", (None, None))])
def test_employee_count(v, want):
    assert clean.parse_employee_count(v) == want


@pytest.mark.parametrize("v,want", [("1,234,567 followers", 1234567), ("12K followers", 12000),
                                    ("1.5M followers", 1500000), (None, None)])
def test_followers(v, want):
    assert clean.parse_followers(v) == want


@pytest.mark.parametrize("v,want", [
    ("Bengaluru, Karnataka, India", ("Bengaluru", "Karnataka", "India")),
    ("Bengaluru, India", ("Bengaluru", None, "India")),
    ("Austin, Texas", ("Austin", "Texas", None)),
    ("India", (None, None, "India")),
    ("Greater Delhi Area", ("Greater Delhi Area", None, None)),
    (None, (None, None, None)),
])
def test_location(v, want):
    assert clean.split_location(v) == want


@pytest.mark.parametrize("v,want", [("Software Development", "Software Development"),
                                    ("IT Services and IT Consulting", "IT Services"),
                                    ("Computer and Network Security", "Computer / Cybersecurity"),
                                    ("Banking", "Financial Services"), ("Farming", "Other"), (None, "Unknown")])
def test_industry(v, want):
    assert clean.normalise_industry(v) == want


def test_title_normalisation():
    assert clean.normalise_title("senior  software engineer (Bangalore)") == "Senior Software Engineer"
    assert clean.normalise_title("  ") is None


def raw(i, title="Software Engineer", company="Acme", loc="Bengaluru, Karnataka, India", run="r1", **kw):
    d = {"_id": f"{run}:0:{i}", "run_id": run, "Designation": title, "Name": company, "Location": loc,
         "employment_type": "Full-time", "work_type": "Hybrid", "applicants": "40 applicants",
         "Industry": "Software Development", "Employee_count": "1,001-5,000 employees",
         "LinkedIn_Followers": "10K followers", "date": datetime(2025, 11, 1, tzinfo=UTC)}
    return d | kw


def test_same_job_in_three_cities_is_one_job_with_three_locations(db):
    db[RAW].insert_many([raw(0), raw(1, loc="Pune, Maharashtra, India"), raw(2, loc="Hyderabad, Telangana, India"),
                         raw(3, title="Data Scientist")])
    r = clean.build(db)
    assert (r["raw_listings"], r["jobs"], r["listings_merged"], r["multi_city_jobs"]) == (4, 2, 2, 1)
    j = db[clean.JOBS].find_one({"title": "Software Engineer"})
    assert j["location_count"] == 3 and j["multi_city"] and j["listing_count"] == 3


def test_same_listing_seen_in_two_runs_is_one_job(db):
    db[RAW].insert_many([raw(0, run="r1"), raw(0, run="r2", date=datetime(2025, 11, 8, tzinfo=UTC))])
    clean.build(db)
    j = db[clean.JOBS].find_one()
    assert db[clean.JOBS].count_documents({}) == 1
    assert j["listing_count"] == 2 and j["location_count"] == 1 and not j["multi_city"]
    assert j["first_seen"].day == 1 and j["last_seen"].day == 8


def test_different_companies_or_contract_types_stay_separate(db):
    db[RAW].insert_many([raw(0), raw(1, company="Globex"), raw(2, employment_type="Internship")])
    assert clean.build(db)["jobs"] == 3


def test_companies_are_unique_and_count_open_jobs(db):
    db[RAW].insert_many([raw(0), raw(1, title="Data Scientist"), raw(2, company="Globex")])
    clean.build(db)
    acme = db[clean.COMPANY].find_one({"name": "Acme"})
    assert db[clean.COMPANY].count_documents({}) == 2
    assert acme["open_jobs"] == 2 and acme["employee_min"] == 1001 and acme["followers"] == 10000


def test_rebuild_is_idempotent_and_drops_stale_documents(db):
    db[RAW].insert_many([raw(0), raw(1, title="Data Scientist")])
    clean.build(db)
    clean.build(db)
    assert db[clean.JOBS].count_documents({}) == 2
    db[RAW].delete_one({"Designation": "Data Scientist"})
    clean.build(db)
    assert db[clean.JOBS].count_documents({}) == 1  # removed only after the new build was written


def test_missing_fields_do_not_crash(db):
    db[RAW].insert_many([raw(0, applicants=None, Location=None, Industry=None, Employee_count=None)])
    r = clean.build(db)
    j = db[clean.JOBS].find_one()
    assert r["missing_applicants"] == 1 and j["locations"] == [] and j["industry"] == "Unknown"
