"""Routes des métriques annuelles et du bilan carbone normalisé."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.database import get_db
from app.middleware.auth import PermissionChecker
from app.models import Equipe, Metrique, User
from app.models.role import PermissionCodes
from app.schemas import MessageResponse, PaginatedResponse
from app.schemas.metrique import (
    BilanResponse,
    MetriqueCreate,
    MetriqueResponse,
    MetriqueUpdate,
)
from app.services.bilan_service import BilanService

router = APIRouter()

MAX_ANNEES_BILAN = 30

can_read_metriques = PermissionChecker([PermissionCodes.METRIQUES_READ])
can_create_metriques = PermissionChecker([PermissionCodes.METRIQUES_CREATE])
can_update_metriques = PermissionChecker([PermissionCodes.METRIQUES_UPDATE])

DOUBLON = HTTPException(
    status_code=status.HTTP_409_CONFLICT,
    detail="Des métriques existent déjà pour cette année et ce périmètre",
)


async def _check_equipe(db: AsyncSession, equipe_id: UUID | None) -> None:
    if equipe_id is None:
        return
    stmt = select(Equipe.id).where(Equipe.id == equipe_id, Equipe.deleted_at.is_(None))
    if (await db.execute(stmt)).scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Équipe non trouvée")


async def _get_or_404(db: AsyncSession, metrique_id: UUID) -> Metrique:
    metrique = await db.get(Metrique, metrique_id)
    if metrique is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Métriques non trouvées")
    return metrique


@router.get("", response_model=PaginatedResponse[MetriqueResponse])
async def list_metriques(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_read_metriques)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    annee: int | None = None,
    equipe_id: UUID | None = None,
    organisation_seule: bool = Query(False, description="Exclut les métriques par équipe"),
):
    """Liste les métriques annuelles, de la plus récente à la plus ancienne."""
    stmt = select(Metrique)
    if annee is not None:
        stmt = stmt.where(Metrique.annee == annee)
    if equipe_id:
        stmt = stmt.where(Metrique.equipe_id == equipe_id)
    if organisation_seule:
        stmt = stmt.where(Metrique.equipe_id.is_(None))

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    stmt = (
        stmt.order_by(Metrique.annee.desc(), Metrique.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return PaginatedResponse(
        items=(await db.execute(stmt)).scalars().all(),
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
    )


@router.post("", response_model=MetriqueResponse, status_code=status.HTTP_201_CREATED)
async def create_metrique(
    payload: MetriqueCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_create_metriques)],
):
    """Saisit les métriques d'une année, pour l'organisation ou pour une équipe."""
    await _check_equipe(db, payload.equipe_id)

    stmt = select(Metrique.id).where(
        Metrique.annee == payload.annee,
        Metrique.equipe_id == payload.equipe_id
        if payload.equipe_id
        else Metrique.equipe_id.is_(None),
    )
    if (await db.execute(stmt)).first() is not None:
        raise DOUBLON

    metrique = Metrique(**payload.model_dump())
    db.add(metrique)
    try:
        await db.commit()
    except IntegrityError:
        # Saisies simultanées : la contrainte d'unicité tranche
        await db.rollback()
        raise DOUBLON from None
    await db.refresh(metrique)
    return metrique


@router.get("/bilan", response_model=BilanResponse)
async def get_bilan(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_read_metriques)],
    annee_debut: int | None = Query(None, ge=1990, le=2100),
    annee_fin: int | None = Query(None, ge=1990, le=2100),
    equipe_id: UUID | None = None,
):
    """
    Bilan carbone par année : émissions par source, évolution et intensités
    (par ETP, par publication, par thèse, par indicateur personnalisé...).

    Par défaut, l'année en cours. Seules les missions validées sont comptées.
    """
    fin = annee_fin or max(annee_debut or 0, date.today().year)
    debut = annee_debut or fin
    if debut > fin or fin - debut >= MAX_ANNEES_BILAN:
        raise HTTPException(
            status_code=422,
            detail=f"Période invalide (de 1 à {MAX_ANNEES_BILAN} années, début avant fin)",
        )
    await _check_equipe(db, equipe_id)
    return BilanResponse(
        equipe_id=equipe_id,
        annees=await BilanService.calculer(db, debut, fin, equipe_id),
    )


@router.get("/{metrique_id}", response_model=MetriqueResponse)
async def get_metrique(
    metrique_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_read_metriques)],
):
    """Récupère des métriques par leur ID."""
    return await _get_or_404(db, metrique_id)


@router.put("/{metrique_id}", response_model=MetriqueResponse)
async def update_metrique(
    metrique_id: UUID,
    payload: MetriqueUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_update_metriques)],
):
    """Modifie les indicateurs saisis (l'année et le périmètre sont fixes)."""
    metrique = await _get_or_404(db, metrique_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "indicateurs_personnalises" and value is None:
            value = {}
        setattr(metrique, field, value)
    await db.commit()
    await db.refresh(metrique)
    return metrique


@router.delete("/{metrique_id}", response_model=MessageResponse)
async def delete_metrique(
    metrique_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[User, Depends(can_update_metriques)],
):
    """Supprime les métriques d'une année (saisie erronée)."""
    await db.delete(await _get_or_404(db, metrique_id))
    await db.commit()
    return MessageResponse(message="Métriques supprimées avec succès")
