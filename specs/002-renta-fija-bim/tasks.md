# Tasks: Renta fija en BIM

**Input**: Design documents from `/specs/002-renta-fija-bim/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Obligatorias y previas a la implementación en libro, intereses, retenciones, conciliación y aislamiento, por el Principio VIII de la constitución.

**Organization**: Tareas agrupadas por historia de usuario. Las referencias `data-model.md → entidad.campo` señalan la definición canónica de cada restricción en el [modelo de esta entrega](./data-model.md).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: puede ejecutarse en paralelo con otras tareas [P] contiguas: archivos distintos y sin dependencias pendientes
- **[Story]**: historia a la que pertenece (US1 a US5)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Fijar las cifras actuales de Banamex y combinar los contratos de la API antes de tocar el código

- [X] T001 Guardar las respuestas de portafolio, movimientos, dividendos y conciliación del caso de referencia de 001, producidas por el código actual, en `backend/tests/fixtures/banamex_before.json`, y compararlas en `backend/tests/integration/test_banamex_unchanged.py` ignorando identificadores, horas y campos nuevos (SC-007)
- [X] T002 [P] Combinar los `api.yaml` de 001 y 002 en `backend/tests/contract_schema.py`, con pruebas de unión, listas y choque de valores en `backend/tests/unit/test_contract_merge.py`, según research.md R10
- [X] T003 [P] Crear ayudantes para depósitos, contratos y pagos del caso de quickstart.md en `backend/tests/contracts_api.py`

**Checkpoint**: todas las pruebas de 001 pasan contra el contrato combinado

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Partida de contrato en el libro, tablas y cálculo puro

**⚠️ CRITICAL**: Ninguna historia comienza antes de terminar esta fase

### Pruebas primero

- [X] T004 [P] Probar fechas propuestas, interés, retención, devengado y redondeo con todos los casos de quickstart.md, incluidos cruce de año, tasa faltante, devolución parcial, corte a mitad de un periodo y meses cortos, en `backend/tests/unit/test_schedule.py`
- [X] T005 [P] Probar el capital por contrato y fecha: contratación, corte, devolución parcial y total, reversa y exceso rechazado, con casos de Hypothesis, en `backend/tests/unit/test_principal.py`
- [X] T006 [P] Probar las partidas de `PLACEMENT`, `INTEREST`, `REDEMPTION` y `OPENING` con contrato, sus campos obligatorios y sus reversas en `backend/tests/unit/test_contract_legs.py`
- [X] T007 [P] Ampliar `backend/tests/integration/test_isolation.py` y `backend/tests/integration/test_ledger_immutable.py` con las tablas nuevas, dos espacios y un contrato de otra cuenta

- [X] T008 [P] Probar la selección de tasas de ISR por país fiscal, año, prioridad del espacio, corrección y año faltante en `backend/tests/integration/test_withholding_rates.py`

### Implementación

- [X] T009 Crear la migración con `BIM`, las cinco tablas nuevas, columnas, restricciones, RLS, permisos y las tasas de 2026 y 2027 con su fuente en `backend/migrations/versions/0006_fixed_income.py`, según data-model.md → `withholding_rate.workspace_id`, `withholding_rate.country`, `withholding_rate.year`, `withholding_rate.rate`, `withholding_rate.source`, `transaction_leg.kind`, `transaction_draft.contract_id` y `reconciliation_item.kind`
- [X] T010 [P] Crear los modelos de contrato en `backend/app/fixed_income/models.py`, según data-model.md → `contract.account_id`, `contract.product`, `contract.currency`, `contract_terms.contract_id`, `contract_terms.alias`, `contract_terms.last4`, `contract_terms.annual_rate`, `contract_terms.start_date`, `contract_terms.payment_dates`, `contract_terms.interest_basis`, `contract_terms.withholding_basis` y `contract_terms.reason`
- [X] T011 [P] Implementar fechas propuestas y estimaciones como funciones puras en `backend/app/fixed_income/schedule.py`, según research.md R3 y R4
- [X] T012 [P] Implementar el capital por contrato y fecha como función pura en `backend/app/fixed_income/principal.py`, según los invariantes 1, 2 y 4 de data-model.md
- [X] T013 Agregar `contract_id` y `scheduled_date` a `backend/app/ledger/entries.py`, `backend/app/ledger/models.py`, `backend/app/ledger/queries.py` y `backend/app/ledger/schemas.py`, según data-model.md → `transaction.contract_id` y `transaction.scheduled_date`
- [X] T014 Agregar los tres tipos, el corte con contrato y la conservación del contrato en las reversas a `backend/app/ledger/legs.py`, según las tablas de tipos y captura y los invariantes 6 y 7 de data-model.md
- [X] T015 Implementar la selección y captura de tasas de retención, con el país fiscal del espacio, en `backend/app/fixed_income/rates.py`, según data-model.md → `withholding_rate.recorded_at`

**Checkpoint**: el cálculo coincide con quickstart.md, el libro acepta contratos y T001 sigue pasando

---

## Phase 3: User Story 1 - Registrar mis contratos y lo que pagaron (Priority: P1) 🎯 MVP

**Goal**: Capturar contratos PRLV y CEDE con sus pagos reales, incluso años completos, y corregirlos

**Independent Test**: el caso de referencia de quickstart.md da los mismos importes, efectivo y capital vigente en cada fecha

### Pruebas primero

- [X] T016 [P] [US1] Probar contra el contrato `/contracts`, `/contract-schedule`, `/contract-drafts`, su confirmación y `/contracts/{id}/terms-drafts`, y que nada cruce entre dos espacios en ninguna de ellas, en `backend/tests/contract/test_contracts_api.py`
- [X] T017 [P] [US1] Probar en `backend/tests/integration/test_contract_drafts.py` el caso de referencia, todo o nada, confirmación repetida, duplicados de contrato y pago, efectivo insuficiente, corte inicial y fechas futuras
- [X] T018 [P] [US1] Probar en `backend/tests/integration/test_contract_corrections.py` la corrección de pagos y contratación, el cambio de tasa sin tocar pagos, la fecha programada en uso, el cambio de inicio, la corrección del nombre y el contrato revertido por completo, que libera su nombre
- [X] T019 [P] [US1] Probar en `frontend/tests/unit/contracts.test.ts` que un pago estimado no se envía si no está marcado y que un importe editado se conserva al recalcular

### Implementación

- [X] T020 [US1] Definir esquemas de contrato, condiciones, pagos y calendario en `backend/app/fixed_income/schemas.py`, según `contracts/api.yaml`
- [X] T021 [US1] Extender `backend/app/ledger/drafts.py` para preparar y confirmar varios movimientos en una transacción, validar el capital, mostrar su efecto como `effect.contracts` de `contracts/api.yaml` y avisar duplicados, según research.md R6 y los invariantes 3, 5 y 8 de data-model.md
- [X] T022 [US1] Implementar borradores de contrato y de condiciones en `backend/app/fixed_income/contracts.py`, según data-model.md → `contract_terms.recorded_by` y `contract_terms.recorded_at`, con auditoría y evidencias enlazadas a cada movimiento
- [X] T023 [US1] Implementar en `backend/app/fixed_income/contracts.py` la consulta con estado del contrato y de cada fecha, incluidas las canceladas y el vencimiento con capital pendiente, estimados, pagos, diferencias y devengado, según los valores calculados de data-model.md
- [X] T024 [US1] Validar en `backend/app/ledger/corrections.py` que corregir un `PLACEMENT` conserve su fecha y que ninguna reversa deje pagos sin contrato vigente
- [X] T025 [US1] Exponer las rutas de contratos en `backend/app/fixed_income/routes.py` y registrarlas en `backend/app/main.py`; agregar el filtro `contract_id` en `backend/app/ledger/routes.py` y `backend/app/ledger/export.py`
- [X] T026 [P] [US1] Permitir elegir institución al crear una cuenta en `frontend/src/views/CatalogView.vue`
- [X] T027 [P] [US1] Mostrar `effect.contracts` en la vista previa de `frontend/src/components/DraftPreview.vue` y los tipos nuevos en `frontend/src/ledger.ts`
- [X] T028 [P] [US1] Crear la tabla de pagos prellenada, con casilla de pagado por fila y diferencia contra lo estimado, en `frontend/src/components/PaymentTable.vue` y `frontend/src/contracts.ts`
- [X] T029 [US1] Crear el formulario de contrato, con corte inicial y evidencias, en `frontend/src/components/ContractForm.vue`
- [X] T030 [US1] Crear la pantalla **Contratos** con lista, detalle, registro de un pago y corrección de condiciones en `frontend/src/views/ContractsView.vue`, `frontend/src/router.ts` y `frontend/src/App.vue`
- [X] T031 [US1] Mostrar movimientos de contrato en `frontend/src/views/TransactionsView.vue` y corregirlos en `frontend/src/views/CaptureView.vue`, que solo ofrece los tipos de contrato al corregir uno; probar la conversión en `frontend/tests/unit/ledger.test.ts`
- [X] T032 [US1] Automatizar el recorrido 1 de quickstart.md en `frontend/tests/e2e/contracts.spec.ts`, con su usuario en `scripts/test.sh`

**Checkpoint**: se registra un PRLV vencido y un CEDE con pagos, y las cifras coinciden con el cálculo a mano

---

## Phase 4: User Story 2 - Conciliar contra el estado de cuenta (Priority: P1)

**Goal**: Comparar el capital de cada contrato y el efectivo con el estado de cuenta de BIM

**Independent Test**: sin el interés de marzo aparece una diferencia de 757.15; al registrarlo, la cuenta cuadra

### Pruebas primero

- [X] T033 [P] [US2] Ampliar `backend/tests/unit/test_reconciliation.py` con capital por contrato, contrato no capturado, contrato desconocido y tolerancia
- [X] T034 [P] [US2] Ampliar `backend/tests/contract/test_reconciliation_api.py` y `backend/tests/integration/test_reconciliation_states.py` con contratos, pago atrasado que pasa a revisión, recálculo y un contrato de otro espacio

### Implementación

- [X] T035 [US2] Agregar contratos a la comparación pura en `backend/app/reconciliation/compare.py`, según la tabla de conciliación de data-model.md
- [X] T036 [US2] Guardar y presentar contratos en `backend/app/reconciliation/models.py`, `backend/app/reconciliation/schemas.py` y `backend/app/reconciliation/service.py`, según data-model.md → `reconciliation_item.contract_id` y `reconciliation_item.reference`
- [X] T037 [US2] Capturar el capital por contrato y contratos no registrados, sin mostrar lo calculado, en `frontend/src/views/ReconciliationView.vue`, con enlaces para registrar lo que falta y el nombre de la institución de la cuenta en lugar de Bancanet; ajustar `frontend/tests/e2e/reconcile.spec.ts`
- [X] T038 [US2] Automatizar el recorrido 2 de quickstart.md en `frontend/tests/e2e/contracts-reconcile.spec.ts`, con su usuario en `scripts/test.sh`

**Checkpoint**: toda omisión introducida se detecta con su importe exacto (SC-004)

---

## Phase 5: User Story 3 - Consultar vencimientos, intereses y retenciones (Priority: P2)

**Goal**: Ver calendario, históricos, comparación fiscal y portafolio consolidado

**Independent Test**: el portafolio da 254,737.09 al 2026-04-16, el resumen de 2026 da 5,227.78 bruto y 490.69 retenido, y la constancia de prueba difiere en 9.31

### Pruebas primero

- [X] T039 [P] [US3] Probar contra el contrato `/payment-calendar`, `/interest`, `/interest/export`, `/tax-certificates` y `/withholding-rates`, con moneda en cada respuesta con importes y sin cruces entre dos espacios, en `backend/tests/contract/test_fixed_income_api.py`
- [X] T040 [P] [US3] Probar en `backend/tests/integration/test_fixed_income_queries.py` totales por año y contrato, vencidos fuera del periodo, fechas canceladas, vencimiento con solo interés, tasa faltante, historial incompleto y constancia corregida
- [X] T041 [P] [US3] Ampliar `backend/tests/contract/test_portfolio_api.py` con Banamex y BIM juntos, devengado fuera del total, contrato vencido y filtro por mercado

### Implementación

- [X] T042 [P] [US3] Implementar el calendario, con lo vencido siempre aparte, y sus totales en `backend/app/fixed_income/calendar.py`
- [X] T043 [P] [US3] Implementar el resumen por año y contrato y su exportación a CSV en `backend/app/fixed_income/interest.py`, con la neutralización de fórmulas de `backend/app/ledger/export.py`
- [X] T044 [P] [US3] Implementar las constancias y su comparación en `backend/app/fixed_income/certificates.py`, según data-model.md → `tax_certificate.account_id`, `tax_certificate.year`, `tax_certificate.currency`, `tax_certificate.nominal_interest`, `tax_certificate.withholding`, `tax_certificate.evidence_id`, `tax_certificate.recorded_by` y `tax_certificate.recorded_at`
- [X] T045 [P] [US3] Agregar renta fija, subtotales y contratos a `backend/app/portfolio/service.py` y `backend/app/portfolio/schemas.py`, según research.md R7
- [X] T046 [US3] Exponer calendario, intereses, constancias y tasas en `backend/app/fixed_income/routes.py`
- [X] T047 [P] [US3] Crear la pantalla **Intereses** con calendario, resumen por año, exportación, constancias y tasas de ISR en `frontend/src/views/InterestView.vue`, `frontend/src/router.ts` y `frontend/src/App.vue`
- [X] T048 [P] [US3] Mostrar ETF, renta fija y efectivo por separado, el devengado estimado, los avisos de vencidos y textos de conciliación sin Bancanet en `frontend/src/views/PortfolioView.vue`
- [X] T049 [US3] Automatizar el recorrido 3 de quickstart.md en `frontend/tests/e2e/interest.spec.ts`, con su usuario en `scripts/test.sh`

**Checkpoint**: el dashboard responde qué vence, cuánto se cobró y cuánto se retuvo, y T001 sigue pasando

---

## Phase 6: User Story 4 - Preguntarle a Claude por BIM (Priority: P2)

**Goal**: Consultar contratos, calendario e intereses en solo lectura, con las cifras del dashboard

**Independent Test**: diez preguntas coinciden con la API y todo intento de escritura se rechaza y audita

### Pruebas primero

- [X] T050 [P] [US4] Ampliar `backend/tests/contract/test_api_tokens.py` y `backend/tests/contract/test_forbidden_surface.py`: tres lecturas nuevas permitidas, cada token limitado a su espacio y todo lo demás rechazado y auditado
- [X] T051 [P] [US4] Probar las tres herramientas, sus avisos y el alias no confiable en `mcp/tests/test_fixed_income_tools.py`, y actualizar los textos esperados en `mcp/tests/test_tools.py`
- [X] T052 [P] [US4] Agregar diez preguntas de renta fija a `mcp/tests/reference_questions.yaml` y sus datos a `mcp/tests/test_reference_questions.py`, con un segundo espacio cuyo token no reciba ningún contrato del primero

### Implementación

- [X] T053 [P] [US4] Permitir `/contracts`, `/payment-calendar` e `/interest` a los tokens en `backend/app/identity/tokens.py`
- [X] T054 [US4] Agregar `list_contracts`, `get_payment_calendar`, `get_interest` y el filtro `contract_id` en `mcp/investment_mcp/server.py`, según `contracts/mcp-tools.md`
- [X] T055 [US4] Agregar los avisos de vencidos, historial incompleto y tasas faltantes, y hacer que los de conciliación y filtro por mercado sirvan para cualquier institución, en `mcp/investment_mcp/envelope.py` y `mcp/investment_mcp/server.py`

**Checkpoint**: Claude y el dashboard dan las mismas cifras de BIM

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Cierre de las historias 1 a 4. Obligatorio antes de capturar datos reales de BIM

- [X] T056 [P] Ampliar `backend/tests/integration/test_backup.py` con contratos, condiciones, constancias y tasas, y con un respaldo creado antes de la migración 0006 (SC-008)
- [X] T057 [P] Agregar 100 contratos con pagos a `backend/tests/seed_volume.py` sin pasar de 5,000 movimientos, y comprobar el límite de 3 segundos en `frontend/tests/e2e/performance.spec.ts` (SC-010)
- [X] T058 [P] Documentar la fuente, vigencia y límites de las tasas de ISR en `docs/data-sources.md`, y exigirlo en `backend/tests/unit/test_data_sources.py`
- [X] T059 [P] Actualizar `README.md` con el uso de contratos, conciliación, intereses y constancias
- [X] T060 Ejecutar `scripts/test.sh` completo y corregir lo que falle
- [ ] T061 Ejecutar los recorridos 1 a 4 de `specs/002-renta-fija-bim/quickstart.md`, medir SC-001 y SC-002 con el usuario, y confirmar con un documento real las bases de días, la retención entre años y si la cuenta de efectivo paga intereses

**Checkpoint**: entrega utilizable sin lectura de PDF

---

## Phase 8: User Story 5 - Leer los PDF de BIM (Priority: P3)

**Goal**: Convertir estados de cuenta y contratos en registros propuestos

**Independent Test**: cada dato leído de las muestras es correcto o aparece como pendiente

**⛔ BLOQUEADA**: no comienza sin las muestras anonimizadas de `contracts/connector.md`

- [ ] T062 [US5] Recibir las muestras, comprobar que no contengan datos personales, guardarlas en `backend/tests/fixtures/bim/` y completar en `specs/002-renta-fija-bim/research.md` R11 el formato y la biblioteca elegida
- [ ] T063 [US5] Definir las rutas de importación en `specs/002-renta-fija-bim/contracts/api.yaml` y revisar estas tareas según el formato real
- [ ] T064 [P] [US5] Probar cada muestra, datos ilegibles, totales que no cuadran, formato desconocido, archivo repetido y texto con instrucciones en `backend/tests/unit/test_bim_pdf.py`
- [ ] T065 [P] [US5] Probar la importación hasta el borrador, su aislamiento y los límites del proceso en `backend/tests/integration/test_document_import.py`
- [ ] T066 [US5] Crear `document_import` y ampliar el origen de los movimientos en `backend/migrations/versions/`, con el número siguiente a la última migración
- [ ] T067 [US5] Implementar el lector en un proceso aparte, sin red y con límites, en `backend/app/connectors/bim_pdf.py`
- [ ] T068 [US5] Implementar el servicio y las rutas de importación en `backend/app/connectors/service.py` y `backend/app/connectors/routes.py`
- [ ] T069 [US5] Crear la revisión de registros propuestos en `frontend/src/views/ImportView.vue`, con su recorrido en `frontend/tests/e2e/import.spec.ts`

**Checkpoint**: ningún dato leído es incorrecto sin aviso (SC-009)

---

## Dependencies & Execution Order

```text
Setup → Foundational → US1 ─┬─→ US2 ─┐
                            └─→ US3 ─┴─→ US4 → Polish
                                                 └─→ US5 (cuando haya muestras)
```

- **T001 va antes que cualquier cambio de código**: fija las cifras contra las que se compara SC-007.
- **US1** es la base de las demás.
- **US2 y US3** se pueden desarrollar por separado después de US1. T038 y T049 no deben coincidir, porque ambas editan `scripts/test.sh`.
- **US4** necesita US2 y US3 para cubrir las diez preguntas.
- **US5** solo necesita US1 y las muestras.
- Dentro de cada historia: pruebas, reglas, servicio, rutas y pantallas.

## Parallel Example

```text
Foundational: T004 a T008; después T010 a T012
US1: T016 a T019; al final T026 a T028
US2: T033 y T034
US3: T039 a T041; después T042 a T045; al final T047 y T048
US4: T050 a T052
Polish: T056 a T059
```

## Requirement Coverage

| Requisito | Tareas |
|---|---|
| FR-001 | T009, T026 |
| FR-002 | T010, T020, T022, T029 |
| FR-003 | T006, T013, T014, T021 |
| FR-004 | T004, T011, T025, T028 |
| FR-005 | T019, T028 |
| FR-006 | T023, T028 |
| FR-007 | T017, T021, T022 |
| FR-008 | T007, T018, T021, T024 |
| FR-009 | T014, T017, T023, T029 |
| FR-010 | T022, T029, T037, T044 |
| FR-011 | T004, T011, T023 |
| FR-012 | T008, T009, T015, T040, T058 |
| FR-013 | T023, T041, T045, T048 |
| FR-014 | T033 a T038 |
| FR-015 | T042, T047, T048 |
| FR-016 | T043, T047 |
| FR-017 | T044, T047 |
| FR-018 | T041, T045, T048 |
| FR-019 | T050 a T055 |
| FR-020 | T007, T009, T016, T022, T034, T039, T050, T056 |
| FR-021 | T050 |
| FR-022 | T067 a T069 |
| FR-023 | T064, T067, T068 |
| SC-001, SC-002 | T061 |
| SC-003 | T004, T017, T040 |
| SC-004 | T033, T034, T038 |
| SC-005 | T052 |
| SC-006 | T007, T016, T034, T039, T050, T052 |
| SC-007 | T001, T060 |
| SC-008 | T056 |
| SC-009 | T064 |
| SC-010 | T057 |

## Implementation Strategy

1. **MVP**: Setup, Foundational y US1. Detenerse y probar el registro con datos ficticios.
2. **Confianza**: agregar US2 y verificar que detecta una omisión.
3. **Utilidad**: agregar US3 y después US4.
4. **Datos reales de BIM**: solo al terminar la Phase 7.
5. **PDF**: cuando lleguen las muestras.

Cada fase termina con todas las pruebas en verde, incluidas las de 001.
