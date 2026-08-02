from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import structlog

from app.core.config import settings
from app.core.database import check_db_health
from app.core.redis import check_redis_health, close_redis
from app.api.v1.endpoints import resume, match, apply, account, webhook

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("talentaiq_career_startup", environment=settings.environment)

    # Only init Sentry if a real DSN is provided
    if settings.sentry_dsn and "your-career" not in settings.sentry_dsn:
        import sentry_sdk
        sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment)

    yield
    await close_redis()
    logger.info("talentaiq_career_shutdown")


app = FastAPI(
    title="TalentAIQ Career API",
    version="1.0.0",
    description="AI job application agent for India — career.talentaiq.in",
    lifespan=lifespan,
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://talentaiq.in",
        "https://career.talentaiq.in",
        "http://localhost:3001",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(429)
async def rate_limit_handler(request: Request, exc):
    return JSONResponse(
        status_code=429,
        content={"detail": str(exc.detail)},
        headers=getattr(exc, 'headers', {}) or {},
    )

app.include_router(resume.router,  prefix="/api/v1/resume",   tags=["Resume"])
app.include_router(match.router,   prefix="/api/v1/match",    tags=["Match"])
app.include_router(apply.router,   prefix="/api/v1/apply",    tags=["Apply"])
app.include_router(account.router, prefix="/api/v1/account",  tags=["Account"])
app.include_router(webhook.router, prefix="/api/v1/webhook",  tags=["Webhook"])

@app.get("/health", tags=["Health"])
async def health():
    db_ok = await check_db_health()
    redis_ok = await check_redis_health()
    return {
        "status": "ok" if (db_ok and redis_ok) else "degraded",
        "db": "ok" if db_ok else "error",
        "redis": "ok" if redis_ok else "error",
        "environment": settings.environment,
        "product": "TalentAIQ Career",
        "version": "1.0.0",
    }
