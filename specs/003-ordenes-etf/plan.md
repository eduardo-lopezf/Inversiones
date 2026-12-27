# Implementation Plan: Órdenes supervisadas de ETF

**Branch**: `main` (sin rama propia, por decisión del usuario) | **Date**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

## Summary

Preparar órdenes de ETF a mano, con reglas o mediante Claude; aprobarlas una por una en el dashboard con un código de 6 dígitos; capturarlas en Bancanet y registrar lo ejecutado en el libro existente. Se agrega un módulo de órdenes que nunca escribe movimientos, un segundo factor y un modo de práctica obligatorio. No se construye el envío a Banamex.

## Technical Context

**Language/Version**: Python 3.14 en el backend, Python 3.11 o posterior en el MCP y TypeScript 6. Sin cambios

**Primary Dependencies**: las existentes y `segno`, para el código QR ([R4](./research.md))

**Storage**: PostgreSQL 18, con una migración nueva, y una llave maestra más en el Keychain

**Testing**: pytest con PostgreSQL real, Hypothesis, Vitest y Playwright

**Target Platform**: macOS con Docker; desplegable en Linux

**Project Type**: aplicación web con servidor MCP local

**Performance Goals**: la lista de órdenes y una propuesta aparecen en menos de 3 segundos con 5,000 movimientos y 500 órdenes (SC-010)

**Constraints**: decimales exactos, sin envío a Banamex, sin credenciales bancarias, aprobación solo desde la Mac y cifras actuales sin cambios

**Scale/Scope**: unas 500 órdenes; dos pantallas nuevas, **Órdenes** y **Reglas y límites**, y cambios en captura, configuración y portafolio

## Constitution Check

*Revisado antes de la investigación, después del diseño y tras `/speckit-analyze`, que detectó dos incumplimientos ya corregidos: la tasa de impuesto por venta sin país y la auditoría de la autorización sin tareas. Resultado: aprobado, sin excepciones.*

| Principio | Cómo se cumple | Resultado |
|---|---|---|
| I. Libro único | Las órdenes no son movimientos. Lo ejecutado entra por el borrador de siempre y se suma desde el libro ([R1](./research.md)) | Aprobado |
| II. Exactitud | `NUMERIC` y `Decimal`; tipo de cambio con fecha y fuente en cada orden en USD; sin precio no hay propuesta; impuesto con tasa, país, vigencia y fuente, o faltante | Aprobado |
| III. Aislamiento | RLS y llaves compuestas en cada tabla nueva; pruebas con dos espacios en la base, en cada ruta y en el MCP | Aprobado |
| IV. Autorización humana | Aprobación individual con sesión y código, ligada a los términos exactos; Claude solo prepara; cada paso y cada rechazo se audita; límites, idempotencia y paro general | Aprobado |
| V. Accesos oficiales | No existe código de envío ni credenciales bancarias ([R13](./research.md)) | Aprobado |
| VI. Conectores | Sin conectores nuevos. El libro solo gana una referencia opcional a la orden, sin reglas por institución | Aprobado |
| VII. Lógica única y privacidad | Dashboard y MCP usan las mismas rutas; los tokens actuales siguen en solo lectura; el segundo factor nunca llega a Claude | Aprobado |
| VIII. Pruebas y simplicidad | [Casos a mano](./quickstart.md) antes del código; práctica obligatoria; una dependencia, justificada en [R4](./research.md) | Aprobado |
| Restricciones | Sin AGPL; respaldo ampliado; al restaurar hay paro y se anula el segundo factor ([R12](./research.md)) | Aprobado |

## Project Structure

### Documentation (this feature)

```text
specs/003-ordenes-etf/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.yaml         # fragmento que se combina con los de 001 y 002
│   └── mcp-tools.md
├── checklists/requirements.md
└── tasks.md             # lo creará /speckit-tasks
```

### Source Code (repository root)

```text
backend/
├── app/
│   ├── trading/                 # nuevo
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── costs.py             # importe, comisión, IVA y apartado: funciones puras
│   │   ├── status.py            # estado de una orden: función pura
│   │   ├── checks.py            # validaciones al preparar y aprobar
│   │   ├── controls.py          # límites, comisiones, tasas y paro
│   │   ├── rules.py
│   │   ├── allocation.py        # aportación y rebalanceo: función pura
│   │   ├── proposals.py
│   │   ├── practice.py
│   │   ├── orders.py            # preparar, aprobar, capturar y cerrar
│   │   └── routes.py
│   ├── identity/
│   │   ├── totp.py              # función pura
│   │   ├── second_factor.py
│   │   ├── tokens.py            # permiso para preparar
│   │   └── cli.py               # reinicio local del segundo factor
│   ├── ledger/                  # order_id en movimientos y borradores
│   └── backup.py                # paro al restaurar
├── migrations/versions/0007_trading.py
└── tests/{unit,integration,contract}/
frontend/
├── src/views/                   # nuevas: OrdersView, RulesView
├── src/components/              # nuevos: OrderForm, OrderCard, ApproveDialog, SecondFactorCard, LimitsCard
└── tests/{unit,e2e}/
mcp/investment_mcp/              # cinco herramientas; el cliente aprende dos POST
scripts/                         # llave maestra en setup.sh, up.sh y lib.sh
```

**Structure Decision**: se conserva el monolito modular. `trading` lee el libro y el mercado, y ninguno de ellos depende de `trading`, salvo la validación de `order_id` al registrar una ejecución.

## Orden de construcción

1. **Base**: migración, contrato combinado, costos, estados y segundo factor. Las cifras de 001 y 002 no deben cambiar.
2. **Límites** (historia 2) y paro general. Van primero porque toda orden depende de ellos.
3. **Órdenes y práctica** (historias 1 y 3), con la pantalla **Órdenes**. Aquí se puede probar el recorrido completo.
4. **Reglas** (historia 4).
5. **Claude** (historia 5).
6. **Cierre**: respaldo, rendimiento, revisión de seguridad y documentos. **Obligatorio antes de habilitar órdenes reales.**

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Un programa con control total de la Mac obtiene la clave del segundo factor | La aplicación no envía órdenes: capturarlas en Bancanet requiere al usuario. Antes de cualquier envío, la verificación debe salir de la Mac ([R3](./research.md)) |
| El usuario captura en Bancanet algo distinto a lo aprobado | Datos listos para copiar, desviaciones visibles y conciliación existente |
| Se olvida registrar una ejecución | La orden sigue apartando fondos y pide confirmación al vencer; la conciliación muestra la diferencia |
| Precios manuales desactualizados | Antigüedad máxima obligatoria al proponer y aprobar |
| Una orden de práctica se confunde con una real | Modo inmutable, obligatorio y visible en pantalla y en Claude; tablas separadas |
| Claude prepara órdenes por una instrucción oculta en un texto | Solo prepara, con tope de 20, límites vigentes, origen visible y aprobación humana |
| Se pierde el teléfono | Códigos de recuperación y reinicio local que activa el paro |

## Complexity Tracking

Sin incumplimientos que justificar.
