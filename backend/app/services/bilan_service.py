"""Bilan carbone annuel : agrégation des émissions et intensités carbone.

Règles de calcul :
- missions : missions validées, rattachées à l'année de départ et, pour le filtre
  par équipe, à l'équipe actuelle du missionnaire ;
- achats : rattachés à l'année d'achat ;
- matériel : fabrication amortie à parts égales sur la durée de vie à partir de
  l'année d'acquisition, plus l'usage de chaque année de service. Le service
  s'arrête à la date de fin de vie, ou à l'année en cours si elle est inconnue.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Achat, Materiel, Metrique, Mission, User
from app.models.mission import StatutMission
from app.schemas.metrique import BilanAnnuel

INDICATEURS = {
    "par_personne": "effectif_total",
    "par_etp": "etp",
    "par_publication": "nb_publications",
    "par_these": "nb_theses",
    "par_brevet": "nb_brevets",
}


def impact_materiel_annee(materiel: Materiel, annee: int, annee_courante: int) -> Decimal:
    """Impact d'un matériel (fabrication amortie + usage) imputé à une année."""
    debut = materiel.date_acquisition.year
    impact = Decimal("0")

    duree = max(materiel.duree_vie_annees, 1)
    if debut <= annee < debut + duree:
        impact += materiel.impact_fabrication_kg / duree

    fin_service = materiel.date_fin_vie.year if materiel.date_fin_vie else annee_courante
    if debut <= annee <= fin_service:
        impact += materiel.impact_usage_annuel_kg

    return impact


class BilanService:
    """Calcule les bilans annuels de l'organisation ou d'une équipe."""

    @staticmethod
    async def _missions_par_annee(
        db: AsyncSession, debut: int, fin: int, equipe_id: UUID | None
    ) -> dict[int, Decimal]:
        annee = extract("year", Mission.date_depart)
        stmt = (
            select(annee, func.sum(Mission.impact_co2_kg))
            .where(
                Mission.deleted_at.is_(None),
                Mission.statut == StatutMission.VALIDEE.value,
                Mission.date_depart.between(date(debut, 1, 1), date(fin, 12, 31)),
            )
            .group_by(annee)
        )
        if equipe_id:
            stmt = stmt.join(User, User.id == Mission.user_id).where(User.equipe_id == equipe_id)
        return {int(a): total for a, total in (await db.execute(stmt)).all()}

    @staticmethod
    async def _achats_par_annee(
        db: AsyncSession, debut: int, fin: int, equipe_id: UUID | None
    ) -> dict[int, Decimal]:
        annee = extract("year", Achat.date_achat)
        stmt = (
            select(annee, func.sum(Achat.impact_co2_kg))
            .where(
                Achat.deleted_at.is_(None),
                Achat.date_achat.between(date(debut, 1, 1), date(fin, 12, 31)),
            )
            .group_by(annee)
        )
        if equipe_id:
            stmt = stmt.where(Achat.equipe_id == equipe_id)
        return {int(a): total for a, total in (await db.execute(stmt)).all()}

    @staticmethod
    async def _materiel_par_annee(
        db: AsyncSession, debut: int, fin: int, equipe_id: UUID | None
    ) -> dict[int, Decimal]:
        stmt = select(Materiel).where(
            Materiel.deleted_at.is_(None),
            Materiel.date_acquisition <= date(fin, 12, 31),
        )
        if equipe_id:
            stmt = stmt.where(Materiel.equipe_id == equipe_id)
        materiels = (await db.execute(stmt)).scalars().all()

        annee_courante = date.today().year
        return {
            annee: sum(
                (impact_materiel_annee(m, annee, annee_courante) for m in materiels),
                Decimal("0"),
            )
            for annee in range(debut, fin + 1)
        }

    @classmethod
    async def calculer(
        cls, db: AsyncSession, annee_debut: int, annee_fin: int, equipe_id: UUID | None = None
    ) -> list[BilanAnnuel]:
        """Bilans de `annee_debut` à `annee_fin` incluses."""
        # Une année de plus en amont, pour l'évolution de la première année demandée
        premiere = annee_debut - 1
        missions = await cls._missions_par_annee(db, premiere, annee_fin, equipe_id)
        achats = await cls._achats_par_annee(db, premiere, annee_fin, equipe_id)
        materiel = await cls._materiel_par_annee(db, premiere, annee_fin, equipe_id)

        stmt = select(Metrique).where(
            Metrique.annee.between(annee_debut, annee_fin),
            Metrique.equipe_id == equipe_id if equipe_id else Metrique.equipe_id.is_(None),
        )
        metriques = {m.annee: m for m in (await db.execute(stmt)).scalars()}

        zero = Decimal("0")

        def total(annee: int) -> Decimal:
            return missions.get(annee, zero) + achats.get(annee, zero) + materiel.get(annee, zero)

        bilans = []
        for annee in range(annee_debut, annee_fin + 1):
            courant, precedent = total(annee), total(annee - 1)
            metrique = metriques.get(annee)
            valeurs = {nom: getattr(metrique, champ, None) for nom, champ in INDICATEURS.items()}
            personnalises = metrique.indicateurs_personnalises if metrique else {}
            bilans.append(
                BilanAnnuel(
                    annee=annee,
                    missions_kg=round(float(missions.get(annee, zero)), 3),
                    achats_kg=round(float(achats.get(annee, zero)), 3),
                    materiel_kg=round(float(materiel.get(annee, zero)), 3),
                    total_kg=round(float(courant), 3),
                    evolution_pct=(
                        round(float((courant - precedent) / precedent * 100), 2)
                        if precedent
                        else None
                    ),
                    intensites=_intensites(courant, valeurs),
                    intensites_personnalisees=_intensites(courant, personnalises),
                )
            )
        return bilans


def _intensites(total: Decimal, valeurs: dict) -> dict[str, float]:
    return {nom: round(float(total) / float(v), 6) for nom, v in valeurs.items() if v}
