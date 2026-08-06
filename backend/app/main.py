from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.routers import (
    ai,
    aging,
    audit,
    auth,
    collection_cases,
    collectors,
    cron,
    customers,
    dashboard,
    forecast,
    notifications,
    notifications_channels,
    regions,
    reports,
    risk,
    search,
    settings as settings_router,
)
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title="منصة تحليل الديون والتحصيل", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(aging.router, prefix="/api/v1")
app.include_router(customers.router, prefix="/api/v1")
app.include_router(collection_cases.router, prefix="/api/v1")
app.include_router(collectors.router, prefix="/api/v1")
app.include_router(search.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(risk.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(cron.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
app.include_router(notifications_channels.router, prefix="/api/v1")
app.include_router(regions.router, prefix="/api/v1")
app.include_router(forecast.router, prefix="/api/v1")
app.include_router(settings_router.router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok"}
