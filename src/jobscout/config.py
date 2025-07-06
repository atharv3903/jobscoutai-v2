"""Settings from environment variables (a `.env` file is read if present).

One name per setting. v1 used MONGODB_URL in the scraper and MONGO_URI in the backend, and hard-coded the
database name in one place but read it from DB_NAME in another; both now come from here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Settings:
    mongodb_uri: str  # Atlas: configured MongoDB connection string
    db_name: str
    linkedin_email: str | None
    linkedin_password: str | None
    search_url: str  # LinkedIn job-search URL; the scraper pages it with &start=
    pages: int  # 25 listings per page
    page_wait_s: float


def load() -> Settings:
    return Settings(
        mongodb_uri=os.getenv("MONGODB_URI", "mongodb://localhost:27017"),
        db_name=os.getenv("DB_NAME", "JobScoutAI_DB"),
        linkedin_email=os.getenv("LINKEDIN_EMAIL"),
        linkedin_password=os.getenv("LINKEDIN_PASSWORD"),
        search_url=os.getenv("LINKEDIN_SEARCH_URL", "https://www.linkedin.com/jobs/search/?currentJobId=4304009679"),
        pages=int(os.getenv("SCRAPE_PAGES", "20")),
        page_wait_s=float(os.getenv("SCRAPE_PAGE_WAIT_S", "15")),
    )


# Collection names (MongoDB database JobScoutAI_DB)
RAW = "DailyData"  # one document per scraped listing, never modified after insert
RUNS = "etl_runs"  # one document per scrape run: pages done, counts, timings
