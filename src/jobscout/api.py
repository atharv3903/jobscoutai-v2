"""Flask REST API: exactly 4 modules (blueprints): jobs, companies, insights, ai.

Kept from v1: Flask with blueprints, the four modules, the route names, Gemini for the AI module.
Fixed in v2:
* app factory with an injected database (testable; one MongoClient per process instead of one per module);
* every list is paginated (v1's /jobs/all and /companies/all returned whole collections);
* search input is escaped (v1 passed raw user text into $regex: slow full scans and crafted patterns that burn CPU);
* /insights/<name> returns 404 for unknown names and 503 before the first build (v1 crashed with a 500 on empty data);
* the AI module only reads insights by name from the registry. v1 took a URL path from the request body and made
  the server fetch it, so a caller could make the server request arbitrary paths (server-side request forgery);
* debug mode off, CORS limited to the configured dashboard origin, timeouts and error handling around the model.
"""

from __future__ import annotations

import os
import re

from flask import Blueprint, Flask, current_app, jsonify, request
from flask_cors import CORS
from pymongo.database import Database

from . import insights as ins
from .clean import COMPANY, JOBS
from .llm import LLMError, make_llm

MAX_LIMIT = 100


def _db() -> Database:
    return current_app.config["DB"]


def _page() -> tuple[int, int]:
    try:
        page = max(1, int(request.args.get("page", 1)))
        limit = min(MAX_LIMIT, max(1, int(request.args.get("limit", 20))))
    except ValueError:
        page, limit = 1, 20
    return page, limit


def _paged(coll: str, query: dict, sort: list[tuple[str, int]]):
    page, limit = _page()
    total = _db()[coll].count_documents(query)
    items = list(_db()[coll].find(query, {"raw_ids": 0}).sort(sort).skip((page - 1) * limit).limit(limit))
    return jsonify({"page": page, "limit": limit, "total": total, "items": items})


# --- jobs ------------------------------------------------------------------------------------------------
jobs_bp = Blueprint("jobs", __name__)


@jobs_bp.get("")
def list_jobs():
    q = request.args.get("q", "").strip()[:100]
    query = {"title": {"$regex": re.escape(q), "$options": "i"}} if q else {}
    return _paged(JOBS, query, [("listing_count", -1), ("_id", 1)])


@jobs_bp.get("/<job_id>")
def get_job(job_id):
    job = _db()[JOBS].find_one({"_id": job_id}, {"raw_ids": 0})
    return (jsonify(job), 200) if job else (jsonify({"error": "job not found"}), 404)


# --- companies -------------------------------------------------------------------------------------------
companies_bp = Blueprint("companies", __name__)


@companies_bp.get("")
def list_companies():
    return _paged(COMPANY, {}, [("open_jobs", -1), ("_id", 1)])


@companies_bp.get("/<company_id>")
def get_company(company_id):
    c = _db()[COMPANY].find_one({"_id": company_id})
    return (jsonify(c), 200) if c else (jsonify({"error": "company not found"}), 404)


@companies_bp.get("/<company_id>/jobs")
def company_jobs(company_id):
    return _paged(JOBS, {"company_id": company_id}, [("title", 1)])


# --- insights --------------------------------------------------------------------------------------------
insights_bp = Blueprint("insights", __name__)


@insights_bp.get("")
def insight_index():
    doc = ins.latest(_db())
    return jsonify({"count": len(ins.REGISTRY), "computed_at": doc["computed_at"] if doc else None,
                    "insights": [{"name": n, "description": d, "path": f"/insights/{n}"}
                                 for n, (_, d) in ins.REGISTRY.items()]})


@insights_bp.get("/<name>")
def get_insight(name):
    if name not in ins.REGISTRY:
        return jsonify({"error": f"unknown insight {name!r}"}), 404
    doc = ins.latest(_db())
    if doc is None:
        return jsonify({"error": "insights not computed yet"}), 503
    return jsonify({"name": name, "computed_at": doc["computed_at"], "data": doc["insights"].get(name)})


# --- ai --------------------------------------------------------------------------------------------------
ai_bp = Blueprint("ai", __name__)
MAX_QUESTION = 500
PROMPT = """You are JobScoutAI's market analyst. Answer the user's question using ONLY the data below, which is
the insight "{name}" ({description}) computed from {jobs} LinkedIn job postings on {when}.
If the data does not answer the question, say so. Quote numbers exactly as they appear in the data.

DATA (JSON):
{data}

QUESTION: {question}
"""


@ai_bp.post("/query")
def ai_query():
    body = request.get_json(silent=True) or {}
    question = str(body.get("question", "")).strip()
    name = body.get("insight")
    if not question or name is None:
        return jsonify({"error": "fields 'question' and 'insight' are required"}), 400
    if len(question) > MAX_QUESTION:
        return jsonify({"error": f"question longer than {MAX_QUESTION} characters"}), 400
    if name not in ins.REGISTRY:
        return jsonify({"error": f"unknown insight {name!r}", "allowed": list(ins.REGISTRY)}), 400
    doc = ins.latest(_db())
    if doc is None:
        return jsonify({"error": "insights not computed yet"}), 503
    llm = current_app.config["LLM"]
    if llm is None:
        return jsonify({"error": "AI is not configured (set GEMINI_API_KEY)"}), 503
    import json

    prompt = PROMPT.format(name=name, description=ins.REGISTRY[name][1], jobs=doc["jobs"], when=doc["computed_at"],
                           data=json.dumps(doc["insights"][name], default=str)[:20_000], question=question)
    try:
        answer = llm.generate(prompt)
    except LLMError as e:
        return jsonify({"error": f"model call failed: {e}"}), 502
    return jsonify({"insight": name, "answer": answer})


# --- app -------------------------------------------------------------------------------------------------


def create_app(db: Database, llm=None, cors_origin: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB"] = db
    app.config["LLM"] = llm
    app.json.sort_keys = False
    CORS(app, origins=[cors_origin or os.getenv("DASHBOARD_ORIGIN", "http://localhost:5173")])
    app.register_blueprint(jobs_bp, url_prefix="/jobs")
    app.register_blueprint(companies_bp, url_prefix="/companies")
    app.register_blueprint(insights_bp, url_prefix="/insights")
    app.register_blueprint(ai_bp, url_prefix="/ai")

    @app.get("/")
    def health():
        return {"service": "jobscout", "modules": ["jobs", "companies", "insights", "ai"]}

    return app


def main() -> None:  # pragma: no cover
    from .db import get_db

    create_app(get_db(), make_llm()).run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":  # pragma: no cover
    main()
