# Data Model: Órdenes supervisadas de ETF

Extiende los modelos de [001](../001-portafolio-etf-banamex/data-model.md) y [002](../002-renta-fija-bim/data-model.md) y conserva sus convenciones. Todas las tablas nuevas son privadas, con `workspace_id`, Row-Level Security y llaves compuestas. Salvo `second_factor` y `recovery_code`, son **de solo inserción**; donde hay versiones, vale la de mayor `recorded_at`.

## Relaciones

```text
account ─┬─ trading_fees
         ├─ investment_rules ── investment_target ── listing
         ├─ order_proposal ── trade_order
         └─ order_terms
trade_order ─┬─ order_terms ── order_approval
             ├─ order_event
             ├─ practice_fill
             └─ transaction (order_id) ── libro contable
trading_request ── trade_order u order_proposal
trading_limits ── trading_limits_listing     trading_control     sale_tax_rate
membership ── second_factor ── recovery_code
```

## Autorización

### `second_factor`

| Campo | Regla |
|---|---|
| `user_id` | Con `workspace_id`, llave foránea a `membership` |
| `nonce` | 32 bytes aleatorios. La clave se deriva de él y de la llave maestra ([R3](./research.md)); nunca se guarda |
| `key_id` | Huella de la llave maestra usada, para explicar por qué un código deja de funcionar si la llave cambió |
| `status` | `pending`, `active` o `replaced`. Máximo uno `pending` y uno `active` por usuario |
| `last_step` | Último intervalo aceptado. Solo aumenta |
| `failures`, `locked_until` | 5 fallos seguidos, de código o de recuperación, bloquean ambos 15 minutos. Un acierto reinicia el conteo. Cada fallo se confirma en su propia transacción, después de revertir la operación que lo usó |
| `created_at`, `activated_at` | Un `pending` vence en 10 minutos |

### `recovery_code`

`second_factor_id`, `code_hash` y `used_at`. Diez por activación. Usar uno los invalida todos junto con su factor al activarse el nuevo. Una restauración deja todo factor en `replaced`.

### Auditoría

Se registra en `audit_event`, sin importes ni códigos: activación, reemplazo, recuperación y reinicio del segundo factor; código o contraseña rechazados y bloqueos, con resultado `denied`; paro, reanudación, habilitación y reinicio de práctica; cambios de límites, comisiones, tasas y reglas; y preparación, cambio de términos, aprobación, captura, cierre y ejecución de cada orden.

## Controles

### `trading_control`

| Campo | Regla |
|---|---|
| `kind` | `PAUSE`, `RESUME`, `ENABLE_REAL`, `PRACTICE_RESET` |
| `recorded_by` | Usuario; nulo si lo registró una restauración o un comando local |

- Hay paro si el último entre `PAUSE` y `RESUME` es `PAUSE`.
- `ENABLE_REAL` exige límites, comisión en alguna cuenta y una compra y una venta de práctica ejecutadas por completo.
- `RESUME` y `ENABLE_REAL` exigen código. `PAUSE` y `PRACTICE_RESET`, no.

### `trading_limits` y `trading_limits_listing`

| Campo | Regla |
|---|---|
| `max_order_mxn` | Mayor que 0, en centavos |
| `max_month_mxn` | Mayor o igual a `max_order_mxn` |
| `max_price_age_days` | De 0 a 7 |
| `listing_id` | Uno o más listados permitidos |

La primera versión y toda versión que aumente un número o agregue un listado exigen código.

### `trading_fees`

`account_id`, `commission_rate` de 0 a 0.05 y `vat_rate` de 0 a 1, como fracción. Comisión = importe × tasa, a centavos; IVA = comisión × tasa, a centavos. Sin esta fila no se preparan órdenes en la cuenta.

### `sale_tax_rate`

`listing_id`, `country`, `rate` de 0 a 1, `valid_from` y `source` de 1 a 200 caracteres. `country` es el país fiscal del espacio, `workspace.tax_country`, y solo valen las tasas de ese país. Se usa la vigente en la fecha de la orden.

## Reglas de inversión

### `investment_rules`

| Campo | Regla |
|---|---|
| `account_id` | Una versión vigente por cuenta |
| `currency` | `MXN` o `USD` |
| `tolerance` | Puntos porcentuales, mayor que 0 y hasta 50 |
| `allow_sells` | Falso si no se indica |
| `contribution_amount` | Nulo o mayor que 0, en centavos |
| `contribution_days` | De 0 a 4 días distintos, de 1 a 28. Con días, el importe es obligatorio |

### `investment_target`

`rules_id`, `instrument_id`, `listing_id` y `weight` mayor que 0. Un ETF aparece una vez. El listado es de ese ETF y cotiza en la moneda de las reglas. Los pesos suman exactamente 100.

### `order_proposal`

| Campo | Regla |
|---|---|
| `kind` | `CONTRIBUTION` o `REBALANCE` |
| `mode` | `real` o `practice` |
| `rules_id`, `account_id` | Versión de reglas usada |
| `amount` | Obligatorio y mayor que 0 en `CONTRIBUTION`; nulo en `REBALANCE` |
| `result` | JSON con precios, tipos de cambio, cálculo por ETF, compras previstas y sobrante |

## Órdenes

### `trading_request`

Una fila por petición de preparar, sea de una orden o de una propuesta.

| Campo | Regla |
|---|---|
| `request_id` | De 8 a 80 caracteres. Único por espacio, con una restricción de la base |
| `request_hash` | Huella del contenido, para rechazar el mismo identificador con otros datos |
| `order_id`, `proposal_id` | Exactamente uno: lo que devolvió la petición |

### `trade_order`

| Campo | Regla |
|---|---|
| `mode` | `real` o `practice`. Nunca cambia |
| `proposal_id` | Nulo si se preparó directamente |
| `actor_type`, `actor_id` | `user` o `api_token`: quién la preparó |
| `rationale` | Hasta 500 caracteres. Texto no confiable |

### `order_terms`

Una fila por versión. Cambiar cualquier dato crea otra y deja sin efecto las aprobaciones anteriores. Solo se permite en órdenes preparadas o aprobadas.

| Campo | Regla |
|---|---|
| `account_id`, `listing_id` | Llaves foráneas del mismo espacio, o listado compartido |
| `side` | `BUY` o `SELL` |
| `quantity` | Entero mayor que 0 |
| `limit_price` | Mayor que 0 y máximo 4 decimales. Obligatorio |
| `currency` | La del listado |
| `commission_rate`, `vat_rate` | Las de la cuenta al preparar |
| `fx_to_base`, `fx_date`, `fx_source` | Obligatorios en USD; nulos en MXN |
| `valid_until` | Fecha, de hoy a 30 días. Si no se indica, hoy, o el lunes si es fin de semana. Termina al final del día en la zona del espacio |

### `order_approval`

`order_id`, `terms_id`, `approved_by`, `approved_at`, `second_factor_id` y `totp_step`. Nunca el código. `(second_factor_id, totp_step)` es único.

Una aprobación es **válida** si `terms_id` es la versión vigente, no pasó `valid_until`, no hay paro y no hubo un `PAUSE` posterior a ella.

### `order_event`

`kind`: `CAPTURED` o `CLOSED`. `CLOSED` lleva `outcome`: `cancelled`, `rejected` o `expired`. Máximo uno de cada tipo por orden. `CAPTURED` exige una aprobación válida.

### `practice_fill`

`order_id` de práctica, `quantity` entera, `price`, `fee`, `vat` y `trade_date`. La suma no rebasa la cantidad de la orden.

### Efectivo de práctica

`practice_cash_mxn` y `practice_cash_usd` son constantes: 100,000.00 y 5,000.00. Se suman al efectivo real solo en memoria. Solo cuentan los `practice_fill` posteriores al último `PRACTICE_RESET`; un reinicio cierra las órdenes de práctica en curso.

## Estados

`ejecutado` es la suma de los `BUY` o `SELL` vigentes con ese `order_id`, o de los `practice_fill`. Se evalúa en este orden:

| Estado | Condición |
|---|---|
| `filled` | Ejecutado ≥ cantidad |
| `cancelled`, `rejected`, `expired` | Existe `CLOSED` con ese resultado. Conserva lo ejecutado |
| `partial` | Ejecutado > 0 |
| `captured` | Existe `CAPTURED` |
| `expired` | Pasó `valid_until` |
| `approved` | Tiene una aprobación válida |
| `prepared` | Los demás casos |

- **En curso**: `approved`, `captured` y `partial`. Apartan su cantidad pendiente.
- Una orden `captured` o `partial` con vigencia vencida **no** cambia sola: se marca `needs_confirmation` hasta registrar la ejecución o cerrarla.
- También se marcan así las `captured` y `partial` si hay paro, o un `SPLIT` de su listado registrado después de sus términos.

## Cálculo

- **Apartado de compra**: total de la cantidad pendiente a su precio límite, con comisión e IVA. **De venta**: títulos pendientes.
- **Disponible para órdenes**: efectivo disponible del libro, o títulos, menos lo apartado por otras órdenes en curso del mismo modo, cuenta y moneda o listado.
- **Consumo de límite**: cantidad × precio en MXN. Lo pendiente usa el precio límite y el tipo de cambio de los términos; lo ejecutado, los del movimiento. El mes suma lo ejecutado y lo pendiente de las **demás** órdenes en curso, más la orden que se revisa, contada una sola vez.

### Validaciones al preparar (P) y al aprobar (A)

| Código | Regla | P | A |
|---|---|---|---|
| `trading_paused` | No hay paro | Sí | Sí |
| `real_disabled` | Órdenes reales habilitadas, si `mode = real` | Sí | Sí |
| `limits_missing`, `fees_missing` | Existen límites y comisión de la cuenta | Sí | Sí |
| `listing_not_allowed` | El listado está permitido | Sí | Sí |
| `order_limit`, `month_limit` | No rebasa los máximos | Sí | Sí |
| `insufficient_cash`, `insufficient_position` | Alcanza lo disponible | Avisa | Sí |
| `stale_price`, `stale_fx` | Precio de referencia y tipo de cambio dentro de `max_price_age_days` | Avisa | Sí |
| `split_since` | No hay un `SPLIT` del listado registrado después de los términos | — | Sí |
| `too_many_prepared` | Menos de 20 órdenes en `prepared` hechas con un token. No limita al usuario | Sí | — |

Aviso adicional: el precio límite es más de 5 % peor que el de referencia.

En práctica, los límites que no existan no se exigen y la antigüedad máxima de precio es de 7 días; los que existan se aplican, contados solo contra órdenes de práctica.

## Cambios en tablas existentes

| Tabla | Cambio |
|---|---|
| `transaction` | `order_id`, llave foránea con el espacio. La cuenta se comprueba contra los términos aprobados. Solo en `BUY`, `SELL` y sus `REVERSAL` |
| `api_token` | `can_prepare`, falso por omisión. `resolve_api_token` lo devuelve |

Un movimiento con `order_id` exige que la orden sea `real`, haya tenido alguna aprobación y coincida en cuenta, listado y operación con su **última versión aprobada**, que es la que se compara aunque después hayan cambiado los términos. Si la orden ya no estaba en curso, o el precio, la cantidad o la fecha difieren de esa versión, se registra y se devuelve en `deviations`. Para ligar un movimiento ya capturado se corrige con el flujo existente, agregando `order_id`. Una corrección conserva el `order_id` del original si no se indica otro, y toma los mismos bloqueos que una ejecución.

## Permisos

`app` recibe `SELECT` e `INSERT` en las tablas nuevas, y `UPDATE` solo en `second_factor (status, last_step, failures, locked_until, activated_at)` y `recovery_code (used_at)`. Como `app` no puede leer `user`, una función `find_password_hash(user_id)`, con el mismo dueño y restricciones que `find_login`, permite volver a comprobar la contraseña.
