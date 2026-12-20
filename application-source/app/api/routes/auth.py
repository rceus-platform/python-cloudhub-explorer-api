"""Authentication API Module.

Responsibilities:
- Handle user registration and password hashing
- Manage user login and JWT generation
- Provide password verification helpers
- Expose auth configuration status for frontend discovery
- Handle Google OAuth app-level login flow

Boundaries:
- Does not handle token verification (delegated to core.security)
- Does not handle database session management (delegated to db.session)
- Does not handle GDrive account linking (delegated to accounts route)
"""

import logging
import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from google_auth_oauthlib.flow import Flow  # type: ignore[import]
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db import models, schemas
from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter()

_GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


def _build_google_flow() -> Flow:
    """Build a Google OAuth flow for app-level login."""

    return Flow.from_client_config(  # type: ignore[no-untyped-call]
        {
            "web": {
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=_GOOGLE_SCOPES,
    )


def _is_email_allowed(email: str) -> bool:
    """Check if the email is in the allowed login list."""

    allowed = settings.ALLOWED_LOGIN_EMAILS.strip()
    if allowed == "*":
        return True
    allowed_list = [e.strip().lower() for e in allowed.split(",") if e.strip()]
    return email.lower() in allowed_list


@router.get("/status")
def auth_status():
    """Return whether authentication is required (public, no auth needed)."""

    return {"require_auth": settings.REQUIRE_AUTH}


@router.post("/register", response_model=schemas.UserResponse)
def register(user: schemas.UserCreate, db: Annotated[Session, Depends(get_db)]):
    """Create a new user account with hashed credentials."""

    existing_user = db.query(models.User).filter(models.User.username == user.username).first()

    if existing_user:
        raise HTTPException(status_code=400, detail="User already exists")

    new_user = models.User(
        username=user.username,
        password_hash=hash_password(user.password),
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@router.post("/login", response_model=schemas.TokenResponse)
def login(user: schemas.UserLogin, db: Annotated[Session, Depends(get_db)]):
    """Authenticate a user and return a JWT access token."""

    db_user = db.query(models.User).filter(models.User.username == user.username).first()

    if not db_user or not verify_password(user.password, str(db_user.password_hash)):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"user_id": db_user.id})

    return {"access_token": token, "token_type": "bearer"}


@router.get("/google/login")
def google_login():
    """Initiate Google OAuth for app-level login (no auth required)."""

    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=503,
            detail="Google OAuth not configured",
        )

    flow = _build_google_flow()
    flow.redirect_uri = settings.GOOGLE_AUTH_REDIRECT_URI

    auth_url, _ = flow.authorization_url(  # type: ignore[no-untyped-call]
        access_type="offline",
        prompt="consent",
    )

    return {"auth_url": auth_url}


@router.get("/google/callback")
def google_callback(code: str, db: Annotated[Session, Depends(get_db)]):
    """Handle Google OAuth callback, find/create user, issue JWT."""

    # Relax token scope validation for Google OAuth
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

    flow = _build_google_flow()
    flow.redirect_uri = settings.GOOGLE_AUTH_REDIRECT_URI
    flow.fetch_token(code=code)  # type: ignore[no-untyped-call]
    credentials = flow.credentials

    # Fetch user email from Google userinfo
    import httpx

    resp = httpx.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {credentials.token}"},
    )
    if resp.status_code != 200:
        logger.error("Failed to fetch Google userinfo: %s", resp.text)
        raise HTTPException(
            status_code=500,
            detail="Failed to fetch Google account info",
        )

    userinfo = resp.json()
    email = userinfo.get("email", "")

    if not email:
        raise HTTPException(
            status_code=400,
            detail="Google account has no email",
        )

    if not _is_email_allowed(email):
        return HTMLResponse(
            content=_error_html("Access denied. Your email is not authorized."),
            status_code=403,
        )

    # Find or create user
    user = db.query(models.User).filter(models.User.username == email).first()

    if not user:
        user = models.User(username=email, password_hash=None)
        db.add(user)
        db.commit()
        db.refresh(user)
        logger.info("Created new user via Google login: %s", email)

    token = create_access_token({"user_id": user.id})

    return HTMLResponse(content=_success_html(token))


def _success_html(token: str) -> str:
    """HTML page that sends the JWT to the opener window via postMessage."""

    return f"""
    <html>
        <body style="background:#050505;color:#fff;
            font-family:system-ui;display:flex;
            align-items:center;justify-content:center;
            height:100vh;margin:0">
            <p>Signing you in...</p>
        </body>
        <script>
            if (window.opener) {{
                window.opener.postMessage(
                    {{ type: 'google-auth-success', token: '{token}' }},
                    '*'
                );
                window.close();
            }} else {{
                document.body.innerHTML =
                    '<h2>Success</h2>'
                    + '<p>Signed in. You can close this tab.</p>';
            }}
        </script>
    </html>
    """


def _error_html(message: str) -> str:
    """HTML page that displays an error in the popup."""

    return f"""
    <html>
        <body style="background:#050505;color:#ff3b30;
            font-family:system-ui;display:flex;
            align-items:center;justify-content:center;
            height:100vh;margin:0">
            <p>{message}</p>
        </body>
        <script>
            setTimeout(function() {{ window.close(); }}, 3000);
        </script>
    </html>
    """
