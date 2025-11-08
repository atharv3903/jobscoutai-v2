"""Command line: python -m jobscout <command>

  scrape     run the LinkedIn scraper (needs LINKEDIN_EMAIL/PASSWORD and Chrome)  -> DailyData, etl_runs
  clean      rebuild Jobs and Company from all raw listings                         -> Jobs, Company, pipeline_builds
  insights   compute the 18 insights                                                 -> Insights
  pipeline   clean + insights
  stats      counts in every collection
  serve      start the API on http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import json
import sys

from pymongo.database import Database

from . import clean, insights
from .config import RAW, RUNS
from .raw_store import RawStore


def stats(db: Database) -> dict:
    out = {c: db[c].count_documents({}) for c in (RAW, RUNS, clean.JOBS, clean.COMPANY, insights.INSIGHTS)}
    out["raw_missing_by_field"] = RawStore(db).stats()["missing_by_field"]
    last = db[clean.BUILDS].find_one({}, sort=[("finished_at", -1)])
    if last:
        out["last_build"] = {k: v for k, v in last.items() if k not in ("_id", "finished_at")}
    return out


def run(cmd: str, db: Database) -> dict:
    if cmd == "clean":
        return clean.build(db)
    if cmd == "insights":
        doc = insights.compute_all(db)
        return {"jobs": doc["jobs"], "companies": doc["companies"], "insights": len(doc["insights"])}
    if cmd == "pipeline":
        return {"clean": run("clean", db), "insights": run("insights", db)}
    if cmd == "stats":
        return stats(db)
    raise ValueError(cmd)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs a real database
    ap = argparse.ArgumentParser(prog="jobscout", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", choices=["scrape", "clean", "insights", "pipeline", "stats", "serve"])
    a = ap.parse_args(argv)
    if a.command == "scrape":
        from .scraper import main as scrape

        scrape()
        return 0
    if a.command == "serve":
        from .api import main as serve

        serve()
        return 0
    from .db import get_db

    print(json.dumps(run(a.command, get_db()), indent=2, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
