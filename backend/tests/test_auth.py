"""
Tests for the auth routes: register, login, /me, refresh, logout.

Uses an in-memory SQLite DB via the same ASGI test-client pattern
as test_chat.py.
"""
import os
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_auth.db")

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import select

import core.database as database
from core.database import Base


TEST_EMAIL    = "authtest@example.com"
TEST_PASSWORD = "AuthTest1!"           # meets validate_password_strength
TEST_NAME     = "Auth Tester"


@pytest.fixture
async def client(tmp_path):
    """Full app wired to an isolated in-memory SQLite DB."""
    import models  # noqa: F401 — registers all ORM models

    db_url = f"sqlite+aiosqlite:///{tmp_path}/auth_test.db"
    engine = create_async_engine(db_url, future=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from contextlib import asynccontextmanager

    # Save originals so we can restore after each test
    _orig_get_db_context = database.get_db_context
    _orig_engine = database._engine
    _orig_session_maker = database._session_maker

    @asynccontextmanager
    async def _ctx():
        async with session_factory() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise
            finally:
                await s.close()

    database.get_db_context = _ctx
    database._engine = engine
    database._session_maker = session_factory

    from main import create_app
    app = create_app()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        # Restore module state completely so later test modules get fresh engines
        database.get_db_context = _orig_get_db_context
        database._engine = _orig_engine
        database._session_maker = _orig_session_maker
        await engine.dispose()


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------

class TestRegister:

    @pytest.mark.asyncio
    async def test_register_success(self, client):
        resp = await client.post("/api/v1/auth/register", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
            "full_name": TEST_NAME,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["email"] == TEST_EMAIL
        assert data["user"]["full_name"] == TEST_NAME
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_register_duplicate_email(self, client):
        payload = {"email": TEST_EMAIL, "password": TEST_PASSWORD}
        await client.post("/api/v1/auth/register", json=payload)
        resp = await client.post("/api/v1/auth/register", json=payload)
        assert resp.status_code == 400
        assert resp.json()["code"] == "EMAIL_TAKEN"

    @pytest.mark.asyncio
    async def test_register_weak_password(self, client):
        resp = await client.post("/api/v1/auth/register", json={
            "email": "weak@example.com",
            "password": "short",
        })
        assert resp.status_code == 400
        assert resp.json()["code"] == "WEAK_PASSWORD"


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

class TestLogin:

    @pytest.fixture(autouse=True)
    async def _seed(self, client):
        """Register the test user before each login test."""
        await client.post("/api/v1/auth/register", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
            "full_name": TEST_NAME,
        })

    @pytest.mark.asyncio
    async def test_login_success(self, client):
        resp = await client.post("/api/v1/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["email"] == TEST_EMAIL
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_login_last_login_at_set(self, client):
        resp = await client.post("/api/v1/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        assert resp.status_code == 200
        assert resp.json()["user"]["last_login_at"] is not None

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, client):
        resp = await client.post("/api/v1/auth/login", json={
            "email": TEST_EMAIL,
            "password": "WrongPass1!",
        })
        assert resp.status_code == 401
        assert resp.json()["code"] == "INVALID_CREDENTIALS"

    @pytest.mark.asyncio
    async def test_login_unknown_email(self, client):
        resp = await client.post("/api/v1/auth/login", json={
            "email": "nobody@example.com",
            "password": TEST_PASSWORD,
        })
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# /me
# ---------------------------------------------------------------------------

class TestMe:

    @pytest.mark.asyncio
    async def test_me_with_valid_token(self, client):
        # Register + login to get a token
        await client.post("/api/v1/auth/register", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        login_resp = await client.post("/api/v1/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        token = login_resp.json()["access_token"]

        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == TEST_EMAIL
        assert "id" in data
        assert "role" in data

    @pytest.mark.asyncio
    async def test_me_no_token_returns_dev_user(self, client):
        resp = await client.get("/api/v1/auth/me")
        assert resp.status_code == 200
        # Dev fallback: returns something (not an error)
        assert "id" in resp.json()

    @pytest.mark.asyncio
    async def test_me_invalid_token_returns_dev_fallback(self, client):
        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
        )
        assert resp.status_code == 200
        assert "id" in resp.json()


# ---------------------------------------------------------------------------
# Refresh
# ---------------------------------------------------------------------------

class TestRefresh:

    @pytest.mark.asyncio
    async def test_refresh_issues_new_access_token(self, client):
        reg = await client.post("/api/v1/auth/register", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        refresh_token = reg.json()["refresh_token"]

        resp = await client.post("/api/v1/auth/refresh", json={
            "refresh_token": refresh_token,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["access_token"] != reg.json()["access_token"]

    @pytest.mark.asyncio
    async def test_refresh_with_access_token_rejected(self, client):
        reg = await client.post("/api/v1/auth/register", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        access_token = reg.json()["access_token"]

        resp = await client.post("/api/v1/auth/refresh", json={
            "refresh_token": access_token,  # wrong token type
        })
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

class TestLogout:

    @pytest.mark.asyncio
    async def test_logout_returns_200(self, client):
        resp = await client.post("/api/v1/auth/logout")
        assert resp.status_code == 200
