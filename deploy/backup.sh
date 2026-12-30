#!/bin/sh
# Sauvegarde PostgreSQL de Hera (format custom de pg_dump, restaurable avec deploy/restore.sh).
#
#   hera-backup.sh           une sauvegarde immédiate
#   hera-backup.sh --loop    une sauvegarde toutes les BACKUP_INTERVAL_HOURS heures
#
# Variables : PGHOST, PGUSER, PGPASSWORD, PGDATABASE, BACKUP_DIR (/backups),
#             BACKUP_RETENTION_DAYS (14), BACKUP_INTERVAL_HOURS (24)
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
INTERVAL_HOURS="${BACKUP_INTERVAL_HOURS:-24}"

backup_once() {
    mkdir -p "$BACKUP_DIR"
    file="$BACKUP_DIR/hera-$(date -u +%Y%m%d-%H%M%S).dump"
    tmp="$file.partial"
    if pg_dump --format=custom --no-owner --file="$tmp"; then
        mv "$tmp" "$file"
        echo "[backup] $(date -u +%FT%TZ) sauvegarde créée : $file"
    else
        rm -f "$tmp"
        echo "[backup] $(date -u +%FT%TZ) ÉCHEC de la sauvegarde" >&2
        return 1
    fi
    find "$BACKUP_DIR" -name 'hera-*.dump' -type f -mtime +"$RETENTION_DAYS" -print -delete \
        | sed 's/^/[backup] supprimée (rétention) : /'
}

if [ "${1:-}" = "--loop" ]; then
    while true; do
        backup_once || true
        sleep $((INTERVAL_HOURS * 3600))
    done
else
    backup_once
fi
