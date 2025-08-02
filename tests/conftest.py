"""Test helpers: an in-memory MongoDB and a fake Selenium driver.

The fake driver serves a scripted results page: the test says which text sits at which XPath, and the scraper
reads it exactly as it would read the real page.
"""

from __future__ import annotations

import mongomock
import pytest
from selenium.common.exceptions import NoSuchElementException

from jobscout import scraper as sc


@pytest.fixture
def db():
    return mongomock.MongoClient()["JobScoutAI_DB"]


class FakeElement:
    def __init__(self, text: str = "", on_click=None):
        self.text = text
        self._on_click = on_click

    def click(self):
        if self._on_click:
            self._on_click()

    def send_keys(self, _):
        pass


class FakeDriver:
    """pages: {url: [listing dict, ...]}; listing dict uses raw field names plus 'chips': [..]."""

    def __init__(self, pages: dict[str, list[dict]], root_div: int = 6):
        self.pages = pages
        self.d = root_div
        self.url = None
        self.current: dict | None = None
        self.visited: list[str] = []

    def get(self, url):
        self.url = url
        self.visited.append(url)
        self.current = None

    def execute_script(self, script, *args):
        if "childNodes" in script:  # direct_text_only
            return args[0].text
        return None

    def _listing_xpaths(self) -> dict[str, str]:
        if self.current is None:
            return {}
        out = {}
        for f in ("Designation", "Name", "Location", "applicants", "Industry", "Employee_count", "LinkedIn_Followers"):
            if self.current.get(f) is not None:
                out[sc.XPATHS[f].format(d=self.d)] = self.current[f]
        chips = sc.XPATHS["chips"].format(d=self.d)
        for k, t in enumerate(self.current.get("chips", []), start=1):
            out[f"({chips})[{k}]"] = t
        return out

    def find_element(self, by, value):
        listings = self.pages.get(self.url, [])
        for i, item in enumerate(listings, start=1):
            if value == sc.XPATHS["card"].format(d=self.d, i=i):
                return FakeElement(on_click=lambda item=item: setattr(self, "current", item))
        xp = self._listing_xpaths()
        if value in xp:
            return FakeElement(xp[value])
        raise NoSuchElementException(value)

    def find_elements(self, by, value):
        if self.current is not None and value == sc.XPATHS["chips"].format(d=self.d):
            return [FakeElement(t) for t in self.current.get("chips", [])]
        return []


def listing(i: int, **kw) -> dict:
    base = {
        "Designation": f"Software Engineer {i}",
        "Name": f"Company {i % 7}",
        "Location": "Bengaluru, Karnataka, India",
        "applicants": f"{10 + i} applicants",
        "Industry": "Software Development",
        "Employee_count": "1,001-5,000 employees",
        "LinkedIn_Followers": "120,345 followers",
        "chips": ["Full-time", "Hybrid"],
    }
    return base | kw
