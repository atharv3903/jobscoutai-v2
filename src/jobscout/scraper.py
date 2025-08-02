"""LinkedIn job-search scraper (Selenium).

How it works:
1. Log in with a LinkedIn account (credentials from the environment, never in code).
2. Open the job-search results page with &start=0, 25, 50, ... (LinkedIn shows 25 listings per page).
3. For each of the 25 cards in the left-hand list: scroll it into view, click it, and read the detail pane on the
   right: title, company, location, chips (employment type / work type), applicant count, and the company box
   (industry, employee count, followers).
4. Save the page's listings to MongoDB (raw layer) and mark the page done, then move to the next page.

Kept from v1: the field list, the XPaths (LinkedIn renders the page under body/div[5] or div[6]; both are tried),
`safe_get_text` with retries, and the chip classification. Changed in v2:
* XPaths live in one table (`XPATHS`) instead of being repeated inline;
* chips are classified by a pure function (unit-tested);
* pages are checkpointed: a restarted run skips finished pages (v1 restarted from page 1 and re-inserted);
* the browser automation is NOT disguised. v1 injected a script hiding `navigator.webdriver`; that is
  bot-detection evasion and was removed. Scraping a logged-in site may breach its terms of use: run only with
  permission, at low volume, and prefer an official API or a licensed dataset.
* nothing runs on import (`main()` is guarded).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from .raw_store import RawStore
from .schema import EMPLOYMENT_TYPES, WORK_TYPES

LISTINGS_PER_PAGE = 25
# Root of the results layout; LinkedIn alternates between div[5] and div[6] depending on banners.
ROOT = "/html/body/div[{d}]/div[3]/div[4]/div/div/main/div/div[2]"
DETAIL = ROOT + "/div[2]/div/div[2]/div/div[2]/div[1]/div"
TOP = DETAIL + "/div[1]/div/div[1]/div"
COMPANY_BOX = DETAIL + "/section/section/div[1]"
XPATHS = {
    "card": ROOT + "/div[1]/div/ul/li[{i}]",
    "Designation": TOP + "/div[2]/div/h1/a",
    "Name": TOP + "/div[1]/div[1]/div/a",
    "Location": TOP + "/div[3]/div/span/span[1]",
    "applicants": TOP + "/div[3]/div/span/span[5]",
    "chips": TOP + "/div[4]/button",
    "Industry": COMPANY_BOX + "/div[2]",
    "Employee_count": COMPANY_BOX + "/div[2]/span[1]",
    "LinkedIn_Followers": COMPANY_BOX + "/div[1]/div/div[2]/div[2]",
}
ROOT_DIVS = (6, 5)


def classify_chips(texts: list[str | None]) -> tuple[str | None, str | None]:
    """The detail pane shows chips such as 'Full-time', 'Hybrid'. Return (employment_type, work_type)."""
    et = wt = None
    for t in texts:
        if not t:
            continue
        t = t.strip()
        if t in EMPLOYMENT_TYPES:
            et = t
        elif t in WORK_TYPES:
            wt = t
    return et, wt


def safe_get_text(driver, xpath: str, retries: int = 3, delay: float = 1.0, direct_text_only: bool = False,
                  sleep: Callable[[float], None] = time.sleep) -> str | None:
    """Text of the element at xpath, retrying while the pane re-renders; None if absent or empty."""
    from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
    from selenium.webdriver.common.by import By

    for attempt in range(retries):
        try:
            el = driver.find_element(By.XPATH, xpath)
            if direct_text_only:  # the industry line mixes text and child spans: take the first text node only
                text = driver.execute_script(
                    "for (const n of arguments[0].childNodes) { if (n.nodeType === Node.TEXT_NODE && "
                    "n.textContent.trim() !== '') return n.textContent.trim(); } return null;", el)
            else:
                text = el.text
            return text.strip() if text and text.strip() else None
        except (NoSuchElementException, StaleElementReferenceException):
            if attempt < retries - 1:
                sleep(delay)
    return None


class LinkedInScraper:
    def __init__(self, driver, store: RawStore, sleep: Callable[[float], None] = time.sleep,
                 page_wait_s: float = 15.0, field_wait_s: float = 0.5):
        self.driver = driver
        self.store = store
        self.sleep = sleep
        self.page_wait_s = page_wait_s
        self.field_wait_s = field_wait_s

    def login(self, email: str, password: str) -> None:
        from selenium.webdriver.common.by import By

        self.driver.get("https://www.linkedin.com/login")
        self.driver.find_element(By.ID, "username").send_keys(email)
        self.driver.find_element(By.ID, "password").send_keys(password)
        self.sleep(0.5)
        self.driver.find_element(By.CLASS_NAME, "btn__primary--large").click()

    def _open_card(self, i: int) -> int | None:
        """Click the i-th card (1-based); return which root div the layout used, or None if absent."""
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.common.by import By

        for d in ROOT_DIVS:
            try:
                card = self.driver.find_element(By.XPATH, XPATHS["card"].format(d=d, i=i))
            except NoSuchElementException:
                continue
            self.driver.execute_script("arguments[0].scrollIntoView();", card)
            self.sleep(self.field_wait_s)
            card.click()
            self.sleep(self.field_wait_s)
            return d
        return None

    def read_listing(self, d: int) -> dict:
        from selenium.webdriver.common.by import By

        def get(field: str, **kw) -> str | None:
            return safe_get_text(self.driver, XPATHS[field].format(d=d), sleep=self.sleep, **kw)

        chips_xpath = XPATHS["chips"].format(d=d)
        n_chips = len(self.driver.find_elements(By.XPATH, chips_xpath))
        chips = [safe_get_text(self.driver, f"({chips_xpath})[{k + 1}]", sleep=self.sleep) for k in range(n_chips)]
        et, wt = classify_chips(chips)
        return {
            "Designation": get("Designation"),
            "Name": get("Name"),
            "Location": get("Location"),
            "employment_type": et,
            "work_type": wt,
            "applicants": get("applicants"),
            "Industry": get("Industry", direct_text_only=True),
            "Employee_count": get("Employee_count"),
            "LinkedIn_Followers": get("LinkedIn_Followers"),
            "date": datetime.now(UTC),
        }

    def scrape_page(self, url: str) -> tuple[list[dict], int]:
        """All listings on one results page. Returns (records, cards_missing)."""
        self.driver.get(url)
        self.sleep(self.page_wait_s)  # the results list renders client-side
        records, missing = [], 0
        for i in range(1, LISTINGS_PER_PAGE + 1):
            d = self._open_card(i)
            if d is None:
                missing += 1
                continue
            records.append(self.read_listing(d))
        return records, missing

    def run(self, search_url: str, pages: int, run_id: str | None = None) -> dict:
        run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
        self.store.start_run(run_id, search_url, pages)
        done = self.store.pages_done(run_id)
        written = missing = 0
        for p in range(pages):
            start = p * LISTINGS_PER_PAGE
            if start in done:
                continue  # resumed run: this page is already stored
            records, miss = self.scrape_page(f"{search_url}&start={start}")
            written += self.store.save_page(run_id, start, records)
            missing += miss
        self.store.finish_run(run_id)
        return {"run_id": run_id, "written": written, "cards_missing": missing}


def make_chrome_driver(headless: bool = True):  # pragma: no cover - needs a browser
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    for a in ("--no-sandbox", "--disable-dev-shm-usage", "--window-size=1920,1080"):
        opts.add_argument(a)
    return webdriver.Chrome(options=opts)


def main() -> None:  # pragma: no cover - needs a browser and an account
    from . import config
    from .db import get_db

    s = config.load()
    if not (s.linkedin_email and s.linkedin_password):
        raise SystemExit("set LINKEDIN_EMAIL and LINKEDIN_PASSWORD")
    driver = make_chrome_driver()
    try:
        sc = LinkedInScraper(driver, RawStore(get_db(s)), page_wait_s=s.page_wait_s)
        sc.login(s.linkedin_email, s.linkedin_password)
        print(sc.run(s.search_url, s.pages))
    finally:
        driver.quit()


if __name__ == "__main__":  # pragma: no cover
    main()
