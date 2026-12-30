#!/bin/sh
# Restaure une sauvegarde Hera dans la base de l'instance.
#
#   ./deploy/restore.sh backups/hera-20261124-020000.dump
#
# ATTENTION : remplace toutes les données actuelles de l'instance.
set -eu

COMPOSE="docker compose -f docker-compose.prod.yml"
DUMP="${1:?Usage : $0 <fichier .dump>}"
[ -f "$DUMP" ] || { echo "Fichier introuvable : $DUMP" >&2; exit 1; }

printf "Cette opération remplace toutes les données de l'instance par %s.\nTaper « restaurer » pour confirmer : " "$DUMP"
read -r answer
[ "$answer" = "restaurer" ] || { echo "Annulé."; exit 1; }

echo "Arrêt de l'API..."
$COMPOSE stop api

echo "Restauration..."
$COMPOSE exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$DUMP"

echo "Redémarrage de l'API (les migrations éventuelles sont appliquées au démarrage)..."
$COMPOSE start api
echo "Restauration terminée."
