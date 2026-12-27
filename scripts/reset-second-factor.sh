#!/bin/bash
# Para quien perdió su teléfono y sus códigos de recuperación: anula el segundo factor y activa el paro.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
echo "Tu segundo factor dejará de funcionar y se activará el paro de órdenes."
echo "Después tendrás que activar otro en Configuración para poder quitarlo."
read -r -p "Correo con el que inicias sesión: " email
read -r -p "Escribe ANULAR para continuar: " answer
[ "$answer" = ANULAR ] || { echo "Sin cambios"; exit 1; }
load_secrets
docker compose exec -T app python -m app.identity.cli reset-second-factor --email "$email" </dev/null
