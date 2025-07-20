"""Raw layer: scraped listings go into `DailyData` exactly as scraped, and are never edited afterwards.

Idempotent and resumable:
* each listing gets a deterministic _id = "<run_id>:<page_start>:<slot>", so re-inserting a page after a crash
  overwrites the same documents instead of duplicating them (v1 used insert_many: a restart re-inserted every page);
* the run document records which pages are done, so a restarted run skips them.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pymongo import ReplaceOne
from pymongo.database import Database

from .config import RAW, RUNS
from .schema import RAW_FIELDS


class RawStore:
    def __init__(self, db: Database):
        self.db = db

    # --- runs ---------------------------------------------------------------------------------------
    def start_run(self, run_id: str, search_url: str, pages: int) -> dict:
        now = datetime.now(UTC)
        self.db[RUNS].update_one(
            {"_id": run_id},
            {"$setOnInsert": {"search_url": search_url, "pages_planned": pages, "started_at": now, "pages_done": [],
                              "status": "running"}},
            upsert=True,
        )
        return self.db[RUNS].find_one({"_id": run_id})

    def pages_done(self, run_id: str) -> set[int]:
        run = self.db[RUNS].find_one({"_id": run_id}, {"pages_done": 1})
        return set(run["pages_done"]) if run else set()

    def finish_run(self, run_id: str, status: str = "done") -> None:
        n = self.db[RAW].count_documents({"run_id": run_id})
        self.db[RUNS].update_one({"_id": run_id},
                                 {"$set": {"status": status, "finished_at": datetime.now(UTC), "listings": n}})

    # --- listings -----------------------------------------------------------------------------------
    def save_page(self, run_id: str, page_start: int, records: list[dict]) -> int:
        """Write one result page (up to 25 listings) and mark the page done. Returns listings written."""
        ops = []
        for slot, rec in enumerate(records):
            doc = {k: rec.get(k) for k in RAW_FIELDS}
            doc.update({"_id": f"{run_id}:{page_start}:{slot}", "run_id": run_id, "page_start": page_start,
                        "slot": slot})
            ops.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        if ops:
            self.db[RAW].bulk_write(ops, ordered=False)
        self.db[RUNS].update_one({"_id": run_id}, {"$addToSet": {"pages_done": page_start}})
        return len(ops)

    def stats(self) -> dict:
        raw = self.db[RAW]
        return {
            "listings": raw.count_documents({}),
            "runs": self.db[RUNS].count_documents({}),
            "missing_by_field": {f: raw.count_documents({f: None}) for f in RAW_FIELDS},
        }
