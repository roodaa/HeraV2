"""Tests des métriques annuelles et du bilan carbone."""

from datetime import date
from decimal import Decimal

import pytest

from app.models import Achat, Equipe, Materiel, Mission
from app.models.mission import StatutMission
from app.services.bilan_service import impact_materiel_annee

URL = "/api/v1/metriques"


def make_materiel(**kwargs) -> Materiel:
    values = {
        "type_materiel": "ordinateur_portable",
        "date_acquisition": date(2022, 9, 1),
        "duree_vie_annees": 4,
        "impact_fabrication_kg": Decimal("200"),
        "impact_usage_annuel_kg": Decimal("10"),
    }
    return Materiel(**(values | kwargs))


def make_mission(user, **kwargs) -> Mission:
    values = {
        "date_depart": date(2024, 5, 1),
        "motif": "Conférence",
        "statut": StatutMission.VALIDEE.value,
        "impact_co2_kg": Decimal("100"),
        "user_id": user.id,
    }
    return Mission(**(values | kwargs))


def make_achat(user, **kwargs) -> Achat:
    values = {
        "date_achat": date(2024, 3, 1),
        "description": "Achat",
        "montant_euros": Decimal("100"),
        "impact_co2_kg": Decimal("40"),
        "user_id": user.id,
    }
    return Achat(**(values | kwargs))


@pytest.fixture
async def equipe(db_session) -> Equipe:
    equipe = Equipe(code="CID", name="Équipe CID")
    db_session.add(equipe)
    await db_session.commit()
    return equipe


class TestCrud:
    async def test_create_and_get(self, client, auth_headers):
        response = await client.post(
            URL,
            headers=auth_headers,
            json={
                "annee": 2024,
                "etp": "42.5",
                "nb_publications": 10,
                "indicateurs_personnalises": {"surface_m2": 1200},
            },
        )
        assert response.status_code == 201
        created = response.json()
        assert created["indicateurs_personnalises"] == {"surface_m2": 1200}

        response = await client.get(f"{URL}/{created['id']}", headers=auth_headers)
        assert response.json() == created

    async def test_same_year_and_scope_is_refused(self, client, auth_headers, equipe):
        assert (await client.post(URL, headers=auth_headers, json={"annee": 2024})).is_success
        assert (
            await client.post(URL, headers=auth_headers, json={"annee": 2024})
        ).status_code == 409

        # Une équipe est un autre périmètre
        body = {"annee": 2024, "equipe_id": str(equipe.id)}
        assert (await client.post(URL, headers=auth_headers, json=body)).status_code == 201
        assert (await client.post(URL, headers=auth_headers, json=body)).status_code == 409

    async def test_list_filters(self, client, auth_headers, equipe):
        for body in (
            {"annee": 2023},
            {"annee": 2024},
            {"annee": 2024, "equipe_id": str(equipe.id)},
        ):
            await client.post(URL, headers=auth_headers, json=body)

        async def years(**params):
            data = (await client.get(URL, headers=auth_headers, params=params)).json()
            return [m["annee"] for m in data["items"]]

        assert await years() == [2024, 2024, 2023]
        assert await years(annee=2023) == [2023]
        assert await years(organisation_seule=True) == [2024, 2023]
        assert await years(equipe_id=str(equipe.id)) == [2024]

    async def test_update_only_sent_fields(self, client, auth_headers):
        created = (
            await client.post(
                URL, headers=auth_headers, json={"annee": 2024, "etp": "10", "nb_theses": 3}
            )
        ).json()

        response = await client.put(
            f"{URL}/{created['id']}", headers=auth_headers, json={"etp": "12"}
        )

        assert response.status_code == 200
        assert Decimal(response.json()["etp"]) == 12
        assert response.json()["nb_theses"] == 3

    async def test_delete(self, client, auth_headers):
        created = (await client.post(URL, headers=auth_headers, json={"annee": 2024})).json()

        assert (
            await client.delete(f"{URL}/{created['id']}", headers=auth_headers)
        ).status_code == 200
        assert (await client.get(f"{URL}/{created['id']}", headers=auth_headers)).status_code == 404

    @pytest.mark.parametrize(
        "body",
        [
            {"annee": 1800},
            {"annee": 2024, "etp": "-1"},
            {"annee": 2024, "indicateurs_personnalises": {"ca": -5}},
        ],
    )
    async def test_invalid_values(self, client, auth_headers, body):
        assert (await client.post(URL, headers=auth_headers, json=body)).status_code == 422

    async def test_unknown_equipe(self, client, auth_headers):
        body = {"annee": 2024, "equipe_id": "00000000-0000-0000-0000-000000000000"}
        assert (await client.post(URL, headers=auth_headers, json=body)).status_code == 404

    async def test_requires_permission(self, client, user_auth_headers):
        assert (await client.get(URL, headers=user_auth_headers)).status_code == 403
        assert (await client.get(f"{URL}/bilan", headers=user_auth_headers)).status_code == 403
        assert (
            await client.post(URL, headers=user_auth_headers, json={"annee": 2024})
        ).status_code == 403


class TestBilan:
    async def get(self, client, headers, **params):
        response = await client.get(f"{URL}/bilan", headers=headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()["annees"]

    async def test_sums_sources_and_normalises(self, client, auth_headers, db_session, admin_user):
        db_session.add_all([make_mission(admin_user), make_achat(admin_user), make_materiel()])
        await db_session.commit()
        await client.post(
            URL,
            headers=auth_headers,
            json={
                "annee": 2024,
                "etp": "10",
                "nb_publications": 4,
                "nb_theses": 0,
                "indicateurs_personnalises": {"surface_m2": 100},
            },
        )

        [bilan] = await self.get(client, auth_headers, annee_debut=2024, annee_fin=2024)

        assert bilan["missions_kg"] == 100
        assert bilan["achats_kg"] == 40
        assert bilan["materiel_kg"] == 60  # 200 / 4 + 10
        assert bilan["total_kg"] == 200
        # nb_theses = 0 : pas de division par zéro, l'intensité est omise
        assert bilan["intensites"] == {"par_etp": 20, "par_publication": 50}
        assert bilan["intensites_personnalisees"] == {"surface_m2": 2}

    async def test_only_validated_missions_count(
        self, client, auth_headers, db_session, admin_user
    ):
        db_session.add_all(
            make_mission(admin_user, statut=statut.value) for statut in StatutMission
        )
        await db_session.commit()

        [bilan] = await self.get(client, auth_headers, annee_debut=2024, annee_fin=2024)

        assert bilan["missions_kg"] == 100

    async def test_evolution_between_years(self, client, auth_headers, db_session, admin_user):
        db_session.add_all(
            [
                make_achat(admin_user, date_achat=date(2022, 12, 31)),
                make_achat(admin_user, date_achat=date(2023, 1, 1), impact_co2_kg=Decimal("50")),
            ]
        )
        await db_session.commit()

        annees = await self.get(client, auth_headers, annee_debut=2022, annee_fin=2024)

        assert [a["total_kg"] for a in annees] == [40, 50, 0]
        assert [a["evolution_pct"] for a in annees] == [None, 25, -100]

        # L'évolution de la première année utilise l'année précédente, non demandée
        [seule] = await self.get(client, auth_headers, annee_debut=2023, annee_fin=2023)
        assert seule["evolution_pct"] == 25

    async def test_filter_by_equipe(self, client, auth_headers, db_session, admin_user, equipe):
        admin_user.equipe_id = equipe.id
        db_session.add_all(
            [
                make_mission(admin_user),
                make_achat(admin_user, equipe_id=equipe.id),
                make_achat(admin_user),
                make_materiel(equipe_id=equipe.id),
                make_materiel(),
            ]
        )
        await db_session.commit()

        [bilan] = await self.get(
            client, auth_headers, annee_debut=2024, annee_fin=2024, equipe_id=str(equipe.id)
        )

        assert (bilan["missions_kg"], bilan["achats_kg"], bilan["materiel_kg"]) == (100, 40, 60)

    async def test_defaults_to_current_year(self, client, auth_headers):
        annees = await self.get(client, auth_headers)
        assert [a["annee"] for a in annees] == [date.today().year]

    async def test_invalid_period(self, client, auth_headers):
        response = await client.get(
            f"{URL}/bilan", headers=auth_headers, params={"annee_debut": 2025, "annee_fin": 2020}
        )
        assert response.status_code == 422


@pytest.mark.parametrize(
    ("annee", "fin_vie", "attendu"),
    [
        (2021, None, 0),  # avant l'acquisition
        (2022, None, 60),  # amortissement 200/4 + usage 10
        (2025, None, 60),
        (2026, None, 10),  # amorti, toujours en service
        (2027, None, 0),  # année future (année courante : 2026)
        (2024, date(2023, 6, 1), 50),  # hors service, amortissement restant
    ],
)
def test_impact_materiel_annee(annee, fin_vie, attendu):
    materiel = make_materiel(date_fin_vie=fin_vie)
    assert impact_materiel_annee(materiel, annee, annee_courante=2026) == attendu


class TestDateFilters:
    """Les filtres de dates doivent être typés : PostgreSQL refuse date >= varchar."""

    @pytest.mark.parametrize(
        ("url", "param"),
        [
            ("/api/v1/achats", "date_debut"),
            ("/api/v1/missions", "date_fin"),
            ("/api/v1/materiel", "date_acquisition_debut"),
        ],
    )
    async def test_invalid_date_is_rejected(self, client, auth_headers, url, param):
        response = await client.get(url, headers=auth_headers, params={param: "hier"})
        assert response.status_code == 422

    async def test_renouvellement_materiel_achete_un_29_fevrier(
        self, client, auth_headers, db_session
    ):
        db_session.add(make_materiel(date_acquisition=date(2024, 2, 29), duree_vie_annees=5))
        await db_session.commit()

        response = await client.get("/api/v1/materiel/stats/renouvellement", headers=auth_headers)

        assert response.status_code == 200
