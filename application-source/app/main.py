"""CloudHub Explorer API Entry Point.

Responsibilities:
- Initialize the FastAPI application and mount middleware
- Register API routers for auth, accounts, files, and video
- Manage database initialization and server lifecycle events

Boundaries:
- Does not handle business logic or data validation (delegated to routes/services)
- Does not handle raw database queries (delegated to models/session)
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import accounts, auth, files, images, items, video
from app.core.config import settings
from app.core.dependencies import get_current_user, get_current_user_dev
from app.db.init_db import ensure_schema_compatibility, init_admin_user
from app.db.models import Base
from app.db.session import SessionLocal, engine
from app.services import background_service

# Configure standard logging
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:     %(message)s",
)
logger = logging.getLogger(__name__)

# Initialize database schema
Base.metadata.create_all(bind=engine)

# Initialize mandatory records (e.g. admin user)
with SessionLocal() as db:
    ensure_schema_compatibility(db)
    init_admin_user(db)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Manage application startup and shutdown events."""

    # Startup
    await background_service.start_worker()
    logger.info("Server started successfully")
    yield
    # Shutdown
    logger.info("Server shutting down")


app = FastAPI(
    title="CloudHub Explorer API",
    description="Unified Cloud File Explorer Backend",
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS with environment-aware origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)

# Mount Routers
app.include_router(auth.router, prefix="/auth", tags=["Auth"])
app.include_router(accounts.router, prefix="/accounts", tags=["Accounts"])
app.include_router(files.router, prefix="/files", tags=["Files"])
app.include_router(images.router, prefix="/images", tags=["Images"])
app.include_router(video.router, prefix="/video", tags=["Video"])
app.include_router(items.router, prefix="/items", tags=["Items"])

# Serve static assets (placeholders, etc.)
app.mount("/assets", StaticFiles(directory="assets"), name="assets")

# Auth bypass when REQUIRE_AUTH is disabled
if not settings.REQUIRE_AUTH:
    from app.core.dependencies import get_current_user_optional

    app.dependency_overrides[get_current_user] = get_current_user_dev
    app.dependency_overrides[get_current_user_optional] = get_current_user_dev


@app.get("/")
def root():
    """Health check endpoint."""

    return {"message": "CloudHub Explorer API is running"}
