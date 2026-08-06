import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine, SessionLocal
from app.models import User, UserRole
from app.auth import hash_password
from app.routers import auth_router, drivers_router, orders_router

app = FastAPI(title="Delivery Route Planner API")

origins = os.getenv("CORS_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(drivers_router.router)
app.include_router(orders_router.router)


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    _bootstrap_admin()


def _bootstrap_admin():
    """Creates a default admin user on first run, from env vars, if none exists."""
    db = SessionLocal()
    try:
        has_admin = db.query(User).filter(User.role == UserRole.admin).first()
        if has_admin:
            return
        admin_username = os.getenv("BOOTSTRAP_ADMIN_USERNAME")
        admin_password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD")
        if not admin_username or not admin_password:
            return  # nothing to bootstrap, create manually via DB if needed
        admin = User(
            username=admin_username,
            password_hash=hash_password(admin_password),
            full_name="Admin",
            role=UserRole.admin,
            is_active=True,
        )
        db.add(admin)
        db.commit()
    finally:
        db.close()


@app.get("/")
def health():
    return {"status": "ok"}
