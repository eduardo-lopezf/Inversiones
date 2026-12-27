#!/bin/bash
# Todas las pruebas, en paralelo, contra una base desechable en memoria. No toca los datos de uso diario.
# KEEP_DB=1 conserva la base al terminar; SKIP_E2E=1 omite los recorridos en el navegador y los respaldos.
# SKIP_BACKUP=1 omite solo los respaldos, que necesitan el Keychain de macOS.
set -uo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"

# Valores aleatorios y desechables: nunca se usan los del Keychain
for name in SUPERUSER APP MIGRATOR BACKUP; do
  value="$(openssl rand -hex 16)"
  export "INV_DB_$name=$value" "DB_${name}_PASSWORD=$value"
done
INV_MASTER_KEY="$(openssl rand -hex 32)"; export INV_MASTER_KEY MASTER_KEY_PASSWORD="$INV_MASTER_KEY"
export APP_PORT=8421
# Sin token: ninguna prueba consulta a Banxico
export INV_BANXICO_TOKEN=
PROJECT="inversiones-test"
dc() { docker compose -p "$PROJECT" -f compose.yaml -f compose.test.yaml "$@"; }
LOGS="$(mktemp -d)"
cleanup() {
  [ -n "${KEEP_DB:-}" ] || dc down -v --remove-orphans >/dev/null 2>&1
  # Solo queda algo aquí si las pruebas de respaldo se interrumpieron
  docker compose -p inversiones-test-backup --profile tools down -v >/dev/null 2>&1
  rm -rf "$LOGS"
}
trap cleanup EXIT

names=(); pids=()
run() { local name="$1"; shift; ( "$@" ) >"$LOGS/$name" 2>&1 & names+=("$name"); pids+=($!); }
failed=0
finish() {
  for i in "${!pids[@]}"; do
    if wait "${pids[$i]}"; then echo "✓ ${names[$i]}: $(grep -v '^[[:space:]]*$' "$LOGS/${names[$i]}" | tail -1)"
    else failed=1; echo "✗ ${names[$i]}"; cat "$LOGS/${names[$i]}"; fi
  done
  names=(); pids=()
}

backend_tests() {
  cd backend && DB_HOST=127.0.0.1 DB_PORT="$DB_PORT" APP_PORT=8420 uv run -q pytest "$@"
}
backend_lint() { cd backend && uv run -q ruff check . && uv run -q python -m compileall -q app; }
# Compara las preguntas de referencia contra la API real, así que también usa la base
mcp_tests() { cd mcp && uv run -q ruff check . && DB_HOST=127.0.0.1 DB_PORT="$DB_PORT" uv run -q pytest; }
# Usa los scripts reales en otra instalación desechable (puerto 8423)
backup_tests() { export BACKUP_TESTS=1; backend_tests tests/integration/test_backup.py; }
users() {
  cd backend && export DB_HOST=127.0.0.1 DB_PORT || return 1
  for user in registro conciliacion valuacion tokens volumen contratos contratos-conciliacion intereses limites ordenes propuestas; do
    printf '%s\n' "$E2E_PASSWORD" |
      uv run -q python -m app.identity.cli create-user --email "$user@$E2E_DOMAIN" || return 1
  done
  APP_PORT=8420 uv run -q python -m tests.seed_orders "ordenes@$E2E_DOMAIN" >"$E2E_TOTP_FILE" || return 1
  APP_PORT=8420 uv run -q python -m tests.seed_orders "propuestas@$E2E_DOMAIN" >"$E2E_TOTP_FILE-propuestas" || return 1
  uv run -q python -m tests.seed_volume "volumen@$E2E_DOMAIN"
}
frontend_unit() { cd frontend && npx vitest run; }
frontend_types() { cd frontend && npx vue-tsc --noEmit && echo "tipos correctos"; }

dc down -v --remove-orphans >/dev/null 2>&1
export E2E_BASE_URL="http://127.0.0.1:$APP_PORT" E2E_DOMAIN="example.test"
E2E_PASSWORD="$(openssl rand -hex 16)"; export E2E_PASSWORD E2E_TOTP_FILE="$LOGS/clave"
[ -n "${SKIP_E2E:-}" ] || run imagen dc build app
dc up -d --wait database >"$LOGS/db" 2>&1 || { cat "$LOGS/db"; exit 1; }
DB_PORT="$(dc port database 5432 | sed 's/.*://')"

DB_HOST=127.0.0.1 DB_PORT="$DB_PORT" bash -c 'cd backend && uv run -q alembic upgrade head' >"$LOGS/db" 2>&1 \
  || { cat "$LOGS/db"; exit 1; }
# Las pruebas de integración intentan TRUNCATE, que bloquea tablas completas: usan su propia copia de la base
dc exec -T database psql -q -U postgres -v ON_ERROR_STOP=1 \
  -c "CREATE DATABASE integracion TEMPLATE inversiones OWNER migrator" \
  -c "CREATE DATABASE integracion_2 TEMPLATE inversiones OWNER migrator" \
  -c "CREATE DATABASE ordenes TEMPLATE inversiones OWNER migrator" \
  -c "REVOKE ALL ON DATABASE integracion, integracion_2, ordenes FROM PUBLIC" \
  -c "GRANT CONNECT ON DATABASE integracion, integracion_2, ordenes TO app, backup" >"$LOGS/db" 2>&1 || { cat "$LOGS/db"; exit 1; }

# Los respaldos y los recorridos necesitan la imagen
finish
backup_pid=
if [ -z "${SKIP_E2E:-}" ] && [ "$failed" = 0 ]; then
  if [ -z "${SKIP_BACKUP:-}" ]; then
    ( backup_tests ) >"$LOGS/respaldo" 2>&1 &
    backup_pid=$!
  fi
  run datos-de-volumen users
fi
# Cada suite crea sus propios espacios de trabajo, así que pueden compartir la base. Se reparten en grupos
# independientes solo para terminar antes
CONTRACT_1="test_api_tokens test_orders_api test_proposals_api test_trading_settings_api test_second_factor_api"
ORDERS_1="test_order_fills test_practice test_order_concurrency"
ORDERS_2="test_orders test_second_factor"
ORDERS_3="test_proposals test_trading_controls"
INTEGRATION_1="test_backup test_banxico test_contract_corrections test_contract_drafts test_drafts test_evidence"
files() { local folder="$1"; shift; printf "tests/$folder/%s.py " "$@"; }
rest() { local folder="$1"; shift; printf "tests/$folder "; printf -- "--ignore=tests/$folder/%s.py " "$@"; }
on() { export DB_NAME="$1"; shift; backend_tests "$@"; }
run backend-unit backend_tests tests/unit
run backend-contract-1 backend_tests $(files contract $CONTRACT_1)
run backend-contract-2 backend_tests $(rest contract $CONTRACT_1)
run backend-ordenes-1 on ordenes $(files integration $ORDERS_1)
run backend-ordenes-2 on ordenes $(files integration $ORDERS_2)
run backend-ordenes-3 on ordenes $(files integration $ORDERS_3)
run backend-integration-1 on integracion $(files integration $INTEGRATION_1)
run backend-integration-2 on integracion_2 $(rest integration $INTEGRATION_1 $ORDERS_1 $ORDERS_2 $ORDERS_3)
run backend-estilo backend_lint
run mcp mcp_tests
run frontend frontend_unit
run frontend-tipos frontend_types
finish

if [ -z "${SKIP_E2E:-}" ] && [ "$failed" = 0 ]; then
  e2e() {
    dc up -d --wait app || return 1
    (cd frontend && npx playwright test --grep-invert "5,000") || { dc logs --tail 30 app; return 1; }
  }
  run recorridos e2e
  finish
fi
if [ -n "$backup_pid" ]; then
  # Es la más larga: empezó con las demás y se espera al final
  names=(respaldo); pids=("$backup_pid"); finish
fi
if [ -z "${SKIP_E2E:-}" ] && [ "$failed" = 0 ]; then
  # Sola, para que las demás pruebas no alteren la medición
  volume() { cd frontend && npx playwright test --grep "5,000" --reporter line; }
  run volumen volume
  finish
fi
exit "$failed"
