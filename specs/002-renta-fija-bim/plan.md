# Implementation Plan: Renta fija en BIM

**Branch**: `main` (sin rama propia, por decisión del usuario) | **Date**: 2026-12-23 | **Spec**: [spec.md](./spec.md)

## Summary

Registrar a mano los contratos PRLV y CEDE de BIM con sus pagos reales, conciliarlos, consultar vencimientos, intereses y retenciones, y verlos junto con Banamex en el dashboard y desde Claude. Se agrega un módulo de renta fija y un tipo de partida al libro contable. Lo esperado se calcula y nunca se guarda como hecho. La lectura de PDF se construye al final, cuando existan muestras.

## Technical Context

**Language/Version**: Python 3.14 en el backend, Python 3.11 o posterior en el MCP y TypeScript 6. Sin cambios

**Primary Dependencies**: las de 001. Ninguna nueva hasta la historia 5

**Storage**: PostgreSQL 18, con una migración nueva, y el volumen de evidencias

**Testing**: pytest con PostgreSQL real, Hypothesis, Vitest y Playwright

**Target Platform**: macOS con Docker; desplegable en Linux

**Project Type**: aplicación web con servidor MCP local

**Performance Goals**: el portafolio con 5,000 movimientos y 100 contratos se muestra en menos de 3 segundos (SC-010)

**Constraints**: decimales exactos, solo MXN, consulta sin internet, sin credenciales bancarias y cifras de Banamex sin cambios

**Scale/Scope**: unos 100 contratos y 120 pagos por contrato; dos pantallas nuevas, **Contratos** e **Intereses**, y cambios en cinco: captura, movimientos, conciliación, portafolio y catálogo

## Constitution Check

*Revisado antes de la investigación, después del diseño y tras `/speckit-analyze`, que detectó dos incumplimientos ya corregidos: importes sin moneda y aislamiento sin probar en las rutas nuevas. Resultado: aprobado, con una excepción en el Principio VI, aceptada por el usuario el 2026-12-23.*

| Principio | Cómo se cumple | Resultado |
|---|---|---|
| I. Libro único | Capital y pagos son movimientos con reversas; el capital vigente se calcula ([modelo](./data-model.md)) | Aprobado |
| II. Exactitud | `NUMERIC` y `Decimal`; moneda en cada importe; tasas de ISR con país, año y fuente; una tasa faltante se muestra ausente; todo lo fiscal se marca como estimado | Aprobado |
| III. Aislamiento | RLS y llaves compuestas en cada tabla privada, y pruebas con dos espacios en la base, en cada ruta nueva y en el MCP | Aprobado |
| IV. Autorización humana | No contrata, renueva ni cancela. Cada pago requiere confirmación | Aprobado |
| V. Accesos oficiales | Solo captura manual y documentos del usuario | Aprobado |
| VI. Conectores | Todo termina en borradores. El libro cambia una vez, por el tipo de producto | **Excepción aceptada** |
| VII. Lógica única y privacidad | Dashboard y MCP usan la misma API; contratos enmascarados; constancias excluidas del MCP | Aprobado |
| VIII. Pruebas y simplicidad | [Casos a mano](./quickstart.md) antes del código; sin servicios ni dependencias nuevas | Aprobado |
| Restricciones | Sin AGPL; respaldo ampliado y probado antes de usar datos reales | Aprobado |

## Project Structure

### Documentation (this feature)

```text
specs/002-renta-fija-bim/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.yaml         # fragmento que se combina con el de 001
│   ├── mcp-tools.md
│   └── connector.md
├── checklists/requirements.md
└── tasks.md             # creado por /speckit-tasks
```

### Source Code (repository root)

```text
backend/
├── app/
│   ├── fixed_income/            # nuevo
│   │   ├── models.py            # contratos, condiciones, tasas y constancias
│   │   ├── schemas.py
│   │   ├── schedule.py          # fechas, interés y retención: funciones puras
│   │   ├── principal.py         # capital por contrato y fecha: función pura
│   │   ├── contracts.py         # borradores de contrato y consulta
│   │   ├── calendar.py
│   │   ├── interest.py          # resumen por año y exportación
│   │   ├── certificates.py      # constancias y su comparación
│   │   ├── rates.py
│   │   └── routes.py
│   ├── ledger/                  # partida CONTRACT, tres tipos y borradores por lote
│   ├── reconciliation/          # capital por contrato
│   ├── portfolio/               # renta fija en el total
│   └── identity/tokens.py       # tres rutas más de lectura
├── migrations/versions/0006_fixed_income.py
└── tests/{unit,integration,contract}/
frontend/
├── src/views/                   # nuevas: ContractsView, InterestView
├── src/components/              # nuevos: ContractForm, PaymentTable
└── tests/{unit,e2e}/
mcp/investment_mcp/server.py     # tres herramientas más
```

**Structure Decision**: se conserva el monolito modular. `fixed_income` contiene las reglas del producto y no menciona a BIM: sirve para cualquier banco. `ledger` sigue siendo el único que escribe movimientos.

## Orden de construcción

1. **Base**: contrato combinado, migración, institución BIM, partida `CONTRACT` y cálculo puro. Las pruebas de 001 deben seguir pasando sin modificar sus cifras.
2. **Registro** (historia 1): borradores por lote, condiciones, pagos y pantalla **Contratos**.
3. **Conciliación** (historia 2).
4. **Consulta** (historia 3): portafolio, calendario, intereses y constancias.
5. **Claude** (historia 4).
6. **Cierre**: respaldo y restauración con contratos, rendimiento y documentos. **Obligatorio antes de capturar datos reales de BIM.**
7. **PDF** (historia 5): cuando existan muestras. No bloquea la entrega.

## Riesgos

| Riesgo | Mitigación |
|---|---|
| BIM cuenta los días de otra forma | Bases configurables por contrato y diferencia visible en cada pago. Se confirma con un documento real |
| Cambiar el libro altera cifras de Banamex | Las pruebas de 001 corren sin cambios y se compara el portafolio antes y después (SC-007) |
| Un estimado se confirma como pago real | Cada fila se marca de forma explícita y la vista previa separa estimado y registrado |
| Capturar todo el historial es tedioso | Contrato y pagos en una sola captura prellenada; corte inicial cuando falten documentos |
| La cuenta de BIM paga intereses propios | No está contemplado. La constancia mostraría la diferencia. Se confirma con el usuario |
| Las muestras de PDF no llegan | Las historias 1 a 4 son una entrega completa |

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principio VI: el libro contable cambia al agregar BIM | El libro solo conoce títulos y efectivo. Un depósito a plazo es otro tipo de activo, no otra institución. El cambio es genérico y se hace una sola vez | Guardar los pagos fuera del libro incumple el Principio I. Simular un ETF con precio 1 exige mercado y ticker ficticios y mezcla el capital con el costo de los ETF |
