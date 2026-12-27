#!/bin/bash
# Sustituye los datos de la aplicación por los de un respaldo. Antes respalda el estado actual.
# Uso: ./scripts/restore.sh archivo
set -euo pipefail
. "$(dirname "$0")/lib.sh"
file="${1:-}"
if [ ! -f "$file" ]; then
  echo "Indica el respaldo: ./scripts/restore.sh archivo" >&2
  echo "Disponibles en $BACKUP_DIR:" >&2
  ls -1 "$BACKUP_DIR" 2>/dev/null >&2 || true
  exit 1
fi
file="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
cd "$ROOT"
load_secrets
load_backup_key
docker compose run --rm -T restore python -m app.backup inspect <"$file"
echo "Se reemplazarán TODOS los datos actuales de la aplicación. Antes se guardará un respaldo de ellos."
read -r -p "Escribe RESTAURAR para continuar: " answer
[ "$answer" = RESTAURAR ] || { echo "Sin cambios"; exit 1; }

# Detenida, nadie captura entre el respaldo previo y el cambio. Si algo falla, vuelve con sus datos intactos
trap 'echo "No se completó. Tus datos anteriores siguen en uso" >&2; docker compose up -d --wait app' EXIT
docker compose stop app
./scripts/backup.sh
docker compose run --rm -T restore <"$file"
docker compose run --rm -T -e DB_NAME=inversiones_restaurada migrate </dev/null
docker compose run --rm -T restore python -m app.backup swap </dev/null
trap - EXIT
docker compose up -d --wait app
echo "Listo. Inicia sesión de nuevo y crea otro token para Claude: los accesos anteriores se revocaron"
echo "Por seguridad quedó activo el paro de órdenes. Para quitarlo, activa otra vez tu segundo factor en Configuración"
