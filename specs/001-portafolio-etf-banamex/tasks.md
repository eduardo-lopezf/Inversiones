# Tasks: Portafolio de ETF en Banamex

**Input**: Design documents from `/specs/001-portafolio-etf-banamex/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Obligatorias y previas a la implementación en libro, costos, conciliación, impuestos y aislamiento, por el Principio VIII de la constitución.

**Organization**: Tareas agrupadas por historia de usuario. Las referencias `data-model.md → entidad.campo` señalan la definición canónica de cada restricción.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: puede ejecutarse en paralelo con otras tareas [P] contiguas: archivos distintos y sin dependencias pendientes
- **[Story]**: historia a la que pertenece (US1 a US4)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Proyecto ejecutable, vacío y con herramientas de calidad

- [X] T001 Crear las carpetas de plan.md, `README.md` y un `.gitignore` que excluya secretos, respaldos, evidencias y datos reales
- [X] T002 [P] Configurar el backend con dependencias fijadas, Ruff y pytest en `backend/pyproject.toml` y `backend/uv.lock`, según research.md R1
- [X] T003 [P] Configurar Vue 3, TypeScript, Vite, Vitest y Playwright en `frontend/package.json`, `frontend/vite.config.ts` y `frontend/playwright.config.ts`
- [X] T004 [P] Configurar el paquete MCP con `mcp` y `httpx` en `mcp/pyproject.toml` y `mcp/uv.lock`, según research.md R10
- [X] T005 [P] Crear `THIRD_PARTY_NOTICES.md` con los avisos MIT de Fintrack, Suivi-Bourse y Alpaca MCP, y los commits de research.md R16
- [X] T006 Crear la imagen de varias etapas, con `age` y el cliente de PostgreSQL, en `Dockerfile`; crear los cuatro roles de data-model.md en `scripts/db-init.sh`; y definir los servicios `database`, `app` y `migrate` en `compose.yaml`; publicar solo `127.0.0.1:8420` y usar secretos de Compose, según research.md R2
- [X] T007 Crear `scripts/up.sh`, `scripts/setup.sh` (secretos en Keychain, token opcional de Banxico y usuario inicial) y `scripts/test.sh` (suites en paralelo y después los recorridos)

**Checkpoint**: los contenedores arrancan y las suites vacías se ejecutan

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Identidad, aislamiento, auditoría y precisión decimal

**⚠️ CRITICAL**: Ninguna historia comienza antes de terminar esta fase

### Pruebas primero

- [X] T008 Crear fixtures con PostgreSQL real, rol de aplicación y dos espacios de trabajo en `backend/tests/conftest.py`
- [X] T009 [P] Probar conversión, redondeo y serialización como cadena, y rechazo de `float`, en `backend/tests/unit/test_decimals.py`
- [X] T010 [P] Probar que sin espacio fijado hay cero filas, que un espacio no lee ni escribe en otro, que `app` no puede evitar RLS ni escribir datos compartidos y que las funciones de identidad solo devuelven lo necesario en `backend/tests/integration/test_isolation.py`
- [X] T011 [P] Probar inicio y cierre de sesión, límite de intentos, vencimiento y verificación de origen en `backend/tests/contract/test_session.py`
- [X] T012 [P] Probar que la auditoría solo admite inserción y no contiene importes ni secretos, y que un acceso fallido se registra sin espacio y nadie puede leerlo, en `backend/tests/integration/test_audit.py`

### Implementación

- [X] T013 [P] Implementar tipos decimales y redondeo de presentación en `backend/app/core/decimals.py`, según research.md R7
- [X] T014 [P] Implementar configuración y lectura de secretos en `backend/app/core/config.py`
- [X] T015 [P] Implementar errores `application/problem+json` y registros estructurados sin datos sensibles en `backend/app/core/errors.py` y `backend/app/core/logging.py`
- [X] T016 Implementar la sesión de base de datos que fija `app.workspace_id` por transacción en `backend/app/core/database.py`, según research.md R8
- [X] T017 Crear los modelos de identidad en `backend/app/identity/models.py` conforme a data-model.md → `user.email`, data-model.md → `user.password_hash`, data-model.md → `workspace.base_currency`, data-model.md → `workspace.timezone`, data-model.md → `workspace.tax_country`, data-model.md → `membership.user_id`, data-model.md → `membership.workspace_id`, data-model.md → `membership.role` y data-model.md → `session.workspace_id`
- [X] T018 [P] Crear el modelo de auditoría en `backend/app/audit/models.py` conforme a data-model.md → `audit_event.actor_type`
- [X] T019 Crear tablas de identidad y auditoría, funciones de `identity_resolver`, permisos por rol y políticas RLS con `FORCE`, según la tabla de permisos de data-model.md, en `backend/migrations/versions/0001_identity_audit.py`
- [X] T020 Implementar el registro y la consulta de auditoría en `backend/app/audit/service.py` y `backend/app/audit/routes.py` (`/audit-events`)
- [X] T021 Implementar contraseñas Argon2id, sesiones opacas, límite de intentos y verificación de origen en `backend/app/identity/service.py` y `backend/app/identity/routes.py` (`/session`)
- [X] T022 Implementar el comando de creación del usuario inicial en `backend/app/identity/cli.py`
- [X] T023 Ensamblar la API, las rutas y el dashboard compilado en `backend/app/main.py`
- [X] T024 Crear el cliente HTTP, la navegación y la pantalla de acceso en `frontend/src/api/client.ts`, `frontend/src/router.ts` y `frontend/src/views/LoginView.vue`

**Checkpoint**: se puede iniciar sesión y las pruebas de aislamiento pasan

---

## Phase 3: User Story 1 - Registrar mi portafolio de Banamex (Priority: P1) 🎯 MVP

**Goal**: Registrar cuentas, saldos iniciales y movimientos, con vista previa y correcciones auditables

**Independent Test**: Capturar el caso de referencia en MXN de quickstart.md y obtener los mismos títulos, costo y efectivo en cada paso

### Tests for User Story 1 ⚠️

> Escribir primero y comprobar que fallan

- [X] T025 [P] [US1] Probar costo promedio, comisión, IVA, venta, costo desconocido y split, incluida una compra anterior registrada después, con el caso de quickstart.md, adaptando casos de Fintrack `test_fifo.py`, en `backend/tests/unit/test_cost.py`
- [X] T026 [P] [US1] Probar que vender en una cuenta no altera otra y que SIC y EE. UU. llevan costos separados en `backend/tests/unit/test_cost_by_account.py`
- [X] T027 [P] [US1] Probar con Hypothesis que la posición nunca es negativa, que una reversa restaura el estado y que el orden es estable en `backend/tests/unit/test_ledger_properties.py`
- [X] T028 [P] [US1] Probar las partidas de cada tipo de movimiento y sus campos obligatorios, incluidos tasa, fecha y fuente en compras y ventas en USD, en `backend/tests/unit/test_transaction_legs.py`
- [X] T029 [P] [US1] Probar que el rol de aplicación y el disparador impiden editar o borrar movimientos en `backend/tests/integration/test_ledger_immutable.py`
- [X] T030 [P] [US1] Probar vencimiento, duplicados, sobreventa, confirmación repetida o simultánea y ausencia de registros parciales en `backend/tests/integration/test_drafts.py`
- [X] T031 [P] [US1] Probar cuentas, instrumentos, borradores, movimientos, correcciones, filtros y exportación contra `contracts/api.yaml`, con dos espacios, en `backend/tests/contract/test_ledger_api.py`

### Implementation for User Story 1

- [X] T032 [P] [US1] Crear los modelos de catálogo en `backend/app/catalog/models.py` conforme a data-model.md → `institution.code`, data-model.md → `instrument.workspace_id`, data-model.md → `instrument.type`, data-model.md → `listing.workspace_id`, data-model.md → `listing.market`, data-model.md → `listing.currency` y data-model.md → `listing.ticker`
- [X] T033 [P] [US1] Crear los modelos del libro en `backend/app/ledger/models.py` conforme a data-model.md → `account.last4`, data-model.md → `transaction.account_id`, data-model.md → `transaction.type`, data-model.md → `transaction.trade_date`, data-model.md → `transaction.settlement_date`, data-model.md → `transaction.sequence`, data-model.md → `transaction.fx_to_base`, data-model.md → `transaction.fx_date`, data-model.md → `transaction.fx_source`, data-model.md → `transaction.split_from`, data-model.md → `transaction.split_to`, data-model.md → `transaction.reverses_id`, data-model.md → `transaction.replaces_id`, data-model.md → `transaction.source`, data-model.md → `transaction.source_ref`, data-model.md → `transaction.connector_version`, data-model.md → `transaction.note`, data-model.md → `transaction_leg.kind`, data-model.md → `transaction_leg.category`, data-model.md → `transaction_leg.listing_id`, data-model.md → `transaction_leg.quantity`, data-model.md → `transaction_leg.currency`, data-model.md → `transaction_leg.amount`, data-model.md → `transaction_leg.cost_amount` y data-model.md → `transaction_draft.status`
- [X] T034 [US1] Crear tablas, llaves compuestas, RLS, permisos de solo inserción, disparador y la institución `BANAMEX` en `backend/migrations/versions/0002_catalog_ledger.py`
- [X] T035 [P] [US1] Implementar como función pura la conversión de cada captura en partidas en `backend/app/ledger/legs.py`
- [X] T036 [P] [US1] Implementar como función pura el costo promedio por cuenta y listado, adaptado de Fintrack `_process_wac` sin su defecto entre cuentas, en `backend/app/ledger/cost.py`
- [X] T037 [US1] Implementar posiciones, efectivo total y disponible a una fecha en `backend/app/ledger/positions.py`
- [X] T038 [US1] Implementar vista previa, advertencias, duplicados, vencimiento y confirmación con bloqueo de cuenta en `backend/app/ledger/drafts.py` conforme a data-model.md → `transaction_draft.expires_at` y data-model.md → `transaction_draft.possible_duplicates`
- [X] T039 [US1] Implementar reversas y sustituciones en una sola transacción, validando la línea de tiempo completa, en `backend/app/ledger/corrections.py`, según research.md R4
- [X] T040 [P] [US1] Implementar búsqueda, alta de ETF y listados en `backend/app/catalog/service.py` y `backend/app/catalog/routes.py` (`/instruments`, `/instruments/{id}/listings`)
- [X] T041 [US1] Implementar cuentas, borradores, movimientos, correcciones y auditoría en `backend/app/ledger/routes.py` (`/accounts`, `/transaction-drafts`, `/transaction-drafts/{id}`, `/transaction-drafts/{id}/confirm`, `/transactions`, `/transactions/{id}/corrections`)
- [X] T042 [US1] Implementar la exportación CSV filtrada, sin fórmulas ejecutables, en `backend/app/ledger/export.py` (`/transactions/export`)
- [X] T043 [US1] Implementar títulos, costo, ganancia realizada y efectivo, con valores nulos donde falte precio, en `backend/app/portfolio/service.py` y `backend/app/portfolio/routes.py` (`/portfolio`)
- [X] T044 [P] [US1] Crear el alta de cuentas y el catálogo de ETF en `frontend/src/views/CatalogView.vue`
- [X] T045 [P] [US1] Crear el formulario por tipo y la vista previa con advertencias en `frontend/src/views/CaptureView.vue` y `frontend/src/components/DraftPreview.vue`
- [X] T046 [P] [US1] Crear la lista filtrable por ETF, listado, fecha y tipo, exportación y corrección en `frontend/src/views/TransactionsView.vue`
- [X] T047 [P] [US1] Crear la vista básica de posiciones y efectivo en `frontend/src/views/PortfolioView.vue`
- [X] T048 [US1] Automatizar el recorrido 1 de quickstart.md en `frontend/tests/e2e/register.spec.ts`

**Checkpoint**: el registro funciona solo y coincide con el cálculo a mano

---

## Phase 4: User Story 2 - Conciliar contra Bancanet (Priority: P1)

**Goal**: Comparar lo observado con lo calculado y señalar cada diferencia

**Independent Test**: Una cuenta completa cuadra; al omitir el dividendo de quickstart.md aparece una diferencia de 18.00

### Tests for User Story 2 ⚠️

- [X] T049 [P] [US2] Probar tolerancia, títulos exactos, posiciones omitidas y efectivo total y disponible en `backend/tests/unit/test_reconciliation.py`
- [X] T050 [P] [US2] Probar los cambios de estado, incluido un movimiento anterior a una conciliación cuadrada, en `backend/tests/integration/test_reconciliation_states.py`
- [X] T051 [P] [US2] Probar tipo real, tamaño, nombre malicioso, descarga como adjunto, aislamiento y una evidencia compartida por varios movimientos en `backend/tests/integration/test_evidence.py`
- [X] T052 [P] [US2] Probar conciliaciones y evidencias contra `contracts/api.yaml`, con dos espacios, en `backend/tests/contract/test_reconciliation_api.py`

### Implementation for User Story 2

- [X] T053 [P] [US2] Crear los modelos en `backend/app/reconciliation/models.py` conforme a data-model.md → `reconciliation.status`, data-model.md → `reconciliation_item.kind`, data-model.md → `reconciliation_item.listing_id` y data-model.md → `reconciliation_item.currency`
- [X] T054 [P] [US2] Crear los modelos en `backend/app/evidence/models.py` conforme a data-model.md → `evidence.sha256`, data-model.md → `evidence.media_type`, data-model.md → `evidence.size_bytes`, data-model.md → `transaction_evidence.transaction_id` y data-model.md → `transaction_evidence.evidence_id`
- [X] T055 [US2] Crear tablas, enlaces y RLS en `backend/migrations/versions/0003_reconciliation_evidence.py`
- [X] T056 [P] [US2] Implementar la comparación como función pura en `backend/app/reconciliation/compare.py`
- [X] T057 [P] [US2] Implementar validación, almacenamiento y descarga en `backend/app/evidence/service.py` y `backend/app/evidence/routes.py` (`/evidence`, `/evidence/{id}`), según research.md R13
- [X] T058 [US2] Implementar registro, recálculo y auditoría en `backend/app/reconciliation/service.py` y `backend/app/reconciliation/routes.py` (`/reconciliations`, `/reconciliations/{id}/recalculate`)
- [X] T059 [US2] Marcar `needs_review` al confirmar o corregir movimientos anteriores, y enlazar las evidencias al confirmar, en `backend/app/ledger/drafts.py` y `backend/app/ledger/corrections.py`
- [X] T060 [US2] Incluir el estado de conciliación por cuenta en `backend/app/portfolio/service.py`
- [X] T061 [US2] Crear la captura de saldos, diferencias y acceso al movimiento faltante en `frontend/src/views/ReconciliationView.vue`
- [X] T062 [US2] Crear el adjunto de evidencia en `frontend/src/components/EvidenceUpload.vue` y usarlo en `frontend/src/views/CaptureView.vue` y `frontend/src/views/ReconciliationView.vue`
- [X] T063 [US2] Mostrar el aviso de cuentas sin conciliar en `frontend/src/views/PortfolioView.vue`
- [X] T064 [US2] Automatizar el recorrido 2 de quickstart.md en `frontend/tests/e2e/reconcile.spec.ts`

**Checkpoint**: el registro puede demostrar que coincide con Bancanet

---

## Phase 5: User Story 3 - Ver el valor y el rendimiento en MXN (Priority: P2)

**Goal**: Valuar en MXN, separar el efecto cambiario y mostrar datos faltantes

**Independent Test**: Obtener las cifras del ETF en USD de quickstart.md y un total incompleto al quitar un precio

### Tests for User Story 3 ⚠️

- [X] T065 [P] [US3] Probar valor, ganancias, efecto cambiario en posiciones abiertas y ventas, rendimiento, costo desconocido, totales incompletos y filtro por mercado sin efectivo en `backend/tests/unit/test_valuation.py`
- [X] T066 [P] [US3] Probar día inhábil, prioridad del dato propio, corrección de precio y aviso de antigüedad en `backend/tests/integration/test_quote_selection.py`
- [X] T067 [P] [US3] Probar Banxico con respuestas simuladas, dato `N/E`, repetición sin duplicados, error y falta de token en `backend/tests/integration/test_banxico.py`
- [X] T068 [P] [US3] Probar precios, tipos de cambio, ingresos y portafolio contra `contracts/api.yaml`, con dos espacios, en `backend/tests/contract/test_portfolio_api.py`

### Implementation for User Story 3

- [X] T069 [US3] Crear los modelos en `backend/app/market_data/models.py` conforme a data-model.md → `price.workspace_id`, data-model.md → `price.value`, data-model.md → `price.kind`, data-model.md → `price.currency`, data-model.md → `price.recorded_at`, data-model.md → `fx_rate.workspace_id`, data-model.md → `fx_rate.base`, data-model.md → `fx_rate.quote`, data-model.md → `fx_rate.rate` y data-model.md → `fx_rate.recorded_at`
- [X] T070 [US3] Crear tablas y RLS en `backend/migrations/versions/0004_market_data.py`
- [X] T071 [US3] Registrar condiciones de uso, vigencia y restricciones de Banxico y de la captura manual en `docs/data-sources.md`; una fuente sin registro no se habilita, según research.md R12
- [X] T072 [US3] Implementar la interfaz de proveedor y la selección del dato vigente en `backend/app/market_data/service.py`, según research.md R12
- [X] T073 [US3] Implementar el cliente del FIX `SF43718`, propio y sin código de LibreFolio, en `backend/app/market_data/banxico.py`, según research.md R11
- [X] T074 [US3] Implementar captura manual y actualización en `backend/app/market_data/routes.py` (`/prices`, `/fx-rates`, `/fx-rates/refresh`)
- [X] T075 [P] [US3] Implementar como funciones puras la valuación y los efectos en `backend/app/portfolio/valuation.py`, según research.md R6
- [X] T076 [US3] Integrar valuación, faltantes y exposición por instrumento en `backend/app/portfolio/service.py`
- [X] T077 [US3] Implementar dividendos y retenciones por periodo en `backend/app/portfolio/income.py` y `backend/app/portfolio/routes.py` (`/income`)
- [X] T078 [P] [US3] Crear la captura de precios en una sola tabla y el tipo de cambio en `frontend/src/components/PriceTable.vue` y `frontend/src/views/CatalogView.vue`
- [X] T079 [P] [US3] Mostrar valor original, MXN, fechas, fuentes, efectos, rendimiento, exposición, ingresos y faltantes, y solicitar el FIX como máximo una vez al día, en `frontend/src/views/PortfolioView.vue`
- [X] T080 [US3] Automatizar el recorrido 3 de quickstart.md en `frontend/tests/e2e/valuation.spec.ts`

**Checkpoint**: el dashboard está completo para uso diario

---

## Phase 6: User Story 4 - Preguntarle a Claude (Priority: P2)

**Goal**: Consultar desde Claude las mismas cifras, sin posibilidad de modificar

**Independent Test**: Las diez preguntas de referencia coinciden con el dashboard y toda escritura responde 403 y queda auditada

### Tests for User Story 4 ⚠️

- [X] T081 [P] [US4] Probar creación, vencimiento, revocación, espacio y rechazo auditado de cada operación no permitida en `backend/tests/contract/test_api_tokens.py`
- [X] T082 [P] [US4] Probar las seis herramientas, sus parámetros, enmascaramiento, advertencias y errores contra `contracts/mcp-tools.md` en `mcp/tests/test_tools.py`
- [X] T083 [P] [US4] Probar que notas con instrucciones quedan dentro del sobre no confiable, adaptando la prueba de Alpaca MCP, en `mcp/tests/test_trust_boundary.py`
- [X] T084 [P] [US4] Definir diez preguntas con su herramienta y cifra esperada en `mcp/tests/reference_questions.yaml`, y compararlas con la API, con dos espacios, en `mcp/tests/test_reference_questions.py`

### Implementation for User Story 4

- [X] T085 [US4] Crear el modelo en `backend/app/identity/tokens.py` y su tabla en `backend/migrations/versions/0005_api_tokens.py` conforme a data-model.md → `api_token.token_hash` y data-model.md → `api_token.scope`
- [X] T086 [US4] Implementar emisión, vencimiento, revocación y último uso en `backend/app/identity/tokens.py`, adaptando `access_tokens.py` de Suivi-Bourse, y las rutas en `backend/app/identity/routes.py` (`/api-tokens`, `/api-tokens/{id}`)
- [X] T087 [US4] Imponer la lista de operaciones permitidas y auditar accesos y rechazos en `backend/app/identity/dependencies.py`, adaptando las reglas de Fintrack `authentication.py`
- [X] T088 [P] [US4] Implementar el cliente que solo admite `GET` y lee el token del Keychain en `mcp/investment_mcp/client.py`, adaptado de Fintrack
- [X] T089 [P] [US4] Implementar el sobre de respuesta y datos no confiables en `mcp/investment_mcp/envelope.py`, adaptado de Alpaca MCP
- [X] T090 [US4] Implementar `get_portfolio`, `list_accounts`, `list_transactions`, `get_income`, `get_reconciliation_status` y `find_instrument` en `mcp/investment_mcp/server.py`
- [X] T091 [US4] Crear `scripts/mcp.sh` y `scripts/mcp-token.sh`, sin mostrar el token en pantalla ni en los argumentos
- [X] T092 [US4] Crear la administración de tokens y la consulta de auditoría en `frontend/src/views/SettingsView.vue`
- [X] T093 [US4] Automatizar creación y revocación de un token en `frontend/tests/e2e/tokens.spec.ts`

**Checkpoint**: Claude consulta las mismas cifras y no puede escribir

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Condiciones obligatorias antes de capturar datos reales

- [X] T094 [P] Probar que el respaldo restaurado conserva movimientos, posiciones, saldos y evidencias, y que un archivo alterado se rechaza, en `backend/tests/integration/test_backup.py`
- [X] T095 Implementar respaldo cifrado con el rol `backup` y restauración en base temporal en `scripts/backup.sh` y `scripts/restore-check.sh`, según research.md R14
- [X] T096 Implementar la restauración completa, con confirmación y respaldo previo, en `scripts/restore.sh`
- [X] T097 [P] Probar el portafolio con 5,000 movimientos en menos de 3 segundos en `frontend/tests/e2e/performance.spec.ts`
- [X] T098 [P] Probar que no existen rutas de órdenes ni campos para credenciales bancarias en `backend/tests/contract/test_forbidden_surface.py`
- [X] T099 [P] Comprobar que solo se publica `127.0.0.1:8420` y que los registros no contienen secretos en `backend/tests/integration/test_deployment.py`
- [X] T100 [P] Documentar instalación, uso diario, respaldo y copia externa de la llave en `README.md`
- [X] T101 Revisar que todo archivo adaptado cite origen y commit, y que no haya código AGPL, en `THIRD_PARTY_NOTICES.md`
- [ ] T102 Ejecutar `specs/001-portafolio-etf-banamex/quickstart.md` completo con datos ficticios, medir SC-001 y SC-002 con el usuario y corregir lo que falle

**Checkpoint**: solo aquí se autoriza capturar datos reales

---

## Dependencies & Execution Order

```text
Setup → Foundational → US1 ─┬─→ US2 ─┐
                            └─→ US3 ─┴─→ US4 → Polish
```

- **US1** es la base de todas: sin movimientos no hay nada que conciliar, valuar o consultar.
- **US2 y US3** se pueden desarrollar por separado después de US1. Si avanzan a la vez, T060 y T076, y T063 y T079, no deben coincidir porque editan los mismos archivos.
- **US4** necesita conciliación y valuación para cubrir las diez preguntas.
- Dentro de cada historia: pruebas, modelos, migración, reglas, rutas y pantallas.
- T095 depende de T094. T102 depende de todas las demás.

## Parallel Example

```text
US1: T025 a T031 en paralelo; después T032 y T033; más adelante T035 y T036; al final T044 a T047
US2: T049 a T052; después T053 y T054; luego T056 y T057
US3: T065 a T068; T075 junto con T072 a T074; al final T078 y T079
US4: T081 a T084; T088 y T089 junto con T085 a T087
```

## Implementation Strategy

1. **MVP**: Setup, Foundational y US1. Detenerse y comprobar el caso de referencia con datos ficticios.
2. **Confianza**: agregar US2 y verificar que detecta una omisión.
3. **Utilidad**: agregar US3 y después US4.
4. **Datos reales**: solo al terminar la Phase 7.

Cada fase termina con todas las pruebas en verde. Las órdenes de ETF y BIM no forman parte de esta lista.
