from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.redis_client import cache_client
from app.routers import ai, applications, extension, jobs, outreach, pdf, profile
from app.seed import seed_initial_data

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="ApplyOS backend API for Profile Vault, Gemini AI Resume Tailoring, PDF Generation, and Chrome Extension Auto-Fill.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=r"^(?:chrome-extension://.*|https://(?:[a-z0-9-]+\.)+vercel\.app)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profile.router)
app.include_router(applications.router)
app.include_router(ai.router)
app.include_router(pdf.router)
app.include_router(extension.router)
app.include_router(outreach.router)
app.include_router(jobs.router)


@app.get("/health", tags=["System"])
def health_check() -> dict:
    db_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    redis_ok = cache_client.ping()
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "redis": "connected" if redis_ok else "memory_fallback",
        "gemini_configured": settings.has_gemini_key,
    }
