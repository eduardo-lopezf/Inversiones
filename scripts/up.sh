#!/bin/bash
# Inicia la aplicación con los secretos del Keychain.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
load_secrets
docker compose up -d --build --wait database app
echo "Aplicación lista en http://127.0.0.1:${APP_PORT:-8420}"
