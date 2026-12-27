# Tasks: Órdenes supervisadas de ETF

**Input**: Design documents from `/specs/003-ordenes-etf/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Obligatorias y previas a la implementación en autorización, órdenes, límites, reglas y aislamiento, por el Principio VIII de la constitución.

**Organization**: Tareas agrupadas por historia de usuario. La historia 2 va antes que la 1 porque ninguna orden existe sin límites. Las referencias `data-model.md → entidad.campo` señalan la definición canónica de cada restricción en el [modelo de esta entrega](./data-model.md).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: puede ejecutarse en paralelo con otras tareas [P] contiguas: archivos distintos y sin dependencias pendientes
- **[Story]**: historia a la que pertenece (US1 a US5)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Fijar las cifras actuales y preparar el contrato, la llave y la dependencia

- [X] T001 Guardar las respuestas de portafolio, contratos, intereses y conciliación del caso de referencia de 002, producidas por el código actual, en `backend/tests/fixtures/bim_before.json`, y compararlas en `backend/tests/integration/test_figures_unchanged.py` ignorando identificadores, horas y campos nuevos, junto con la prueba existente de Banamex
- [X] T002 [P] Combinar el `api.yaml` de 003 en `backend/tests/contract_schema.py` y ampliar `backend/tests/unit/test_contract_merge.py` con tres partes
- [X] T003 [P] Confirmar en el paquete descargado que la licencia de `segno` permite su uso, y agregarlo con versión fija a `backend/pyproject.toml` y `backend/uv.lock`; si no la permite, detenerse y revisar research.md R4
- [X] T004 [P] Crear la llave maestra en el Keychain desde `scripts/setup.sh` y, si falta en una instalación existente, desde `scripts/up.sh`, con `scripts/lib.sh`; entregarla solo al contenedor `app` en `compose.yaml` y `compose.test.yaml`, y comprobarlo en `backend/tests/integration/test_deployment.py`
- [X] T005 [P] Crear ayudantes para límites, comisiones, códigos temporales, órdenes y el caso de quickstart.md en `backend/tests/trading_api.py`

**Checkpoint**: todas las pruebas de 001 y 002 pasan contra el contrato combinado

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tablas, cálculo puro y segundo factor

**⚠️ CRITICAL**: Ninguna historia comienza antes de terminar esta fase

### Pruebas primero

- [X] T006 [P] Probar los vectores del RFC 6238 de quickstart.md, la tolerancia de un intervalo y la derivación de la clave en `backend/tests/unit/test_totp.py`
- [X] T007 [P] Probar importe, comisión, IVA, total, apartado de compras y ventas y consumo en MXN y USD, sin contar dos veces la orden revisada, con el caso de quickstart.md en `backend/tests/unit/test_order_costs.py`
- [X] T008 [P] Probar cada estado, su orden de evaluación, `needs_confirmation` por vigencia, paro y split, y todo lo que invalida una aprobación, con casos de Hypothesis, en `backend/tests/unit/test_order_status.py`
- [X] T009 [P] Ampliar `backend/tests/integration/test_isolation.py` y `backend/tests/integration/test_ledger_immutable.py` con las tablas nuevas, dos espacios y las columnas que `app` puede actualizar
- [X] T010 [P] Probar en `backend/tests/integration/test_second_factor.py` activación, vencimiento a los 10 minutos, código de un solo uso, dos usos simultáneos, fallo que se conserva aunque la operación se revierta, bloqueo que sobrevive a un reinicio, límite de intentos de contraseña y recuperación, reemplazo, recuperación, reinicio local con paro, llave maestra distinta, auditoría de cada acción y rechazo, y que la clave no aparezca en la base, los registros ni la auditoría
- [X] T011 [P] Probar contra el contrato `/second-factor` y `/second-factor/confirm`, sin cruces entre dos espacios, en `backend/tests/contract/test_second_factor_api.py`

### Implementación

- [X] T012 Crear la migración con las tablas nuevas, columnas, restricciones, RLS, permisos y las funciones `resolve_api_token`, ampliada, y `find_password_hash` en `backend/migrations/versions/0007_trading.py`, según data-model.md → `transaction.order_id`, `api_token.can_prepare`, `order_approval.second_factor_id` y `order_approval.totp_step`
- [X] T013 [P] Crear los modelos de controles, reglas y órdenes en `backend/app/trading/models.py`, según data-model.md → `trading_control.kind`, `trading_control.recorded_by`, `trade_order.mode`, `trade_order.proposal_id`, `trade_order.actor_type`, `trade_order.actor_id`, `order_event.kind`, `order_event.outcome`, `practice_fill.order_id` y `practice_fill.quantity`
- [X] T014 [P] Implementar TOTP y la derivación de la clave como funciones puras en `backend/app/identity/totp.py`, según research.md R3
- [X] T015 [P] Implementar costos, apartado y consumo como funciones puras en `backend/app/trading/costs.py`, según la sección Cálculo de data-model.md
- [X] T016 [P] Implementar el estado y la validez de una aprobación como función pura en `backend/app/trading/status.py`, según la sección Estados de data-model.md
- [X] T017 Implementar activación, verificación, bloqueo y recuperación en `backend/app/identity/second_factor.py`, con cada fallo en su propia transacción y la auditoría de data-model.md, según data-model.md → `second_factor.user_id`, `second_factor.nonce`, `second_factor.key_id`, `second_factor.status`, `second_factor.last_step`, `second_factor.failures`, `second_factor.locked_until`, `second_factor.created_at`, `second_factor.activated_at`, `recovery_code.second_factor_id`, `recovery_code.code_hash` y `recovery_code.used_at`
- [X] T018 Exponer las rutas del segundo factor, con la matriz del QR, en `backend/app/identity/routes.py`
- [X] T019 Agregar el reinicio local, que activa el paro y se audita, en `backend/app/identity/cli.py` y `scripts/reset-second-factor.sh`

**Checkpoint**: costos, estados y códigos coinciden con quickstart.md, y T001 sigue pasando

---

## Phase 3: User Story 2 - Definir límites y reglas (Priority: P1)

**Goal**: Fijar qué se puede operar y cuánto, con paro general y segundo factor

**Independent Test**: ampliar un límite sin código se rechaza, reducirlo no lo pide, y el paro se activa sin código y se quita solo con él

### Pruebas primero

- [X] T020 [P] [US2] Probar contra el contrato `/trading-settings`, `/trading-control`, `/trading-limits`, `/trading-fees`, `/investment-rules` y `/sale-tax-rates`, sin cruces entre dos espacios, en `backend/tests/contract/test_trading_settings_api.py`
- [X] T021 [P] [US2] Probar en `backend/tests/integration/test_trading_controls.py` primera versión, ampliación de cada número, listado agregado, reducción, código inválido sin cambios parciales, paro, reanudación, requisitos para habilitar órdenes reales, pesos que no suman 100, listado en otra moneda, ETF repetido, vigencia y país de tasas, y auditoría de cada cambio y rechazo

### Implementación

- [X] T022 [US2] Definir los esquemas de configuración en `backend/app/trading/schemas.py`, según `contracts/api.yaml`
- [X] T023 [US2] Implementar límites, comisiones, tasas, paro y habilitación, con el bloqueo de órdenes del espacio y su auditoría, en `backend/app/trading/controls.py`, según data-model.md → `trading_limits.max_order_mxn`, `trading_limits.max_month_mxn`, `trading_limits.max_price_age_days`, `trading_limits_listing.listing_id`, `trading_fees.account_id`, `trading_fees.commission_rate`, `trading_fees.vat_rate`, `sale_tax_rate.listing_id`, `sale_tax_rate.country`, `sale_tax_rate.rate`, `sale_tax_rate.valid_from` y `sale_tax_rate.source`
- [X] T024 [US2] Implementar las reglas por cuenta, con su auditoría, en `backend/app/trading/rules.py`, según data-model.md → `investment_rules.account_id`, `investment_rules.currency`, `investment_rules.tolerance`, `investment_rules.allow_sells`, `investment_rules.contribution_amount`, `investment_rules.contribution_days`, `investment_target.rules_id`, `investment_target.instrument_id`, `investment_target.listing_id` e `investment_target.weight`
- [X] T025 [US2] Exponer la configuración en `backend/app/trading/routes.py` y registrarla en `backend/app/main.py`
- [X] T026 [P] [US2] Crear la activación del segundo factor, con QR, clave en texto y códigos de recuperación, en `frontend/src/components/SecondFactorCard.vue` y mostrarla en `frontend/src/views/SettingsView.vue`
- [X] T027 [P] [US2] Crear límites, consumo del mes, comisiones y tasas en `frontend/src/components/LimitsCard.vue`, que pide el código solo cuando el servidor lo exige
- [X] T028 [US2] Crear la pantalla **Reglas y límites**, con distribución objetivo y paro visible, en `frontend/src/views/RulesView.vue`, `frontend/src/router.ts` y `frontend/src/App.vue`
- [X] T029 [US2] Automatizar la activación del segundo factor, los límites y el paro en `frontend/tests/e2e/limits.spec.ts`, con su usuario en `scripts/test.sh`

**Checkpoint**: los controles existen antes que cualquier orden

---

## Phase 4: User Story 1 - Preparar, aprobar y registrar una orden (Priority: P1) 🎯 MVP

**Goal**: Recorrer una orden desde su preparación hasta el historial

**Independent Test**: la ejecución en partes de quickstart.md da los mismos títulos, efectivo, apartado y estados. Las pruebas habilitan órdenes reales con un ayudante; el usuario solo podrá hacerlo al terminar la Phase 5

### Pruebas primero

- [X] T030 [P] [US1] Probar contra el contrato `/orders`, `/orders/{id}` y sus acciones `terms`, `approve`, `capture` y `close`, sin cruces entre dos espacios en ninguna, en `backend/tests/contract/test_orders_api.py`
- [X] T031 [P] [US1] Probar en `backend/tests/integration/test_orders.py` cada validación de data-model.md al preparar y al aprobar, cada término que invalida la aprobación, términos que cambiaron después de abrir la pantalla, código que no se gasta si falla una validación, vencimiento, cierre parcial, split posterior, paro con órdenes capturadas, captura de una orden que por sí sola llega al límite, captura de una versión anterior, antigüedad de precio, y auditoría de cada paso y rechazo
- [X] T032 [P] [US1] Probar en `backend/tests/integration/test_order_concurrency.py` pares simultáneos que juntos rebasan efectivo, títulos y límite mensual, diez peticiones iguales, mismo identificador con otro contenido y doble aprobación (SC-006, SC-007)
- [X] T033 [P] [US1] Probar en `backend/tests/integration/test_order_fills.py` ejecución en partes, desviaciones contra la última versión aprobada, reversa que reabre la orden y vuelve a apartar fondos mientras se aprueba otra, movimiento existente que se liga al corregirlo, y rechazo si la orden es de práctica, nunca se aprobó o no coincide en cuenta, listado u operación
- [X] T034 [P] [US1] Probar en `frontend/tests/unit/orders.test.ts` que el formulario envía decimales como texto, reutiliza el identificador al reintentar y lo renueva si cambian los datos

### Implementación

- [X] T035 [US1] Definir los esquemas de orden, términos y costos en `backend/app/trading/schemas.py`, según `contracts/api.yaml`
- [X] T036 [US1] Implementar las validaciones, lo disponible después de apartados y los avisos en `backend/app/trading/checks.py`, según la tabla de validaciones de data-model.md
- [X] T037 [US1] Implementar preparar y cambiar términos, con su auditoría, en `backend/app/trading/orders.py`, según data-model.md → `trading_request.request_id`, `trading_request.request_hash`, `trading_request.order_id`, `trade_order.rationale`, `order_terms.account_id`, `order_terms.listing_id`, `order_terms.side`, `order_terms.quantity`, `order_terms.limit_price`, `order_terms.currency`, `order_terms.commission_rate`, `order_terms.vat_rate`, `order_terms.fx_to_base`, `order_terms.fx_date`, `order_terms.fx_source` y `order_terms.valid_until`
- [X] T038 [US1] Implementar aprobar, capturar y cerrar, con su auditoría, en `backend/app/trading/orders.py`, con los bloqueos de research.md R6 y la verificación del código al final, según data-model.md → `order_approval.order_id`, `order_approval.terms_id`, `order_approval.approved_by` y `order_approval.approved_at`
- [X] T039 [US1] Agregar `order_id` a `backend/app/ledger/entries.py`, `backend/app/ledger/models.py`, `backend/app/ledger/queries.py`, `backend/app/ledger/schemas.py` y `backend/app/ledger/legs.py`, y conservarlo en las reversas
- [X] T040 [US1] Validar la orden, tomar primero el bloqueo del espacio también al corregir, auditar la ejecución y devolver `deviations` al prepararla y confirmarla en `backend/app/ledger/drafts.py`, `backend/app/ledger/corrections.py` y `backend/app/trading/checks.py`
- [X] T041 [US1] Implementar en `backend/app/trading/orders.py` la consulta paginada con estado, ejecutado, apartado, estimación de venta, origen, `passed_checks` e historial, según research.md R9
- [X] T042 [US1] Exponer las rutas de órdenes en `backend/app/trading/routes.py`
- [X] T043 [P] [US1] Crear el formulario de orden con costo, límites consumidos y avisos en `frontend/src/components/OrderForm.vue` y `frontend/src/orders.ts`
- [X] T044 [P] [US1] Crear la confirmación con términos exactos y código en `frontend/src/components/ApproveDialog.vue`
- [X] T045 [US1] Crear la tarjeta de una orden con estado, origen, motivo como texto, propuesta y reglas de donde salió, validaciones que cumple, datos para copiar en Bancanet solo si `can_capture` y acciones en `frontend/src/components/OrderCard.vue`
- [X] T046 [US1] Crear la pantalla **Órdenes** en `frontend/src/views/OrdersView.vue`, `frontend/src/router.ts` y `frontend/src/App.vue`
- [X] T047 [US1] Registrar una ejecución desde la orden, con los datos prellenados y las desviaciones visibles, y permitir ligar un movimiento existente a su orden al corregirlo, en `frontend/src/views/CaptureView.vue`, `frontend/src/ledger.ts` y `frontend/src/components/DraftPreview.vue`

**Checkpoint**: una orden completa da las cifras de quickstart.md y T001 sigue pasando

---

## Phase 5: User Story 3 - Practicar sin dinero (Priority: P1)

**Goal**: Recorrer el mismo proceso sin tocar cifras reales, como requisito para operar

**Independent Test**: una compra y una venta de práctica completas dejan idénticos el portafolio, el efectivo y los límites reales, y permiten habilitar órdenes reales

### Pruebas primero

- [X] T048 [P] [US3] Probar en `backend/tests/integration/test_practice.py` el proceso completo, efectivo ficticio, límites contados aparte, portafolio y límites reales idénticos (SC-008), reinicio, secuencia imposible por un movimiento real y rechazo de una ejecución simulada en una orden real, y antigüedad de precio sin límites configurados
- [X] T049 [P] [US3] Agregar `/orders/{id}/practice-fills` y su aislamiento a `backend/tests/contract/test_orders_api.py`

### Implementación

- [X] T050 [US3] Implementar el estado de práctica en memoria, las ejecuciones simuladas y el reinicio en `backend/app/trading/practice.py`, según data-model.md → `practice_fill.price`, `practice_fill.fee`, `practice_fill.vat` y `practice_fill.trade_date`
- [X] T051 [US3] Usar ese estado en `backend/app/trading/checks.py` y `backend/app/trading/orders.py`, y exigir la práctica completa al habilitar órdenes reales en `backend/app/trading/controls.py`
- [X] T052 [US3] Exponer la ejecución simulada en `backend/app/trading/routes.py`
- [X] T053 [US3] Distinguir la práctica en `frontend/src/views/OrdersView.vue`, `frontend/src/components/OrderCard.vue` y `frontend/src/components/OrderForm.vue`, con sus pasos pendientes, el reinicio y la habilitación de órdenes reales en `frontend/src/views/RulesView.vue`
- [X] T054 [US3] Automatizar en `frontend/tests/e2e/orders.spec.ts` la práctica, la habilitación y después la orden real en partes, con su usuario en `scripts/test.sh`

**Checkpoint**: el usuario puede probar el recorrido completo con datos ficticios

---

## Phase 6: User Story 4 - Generar propuestas con mis reglas (Priority: P2)

**Goal**: Calcular las órdenes que acercan la cuenta a su distribución objetivo

**Independent Test**: la aportación da 19 títulos y un sobrante de 472.45; el rebalanceo da una venta de 40 y una ganancia estimada de 1,971.00

### Pruebas primero

- [X] T055 [P] [US4] Probar en `backend/tests/unit/test_allocation.py` los casos de quickstart.md, incluidos los reducidos por límite mensual y efectivo, y con Hypothesis que nunca se rebasen el efectivo disponible, los límites por orden y mensual, los títulos del listado ni el objetivo, que las cantidades sean enteras y que el resultado no dependa del orden de los datos
- [X] T056 [P] [US4] Probar en `backend/tests/integration/test_proposals.py` precio o tipo de cambio faltante y antiguo, ventas deshabilitadas, desviación dentro de la tolerancia, mismo ETF en dos mercados, costo o tasa faltante, aportación insuficiente, límite mensual, todas o ninguna, petición repetida y aviso de aportación pendiente, que una propuesta de práctica no quita
- [X] T057 [P] [US4] Probar contra el contrato `/order-proposal` y `/order-proposals`, sin cruces entre dos espacios, en `backend/tests/contract/test_proposals_api.py`

### Implementación

- [X] T058 [P] [US4] Implementar aportación y rebalanceo como funciones puras en `backend/app/trading/allocation.py`, según research.md R8
- [X] T059 [US4] Implementar el cálculo y la preparación de propuestas en `backend/app/trading/proposals.py`, según data-model.md → `order_proposal.kind`, `order_proposal.mode`, `order_proposal.rules_id`, `order_proposal.account_id`, `order_proposal.amount`, `order_proposal.result` y `trading_request.proposal_id`
- [X] T060 [US4] Exponer las rutas de propuestas en `backend/app/trading/routes.py` y las aportaciones pendientes en `backend/app/trading/controls.py`
- [X] T061 [US4] Crear la propuesta con distribución actual y objetivo, órdenes, compras previstas, impuesto estimado y sobrante en `frontend/src/components/ProposalCard.vue` y `frontend/src/views/OrdersView.vue`
- [X] T062 [P] [US4] Avisar de una aportación pendiente y de órdenes que requieren confirmación en `frontend/src/views/PortfolioView.vue`
- [X] T063 [US4] Automatizar el recorrido 6 de quickstart.md en `frontend/tests/e2e/proposals.spec.ts`, con su usuario en `scripts/test.sh`

**Checkpoint**: las propuestas coinciden con el cálculo a mano y cada orden se aprueba por separado

---

## Phase 7: User Story 5 - Pedirle a Claude que prepare órdenes (Priority: P2)

**Goal**: Preparar órdenes desde Claude y aprobarlas en el dashboard

**Independent Test**: Claude prepara las mismas órdenes que el dashboard, y todo intento de aprobar o cambiar controles se rechaza y audita

### Pruebas primero

- [X] T064 [P] [US5] Ampliar `backend/tests/contract/test_api_tokens.py` y `backend/tests/contract/test_forbidden_surface.py`: tokens existentes en solo lectura, `can_prepare` limitado a dos escrituras y a su espacio, recorrido de todas las rutas registradas para rechazar y auditar las demás, y tope de 20 órdenes preparadas con tokens, que no impide preparar al usuario
- [X] T065 [P] [US5] Probar en `mcp/tests/test_trading_tools.py` las cinco herramientas, sus anotaciones, el modo obligatorio, los avisos de práctica, el motivo no confiable y el mensaje sin permiso, y ampliar `mcp/tests/test_trust_boundary.py` para que el cliente solo pueda escribir en dos rutas
- [X] T066 [P] [US5] Agregar preguntas de órdenes, límites y propuestas a `mcp/tests/reference_questions.yaml` y sus datos a `mcp/tests/test_reference_questions.py`, con un segundo espacio

### Implementación

- [X] T067 [US5] Permitir las lecturas y las dos escrituras a los tokens con permiso en `backend/app/identity/tokens.py` y `backend/app/identity/routes.py`, según research.md R11
- [X] T068 [US5] Agregar los dos `POST` permitidos y corregir el error que dice que el acceso es de solo lectura en `mcp/investment_mcp/client.py`
- [X] T069 [US5] Agregar las cinco herramientas y sus avisos, y actualizar las instrucciones y textos que dicen "solo lectura", en `mcp/investment_mcp/server.py`, `mcp/investment_mcp/envelope.py`, `mcp/investment_mcp/__init__.py`, `scripts/mcp.sh` y `scripts/mcp-token.sh`, según `contracts/mcp-tools.md`
- [X] T070 [US5] Permitir elegir ese permiso al crear un token, explicar qué autoriza y nombrar las acciones nuevas en la actividad en `frontend/src/views/SettingsView.vue`; ajustar `frontend/tests/e2e/tokens.spec.ts`

**Checkpoint**: Claude prepara y solo el usuario aprueba (SC-005)

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Cierre. Obligatorio antes de habilitar órdenes reales con datos reales

- [X] T071 [P] Activar el paro y anular el segundo factor en cada espacio al restaurar en `backend/app/backup.py`, y ampliar `backend/tests/integration/test_backup.py` con órdenes, aprobaciones, reglas y límites, una aprobación, un factor reemplazado y un código de recuperación usado que no reviven, la clave ausente del respaldo y un respaldo anterior a la migración 0007 (SC-009)
- [X] T072 [P] Agregar 500 órdenes a `backend/tests/seed_volume.py` y comprobar el límite de 3 segundos de lista y propuesta en `frontend/tests/e2e/performance.spec.ts` (SC-010)
- [X] T073 [P] Comprobar en `backend/tests/integration/test_deployment.py` que ningún módulo de órdenes haga conexiones de red y que no exista una ruta de envío (FR-024)
- [X] T074 [P] Actualizar `README.md` con segundo factor, recuperación, práctica, límites, paro, permiso de Claude, el límite de seguridad de research.md R3 y sin afirmar que Claude es solo de lectura
- [X] T075 Revisar la seguridad de identidad, tokens y aprobación en `backend/app/identity/` y `backend/app/trading/`, y corregir lo encontrado con su prueba
- [X] T076 Ejecutar `scripts/test.sh` completo y corregir lo que falle
- [ ] T077 Recorrer `specs/003-ordenes-etf/quickstart.md` con el usuario, con una app de autenticación real, y medir SC-001

**Checkpoint**: entrega utilizable con aprobación humana y sin envío automático

---

## Dependencies & Execution Order

```text
Setup → Foundational → US2 → US1 → US3 → US4 → US5 → Polish
```

- **T001 va antes que cualquier cambio de código**: fija las cifras contra las que se compara.
- **US2** necesita el segundo factor de Foundational.
- **US1** necesita los límites de US2. **US3** reutiliza el proceso de US1.
- **US4** necesita US3 para generar propuestas de práctica.
- **US5** necesita US4 para preparar propuestas; `prepare_order` solo necesita US3.
- `backend/app/trading/routes.py`, `backend/app/trading/orders.py` y `scripts/test.sh` se editan en varias fases, nunca en paralelo.
- Dentro de cada historia: pruebas, reglas, servicio, rutas y pantallas.

## Parallel Example

```text
Setup: T002 a T005
Foundational: T006 a T011; después T013 a T016
US2: T020 y T021; al final T026 y T027
US1: T030 a T034; después de T042, T043 y T044
US3: T048 y T049
US4: T055 a T057
US5: T064 a T066
Polish: T071 a T074
```

## Requirement Coverage

| Requisito | Tareas |
|---|---|
| FR-001 | T035, T037, T043 |
| FR-002 | T007, T015, T036, T043 |
| FR-003 | T007, T015, T031, T036 |
| FR-004 | T009, T032, T037, T059 |
| FR-005 | T008, T016, T038, T041 |
| FR-006 | T033, T039, T040, T047 |
| FR-007 | T038, T044 |
| FR-008 | T008, T016, T031, T037 |
| FR-009 | T031, T036, T038 |
| FR-010 | T010, T017 |
| FR-011 | T010, T011, T017 a T019, T026 |
| FR-012 | T021, T023, T032, T036 |
| FR-013 | T021, T023, T027 |
| FR-014 | T008, T021, T023, T031 |
| FR-015 | T024, T028, T060 |
| FR-016 | T055, T058, T059, T061 |
| FR-017 | T056, T059 |
| FR-018 | T041, T056, T061 |
| FR-019 | T064 a T070 |
| FR-020 | T064, T065, T067 |
| FR-021 | T013, T037, T041, T045, T065 |
| FR-022 | T048, T050, T051, T053 |
| FR-023 | T021, T051, T054 |
| FR-024 | T073 |
| FR-025 | T009, T010, T012, T017, T020, T021, T023, T024, T030, T031, T037, T038, T057, T071 |
| SC-001 | T077 |
| SC-002 | T007, T033, T055 |
| SC-003 | T031, T064 |
| SC-004 | T008, T031 |
| SC-005 | T009, T020, T030, T057, T064, T066 |
| SC-006, SC-007 | T032 |
| SC-008 | T048 |
| SC-009 | T071 |
| SC-010 | T072 |

## Implementation Strategy

1. **MVP**: Setup, Foundational, US2, US1 y US3. Detenerse y probar la práctica y una orden con datos ficticios.
2. **Reglas**: agregar US4.
3. **Claude**: agregar US5.
4. **Órdenes reales**: solo al terminar la Phase 8.

Cada fase termina con todas las pruebas en verde, incluidas las de 001 y 002.
