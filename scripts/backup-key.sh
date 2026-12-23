#!/bin/bash
# Copia la llave de los respaldos al portapapeles, o la recupera con --import en otra Mac.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
saved="$(keychain_get backup-key || true)"
if [ "${1:-}" = --import ]; then
  read -r -s -p "Pega la llave (no se mostrará): " key; echo
  case "$key" in
    AGE-SECRET-KEY-*[!A-Z0-9-]* | AGE-SECRET-KEY-) echo "La llave está incompleta o tiene caracteres de más" >&2; exit 1 ;;
    AGE-SECRET-KEY-*) ;;
    *) echo "Esa no es una llave de respaldo" >&2; exit 1 ;;
  esac
  if [ -n "$saved" ] && [ "$saved" != "$key" ]; then
    echo "Ya hay otra llave en el Keychain. Sin una copia de ella, sus respaldos dejarán de abrirse."
    read -r -p "Escribe REEMPLAZAR para continuar: " answer
    [ "$answer" = REEMPLAZAR ] || { echo "Sin cambios"; exit 1; }
  fi
  keychain_set backup-key "$key"
  echo "Llave guardada en el Keychain"
else
  [ -n "$saved" ] || { echo "Aún no hay llave. Se crea con el primer ./scripts/backup.sh" >&2; exit 1; }
  printf '%s' "$saved" | pbcopy
  echo "Llave copiada. Pégala en tu gestor de contraseñas y después copia otra cosa, para quitarla del portapapeles"
fi
