"""Vérifie que les migrations Alembic produisent le schéma décrit par les modèles.

Le SQL est généré hors ligne pour PostgreSQL : aucun serveur n'est nécessaire.
Ce test ne couvre que des migrations faites de CREATE. Dès qu'une migration
contiendra des ALTER, le remplacer par « alembic check » sur une vraie base.
"""

import io
import re
from pathlib import Path

from alembic.config import Config
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from alembic import command
from app.config.database import Base

BACKEND = Path(__file__).resolve().parent.parent


def _statements(sql: str) -> set[str]:
    """Instructions CREATE, normalisées (espaces et ordre des clauses ignorés)."""
    result = set()
    for statement in sql.split(";"):
        statement = re.sub(r"--.*", "", statement)
        statement = " ".join(statement.split())
        if statement.startswith("CREATE") and "alembic_version" not in statement:
            result.add(" , ".join(sorted(part.strip(" ()") for part in statement.split(", "))))
    return result


def test_migrations_match_models():
    buffer = io.StringIO()
    config = Config(str(BACKEND / "alembic.ini"), output_buffer=buffer)
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, "head", sql=True)

    dialect = postgresql.dialect()
    expected = []
    for table in Base.metadata.sorted_tables:
        expected.append(str(CreateTable(table).compile(dialect=dialect)))
        expected += [str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes]

    assert _statements(buffer.getvalue()) == _statements(";".join(expected))
