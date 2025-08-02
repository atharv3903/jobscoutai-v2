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
