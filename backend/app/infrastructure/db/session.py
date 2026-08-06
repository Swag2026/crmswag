import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

settings = get_settings()

# On Vercel, each request may hit a different (or cold) serverless
# instance, so an in-process connection pool mostly just accumulates
# stale connections. NullPool opens a fresh connection per request and
# relies on the DB-side pooler (Neon's pooled connection string) instead
# — same pattern used for any serverless deployment target, not just Vercel.
_is_serverless = bool(os.environ.get("VERCEL"))
engine = create_engine(settings.database_url, poolclass=NullPool if _is_serverless else None, pool_pre_ping=not _is_serverless)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
