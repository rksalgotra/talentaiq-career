"""
Proxy manager — Webshare India residential proxy rotation.
In development (ENVIRONMENT=development): no proxy, direct connection.
In production: routes through Webshare's rotating residential pool,
targeted to Indian cities via username-encoded geo parameters.

Webshare username format: {username}-{country_code}-{geo_params}-{session_id}
e.g. "myuser-in-city_mumbai-rotate" — see https://apidocs.webshare.io/proxy-connection
"""
import random
from app.core.config import settings

INDIA_CITIES = [
    "mumbai", "delhi", "bengaluru", "chennai",
    "hyderabad", "pune", "kolkata", "ahmedabad",
]


def get_proxy_config() -> dict | None:
    """
    Returns Playwright proxy config dict or None for dev.
    Rotates city on each call for IP diversity within India.
    """
    if settings.environment == "development":
        return None
    if not settings.webshare_username or not settings.webshare_password:
        return None

    city = random.choice(INDIA_CITIES)
    return {
        "server": "http://p.webshare.io:80",
        "username": f"{settings.webshare_username}-in-city_{city}-rotate",
        "password": settings.webshare_password,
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
