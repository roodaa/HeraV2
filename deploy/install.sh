#!/bin/sh
# Prépare une instance Hera : crée le fichier .env avec des secrets générés.
# À lancer une seule fois, depuis la racine du dépôt.
set -eu

if [ -f .env ]; then
    echo ".env existe déjà : rien n'est modifié (supprimez-le pour régénérer les secrets)."
    exit 0
fi

command -v docker >/dev/null 2>&1 || { echo "Docker est requis : https://docs.docker.com/engine/install/" >&2; exit 1; }

secret() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | cut -c1-"$1"; }

printf "Nom de domaine de l'instance (ex. hera.mon-entreprise.fr) : "
read -r domain
[ -n "$domain" ] || { echo "Domaine requis." >&2; exit 1; }

setup_token="$(secret 24)"

umask 077
cat > .env <<EOF
# Généré par deploy/install.sh le $(date -u +%F). Ne pas versionner.
HERA_DOMAIN=$domain

POSTGRES_USER=hera
POSTGRES_DB=hera_db
POSTGRES_PASSWORD=$(secret 32)

SECRET_KEY=$(secret 64)
AUTH_PROVIDER=local

# Exigé par l'assistant de premier démarrage (en-tête X-Setup-Token).
# Peut être vidé une fois l'instance initialisée.
SETUP_TOKEN=$setup_token

BACKUP_DIR=./backups
BACKUP_INTERVAL_HOURS=24
BACKUP_RETENTION_DAYS=14
EOF

echo
echo ".env créé. Démarrage :"
echo "    docker compose -f docker-compose.prod.yml up -d --build"
echo
echo "Puis initialisez l'instance avec ce jeton d'installation : $setup_token"
echo "(voir la section « Installation en production » du README)"
