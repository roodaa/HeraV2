"""Schémas des métriques annuelles et du bilan carbone."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.schemas.common import BaseSchema

Annee = Annotated[int, Field(ge=1990, le=2100)]
NomIndicateur = Annotated[str, Field(min_length=1, max_length=100)]
ValeurIndicateur = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class MetriqueValues(BaseSchema):
    """Indicateurs saisis pour une année."""

    effectif_total: int | None = Field(None, ge=0)
    etp: Decimal | None = Field(None, ge=0, max_digits=6, decimal_places=2)
    nb_publications: int | None = Field(None, ge=0)
    nb_theses: int | None = Field(None, ge=0)
    nb_brevets: int | None = Field(None, ge=0)
    indicateurs_personnalises: dict[NomIndicateur, ValeurIndicateur] = Field(
        default_factory=dict,
        max_length=50,
        description="Indicateurs propres à l'organisation (chiffre d'affaires, surface...)",
    )


class MetriqueCreate(MetriqueValues):
    annee: Annee
    equipe_id: UUID | None = Field(None, description="Vide = toute l'organisation")


class MetriqueUpdate(MetriqueValues):
    """Seuls les champs envoyés sont modifiés."""

    indicateurs_personnalises: dict[NomIndicateur, ValeurIndicateur] | None = Field(
        None, max_length=50
    )


class MetriqueResponse(MetriqueValues):
    id: UUID
    annee: int
    equipe_id: UUID | None
    created_at: datetime
    updated_at: datetime


class BilanAnnuel(BaseSchema):
    """Empreinte d'une année et intensités carbone associées (en kgCO2e)."""

    annee: int
    missions_kg: float
    achats_kg: float
    materiel_kg: float
    total_kg: float
    evolution_pct: float | None = Field(
        None, description="Évolution du total par rapport à l'année précédente"
    )
    intensites: dict[str, float] = Field(
        description="kgCO2e par unité d'indicateur ; un indicateur absent ou nul est omis"
    )
    intensites_personnalisees: dict[str, float]


class BilanResponse(BaseSchema):
    equipe_id: UUID | None
    annees: list[BilanAnnuel]
