"""Assistant de premier démarrage et paramètres de l'instance.

Une instance fraîchement installée n'a ni organisation ni administrateur.
`POST /setup` les crée en une fois, charge les référentiels par défaut, puis
se verrouille : il ne peut plus être appelé une fois l'instance initialisée.
"""

import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.config.settings import get_settings
from app.middleware.auth import PermissionChecker
from app.models import Organisation, User
from app.models.organisation import ORGANISATION_ID
from app.models.role import PermissionCodes, SystemRoles
from app.schemas.setup import (
    InstanceInfo,
    OrganisationResponse,
    OrganisationUpdate,
    SetupRequest,
    SetupResponse,
    SetupStatus,
)
from app.services.auth_service import AuthService
from app.utils import seed

setup_router = APIRouter()
instance_router = APIRouter()

can_manage_settings = PermissionChecker([PermissionCodes.ADMIN_SETTINGS])


async def get_organisation(db: AsyncSession) -> Organisation | None:
    return await db.get(Organisation, ORGANISATION_ID)


def _check_setup_token(provided: str | None) -> None:
    expected = get_settings().setup_token
    if expected and not (provided and secrets.compare_digest(provided, expected)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Jeton d'installation manquant ou invalide (en-tête X-Setup-Token)",
        )


@setup_router.get("/status", response_model=SetupStatus)
async def setup_status(db: Annotated[AsyncSession, Depends(get_db)]):
    """Indique si l'instance a déjà été initialisée."""
    settings = get_settings()
    return SetupStatus(
        initialized=await get_organisation(db) is not None,
        setup_token_required=bool(settings.setup_token),
        version=settings.app_version,
    )


@setup_router.post("", response_model=SetupResponse, status_code=status.HTTP_201_CREATED)
async def run_setup(
    payload: SetupRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_setup_token: Annotated[str | None, Header()] = None,
):
    """
    Initialise l'instance : organisation, premier administrateur et référentiels
    par défaut (permissions, rôles, facteurs d'émission).
    """
    _check_setup_token(x_setup_token)

    if await get_organisation(db) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Instance déjà initialisée"
        )

    # Référentiels par défaut (idempotents)
    permissions = await seed.seed_permissions(db)
    roles = await seed.seed_roles(db, permissions)
    await seed.seed_facteurs_transport(db)
    await seed.seed_facteurs_materiel(db)
    await seed.seed_facteur_electricite(db)

    existing = (
        await db.execute(select(User).where(User.email == payload.admin.email))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un utilisateur existe déjà avec cet email",
        )

    admin = User(
        email=payload.admin.email,
        first_name=payload.admin.first_name,
        last_name=payload.admin.last_name,
        hashed_password=AuthService.hash_password(payload.admin.password),
        auth_provider="local",
        is_active=True,
        is_superuser=True,
        roles=[roles[SystemRoles.ADMIN]],
    )
    organisation = Organisation(
        id=ORGANISATION_ID,
        **payload.organisation.model_dump(),
        setup_completed_at=datetime.now(UTC),
    )
    db.add_all([admin, organisation])
    try:
        await db.commit()
    except IntegrityError:
        # Deux initialisations simultanées : la seconde échoue sur la ligne unique
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Instance déjà initialisée"
        ) from None

    await db.refresh(organisation)
    return SetupResponse(
        organisation=OrganisationResponse.model_validate(organisation),
        admin_id=admin.id,
    )


@instance_router.get("", response_model=InstanceInfo)
async def get_instance(db: Annotated[AsyncSession, Depends(get_db)]):
    """Informations publiques de l'instance (sans authentification)."""
    settings = get_settings()
    organisation = await get_organisation(db)
    return InstanceInfo(
        initialized=organisation is not None,
        version=settings.app_version,
        auth_provider=settings.auth_provider,
        organisation=OrganisationResponse.model_validate(organisation) if organisation else None,
    )


@instance_router.put("", response_model=OrganisationResponse)
async def update_instance(
    payload: OrganisationUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_manage_settings)],
):
    """Modifie les paramètres de l'organisation."""
    organisation = await get_organisation(db)
    if organisation is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Instance non initialisée")

    for field, value in payload.model_dump(exclude_unset=True).items():
        if field in ("nom", "pays") and value is None:
            continue
        setattr(organisation, field, value)

    await db.commit()
    await db.refresh(organisation)
    return organisation
