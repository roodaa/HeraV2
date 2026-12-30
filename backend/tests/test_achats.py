"""Tests pour l'API des achats."""

from datetime import date
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.models import User
from app.models.achat import Achat
from app.models.facteur_emission import FacteurEmissionNacres
from app.services.co2_service import DEFAULT_FACTEUR_ACHAT, CO2Service


@pytest_asyncio.fixture
async def facteurs_nacres(db_session) -> list[FacteurEmissionNacres]:
    """Crée les facteurs d'émission NACRES de test."""
    CO2Service.clear_cache()
    facteurs = [
        FacteurEmissionNacres(
            code_nacres=code,
            libelle=libelle,
            facteur_kg_par_euro=facteur,
            source="Test ADEME",
            date_debut=date(2024, 1, 1),
            is_active=True,
        )
        for code, libelle, facteur in [
            ("A01", "Produits chimiques", Decimal("0.5")),
            ("B02", "Équipements de laboratoire", Decimal("0.8")),
        ]
    ]
    db_session.add_all(facteurs)
    await db_session.commit()
    yield facteurs
    CO2Service.clear_cache()


async def make_achat(db_session, user: User, **kwargs) -> Achat:
    values = {
        "date_achat": date(2024, 3, 15),
        "description": "Achat de test",
        "montant_euros": Decimal("100.00"),
        "impact_co2_kg": Decimal("50.000"),
        "user_id": user.id,
    }
    values.update(kwargs)
    achat = Achat(**values)
    db_session.add(achat)
    await db_session.commit()
    await db_session.refresh(achat)
    return achat


class TestListAchats:
    @pytest.mark.asyncio
    async def test_list_achats_empty(self, client: AsyncClient, auth_headers: dict):
        response = await client.get("/api/v1/achats", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["items"] == []

    @pytest.mark.asyncio
    async def test_list_achats_with_data(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        await make_achat(db_session, admin_user, description="Écran")
        await make_achat(db_session, admin_user, description="Réactifs")

        response = await client.get("/api/v1/achats", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert {a["description"] for a in data["items"]} == {"Écran", "Réactifs"}

    @pytest.mark.asyncio
    async def test_list_achats_filter_categorie(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        await make_achat(db_session, admin_user, categorie="equipement")
        await make_achat(db_session, admin_user, categorie="consommable")

        response = await client.get(
            "/api/v1/achats", params={"categorie": "equipement"}, headers=auth_headers
        )

        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["categorie"] == "equipement"

    @pytest.mark.asyncio
    async def test_list_achats_filter_date_range(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        await make_achat(
            db_session, admin_user, description="Janvier", date_achat=date(2024, 1, 10)
        )
        await make_achat(db_session, admin_user, description="Juin", date_achat=date(2024, 6, 10))

        response = await client.get(
            "/api/v1/achats",
            params={"date_debut": "2024-05-01", "date_fin": "2024-07-01"},
            headers=auth_headers,
        )

        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["description"] == "Juin"

    @pytest.mark.asyncio
    async def test_list_achats_requires_permission(
        self, client: AsyncClient, user_auth_headers: dict
    ):
        response = await client.get("/api/v1/achats", headers=user_auth_headers)

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_list_achats_requires_auth(self, client: AsyncClient):
        response = await client.get("/api/v1/achats")

        assert response.status_code == 401


class TestCreateAchat:
    @pytest.mark.asyncio
    async def test_create_achat_with_nacres(
        self, client: AsyncClient, auth_headers: dict, facteurs_nacres
    ):
        response = await client.post(
            "/api/v1/achats",
            headers=auth_headers,
            json={
                "date_achat": "2024-03-15",
                "description": "Achat de produits chimiques",
                "montant_euros": "1000.00",
                "code_nacres": "A01",
                "categorie": "consommable",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["code_nacres"] == "A01"
        assert float(data["impact_co2_kg"]) == 500.0
        assert float(data["facteur_emission"]) == 0.5

    @pytest.mark.asyncio
    async def test_create_achat_without_nacres_uses_default_factor(
        self, client: AsyncClient, auth_headers: dict
    ):
        response = await client.post(
            "/api/v1/achats",
            headers=auth_headers,
            json={
                "date_achat": "2024-03-15",
                "description": "Prestation",
                "montant_euros": "200.00",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert Decimal(data["impact_co2_kg"]) == Decimal("200") * DEFAULT_FACTEUR_ACHAT

    @pytest.mark.asyncio
    async def test_create_achat_negative_amount(self, client: AsyncClient, auth_headers: dict):
        response = await client.post(
            "/api/v1/achats",
            headers=auth_headers,
            json={"date_achat": "2024-03-15", "description": "Invalide", "montant_euros": "-10"},
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_create_achat_unknown_equipe(self, client: AsyncClient, auth_headers: dict):
        response = await client.post(
            "/api/v1/achats",
            headers=auth_headers,
            json={
                "date_achat": "2024-03-15",
                "description": "Achat",
                "montant_euros": "10",
                "equipe_id": "00000000-0000-0000-0000-000000000000",
            },
        )

        assert response.status_code == 404


class TestGetUpdateDeleteAchat:
    @pytest.mark.asyncio
    async def test_get_achat(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        achat = await make_achat(db_session, admin_user, description="Test achat")

        response = await client.get(f"/api/v1/achats/{achat.id}", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["description"] == "Test achat"
        assert data["user"]["email"] == admin_user.email

    @pytest.mark.asyncio
    async def test_get_achat_not_found(self, client: AsyncClient, auth_headers: dict):
        response = await client.get(
            "/api/v1/achats/00000000-0000-0000-0000-000000000000", headers=auth_headers
        )

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_update_achat_recalculates_impact(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User, facteurs_nacres
    ):
        achat = await make_achat(db_session, admin_user, code_nacres="A01")

        response = await client.put(
            f"/api/v1/achats/{achat.id}",
            headers=auth_headers,
            json={"montant_euros": "600.00", "code_nacres": "B02"},
        )

        assert response.status_code == 200
        data = response.json()
        assert float(data["montant_euros"]) == 600.0
        assert float(data["impact_co2_kg"]) == 480.0

    @pytest.mark.asyncio
    async def test_update_description_keeps_impact(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        achat = await make_achat(db_session, admin_user)

        response = await client.put(
            f"/api/v1/achats/{achat.id}",
            headers=auth_headers,
            json={"description": "Description modifiée"},
        )

        data = response.json()
        assert data["description"] == "Description modifiée"
        assert float(data["impact_co2_kg"]) == 50.0

    @pytest.mark.asyncio
    async def test_delete_achat_is_soft(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        achat = await make_achat(db_session, admin_user)

        response = await client.delete(f"/api/v1/achats/{achat.id}", headers=auth_headers)
        assert response.status_code == 200

        get_response = await client.get(f"/api/v1/achats/{achat.id}", headers=auth_headers)
        assert get_response.status_code == 404

        await db_session.refresh(achat)
        assert achat.deleted_at is not None


class TestAchatsReferentiels:
    @pytest.mark.asyncio
    async def test_codes_nacres(self, client: AsyncClient, auth_headers: dict, facteurs_nacres):
        response = await client.get("/api/v1/achats/codes-nacres", headers=auth_headers)

        assert response.status_code == 200
        codes = {c["code"] for c in response.json()["codes_nacres"]}
        assert codes == {"A01", "B02"}

    @pytest.mark.asyncio
    async def test_stats_summary(
        self, client: AsyncClient, auth_headers: dict, db_session, admin_user: User
    ):
        await make_achat(
            db_session,
            admin_user,
            categorie="equipement",
            montant_euros=Decimal("100"),
            impact_co2_kg=Decimal("10"),
        )
        await make_achat(
            db_session,
            admin_user,
            categorie="equipement",
            montant_euros=Decimal("200"),
            impact_co2_kg=Decimal("20"),
        )
        await make_achat(
            db_session,
            admin_user,
            categorie="consommable",
            montant_euros=Decimal("50"),
            impact_co2_kg=Decimal("5"),
        )

        response = await client.get("/api/v1/achats/stats/summary", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["total_achats"] == 3
        assert data["total_montant_euros"] == 350.0
        assert data["achats_par_categorie"] == {"equipement": 2, "consommable": 1}
        assert data["impact_par_categorie"]["equipement"] == 30.0
