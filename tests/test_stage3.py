from datetime import UTC, datetime

import pytest
from test_stage2 import raw

from jobscout import clean
from jobscout import insights as ins
from jobscout.api import create_app
from jobscout.config import RAW
from jobscout.llm import LLMError

CITIES = ["Bengaluru, Karnataka, India", "Pune, Maharashtra, India", "Hyderabad, Telangana, India"]
TITLES = ["Software Engineer", "Senior Data Scientist", "Python Developer", "Machine Learning Intern",
          "Engineering Manager", "Java Developer"]
COMPANIES = ["Acme", "Globex", "Initech", "Umbrella"]


@pytest.fixture
def built(db):
    docs, n = [], 0
    for wk, day in enumerate((1, 15)):
        for ti, t in enumerate(TITLES):
            for ci, comp in enumerate(COMPANIES):
                if (ti + ci + wk) % 3 == 0:
                    continue
                n += 1
                docs.append(raw(n, title=t, company=comp, loc=CITIES[(ti + ci) % 3],
                                work_type=["Remote", "Hybrid", "On-site"][(ti + ci) % 3],
                                applicants=f"{10 * (ti + 1) + ci} applicants",
                                Industry=["Software Development", "Banking"][ci % 2],
                                LinkedIn_Followers=f"{(ci + 1) * 1000} followers",
                                date=datetime(2025, 11, day, tzinfo=UTC), run=f"r{wk}"))
    db[RAW].insert_many(docs)
    clean.build(db)
    ins.compute_all(db)
    return db


class FakeLLM:
    def __init__(self, fail=False):
        self.fail = fail
        self.prompts = []

    def generate(self, prompt):
        if self.fail:
            raise LLMError("quota exceeded")
        self.prompts.append(prompt)
        return "Bengaluru leads."


def client(db, llm=None):
    return create_app(db, llm).test_client()


def test_exactly_18_insights_and_all_computed(built):
    doc = ins.latest(built)
    assert len(ins.REGISTRY) == 18 and len(doc["insights"]) == 18
    assert all(v is not None for v in doc["insights"].values())


@pytest.mark.parametrize("title,want", [("Senior Software Engineer", "Senior"), ("Sr. Analyst", "Senior"),
                                        ("Machine Learning Intern", "Intern"), ("Engineering Manager", "Manager"),
                                        ("Principal Engineer", "Lead / Principal"), ("Software Engineer", "Mid-Level"),
                                        ("Javascript Developer", "Mid-Level")])
def test_seniority_uses_word_boundaries(title, want):
    assert ins.seniority(title) == want


def test_skills_do_not_confuse_java_and_javascript():
    assert ins.skills("Java Developer") == ["Java"]
    assert ins.skills("JavaScript / React Engineer") == ["JavaScript", "React"]
    assert ins.skills("Senior ML Engineer, AWS") == ["AWS", "Machine Learning"]


def test_multi_city_job_counts_once_per_city(db):
    db[RAW].insert_many([raw(0), raw(1, loc="Pune, Maharashtra, India")])
    clean.build(db)
    doc = ins.compute_all(db)
    assert doc["insights"]["jobs_by_city"] == {"Bengaluru": 1, "Pune": 1}
    assert doc["insights"]["role_popularity"] == {"Software Engineer": 1}


def test_growth_needs_two_weeks_and_a_minimum_base(built, db):
    g = ins.latest(built)["insights"]["fastest_growing_roles"]
    assert "note" not in g
    db2 = db.client["other"]
    db2[RAW].insert_many([raw(0)])
    clean.build(db2)
    assert "note" in ins.compute_all(db2)["insights"]["fastest_growing_roles"]


def test_prestige_is_bounded(built):
    for row in ins.latest(built)["insights"]["prestigious_companies"]:
        assert 0 <= row["prestige"] <= 100


def test_api_has_exactly_four_modules_and_lists_18_insights(built):
    c = client(built)
    assert c.get("/").json["modules"] == ["jobs", "companies", "insights", "ai"]
    r = c.get("/insights").json
    assert r["count"] == 18 and len(r["insights"]) == 18


def test_jobs_are_paginated_and_limit_is_capped(built):
    c = client(built)
    r = c.get("/jobs?limit=5&page=2").json
    assert r["limit"] == 5 and r["page"] == 2 and len(r["items"]) == 5 and r["total"] > 10
    assert c.get("/jobs?limit=100000").json["limit"] == 100
    assert "raw_ids" not in r["items"][0]


def test_search_escapes_regex(built):
    c = client(built)
    assert c.get("/jobs?q=python").json["total"] > 0
    assert c.get("/jobs?q=(a%2B)%2B$").json["total"] == 0  # a catastrophic-backtracking pattern is just text


def test_unknown_ids_and_insights_are_404(built):
    c = client(built)
    assert c.get("/jobs/nope").status_code == 404
    assert c.get("/companies/nope").status_code == 404
    assert c.get("/insights/salary_by_role").status_code == 404


def test_company_jobs(built):
    c = client(built)
    comp = c.get("/companies?limit=1").json["items"][0]
    jobs = c.get(f"/companies/{comp['_id']}/jobs").json
    assert jobs["total"] == comp["open_jobs"]


def test_insights_before_first_build_are_503_not_500(db):
    c = client(db)
    assert c.get("/insights/industry_heatmap").status_code == 503


def test_ai_reads_only_registered_insights(built):
    llm = FakeLLM()
    c = client(built, llm)
    r = c.post("/ai/query", json={"question": "Which city hires most?", "insight": "jobs_by_city"})
    assert r.status_code == 200 and r.json["answer"] == "Bengaluru leads."
    assert '"Bengaluru"' in llm.prompts[0] and "Which city hires most?" in llm.prompts[0]
    bad = c.post("/ai/query", json={"question": "x", "insight": "../../admin"})
    assert bad.status_code == 400 and len(llm.prompts) == 1


def test_ai_validates_and_handles_model_failure(built):
    c = client(built, FakeLLM())
    assert c.post("/ai/query", json={"insight": "jobs_by_city"}).status_code == 400
    assert c.post("/ai/query", json={"question": "x" * 501, "insight": "jobs_by_city"}).status_code == 400
    assert client(built, None).post("/ai/query", json={"question": "q", "insight": "jobs_by_city"}).status_code == 503
    r = client(built, FakeLLM(fail=True)).post("/ai/query", json={"question": "q", "insight": "jobs_by_city"})
    assert r.status_code == 502
