"""
Proxy manager — Oxylabs India residential proxy rotation.
In development (ENVIRONMENT=development): no proxy, direct connection.
In production: routes through Oxylabs India residential IP pool.
"""
import random
from app.core.config import settings


INDIA_CITIES = [
    "Mumbai", "Delhi", "Bengaluru", "Chennai",
    "Hyderabad", "Pune", "Kolkata", "Ahmedabad",
]


def get_proxy_config() -> dict | None:
    """
    Returns Playwright proxy config dict or None for dev.
    Rotates city on each call for IP diversity.
    """
    if settings.environment == "development":
        return None

    if not settings.oxylabs_username or not settings.oxylabs_password:
        return None

    city = random.choice(INDIA_CITIES)

    return {
        "server": "https://pr.oxylabs.io:7777",
        "username": f"customer-{settings.oxylabs_username}-cc-IN-city-{city}",
        "password": settings.oxylabs_password,
    }


def get_browser_args() -> list[str]:
    """Anti-detection browser launch args."""
    return [
        "--no-sandbox",
        "--disable-blink-features=AutomationControlled",
        "--disable-infobars",
        "--disable-extensions",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--window-size=1280,800",
    ]


def get_context_options() -> dict:
    """Playwright browser context options — mimics real Indian user."""
    return {
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "viewport": {"width": 1280, "height": 800},
        "locale": "en-IN",
        "timezone_id": "Asia/Kolkata",
        "extra_http_headers": {
            "Accept-Language": "en-IN,en;q=0.9",
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,image/webp,*/*;q=0.8"
            ),
        },
    }
