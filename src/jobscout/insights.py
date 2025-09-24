"""Stage 3: the analytics engine. Exactly 18 named insights, computed from the clean Jobs and Company collections.

v1's generate_insights.py defined 19 keys and could not run (it used an undefined `db` and read a
`Cleaned_Data` collection nothing wrote). v2 keeps 18 of the ideas (v1's `hiring_consistency_score` is dropped:
it needs months of daily scrapes) and fixes their definitions:

* seniority and skills use word boundaries ("sr" no longer matches inside other words);
* "prestige" and "flex" were unnormalised products dominated by company size; now they are documented ratios;
* "fastest growing" required no minimum base (0 -> 2 counted as top growth); now it needs >= MIN_BASE jobs.

Each insight is a function of (jobs, companies) DataFrames returning plain JSON. The registry is the single
source of truth: the API lists it, the dashboard reads it, a test asserts there are exactly 18.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from pymongo.database import Database

from .clean import COMPANY, JOBS

INSIGHTS = "Insights"
TOP = 10
MIN_BASE = 3  # minimum jobs for a role/industry to be ranked by a ratio

SENIORITY = (  # first match wins
    ("Intern", r"\bintern(ship)?\b|\btrainee\b"),
    ("Junior", r"\bjunior\b|\bjr\.?\b|\bassociate\b|\bentry\b|\bgraduate\b"),
    ("Lead / Principal", r"\blead\b|\bprincipal\b|\bstaff\b|\barchitect\b"),
    ("Manager", r"\bmanager\b|\bhead\b|\bdirector\b|\bvp\b"),
    ("Senior", r"\bsenior\b|\bsr\.?\b"),
)
SKILLS = {
    "Python": r"\bpython\b", "Java": r"\bjava\b(?!script)", "JavaScript": r"\bjavascript\b|\bjs\b",
    "React": r"\breact\b", "Node.js": r"\bnode(\.js)?\b", "SQL": r"\bsql\b", "AWS": r"\baws\b",
    "Cloud": r"\bcloud\b", "Docker": r"\bdocker\b", "Kubernetes": r"\bkubernetes\b|\bk8s\b",
    "C++": r"c\+\+", "C#": r"c#|\.net\b", "Machine Learning": r"\bmachine learning\b|\bml\b",
    "AI": r"\bai\b|\bartificial intelligence\b|\bgenai\b", "Data": r"\bdata\b", "DevOps": r"\bdevops\b",
}


def seniority(title: str | None) -> str:
    t = (title or "").lower()
    for label, pat in SENIORITY:
        if re.search(pat, t):
            return label
    return "Mid-Level"


def skills(title: str | None) -> list[str]:
    t = (title or "").lower()
    return [s for s, pat in SKILLS.items() if re.search(pat, t)]


def _counts(s: pd.Series, n: int | None = TOP) -> dict:
    vc = s.dropna().value_counts()
    return {str(k): int(v) for k, v in (vc.head(n) if n else vc).items()}


def _matrix(df: pd.DataFrame, rows: str, cols: str) -> dict:
    t = pd.crosstab(df[rows], df[cols])
    return {str(r): {str(c): int(v) for c, v in t.loc[r].items()} for r in t.index}


def _per_city(jobs: pd.DataFrame) -> pd.DataFrame:
    """One row per (job, distinct city) so a multi-city job counts once in each of its cities."""
    rows = [{"job": j, "title": t, "company_id": c, "city": loc.get("city"), "state": loc.get("state")}
            for j, t, c, locs in zip(jobs["_id"], jobs["title"], jobs["company_id"], jobs["locations"], strict=True)
            for loc in locs]
    return pd.DataFrame(rows, columns=["job", "title", "company_id", "city", "state"]).drop_duplicates(["job", "city"])


# --- the 18 insights ---------------------------------------------------------------------------------------


def industry_heatmap(j, c):
    return _counts(j["industry"], None)


def top_hiring_companies(j, c):
    return _counts(j["company"])


def competition(j, c):
    a = j["applicants_max"].dropna()
    if a.empty:
        return {"jobs_with_count": 0}
    med = float(a.median())
    roles = j.dropna(subset=["applicants_max"]).groupby("title")["applicants_max"].median()
    roles = roles[j.groupby("title").size().reindex(roles.index) >= 1]
    return {"jobs_with_count": int(len(a)), "mean_applicants": round(float(a.mean()), 1), "median_applicants": med,
            "most_contested_roles": {k: float(v) for k, v in roles.sort_values(ascending=False).head(TOP).items()},
            "least_contested_roles": {k: float(v) for k, v in roles.sort_values().head(TOP).items()}}


def jobs_by_city(j, c):
    return _counts(_per_city(j)["city"], 20)


def jobs_by_state(j, c):
    return _counts(_per_city(j)["state"], 20)


def seniority_breakdown(j, c):
    return _counts(j["title"].map(seniority), None)


def skill_frequency(j, c):
    return _counts(j["title"].map(skills).explode(), None)


def work_type_distribution(j, c):
    return _counts(j["work_type"], None)


def prestigious_companies(j, c):
    """Prestige = mean of the company's percentile rank in followers and in size (0-100). Documented, bounded."""
    c = c.dropna(subset=["followers"]).copy()
    if c.empty:
        return []
    size = c["employee_max"].fillna(c["employee_min"])
    c["prestige"] = 100 * (c["followers"].rank(pct=True) + size.rank(pct=True).fillna(0.5)) / 2
    top = c.sort_values("prestige", ascending=False).head(TOP)
    return [{"company": n, "prestige": round(float(p), 1), "followers": int(f)}
            for n, p, f in zip(top["name"], top["prestige"], top["followers"], strict=True)]


def flex_index_top_roles(j, c):
    """Flex index of a role = share of its jobs offered Remote or Hybrid (roles with >= MIN_BASE jobs)."""
    g = j.assign(flex=j["work_type"].isin(["Remote", "Hybrid"])).groupby("title")["flex"].agg(["mean", "size"])
    g = g[g["size"] >= MIN_BASE].sort_values(["mean", "size"], ascending=False).head(TOP)
    return {t: {"flex_share": round(float(m), 3), "jobs": int(n)} for t, m, n in zip(g.index, g["mean"], g["size"],
                                                                                    strict=True)}


def fastest_growing_roles(j, c):
    """Relative growth in jobs first seen in the latest week vs the earliest week (roles with >= MIN_BASE jobs).

    Needs scrapes from at least two different weeks; otherwise returns an explanation instead of a ranking.
    """
    week = pd.to_datetime(j["first_seen"], utc=True).dt.tz_localize(None).dt.to_period("W")  # weeks in UTC
    if week.nunique() < 2:
        return {"note": "needs scrape runs from at least two different weeks"}
    first, last = week.min(), week.max()
    a = j[week == first].groupby("title").size()
    b = j[week == last].groupby("title").size()
    t = pd.concat([a, b], axis=1, keys=["first", "last"]).fillna(0)
    t = t[t["first"] >= MIN_BASE]
    t["growth"] = (t["last"] - t["first"]) / t["first"]
    t = t.sort_values("growth", ascending=False).head(TOP)
    return {r: {"growth": round(float(g), 3), "first_week": int(f), "last_week": int(n)}
            for r, g, f, n in zip(t.index, t["growth"], t["first"], t["last"], strict=True)}


def industry_seniority_matrix(j, c):
    return _matrix(j.assign(seniority=j["title"].map(seniority)), "industry", "seniority")


def best_cities_for_roles(j, c):
    pc = _per_city(j).dropna(subset=["city"])
    top_roles = pc["title"].value_counts().head(TOP).index
    top_cities = pc["city"].value_counts().head(TOP).index
    return _matrix(pc[pc["title"].isin(top_roles) & pc["city"].isin(top_cities)], "title", "city")


def avg_company_size_per_role(j, c):
    """Median lower bound of employer size for each role (roles with >= MIN_BASE jobs)."""
    m = j.merge(c[["_id", "employee_min"]], left_on="company_id", right_on="_id", how="left",
                suffixes=("", "_c"))
    g = m.groupby("title")["employee_min"].agg(["median", "size"])
    g = g[(g["size"] >= MIN_BASE) & g["median"].notna()].sort_values("median", ascending=False).head(TOP)
    return {t: int(v) for t, v in g["median"].items()}


def industry_worktype_preference(j, c):
    t = pd.crosstab(j["industry"], j["work_type"], normalize="index")
    return {str(r): {str(k): round(float(v), 3) for k, v in t.loc[r].items()} for r in t.index}


def industry_competitiveness_score(j, c):
    """Median applicants per job, by industry (industries with >= MIN_BASE jobs that show a count)."""
    g = j.dropna(subset=["applicants_max"]).groupby("industry")["applicants_max"].agg(["median", "size"])
    g = g[g["size"] >= MIN_BASE].sort_values("median", ascending=False)
    return {k: float(v) for k, v in g["median"].items()}


def city_hiring_density(j, c):
    """Distinct companies hiring in each city (breadth of the local market, not just volume)."""
    pc = _per_city(j).dropna(subset=["city"])
    return {k: int(v) for k, v in pc.groupby("city")["company_id"].nunique().sort_values(ascending=False)
            .head(20).items()}


def role_popularity(j, c):
    return _counts(j["title"], 20)


REGISTRY: dict[str, tuple[Callable, str]] = {
    "industry_heatmap": (industry_heatmap, "Jobs per industry"),
    "top_hiring_companies": (top_hiring_companies, "Companies with the most distinct open roles"),
    "competition": (competition, "Applicant counts: average, median, most and least contested roles"),
    "jobs_by_city": (jobs_by_city, "Jobs per city (a multi-city job counts once in each city)"),
    "jobs_by_state": (jobs_by_state, "Jobs per state"),
    "seniority_breakdown": (seniority_breakdown, "Jobs per seniority level, from the title"),
    "skill_frequency": (skill_frequency, "Skills named in job titles"),
    "work_type_distribution": (work_type_distribution, "On-site / Hybrid / Remote"),
    "prestigious_companies": (prestigious_companies, "Companies ranked by follower and size percentiles"),
    "flex_index_top_roles": (flex_index_top_roles, "Roles most often offered Remote or Hybrid"),
    "fastest_growing_roles": (fastest_growing_roles, "Roles growing fastest between the first and last week"),
    "industry_seniority_matrix": (industry_seniority_matrix, "Seniority mix per industry"),
    "best_cities_for_roles": (best_cities_for_roles, "Top roles x top cities"),
    "avg_company_size_per_role": (avg_company_size_per_role, "Typical employer size for each role"),
    "industry_worktype_preference": (industry_worktype_preference, "Work-type shares per industry"),
    "industry_competitiveness_score": (industry_competitiveness_score, "Median applicants per job by industry"),
    "city_hiring_density": (city_hiring_density, "Distinct companies hiring per city"),
    "role_popularity": (role_popularity, "Most common job titles"),
}
assert len(REGISTRY) == 18


def _frames(db: Database) -> tuple[pd.DataFrame, pd.DataFrame]:
    jobs = pd.DataFrame(list(db[JOBS].find({})))
    comps = pd.DataFrame(list(db[COMPANY].find({})))
    if jobs.empty:
        return jobs, comps
    jobs["work_type"] = jobs["work_types"].map(lambda w: next((x for x in w if x != "Unknown"), "Unknown"))
    jobs["applicants_max"] = pd.to_numeric(jobs["applicants_max"], errors="coerce")
    for col in ("employee_min", "employee_max", "followers"):
        if col in comps:
            comps[col] = pd.to_numeric(comps[col], errors="coerce")
    return jobs, comps


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    return o


def compute_all(db: Database) -> dict:
    """Compute all 18 insights into one document. Older documents are kept (history); the API reads the latest."""
    jobs, comps = _frames(db)
    doc = {"computed_at": datetime.now(UTC), "jobs": int(len(jobs)), "companies": int(len(comps)), "insights": {}}
    for name, (fn, _) in REGISTRY.items():
        doc["insights"][name] = _jsonable(fn(jobs, comps)) if not jobs.empty else None
    db[INSIGHTS].insert_one(doc)
    db[INSIGHTS].create_index([("computed_at", -1)])
    return doc


def latest(db: Database) -> dict | None:
    return db[INSIGHTS].find_one({}, sort=[("computed_at", -1)])
