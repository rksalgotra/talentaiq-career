"""
LinkedIn scraper — two responsibilities:
1. watch_linkedin()  — detect new Easy Apply job postings
2. apply_linkedin()  — submit Easy Apply multi-step form
"""
import time
import random
import json
from playwright.sync_api import Page, BrowserContext, TimeoutError as PWTimeout
from celery.utils.log import get_task_logger
from app.workers.proxy import get_proxy_config, get_browser_args, get_context_options

logger = get_task_logger(__name__)

LI_BASE = "https://www.linkedin.com"
LI_JOBS_SEARCH = (
    f"{LI_BASE}/jobs/search/"
    "?keywords={{keywords}}&location=India"
    "&f_TPR=r86400"        # posted in last 24 hours
    "&f_LF=f_AL"           # Easy Apply only
    "&sortBy=DD"           # date descending
)

# BFSI + IT search terms for LinkedIn
DEFAULT_KEYWORDS = [
    "risk analyst", "compliance manager", "credit analyst",
    "data scientist BFSI", "python developer fintech",
    "product manager banking", "treasury analyst",
    "audit manager", "relationship manager bank",
]


def _random_delay(min_ms: int = 800, max_ms: int = 2500):
    time.sleep(random.uniform(min_ms / 1000, max_ms / 1000))


def _scroll_feed(page: Page, steps: int = 4):
    for _ in range(steps):
        page.evaluate("window.scrollBy(0, window.innerHeight * 0.8)")
        _random_delay(500, 1000)


def _load_session_cookies(context: BrowserContext, cookies_json: str):
    """
    Load candidate's LinkedIn session cookies into Playwright context.
    cookies_json: decrypted JSON string from DB (linkedin_session_encrypted).
    Format: [{"name": "li_at", "value": "...", "domain": ".linkedin.com", ...}]
    """
    try:
        cookies = json.loads(cookies_json)
        context.add_cookies(cookies)
        logger.info("linkedin_session_loaded", cookie_count=len(cookies))
    except Exception as e:
        logger.error("linkedin_session_load_error", error=str(e))


# ── Watch: detect new postings ────────────────────────────────────────────

def _extract_job_cards_li(page: Page) -> list[dict]:
    """Extract job listing cards from LinkedIn search results."""
    cards = []

    try:
        page.wait_for_selector(".jobs-search__results-list li", timeout=10000)
    except PWTimeout:
        logger.warning("linkedin_no_cards")
        return cards

    items = page.locator(".jobs-search__results-list li").all()
    logger.info("linkedin_cards_found", count=len(items))

    for item in items:
        try:
            title_el = item.locator(".base-search-card__title")
            company_el = item.locator(".base-search-card__subtitle")
            location_el = item.locator(".job-search-card__location")
            link_el = item.locator("a.base-card__full-link")

            title = title_el.inner_text().strip() if title_el.count() else ""
            company = company_el.inner_text().strip() if company_el.count() else ""
            location = location_el.inner_text().strip() if location_el.count() else ""
            apply_url = link_el.get_attribute("href") or "" if link_el.count() else ""

            if not title or not apply_url:
                continue

            # Extract LinkedIn job ID from URL
            # e.g. https://www.linkedin.com/jobs/view/3940123456/
            job_id = ""
            if "/jobs/view/" in apply_url:
                parts = apply_url.split("/jobs/view/")
                if len(parts) > 1:
                    job_id = parts[1].split("/")[0].split("?")[0]

            if not job_id:
                continue

            city = location.split(",")[0].strip() if location else ""

            cards.append({
                "job_id": f"li_{job_id}",
                "title": title,
                "company": company,
                "city": city,
                "location_raw": location,
                "apply_url": apply_url.split("?")[0],  # strip tracking params
                "apply_type": "easy_apply",
                "source": "linkedin",
            })
        except Exception as e:
            logger.debug("linkedin_card_parse_error", error=str(e))
            continue

    return cards


def _extract_jd_text_li(page: Page, apply_url: str) -> tuple[str, list[dict]]:
    """
    Navigate to LinkedIn job page, extract JD text and any screening questions.
    Returns (jd_text, open_text_questions).
    """
    jd_text = ""
    questions = []

    try:
        page.goto(apply_url, wait_until="domcontentloaded", timeout=15000)
        _random_delay(1000, 2000)

        # JD text
        jd_el = page.locator(".show-more-less-html__markup").first
        if jd_el.count():
            jd_text = jd_el.inner_text().strip()
        else:
            jd_el = page.locator(".description__text").first
            if jd_el.count():
                jd_text = jd_el.inner_text().strip()

        # Check if Easy Apply is available (not redirect-only)
        easy_apply_btn = page.locator("button.jobs-apply-button:has-text('Easy Apply')").first
        if not easy_apply_btn.count():
            logger.info("linkedin_no_easy_apply", url=apply_url[:80])

    except PWTimeout:
        logger.warning("linkedin_jd_timeout", url=apply_url[:80])
    except Exception as e:
        logger.debug("linkedin_jd_error", error=str(e))

    return jd_text, questions


def watch_linkedin(limit: int = 50) -> list[dict]:
    """
    Full Playwright scrape of LinkedIn for new Easy Apply job postings.
    Note: uses LinkedIn's public job search (no auth required for search).
    Auth (session cookies) only required for Easy Apply submission.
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

        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        page = context.new_page()

        try:
            for keyword in DEFAULT_KEYWORDS[:5]:
                if len(all_jobs) >= limit:
                    break

                search_url = LI_JOBS_SEARCH.format(
                    keywords=keyword.replace(" ", "%20")
                )
                logger.info("linkedin_search", keyword=keyword)

                try:
                    page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                    _random_delay(1500, 2500)
                    _scroll_feed(page)

                    cards = _extract_job_cards_li(page)

                    for card in cards[:3]:
                        if len(all_jobs) >= limit:
                            break
                        jd_text, questions = _extract_jd_text_li(page, card["apply_url"])
                        card["jd_text"] = jd_text
                        card["questions"] = questions
                        all_jobs.append(card)
                        _random_delay(2000, 4000)

                except PWTimeout:
                    logger.warning("linkedin_search_timeout", keyword=keyword)
                    continue
                except Exception as e:
                    logger.error("linkedin_search_error", keyword=keyword, error=str(e))
                    continue

                _random_delay(3000, 5000)

        finally:
            browser.close()

    logger.info("linkedin_watch_complete", total=len(all_jobs))
    return all_jobs


# ── Apply: LinkedIn Easy Apply ────────────────────────────────────────────

def apply_linkedin(page: Page, candidate_data: dict, job_data: dict) -> dict:
    """
    Submit LinkedIn Easy Apply multi-step form.
    Requires candidate's LinkedIn session cookies loaded into context.
    """
    apply_url = job_data["apply_url"]
    receipt = {
        "portal": "linkedin",
        "fields_submitted": {},
        "confirmation_id": None,
        "portal_response": None,
        "status": "failed",
    }

    try:
        logger.info("linkedin_apply_start", url=apply_url[:80])
        page.goto(apply_url, wait_until="domcontentloaded", timeout=20000)
        _random_delay(1500, 2500)

        # ── Step 1: Click Easy Apply button ──────────────────────────
        easy_apply_btn = page.locator(
            "button.jobs-apply-button:has-text('Easy Apply')"
        ).first

        if not easy_apply_btn.is_visible(timeout=5000):
            receipt["status"] = "no_easy_apply_button"
            return receipt

        easy_apply_btn.click()
        _random_delay(1500, 2500)

        # ── Step 2: Walk through modal steps ─────────────────────────
        max_steps = 8   # LinkedIn Easy Apply rarely exceeds 6 steps
        step = 0

        while step < max_steps:
            step += 1
            _random_delay(800, 1500)

            # Check if we're done
            submit_btn = page.locator("button[aria-label='Submit application']").first
            if submit_btn.is_visible(timeout=1000):
                submit_btn.click()
                _random_delay(2000, 3000)
                receipt["status"] = "applied"
                break

            # Check for "Next" or "Review" button
            next_btn = page.locator(
                "button[aria-label='Continue to next step'], "
                "button[aria-label='Review your application']"
            ).first

            # ── Handle current step fields ────────────────────────────

            # Phone number
            phone_field = page.locator(
                "input[id*='phoneNumber'], input[name*='phone']"
            ).first
            if phone_field.is_visible(timeout=500):
                if not phone_field.input_value():
                    phone_field.fill(candidate_data.get("phone", ""))
                    receipt["fields_submitted"]["phone"] = "provided"
                _random_delay(200, 400)

            # City / location
            city_field = page.locator(
                "input[id*='city'], input[placeholder*='City']"
            ).first
            if city_field.is_visible(timeout=500):
                if not city_field.input_value():
                    city_field.fill(candidate_data.get("city", "Bengaluru"))
                    _random_delay(500, 800)
                    # Select first autocomplete suggestion
                    suggestion = page.locator(
                        ".basic-typeahead__triggered-content li"
                    ).first
                    if suggestion.is_visible(timeout=2000):
                        suggestion.click()
                receipt["fields_submitted"]["city"] = "provided"

            # Years of experience (numeric fields)
            exp_fields = page.locator(
                "input[id*='experience'], input[placeholder*='years']"
            ).all()
            for exp_field in exp_fields:
                if exp_field.is_visible(timeout=500) and not exp_field.input_value():
                    exp_field.fill(
                        str(int(candidate_data.get("total_experience_years", 3)))
                    )
                    receipt["fields_submitted"]["experience"] = "provided"
                    _random_delay(200, 400)

            # Open text / textarea answers
            textareas = page.locator("textarea").all()
            for ta in textareas:
                if ta.is_visible(timeout=500) and not ta.input_value():
                    # Match question to prepared answers
                    label = ""
                    try:
                        label_id = ta.get_attribute("aria-labelledby") or ""
                        label_el = page.locator(f"#{label_id}").first
                        if label_el.count():
                            label = label_el.inner_text().lower()
                    except Exception:
                        pass

                    answer = ""
                    for qa in candidate_data.get("open_text_answers", []):
                        if any(
                            word in label
                            for word in qa.get("question", "").lower().split()[:3]
                        ):
                            answer = qa.get("answer", "")
                            break

                    if not answer and candidate_data.get("cover_letter"):
                        answer = candidate_data["cover_letter"][:1000]

                    if answer:
                        ta.fill(answer[:2000])
                        receipt["fields_submitted"]["open_text"] = "provided"
                        _random_delay(500, 800)

            # Radio buttons — work authorisation
            radio_labels = page.locator("label").all()
            for label in radio_labels:
                try:
                    text = label.inner_text().lower()
                    if any(word in text for word in ["authorised", "authorized", "eligible", "legally"]):
                        radio = page.locator(f"input[type='radio'][id='{label.get_attribute('for')}']")
                        if radio.count() and not radio.is_checked():
                            radio.check()
                            _random_delay(200, 400)
                except Exception:
                    continue

            # Select dropdowns — defaults
            selects = page.locator("select").all()
            for sel_el in selects:
                if sel_el.is_visible(timeout=500):
                    try:
                        options = sel_el.locator("option").all()
                        if options and len(options) > 1:
                            # Pick first non-empty option
                            for opt in options[1:]:
                                val = opt.get_attribute("value")
                                if val:
                                    sel_el.select_option(val)
                                    break
                    except Exception:
                        pass

            # Click Next / Review
            if next_btn.is_visible(timeout=2000):
                next_btn.click()
                _random_delay(1000, 2000)
            else:
                # No next button and no submit — may be done or stuck
                logger.warning("linkedin_apply_stuck", step=step)
                break

        # ── Step 3: Capture confirmation ──────────────────────────────
        if receipt["status"] == "applied":
            confirm_selectors = [
                "div[class*='post-apply']",
                "h2:has-text('Your application was sent')",
                "div:has-text('Application submitted')",
            ]
            for sel in confirm_selectors:
                try:
                    el = page.locator(sel).first
                    if el.is_visible(timeout=5000):
                        receipt["portal_response"] = el.inner_text().strip()[:300]
                        break
                except Exception:
                    continue

        logger.info(
            "linkedin_apply_complete",
            status=receipt["status"],
            steps_taken=step,
            company=job_data.get("company"),
        )

    except PWTimeout as e:
        logger.error("linkedin_apply_timeout", error=str(e))
        receipt["status"] = "timeout"
    except Exception as e:
        logger.error("linkedin_apply_error", error=str(e))
        receipt["status"] = f"error: {str(e)[:100]}"

    return receipt
