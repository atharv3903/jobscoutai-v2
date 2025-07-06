"""MongoDB connection. Production: MongoDB Atlas (mongodb+srv URI). Tests: mongomock (in memory)."""

from __future__ import annotations

from pymongo import MongoClient
from pymongo.database import Database

from . import config

_client: MongoClient | None = None


def get_db(settings: config.Settings | None = None) -> Database:
    """One client per process (MongoClient keeps its own connection pool; never create one per request)."""
    global _client
    s = settings or config.load()
    if _client is None:
        _client = MongoClient(s.mongodb_uri, serverSelectionTimeoutMS=10_000, appname="jobscout")
    return _client[s.db_name]
