#!/bin/bash
# Restaura un respaldo en una base temporal y comprueba que sea idéntico al original. No toca tus datos.
# Uso: ./scripts/restore-check.sh [archivo]   (sin archivo usa el más reciente)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
file="${1:-$(latest_backup)}"
[ -f "$file" ] || { echo "No hay un respaldo que comprobar. Crea uno con ./scripts/backup.sh" >&2; exit 1; }
file="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
cd "$ROOT"
load_secrets
load_backup_key
# Proyecto aparte, con sus propios volúmenes, que se elimina al terminar
temporary() { docker compose -p "${COMPOSE_PROJECT_NAME:-inversiones}-restore-check" --profile tools "$@"; }
trap 'temporary down -v >/dev/null 2>&1' EXIT
temporary down -v >/dev/null 2>&1
echo "Comprobando $file"
temporary run --rm -T restore <"$file"
temporary run --rm -T -e DB_NAME=inversiones_restaurada migrate </dev/null
echo "La restauración funciona"
