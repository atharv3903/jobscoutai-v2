"""Stage 2: raw listings -> clean `Company` and `Jobs` collections.

Field parsers are kept from v1 (`parse_employee_count`, `split_location`, work type and industry normalisation),
with fixes noted inline. What v2 changes:

* **Real multi-city deduplication.** v1's job id hashed (title, company, city, state, country, scrape time), so the
  same job posted in three cities, or seen in two scrape runs, became separate jobs. v2's key is
  (normalised title, company, employment type): one Jobs document per job, with a `locations` list.
* **No empty window.** v1 did delete_many({}) then insert_many: readers saw empty collections, and a crash between
  the two lost the serving data. v2 upserts every document tagged with a build id, then deletes only documents
  from older builds.
* **v1 crashed on its first line of real work:** it read column `Total_applicants`; the scraper writes `applicants`.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime

from pymongo import ReplaceOne
from pymongo.database import Database

from .config import RAW

COMPANY = "Company"
JOBS = "Jobs"
BUILDS = "pipeline_builds"

COUNTRIES = {"india", "united states", "united kingdom", "canada", "germany", "singapore", "australia",
             "netherlands", "france", "ireland", "united arab emirates", "japan"}


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip())


def stable_id(*parts) -> str:
    text = "|".join("" if _blank(p) else str(p).strip().lower() for p in parts)
    return hashlib.md5(text.encode()).hexdigest()  # an identifier, not security: md5 is fine here


# --- field parsers --------------------------------------------------------------------------------------


def parse_applicants(v) -> int | None:
    """'47 applicants' -> 47; 'Over 100 applicants' -> 100 (a lower bound); missing -> None (v1 used -1)."""
    if _blank(v):
        return None
    m = re.search(r"\d[\d,]*", str(v))
    return int(m.group().replace(",", "")) if m else None


def parse_employee_count(v) -> tuple[int | None, int | None]:
    """'1,001-5,000 employees' -> (1001, 5000); '10,001+ employees' -> (10001, None); '11 employees' -> (11, 11)."""
    if _blank(v):
        return None, None
    s = str(v).replace(",", "")
    nums = [int(n) for n in re.findall(r"\d+", s)]
    if not nums:
        return None, None
    if "+" in s:
        return nums[0], None
    if len(nums) >= 2:
        return nums[0], nums[1]
    return nums[0], nums[0]


def parse_followers(v) -> int | None:
    """'1,234,567 followers' -> 1234567; '12K followers' -> 12000 (v1 dropped the K/M suffix)."""
    if _blank(v):
        return None
    s = str(v).replace(",", "").strip().lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*([km]?)", s)
    if not m:
        return None
    n = float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2)]
    return int(n)


def split_location(v) -> tuple[str | None, str | None, str | None]:
    """'City, State, Country' -> (city, state, country).

    Two parts are ambiguous: 'Bengaluru, India' is (city, -, country), 'Austin, Texas' is (city, state, -).
    v1 always read two parts as (state, country). v2 checks the last part against known countries.
    One part: a country, or a city/region ('Bengaluru', 'Greater Delhi Area').
    """
    if _blank(v):
        return None, None, None
    parts = [p.strip() for p in str(v).split(",") if p.strip()]
    if len(parts) >= 3:
        return parts[0], parts[1], parts[-1]
    if len(parts) == 2:
        if parts[1].lower() in COUNTRIES:
            return parts[0], None, parts[1]
        return parts[0], parts[1], None
    p = parts[0]
    return (None, None, p) if p.lower() in COUNTRIES else (p, None, None)


def normalise_work_type(v) -> str:
    if _blank(v):
        return "Unknown"
    s = str(v).lower()
    if "remote" in s:
        return "Remote"
    if "hybrid" in s:
        return "Hybrid"
    if "on-site" in s or "onsite" in s or "on site" in s:
        return "On-site"
    return "Unknown"


INDUSTRY_RULES = (  # first match wins; kept from v1 and ordered so specific rules come first
    (("software",), "Software Development"),
    (("it services", "consulting", "information technology"), "IT Services"),
    (("semiconductor", "electronics"), "Semiconductor / Hardware"),
    (("computer", "security"), "Computer / Cybersecurity"),
    (("internet", "publishing", "media"), "Internet / Media"),
    (("financial", "bank", "fintech"), "Financial Services"),
    (("insurance",), "Insurance"),
    (("education", "e-learning"), "Education"),
    (("human resources", "recruit", "staffing"), "HR / Staffing"),
    (("health", "hospital", "pharma", "biotech"), "Healthcare"),
    (("manufactur",), "Manufacturing"),
    (("logistics", "transport"), "Transportation"),
    (("energy", "oil", "gas"), "Energy"),
)


def normalise_industry(v) -> str:
    if _blank(v):
        return "Unknown"
    s = str(v).lower()
    for keys, label in INDUSTRY_RULES:
        if any(k in s for k in keys):
            return label
    return "Other"


def normalise_title(v) -> str | None:
    """Collapse whitespace, drop trailing location/referral noise in brackets, title-case.

    'senior  software engineer (Bangalore)' -> 'Senior Software Engineer'
    """
    if _blank(v):
        return None
    s = re.sub(r"\s*[\(\[][^)\]]*[\)\]]\s*$", "", str(v))
    s = re.sub(r"\s+", " ", s).strip()
    return s.title() if s else None


def normalise_company(v) -> str | None:
    if _blank(v):
        return None
    return re.sub(r"\s+", " ", str(v)).strip()


# --- build ----------------------------------------------------------------------------------------------


def clean_listing(raw: dict) -> dict:
    city, state, country = split_location(raw.get("Location"))
    emp_min, emp_max = parse_employee_count(raw.get("Employee_count"))
    company = normalise_company(raw.get("Name"))
    title = normalise_title(raw.get("Designation"))
    et = raw.get("employment_type") or "Unknown"
    return {
        "raw_id": raw.get("_id"),
        "title": title,
        "company": company,
        "company_id": stable_id(company),
        "job_key": stable_id(title, company, et),  # no location, no timestamp: that is the dedup
        "employment_type": et,
        "work_type": normalise_work_type(raw.get("work_type")),
        "location": {"city": city, "state": state, "country": country},
        "applicants": parse_applicants(raw.get("applicants")),
        "industry": normalise_industry(raw.get("Industry")),
        "industry_raw": raw.get("Industry"),
        "employee_min": emp_min,
        "employee_max": emp_max,
        "followers": parse_followers(raw.get("LinkedIn_Followers")),
        "seen_at": raw.get("date"),
    }


def _merge_jobs(listings: list[dict]) -> dict[str, dict]:
    jobs: dict[str, dict] = {}
    for x in listings:
        j = jobs.get(x["job_key"])
        if j is None:
            j = jobs[x["job_key"]] = {
                "_id": x["job_key"], "title": x["title"], "company": x["company"], "company_id": x["company_id"],
                "employment_type": x["employment_type"], "work_types": [], "locations": [], "industry": x["industry"],
                "applicants_max": None, "listing_count": 0, "first_seen": x["seen_at"], "last_seen": x["seen_at"],
                "raw_ids": [],
            }
        j["listing_count"] += 1
        j["raw_ids"].append(x["raw_id"])
        if x["location"] not in j["locations"] and any(x["location"].values()):
            j["locations"].append(x["location"])
        if x["work_type"] not in j["work_types"]:
            j["work_types"].append(x["work_type"])
        if x["applicants"] is not None:
            j["applicants_max"] = max(j["applicants_max"] or 0, x["applicants"])
        if x["seen_at"] is not None:
            j["first_seen"] = min(filter(None, (j["first_seen"], x["seen_at"])))
            j["last_seen"] = max(filter(None, (j["last_seen"], x["seen_at"])))
    for j in jobs.values():
        j["location_count"] = len(j["locations"])
        j["multi_city"] = len({loc["city"] for loc in j["locations"] if loc["city"]}) > 1
    return jobs


def _merge_companies(listings: list[dict]) -> dict[str, dict]:
    comps: dict[str, dict] = {}
    for x in listings:
        if x["company"] is None:
            continue
        c = comps.setdefault(x["company_id"], {"_id": x["company_id"], "name": x["company"], "industry": "Unknown",
                                               "employee_min": None, "employee_max": None, "followers": None,
                                               "job_keys": set()})
        c["job_keys"].add(x["job_key"])
        if c["industry"] == "Unknown":
            c["industry"] = x["industry"]
        for k in ("employee_min", "employee_max", "followers"):  # latest non-missing value wins
            if x[k] is not None:
                c[k] = x[k]
    for c in comps.values():
        c["open_jobs"] = len(c.pop("job_keys"))
    return comps


def build(db: Database) -> dict:
    """Rebuild Company and Jobs from all raw listings. Safe to run repeatedly; readers never see empty data."""
    raw = list(db[RAW].find({}))
    listings = [clean_listing(r) for r in raw]
    jobs = _merge_jobs(listings)
    comps = _merge_companies(listings)
    build_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]

    for coll, docs in ((JOBS, jobs), (COMPANY, comps)):
        ops = [ReplaceOne({"_id": k}, d | {"build_id": build_id}, upsert=True) for k, d in docs.items()]
        if ops:
            db[coll].bulk_write(ops, ordered=False)
        db[coll].delete_many({"build_id": {"$ne": build_id}})  # stale documents only, after the new ones exist
    db[JOBS].create_index("company_id")
    db[JOBS].create_index("title")

    report = {
        "_id": build_id,
        "raw_listings": len(raw),
        "jobs": len(jobs),
        "companies": len(comps),
        "listings_merged": len(raw) - len(jobs),
        "multi_city_jobs": sum(j["multi_city"] for j in jobs.values()),
        "missing_title": sum(x["title"] is None for x in listings),
        "missing_company": sum(x["company"] is None for x in listings),
        "missing_applicants": sum(x["applicants"] is None for x in listings),
        "finished_at": datetime.now(UTC),
    }
    db[BUILDS].insert_one(report)
    return report
