# Data Model: Renta fija en BIM

Extiende el [modelo de 001](../001-portafolio-etf-banamex/data-model.md) y conserva sus convenciones. **P** indica tabla privada con `workspace_id` y Row-Level Security.

## Relaciones

```text
account ─┬─ contract ─┬─ contract_terms
         │            └─ transaction ── transaction_leg (CONTRACT, CASH)
         ├─ reconciliation ── reconciliation_item ── contract
         └─ tax_certificate ── evidence
withholding_rate
```

## Catálogo

- `institution`: se agrega `BIM`, compartida, país `MX`.
- `withholding_rate`: `workspace_id` nulo o propio, `country`, `year`, `rate`, `source`, `recorded_at`.
  - Se elige por año y por el país fiscal del espacio, `workspace.tax_country`. Una tasa capturada toma ese mismo país.
  - `rate` es la fracción anual del capital, de 0 a 1: `0.0090` para 0.90 %.
  - Solo inserción. Vale la del espacio sobre la compartida y, entre iguales, la de mayor `recorded_at`.
  - Datos iniciales: 2026 y 2027 ([R5](./research.md)).

## Contratos (P, solo inserción)

### `contract`

| Campo | Regla |
|---|---|
| `account_id` | Llave foránea compuesta con `workspace_id` |
| `product` | `PRLV` o `CEDE` |
| `currency` | Solo `MXN` |

Si el producto está mal, se revierten sus movimientos y se captura otro contrato.

### `contract_terms`

Una fila por versión. Vale la de mayor `recorded_at`.

| Campo | Regla |
|---|---|
| `contract_id` | Llave foránea compuesta con `workspace_id` |
| `alias` | De 1 a 60 caracteres. Único entre las condiciones vigentes de los contratos de la cuenta que no estén en `void`; se valida con la cuenta bloqueada |
| `last4` | Últimos 4 caracteres del número, opcional. Nunca el número completo |
| `annual_rate` | Fracción mayor que 0 y hasta 1: `0.10` para 10 % |
| `start_date` | Inicio del contrato |
| `payment_dates` | De 1 a 120 fechas en orden, sin repetir y posteriores al inicio. La última es el vencimiento. Un PRLV tiene exactamente una |
| `interest_basis` | 360 o 365. Propuesta: 360 |
| `withholding_basis` | 360 o 365. Propuesta: 365 |
| `reason` | Obligatorio desde la segunda versión |
| `recorded_by`, `recorded_at` | Autor y momento |

El vencimiento no se guarda por separado: es la última fecha.

## Cambios en el libro contable

### `transaction`

| Campo nuevo | Regla |
|---|---|
| `contract_id` | Llave foránea con cuenta y espacio: un contrato y sus movimientos siempre comparten cuenta. Obligatorio en `PLACEMENT`, `INTEREST` y `REDEMPTION`; opcional en `OPENING`; en `REVERSAL`, el del original; nulo en los demás |
| `scheduled_date` | Fecha programada que cubre el pago. Solo en `INTEREST`, `REDEMPTION` y sus reversas. Nula si el pago no estaba programado |

### `transaction_leg`

`kind` admite `CONTRACT`, con `currency` y `amount` obligatorios y sin campos de títulos. Positivo aumenta el capital y negativo lo reduce. Usa las categorías existentes.

### Tipos

| Tipo | Contrato | Efectivo |
|---|---|---|
| `PLACEMENT` | `+principal` | `−principal` |
| `INTEREST` | | `+income`, `−withholding` |
| `REDEMPTION` | `−principal` | `+principal`, `+income` opcional, `−withholding` opcional |
| `OPENING` con contrato | `+opening` | |

El pago final de un PRLV o CEDE es un solo `REDEMPTION` con capital, interés y retención. Una devolución parcial usa el mismo tipo.

### Captura

| Tipo | Obligatorios | Opcionales |
|---|---|---|
| `PLACEMENT` | `contract_id`, `principal` | |
| `INTEREST` | `contract_id`, `interest` | `withholding`, `scheduled_date` |
| `REDEMPTION` | `contract_id`, `principal` | `interest`, `withholding`, `scheduled_date` |
| `OPENING` con contrato | `contract_id`, `principal` | |

Además de cuenta, tipo y fecha; nota y evidencias son opcionales, y cualquier otro campo se rechaza. `principal` e `interest` son mayores que 0 y `withholding` no es negativa. La moneda sale del contrato y la liquidación es la fecha de operación. `PLACEMENT` y `OPENING` con contrato solo se capturan al crear el contrato o al corregirlos.

### Invariantes

Se conservan los de 001 y se agregan:

1. El capital de un contrato nunca es negativo en ninguna fecha.
2. Un contrato tiene un solo `PLACEMENT` u `OPENING` vigente, nunca ambos.
3. `PLACEMENT.trade_date` es igual a `start_date`. En un `OPENING`, la fecha de corte es posterior al inicio.
4. Un interés o devolución no puede ser anterior a la contratación o corte de su contrato.
5. `scheduled_date` debe existir en las condiciones vigentes y ser posterior al corte, si lo hay.
6. La retención no puede superar el interés bruto más el capital devuelto en ese movimiento.
7. Todo `INTEREST` y `REDEMPTION` usa la moneda del contrato.
8. El efectivo insuficiente genera una advertencia, no un rechazo.

### Cambiar condiciones

- Agrega una versión después de vista previa y confirmación. No modifica movimientos.
- Si quita una fecha que ya tiene un pago, se rechaza e indica cuál corregir primero.
- Si cambia el inicio, la misma confirmación corrige la fecha del `PLACEMENT` con una reversa enlazada.

## Borradores

`transaction_draft` agrega `contract_id`. En un contrato nuevo es nulo hasta confirmar, porque el contrato se crea en ese momento; al cambiar condiciones se llena desde el inicio; en los demás borradores siempre es nulo. Un borrador confirmado tiene `transaction_id`, `contract_id` o ambos.

`effect` agrega `contracts`: por contrato, `contract_id` (nulo si es nuevo), `alias`, `currency`, `principal_before`, `principal_after` y las sumas de `interest` y `withholding` que se registrarán.

`payload` admite dos formas nuevas, además de movimiento y corrección:

- **Contrato**: datos, condiciones, contratación o corte, pagos y evidencias. Se registra todo o nada. Las evidencias se enlazan a cada movimiento.
- **Condiciones**: contrato, condiciones nuevas y motivo.

**Duplicados.** Contrato: misma cuenta, producto, inicio, vencimiento, capital y tasa. Pago: mismo contrato, tipo, fecha e importes. Dos pagos vigentes para una misma fecha programada también generan el aviso.

## Conciliación

`reconciliation_item.kind` agrega:

| Tipo | Campos | Comparación |
|---|---|---|
| `CONTRACT` | `contract_id`, `currency` | Capital observado contra el calculado |
| `CONTRACT_UNKNOWN` | `reference` de 1 a 60 caracteres, `currency` | Calculado siempre 0 |

Un contrato con capital que no se capture aparece como diferencia. Tolerancia: 0.01.

## Constancia anual (P, solo inserción)

`tax_certificate`: `account_id`, `year`, `currency`, `nominal_interest`, `withholding`, `evidence_id` opcional, `recorded_by`, `recorded_at`. Moneda solo `MXN` e importes no negativos. Vale la más reciente por cuenta y año.

## Valores calculados

| Valor | Regla |
|---|---|
| Capital vigente | Suma de partidas `CONTRACT` hasta la fecha |
| Interés y retención esperados | [R4](./research.md). Ausente si falta la tasa de algún año del periodo; el bruto sí se muestra |
| Neto esperado | `bruto − retención`, o ausente si falta la retención |
| Diferencia de un pago | `registrado − esperado`, por bruto y retención |
| Capital antes del corte | En el periodo que contiene una fecha de corte, los días previos usan el capital del corte. Aplica a lo esperado y a lo devengado |
| Interés devengado | Estimado desde la última fecha programada, o el inicio, hasta la consulta. Cero desde el vencimiento |
| Total del portafolio | Títulos + efectivo + capital vigente. Al filtrar por mercado solo cuenta los títulos |
| Resumen por año | Partidas `income` y `withholding` de movimientos con contrato, según `trade_date` |

**Estado de una fecha programada**, el primero que se cumpla:

| Estado | Condición |
|---|---|
| `before_opening` | Es anterior o igual al corte |
| `paid` | Tiene un pago vigente. En el vencimiento, además, ya no queda capital |
| `cancelled` | El contrato ya no tenía capital al comenzar ese día |
| `overdue` | Ya pasó |
| `expected` | En otro caso |

**Falta por cobrar** en una fecha `overdue` o `expected`: en el vencimiento, el capital vigente; en cualquiera, el interés esperado si no tiene interés registrado. Una fecha `cancelled` no espera nada: el interés de una devolución anticipada se registra junto con ella.

**Estado del contrato**:

```text
active ──pasa el vencimiento con capital──▶ overdue ──se registra el pago──▶ finished
active ──se devuelve todo el capital──────────────────────────────────────▶ finished
```

Sin contratación ni corte vigente es `void`: fue revertido y no aparece en consultas, salvo en movimientos.

## Lectura de PDF

`document_import` se creará en su propia migración, cuando existan muestras. Su diseño está en [connector.md](./contracts/connector.md). Hasta entonces, `transaction.source` solo admite `manual`.
