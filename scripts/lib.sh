# Funciones comunes. Se incluye con `.`; no se ejecuta directamente.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE_PREFIX="investment-platform"
# Un Keychain alterno solo se usa para probar estos scripts
KEYCHAIN="${INVERSIONES_KEYCHAIN:-}"

keychain_get() {
  if [ -n "$KEYCHAIN" ]; then
    security find-generic-password -a inversiones -s "$SERVICE_PREFIX/$1" -w "$KEYCHAIN" 2>/dev/null
  else
    security find-generic-password -a inversiones -s "$SERVICE_PREFIX/$1" -w 2>/dev/null
  fi
}

# Guarda por la entrada estándar, para que el valor no aparezca en la lista de procesos
keychain_set() {
  printf 'add-generic-password -U -a inversiones -s "%s" -w "%s" %s\n' "$SERVICE_PREFIX/$1" "$2" "${KEYCHAIN:+\"$KEYCHAIN\"}" |
    security -i >/dev/null
  [ "$(keychain_get "$1")" = "$2" ] || { echo "No se pudo guardar $1 en el Keychain" >&2; return 1; }
}

ask_banxico_token() {
  local token
  read -r -s -p "Token de Banxico (opcional, Enter para omitir): " token; echo
  [ -n "$token" ] || return 0
  case "$token" in *[!a-zA-Z0-9]*) echo "El token solo debe tener letras y números" >&2; return 1 ;; esac
  keychain_set banxico-token "$token"
}

BACKUP_DIR="${INVERSIONES_BACKUP_DIR:-$ROOT/backups}"
latest_backup() { ls -1 "$BACKUP_DIR"/inversiones-*.age 2>/dev/null | tail -1; }

# La llave privada de los respaldos. Con "create" la genera si aún no existe
load_backup_key() {
  INV_BACKUP_KEY="$(keychain_get backup-key || true)"
  if [ -z "$INV_BACKUP_KEY" ] && [ "${1:-}" = create ]; then
    INV_BACKUP_KEY="$(docker run --rm --network none inversiones-app age-keygen 2>/dev/null | grep '^AGE-SECRET-KEY-')"
    keychain_set backup-key "$INV_BACKUP_KEY"
    NEW_BACKUP_KEY=1
  fi
  if [ -z "$INV_BACKUP_KEY" ]; then
    echo "Falta la llave de los respaldos. Si la guardaste, ejecuta ./scripts/backup-key.sh --import" >&2
    exit 1
  fi
  export INV_BACKUP_KEY
}

# De ella se deriva la clave del segundo factor. No va en los respaldos: sin ella, los códigos dejan de funcionar
load_master_key() {
  INV_MASTER_KEY="$(keychain_get master-key || true)"
  if [ -z "$INV_MASTER_KEY" ]; then
    INV_MASTER_KEY="$(openssl rand -hex 32)"
    keychain_set master-key "$INV_MASTER_KEY"
  fi
  export INV_MASTER_KEY
}

load_secrets() {
  for name in db-superuser db-app db-migrator db-backup; do
    value="$(keychain_get "$name")" || value=""
    [ -n "$value" ] || { echo "Falta el secreto $name. Ejecuta primero ./scripts/setup.sh" >&2; exit 1; }
    var="INV_$(printf '%s' "$name" | tr 'a-z-' 'A-Z_')"
    export "$var=$value"
  done
  # Opcional: vacío significa sin token
  INV_BANXICO_TOKEN="$(keychain_get banxico-token || true)"
  export INV_BANXICO_TOKEN
  # Las instalaciones anteriores no la tienen: se crea al iniciar
  load_master_key
}
