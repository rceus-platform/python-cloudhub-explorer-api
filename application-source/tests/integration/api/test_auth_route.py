"""Tests for authentication routes."""

from unittest.mock import MagicMock, patch

from app.db import models


def test_register_success(client, mock_db):
    """Test successful user registration."""

    mock_db._query_results[models.User] = []

    def mock_refresh(obj):
        obj.id = 1
        return obj

    mock_db.refresh.side_effect = mock_refresh

    payload = {"username": "newuser", "password": "password123"}
    response = client.post("/auth/register", json=payload)

    assert response.status_code == 200
    assert response.json()["username"] == "newuser"
    assert response.json()["id"] == 1
    mock_db.add.assert_called_once()
    mock_db.commit.assert_called_once()


def test_register_existing(client, mock_db):
    """Test registration with an existing username."""

    mock_db._query_results[models.User] = [models.User(username="existing")]

    payload = {"username": "existing", "password": "password123"}
    response = client.post("/auth/register", json=payload)

    assert response.status_code == 400
    assert response.json()["detail"] == "User already exists"


def test_login_success(client, mock_db):
    """Test successful user login."""

    user = models.User(id=1, username="test", password_hash="hashed")
    mock_db._query_results[models.User] = [user]

    with (
        patch("app.api.routes.auth.verify_password", return_value=True),
        patch("app.api.routes.auth.create_access_token", return_value="fake_token"),
    ):
        payload = {"username": "test", "password": "password123"}
        response = client.post("/auth/login", json=payload)

        assert response.status_code == 200
        assert response.json()["access_token"] == "fake_token"


def test_login_invalid_credentials(client, mock_db):
    """Test login with invalid credentials."""

    mock_db._query_results[models.User] = []

    payload = {"username": "wrong", "password": "password123"}
    response = client.post("/auth/login", json=payload)

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_auth_status_returns_require_auth(client):
    """Test that /auth/status returns the current REQUIRE_AUTH setting."""

    response = client.get("/auth/status")

    assert response.status_code == 200
    data = response.json()
    assert "require_auth" in data
    assert isinstance(data["require_auth"], bool)


def test_auth_status_when_disabled(client):
    """Test /auth/status returns false when REQUIRE_AUTH is disabled."""

    with patch("app.api.routes.auth.settings") as mock_settings:
        mock_settings.REQUIRE_AUTH = False
        response = client.get("/auth/status")

    assert response.status_code == 200
    assert response.json()["require_auth"] is False


def test_auth_status_when_enabled(client):
    """Test /auth/status returns true when REQUIRE_AUTH is enabled."""

    with patch("app.api.routes.auth.settings") as mock_settings:
        mock_settings.REQUIRE_AUTH = True
        response = client.get("/auth/status")

    assert response.status_code == 200
    assert response.json()["require_auth"] is True


def test_google_login_not_configured(client):
    """Test Google login when Google client ID is not configured."""

    with patch("app.api.routes.auth.settings") as mock_settings:
        mock_settings.GOOGLE_CLIENT_ID = ""
        response = client.get("/auth/google/login")

    assert response.status_code == 503
    assert response.json()["detail"] == "Google OAuth not configured"


def test_google_login_success(client):
    """Test Google login initiating OAuth flow and returning auth_url."""

    with patch("app.api.routes.auth.settings") as mock_settings:
        mock_settings.GOOGLE_CLIENT_ID = "test-client-id"
        mock_settings.GOOGLE_AUTH_REDIRECT_URI = "http://localhost:8000/auth/google/callback"
        with patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow:
            mock_flow.return_value.authorization_url.return_value = (
                "https://accounts.google.com/o/oauth2/auth?test=1",
                "state",
            )
            response = client.get("/auth/google/login")

    assert response.status_code == 200
    assert "auth_url" in response.json()
    assert response.json()["auth_url"] == "https://accounts.google.com/o/oauth2/auth?test=1"


def test_google_callback_userinfo_fail(client):
    """Test Google callback when fetching userinfo fails."""

    with patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow:
        flow_inst = mock_flow.return_value
        flow_inst.credentials.token = "fake-token"
        mock_resp = MagicMock()
        mock_resp.status_code = 400
        mock_resp.text = "Bad Request"
        with patch("httpx.get", return_value=mock_resp):
            response = client.get("/auth/google/callback?code=testcode")

    assert response.status_code == 500
    assert response.json()["detail"] == "Failed to fetch Google account info"


def test_google_callback_no_email(client):
    """Test Google callback when userinfo returns no email."""

    with patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow:
        flow_inst = mock_flow.return_value
        flow_inst.credentials.token = "fake-token"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {}
        with patch("httpx.get", return_value=mock_resp):
            response = client.get("/auth/google/callback?code=testcode")

    assert response.status_code == 400
    assert response.json()["detail"] == "Google account has no email"


def test_google_callback_disallowed_email(client):
    """Test Google callback when email is not on the allowlist."""

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"email": "stranger@example.com"}

    with (
        patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow,
        patch("httpx.get", return_value=mock_resp),
        patch("app.api.routes.auth.settings") as mock_settings,
    ):
        flow_inst = mock_flow.return_value
        flow_inst.credentials.token = "fake-token"
        mock_settings.ALLOWED_LOGIN_EMAILS = "admin@example.com"
        response = client.get("/auth/google/callback?code=testcode")

    assert response.status_code == 403
    assert "Access denied" in response.text


def test_google_callback_new_user_success(client, mock_db):
    """Test Google callback creating a new user and returning JWT in HTML."""

    mock_db._query_results[models.User] = []

    def mock_refresh(obj):
        obj.id = 42
        return obj

    mock_db.refresh.side_effect = mock_refresh

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"email": "newuser@example.com"}

    with (
        patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow,
        patch("httpx.get", return_value=mock_resp),
        patch("app.api.routes.auth.create_access_token", return_value="jwt-token-42"),
    ):
        flow_inst = mock_flow.return_value
        flow_inst.credentials.token = "fake-token"
        response = client.get("/auth/google/callback?code=testcode")

    assert response.status_code == 200
    assert "google-auth-success" in response.text
    assert "jwt-token-42" in response.text
    mock_db.add.assert_called_once()
    mock_db.commit.assert_called_once()


def test_google_callback_existing_user_success(client, mock_db):
    """Test Google callback logging in an existing user."""

    existing_user = models.User(id=7, username="existing@example.com", password_hash=None)
    mock_db._query_results[models.User] = [existing_user]

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"email": "existing@example.com"}

    with (
        patch("google_auth_oauthlib.flow.Flow.from_client_config") as mock_flow,
        patch("httpx.get", return_value=mock_resp),
        patch("app.api.routes.auth.create_access_token", return_value="jwt-token-7"),
    ):
        flow_inst = mock_flow.return_value
        flow_inst.credentials.token = "fake-token"
        response = client.get("/auth/google/callback?code=testcode")

    assert response.status_code == 200
    assert "google-auth-success" in response.text
    assert "jwt-token-7" in response.text
    mock_db.add.assert_not_called()
