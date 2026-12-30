"""Modèle organisation : identité de l'instance Hera.

Hera est auto-hébergé : une instance = une organisation. La table ne contient
donc qu'une seule ligne (id fixe = 1), créée par l'assistant de premier démarrage.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.config.database import Base
from app.models.base import TimestampMixin

ORGANISATION_ID = 1


class Organisation(Base, TimestampMixin):
    """Organisation propriétaire de l'instance (ligne unique)."""

    __tablename__ = "organisation"
    __table_args__ = (CheckConstraint("id = 1", name="ck_organisation_singleton"),)

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=False, default=ORGANISATION_ID
    )
    nom: Mapped[str] = mapped_column(String(200), nullable=False)
    # Code pays ISO 3166-1 alpha-2, utilisé pour le facteur d'émission de l'électricité
    pays: Mapped[str] = mapped_column(String(2), nullable=False, default="FR")
    annee_reference: Mapped[int | None] = mapped_column(Integer, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    setup_completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:
        return f"<Organisation {self.nom}>"
