#!/bin/sh
# Point d'entrée du conteneur API : met le schéma de la base à jour avant de démarrer.
set -e

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "Application des migrations de base de données..."
    alembic upgrade head
fi

exec "$@"
