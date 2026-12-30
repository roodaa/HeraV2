"""Schémas de l'assistant de premier démarrage et des paramètres d'instance."""

from datetime import datetime
from uuid import UUID

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import BaseSchema


def _normalise_pays(value: str) -> str:
    value = value.strip().upper()
    if len(value) != 2 or not value.isalpha():
        raise ValueError("Code pays ISO à 2 lettres attendu (ex. FR)")
    return value


class OrganisationBase(BaseSchema):
    nom: str = Field(..., min_length=1, max_length=200)
    pays: str = Field("FR", description="Code pays ISO 3166-1 alpha-2")
    annee_reference: int | None = Field(None, ge=1990, le=2100)
    logo_url: str | None = Field(None, max_length=500)

    @field_validator("pays")
    @classmethod
    def _pays(cls, value: str) -> str:
        return _normalise_pays(value)


class OrganisationUpdate(BaseSchema):
    nom: str | None = Field(None, min_length=1, max_length=200)
    pays: str | None = None
    annee_reference: int | None = Field(None, ge=1990, le=2100)
    logo_url: str | None = Field(None, max_length=500)

    @field_validator("pays")
    @classmethod
    def _pays(cls, value: str | None) -> str | None:
        return None if value is None else _normalise_pays(value)


class OrganisationResponse(OrganisationBase):
    setup_completed_at: datetime


class SetupAdmin(BaseSchema):
    email: EmailStr
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=10, max_length=128)


class SetupRequest(BaseSchema):
    organisation: OrganisationBase
    admin: SetupAdmin


class SetupStatus(BaseSchema):
    initialized: bool
    setup_token_required: bool
    version: str


class SetupResponse(BaseSchema):
    organisation: OrganisationResponse
    admin_id: UUID


class InstanceInfo(BaseSchema):
    """Informations publiques de l'instance (page de connexion, en-tête...)."""

    initialized: bool
    version: str
    auth_provider: str
    organisation: OrganisationResponse | None
