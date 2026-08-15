"""
Naukri scraper — two responsibilities:
1. watch_naukri()  — detect new job postings (called by watch task)
2. apply_naukri()  — submit Quick Apply for a candidate (called by apply task)
"""
import time
import random
import json
from datetime import datetime, timezone
from playwright.sync_api import Page, BrowserContext, TimeoutError as PWTimeout
from celery.utils.log import get_task_logger
from app.workers.proxy import get_proxy_config, get_browser_args, get_context_options

logger = get_task_logger(__name__)

NAUKRI_BASE = "https://www.naukri.com"
NAUKRI_SEARCH = (
    f"{NAUKRI_BASE}/jobs-in-india"
    "?k={keywords}&l={location}&experience={exp_min}-{exp_max}"
    "&jobAge=1&applyAbility=1"
)

# Keywords tuned for BFSI + IT freshers / 0-3 years experience
DEFAULT_KEYWORDS = [
    "graduate trainee banking", "management trainee BFSI",
    "associate software engineer", "junior data analyst",
    "trainee relationship officer", "freshers IT support",
    "graduate engineer trainee", "business analyst trainee",
    "junior developer", "customer service associate banking",
]

DEFAULT_LOCATIONS = ["Mumbai", "Bengaluru", "Delhi", "Hyderabad", "Pune", "Chennai"]


# ── Human-like interaction helpers ────────────────────────────────────────

def _random_delay(min_ms: int = 800, max_ms: int = 2500):
    """Random delay to mimic human interaction pace."""
    time.sleep(random.uniform(min_ms / 1000, max_ms / 1000))


def _scroll_page(page: Page, steps: int = 3):
    """Scroll down in steps to trigger lazy-loaded content."""
    for _ in range(steps):
        page.evaluate("window.scrollBy(0, window.innerHeight * 0.7)")
        _random_delay(400, 800)


def _dismiss_popups(page: Page):
    """Dismiss login prompts and cookie banners if they appear."""
    selectors = [
        "button[data-ga-track='login_close']",
        ".modal-close",
        "#login_Layer .close-btn",
        "button.crossIcon",
    ]
    for sel in selectors:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1000):
                el.click()
                _random_delay(300, 600)
        except Exception:
            pass


# ── Job listing extraction ────────────────────────────────────────────────

def _extract_job_cards(page: Page) -> list[dict]:
    """Extract job cards from Naukri search results page."""
    cards = []
    try:
        page.wait_for_selector(".jobTuple", timeout=10000)
    except PWTimeout:
        logger.warning("naukri_no_job_cards")
        return cards

    job_elements = page.locator(".jobTuple").all()
    logger.info("naukri_cards_found", count=len(job_elements))

    for el in job_elements:
        try:
            title_el = el.locator(".title")
            company_el = el.locator(".comp-name")
            location_el = el.locator(".locWdth")
            exp_el = el.locator(".expwdth")
            salary_el = el.locator(".salary")
            job_id_attr = el.get_attribute("data-job-id") or ""
            apply_url_el = el.locator("a.title")

            title = title_el.inner_text().strip() if title_el.count() else ""
            company = company_el.inner_text().strip() if company_el.count() else ""
            location_raw = location_el.inner_text().strip() if location_el.count() else ""
            exp_raw = exp_el.inner_text().strip() if exp_el.count() else ""
            salary_raw = salary_el.inner_text().strip() if salary_el.count() else ""
            apply_url = apply_url_el.get_attribute("href") or "" if apply_url_el.count() else ""

            if not title or not company or not job_id_attr:
                continue

            # Parse city from location string e.g. "Mumbai, Pune"
            cities = [c.strip() for c in location_raw.split(",")]

            cards.append({
                "job_id": job_id_attr,
                "title": title,
                "company": company,
                "city": cities[0] if cities else "",
                "location_raw": location_raw,
                "experience_raw": exp_raw,
                "salary_display": salary_raw if "Not" not in salary_raw else None,
                "apply_url": apply_url if apply_url.startswith("http") else f"{NAUKRI_BASE}{apply_url}",
                "apply_type": "quick_apply",
                "source": "naukri",
            })
        except Exception as e:
            logger.debug("naukri_card_parse_error", error=str(e))
            continue

    return cards


def _extract_jd_text(page: Page, apply_url: str) -> str:
    """Navigate to individual JD page and extract full description text."""
    try:
        page.goto(apply_url, wait_until="domcontentloaded", timeout=15000)
        _random_delay(800, 1500)
        _dismiss_popups(page)

        # Naukri JD container
        jd_el = page.locator(".job-desc").first
        if jd_el.count():
            return jd_el.inner_text().strip()

        # Fallback selector
        jd_el = page.locator("[class*='jobDescText']").first
        if jd_el.count():
            return jd_el.inner_text().strip()

        return ""
    except PWTimeout:
        logger.warning("naukri_jd_timeout", url=apply_url[:80])
        return ""
    except Exception as e:
        logger.debug("naukri_jd_error", error=str(e))
        return ""


# ── Watch: detect new postings ────────────────────────────────────────────

def watch_naukri(limit: int = 50) -> list[dict]:
    """
    Full Playwright scrape of Naukri for new job postings.
    Returns list of normalised job dicts ready for watch task.
    Called every 5 minutes by watch_portal Celery task.
    """
    from playwright.sync_api import sync_playwright

    all_jobs = []

    with sync_playwright() as pw:
        proxy = get_proxy_config()
        browser = pw.chromium.launch(
            headless=True,
            args=get_browser_args(),
            proxy=proxy,
        )
        context = browser.new_context(**get_context_options())

        # Stealth: override navigator.webdriver
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3]});
        """)

        page = context.new_page()

        try:
            for keyword in DEFAULT_KEYWORDS[:5]:    # 5 keyword searches per run
                if len(all_jobs) >= limit:
                    break

                search_url = (
                    f"{NAUKRI_BASE}/{keyword.replace(' ', '-')}-jobs"
                    f"?jobAge=1&applyAbility=1&experience=0-3"
                )
                logger.info("naukri_search", keyword=keyword)

                try:
                    page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                    _random_delay(1000, 2000)
                    _dismiss_popups(page)
                    _scroll_page(page)

                    cards = _extract_job_cards(page)

                    # Fetch JD text for first 3 cards per keyword
                    # (throttle to avoid rate limiting)
                    for card in cards[:3]:
                        if len(all_jobs) >= limit:
                            break
                        jd_text = _extract_jd_text(page, card["apply_url"])
                        card["jd_text"] = jd_text
                        all_jobs.append(card)
                        _random_delay(1500, 3000)

                except PWTimeout:
                    logger.warning("naukri_search_timeout", keyword=keyword)
                    continue
                except Exception as e:
                    logger.error("naukri_search_error", keyword=keyword, error=str(e))
                    continue

                _random_delay(2000, 4000)   # delay between keyword searches

        finally:
            browser.close()

    logger.info("naukri_watch_complete", total=len(all_jobs))
    return all_jobs


# ── Apply: Naukri Quick Apply ─────────────────────────────────────────────

def apply_naukri(page: Page, candidate_data: dict, job_data: dict) -> dict:
    """
    Submit a Naukri Quick Apply for a candidate.
    Called by apply task with an active Playwright page/context.

    Requires candidate to have a Naukri session cookie stored
    (encrypted in DB — candidate logs in once via Career onboarding).

    Returns receipt dict.
    """
    apply_url = job_data["apply_url"]
    receipt = {
        "portal": "naukri",
        "fields_submitted": {},
        "confirmation_id": None,
        "portal_response": None,
        "status": "failed",
    }

    try:
        logger.info("naukri_apply_start", url=apply_url[:80])
        page.goto(apply_url, wait_until="domcontentloaded", timeout=20000)
        _random_delay(1000, 2000)
        _dismiss_popups(page)

        # ── Step 1: Click Apply button ────────────────────────────────
        apply_btn_selectors = [
            "button#apply-button",
            "button.apply-button",
            "[data-ga-track='apply_now']",
            "button:has-text('Apply')",
        ]
        clicked = False
        for sel in apply_btn_selectors:
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=3000):
                    btn.click()
                    clicked = True
                    _random_delay(1000, 1500)
                    break
            except Exception:
                continue

        if not clicked:
            logger.warning("naukri_apply_no_button", url=apply_url[:80])
            receipt["status"] = "no_apply_button"
            return receipt

        # ── Step 2: Handle Quick Apply modal ─────────────────────────
        # Naukri Quick Apply typically has:
        # - Notice period dropdown
        # - Current CTC field
        # - Expected CTC field
        # - Optional: cover note textarea

        _random_delay(1000, 2000)

        # Notice period
        notice_sel = "select[name='noticePeriod'], select#noticePeriod"
        try:
            notice_el = page.locator(notice_sel).first
            if notice_el.is_visible(timeout=2000):
                notice_days = candidate_data.get("notice_period_days", 30)
                # Map days to Naukri dropdown values
                notice_map = {0: "0", 15: "15", 30: "1month", 60: "2months", 90: "3months"}
                closest = min(notice_map.keys(), key=lambda x: abs(x - notice_days))
                notice_el.select_option(notice_map[closest])
                receipt["fields_submitted"]["notice_period"] = notice_map[closest]
                _random_delay(300, 600)
        except Exception:
            pass

        # Current CTC
        ctc_sel = "input[name='currentCTC'], input#currentCTC"
        try:
            ctc_el = page.locator(ctc_sel).first
            if ctc_el.is_visible(timeout=2000) and candidate_data.get("current_salary_lpa"):
                ctc_val = str(int(candidate_data["current_salary_lpa"] * 100000))
                ctc_el.fill(ctc_val)
                receipt["fields_submitted"]["current_ctc"] = ctc_val
                _random_delay(300, 500)
        except Exception:
            pass

        # Expected CTC
        exp_ctc_sel = "input[name='expectedCTC'], input#expectedCTC"
        try:
            exp_ctc_el = page.locator(exp_ctc_sel).first
            if exp_ctc_el.is_visible(timeout=2000) and candidate_data.get("expected_salary_min_lpa"):
                exp_val = str(int(candidate_data["expected_salary_min_lpa"] * 100000))
                exp_ctc_el.fill(exp_val)
                receipt["fields_submitted"]["expected_ctc"] = exp_val
                _random_delay(300, 500)
        except Exception:
            pass

        # Cover note (optional)
        cover_note_sel = "textarea[name='coverNote'], textarea#coverNote"
        try:
            cover_el = page.locator(cover_note_sel).first
            if cover_el.is_visible(timeout=2000) and candidate_data.get("cover_letter"):
                # Naukri cover note max 2000 chars
                note = candidate_data["cover_letter"][:2000]
                cover_el.fill(note)
                receipt["fields_submitted"]["cover_note"] = "provided"
                _random_delay(500, 800)
        except Exception:
            pass

        # ── Step 3: Submit ────────────────────────────────────────────
        submit_selectors = [
            "button[type='submit']:has-text('Apply')",
            "button.submit-btn",
            "button#quick-apply-btn",
            "button:has-text('Submit')",
        ]
        submitted = False
        for sel in submit_selectors:
            try:
                submit_btn = page.locator(sel).first
                if submit_btn.is_visible(timeout=2000):
                    submit_btn.click()
                    submitted = True
                    _random_delay(2000, 3000)
                    break
            except Exception:
                continue

        if not submitted:
            receipt["status"] = "submit_button_not_found"
            return receipt

        # ── Step 4: Capture confirmation ──────────────────────────────
        confirm_selectors = [
            ".applied-success",
            "[class*='success']",
            "div:has-text('Application submitted')",
            "div:has-text('Successfully applied')",
        ]
        for sel in confirm_selectors:
            try:
                confirm_el = page.locator(sel).first
                if confirm_el.is_visible(timeout=5000):
                    receipt["portal_response"] = confirm_el.inner_text().strip()[:500]
                    receipt["status"] = "applied"
                    break
            except Exception:
                continue

        # Try to get application reference from URL or page
        current_url = page.url
        if "applied" in current_url or "success" in current_url:
            receipt["status"] = "applied"

        logger.info(
            "naukri_apply_complete",
            status=receipt["status"],
            company=job_data.get("company"),
        )

    except PWTimeout as e:
        logger.error("naukri_apply_timeout", error=str(e))
        receipt["status"] = "timeout"
    except Exception as e:
        logger.error("naukri_apply_error", error=str(e))
        receipt["status"] = f"error: {str(e)[:100]}"

    return receipt
