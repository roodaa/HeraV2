"""Tests de l'assistant de premier démarrage et des paramètres d'instance."""

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.config.settings import get_settings
from app.models import FacteurEmissionTransport, Permission, Role, User

SETUP_PAYLOAD = {
    "organisation": {"nom": "ACME Industrie", "pays": "fr", "annee_reference": 2024},
    "admin": {
        "email": "rse@acme.local",
        "first_name": "Alice",
        "last_name": "Martin",
        "password": "un-mot-de-passe-solide",
    },
}


@pytest.fixture
def setup_token():
    settings = get_settings()
    previous = settings.setup_token
    settings.setup_token = "jeton-secret"
    yield "jeton-secret"
    settings.setup_token = previous


class TestSetup:
    @pytest.mark.asyncio
    async def test_status_on_fresh_instance(self, client: AsyncClient):
        response = await client.get("/api/v1/setup/status")

        assert response.status_code == 200
        data = response.json()
        assert data["initialized"] is False
        assert data["setup_token_required"] is False

    @pytest.mark.asyncio
    async def test_setup_creates_organisation_admin_and_referentials(
        self, client: AsyncClient, db_session
    ):
        response = await client.post("/api/v1/setup", json=SETUP_PAYLOAD)

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["organisation"]["nom"] == "ACME Industrie"
        assert data["organisation"]["pays"] == "FR"

        admin = (await db_session.execute(select(User))).scalar_one()
        assert admin.email == "rse@acme.local"
        assert admin.is_superuser
        assert [r.code for r in admin.roles] == ["admin"]
        assert (await db_session.scalar(select(func.count()).select_from(Permission))) > 0
        assert (await db_session.scalar(select(func.count()).select_from(Role))) > 0
        assert (
            await db_session.scalar(select(func.count()).select_from(FacteurEmissionTransport))
        ) > 0

        status = (await client.get("/api/v1/setup/status")).json()
        assert status["initialized"] is True

    @pytest.mark.asyncio
    async def test_admin_can_log_in_after_setup(self, client: AsyncClient):
        await client.post("/api/v1/setup", json=SETUP_PAYLOAD)

        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "rse@acme.local", "password": "un-mot-de-passe-solide"},
        )

        assert response.status_code == 200
        token = response.json()["access_token"]
        me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.json()["is_superuser"] is True

    @pytest.mark.asyncio
    async def test_setup_is_locked_once_done(self, client: AsyncClient):
        first = await client.post("/api/v1/setup", json=SETUP_PAYLOAD)
        assert first.status_code == 201

        payload = {**SETUP_PAYLOAD, "admin": {**SETUP_PAYLOAD["admin"], "email": "pirate@x.local"}}
        second = await client.post("/api/v1/setup", json=payload)

        assert second.status_code == 409

    @pytest.mark.asyncio
    async def test_setup_rejects_weak_password_and_bad_country(self, client: AsyncClient):
        payload = {
            "organisation": {"nom": "ACME", "pays": "France"},
            "admin": {**SETUP_PAYLOAD["admin"], "password": "court"},
        }

        response = await client.post("/api/v1/setup", json=payload)

        assert response.status_code == 422
        fields = {err["loc"][-1] for err in response.json()["detail"]}
        assert fields == {"pays", "password"}

    @pytest.mark.asyncio
    async def test_setup_token_required_when_configured(self, client: AsyncClient, setup_token):
        status = (await client.get("/api/v1/setup/status")).json()
        assert status["setup_token_required"] is True

        missing = await client.post("/api/v1/setup", json=SETUP_PAYLOAD)
        wrong = await client.post(
            "/api/v1/setup", json=SETUP_PAYLOAD, headers={"X-Setup-Token": "mauvais"}
        )
        ok = await client.post(
            "/api/v1/setup", json=SETUP_PAYLOAD, headers={"X-Setup-Token": setup_token}
        )

        assert missing.status_code == 403
        assert wrong.status_code == 403
        assert ok.status_code == 201


class TestInstance:
    @pytest.mark.asyncio
    async def test_public_info_before_setup(self, client: AsyncClient):
        response = await client.get("/api/v1/instance")

        assert response.status_code == 200
        data = response.json()
        assert data["initialized"] is False
        assert data["organisation"] is None
        assert data["auth_provider"] == "local"

    @pytest.mark.asyncio
    async def test_public_info_after_setup(self, client: AsyncClient):
        await client.post("/api/v1/setup", json=SETUP_PAYLOAD)

        data = (await client.get("/api/v1/instance")).json()

        assert data["initialized"] is True
        assert data["organisation"]["nom"] == "ACME Industrie"

    @pytest.mark.asyncio
    async def test_update_requires_admin_settings(
        self, client: AsyncClient, user_auth_headers: dict
    ):
        await client.post("/api/v1/setup", json=SETUP_PAYLOAD)

        response = await client.put(
            "/api/v1/instance", json={"nom": "Autre"}, headers=user_auth_headers
        )

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_admin_updates_organisation(self, client: AsyncClient):
        await client.post("/api/v1/setup", json=SETUP_PAYLOAD)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "rse@acme.local", "password": "un-mot-de-passe-solide"},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        response = await client.put(
            "/api/v1/instance", json={"nom": "ACME Group", "pays": "be"}, headers=headers
        )

        assert response.status_code == 200
        assert response.json()["nom"] == "ACME Group"
        assert response.json()["pays"] == "BE"
