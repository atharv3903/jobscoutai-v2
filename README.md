# JobScoutAI v2

JobScoutAI explores a sample of job listings through a Python data pipeline,
a Flask API, and a React dashboard. This rebuild extends the original
[CS699 team project at IIT Bombay](https://github.com/atharv3903/JobScoutAI).
The earlier team contributed the Selenium collection approach, listing schema,
API structure, and dashboard that v2 builds on.

The dates in this Git history reconstruct the July–November 2025 course timeline
from saved stages. The v2 snapshots are from the November 2026 rebuild.

## Python setup

Use Python 3.12. From the repository root, create an environment and install the
pinned dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
```

The existing tests use synthetic listings and test doubles for MongoDB and the browser.

```sh
.venv/bin/python -m pytest
```

## Run with sample data

Copy `.env.example` to `.env` and point `MONGODB_URI` at a MongoDB instance you control.
Load listings you have permission to use into `DailyData`, then build the analytics
and serve the API on localhost.

```sh
export PYTHONPATH=src
.venv/bin/python -m jobscout pipeline
.venv/bin/python -m jobscout serve
```

The pipeline normalizes listings, folds multi-city duplicates into single jobs,
and replaces the two derived collections one at a time. The API serves 18
registered insights. Gemini, when configured, receives the stored result for
the selected insight. Use a dataset you are permitted to share with that service.

## Dashboard

Use Node.js 20 or newer. From `frontend/`, copy `.env.example` to `.env`,
then use `npm ci` and `npm run dev`. The default API URL is
`http://localhost:5000` and the development dashboard runs on port 5173.
