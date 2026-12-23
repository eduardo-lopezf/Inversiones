#!/bin/bash
# Crea un respaldo cifrado de la base y las evidencias, y comprueba que se pueda abrir.
# INVERSIONES_BACKUP_DIR cambia la carpeta de destino, por ejemplo a un disco externo.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
umask 077
load_secrets
load_backup_key create
mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/inversiones-$(date +%Y%m%d-%H%M%S).age"
trap 'rm -f "$file.part"' EXIT
docker compose run --rm -T backup </dev/null >"$file.part"
docker compose run --rm -T restore python -m app.backup inspect <"$file.part"
mv "$file.part" "$file"
echo "Guardado en $file"
if [ -n "${NEW_BACKUP_KEY:-}" ]; then
  echo
  echo "IMPORTANTE: se creó la llave de tus respaldos. Sin ella no se pueden abrir."
  echo "Guarda una copia fuera de esta Mac con ./scripts/backup-key.sh"
fi
