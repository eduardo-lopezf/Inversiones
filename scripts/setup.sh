#!/bin/bash
# Primera instalación: secretos en el Keychain, base de datos y usuario inicial.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"

for name in db-superuser db-app db-migrator db-backup; do
  if [ -z "$(keychain_get "$name" || true)" ]; then
    keychain_set "$name" "$(openssl rand -hex 24)"
    echo "Secreto $name creado en el Keychain"
  fi
done

if [ -z "$(keychain_get banxico-token || true)" ]; then
  ask_banxico_token
fi

load_secrets
docker compose build
docker compose up -d --wait database
# Sin entrada estándar: lo que se escribe es para las preguntas siguientes
docker compose run --rm -T migrate </dev/null

read -r -p "Correo para iniciar sesión: " email
read -r -s -p "Contraseña (mínimo 12 caracteres): " password; echo
read -r -s -p "Repite la contraseña: " again; echo
[ "$password" = "$again" ] || { echo "Las contraseñas no coinciden" >&2; exit 1; }
printf '%s\n' "$password" | docker compose run --rm -T migrate python -m app.identity.cli create-user --email "$email"
echo "Listo. Inicia la aplicación con ./scripts/up.sh"
