#!/bin/bash
# Guarda o cambia el token opcional de Banxico en el Keychain.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
ask_banxico_token
load_secrets
# El contenedor recibe los secretos al crearse; up.sh lo vuelve a crear. No contiene datos
docker compose rm --stop --force app
echo "Ejecuta ./scripts/up.sh para usar el token"
