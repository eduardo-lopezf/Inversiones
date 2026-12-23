# Data Model: Portafolio de ETF en Banamex

Convenciones: identificadores UUID, importes `NUMERIC(28,10)`, monedas ISO 4217, fechas de operación `DATE` y marcas de tiempo en UTC. **P** indica tabla privada con `workspace_id` y Row-Level Security.

## Relaciones

```text
workspace ─┬─ membership ── user ── session
           ├─ api_token
           ├─ account ─┬─ transaction ─── transaction_leg ── listing ── instrument
           │           ├─ transaction_draft                    └─ price
           │           └─ reconciliation ── reconciliation_item
           ├─ evidence
           └─ audit_event
institution ── account                       fx_rate
```

## Identidad

| Entidad | Campos principales | Reglas |
|---|---|---|
| `user` | `email`, `password_hash`, `is_active` | Correo único. Hash Argon2id |
| `workspace` | `name`, `base_currency`, `timezone`, `tax_country` | Valores iniciales: MXN, `America/Mexico_City`, MX |
| `membership` | `user_id`, `workspace_id`, `role` | Única por par. Solo rol `owner` en esta entrega |
| `session` | `token_hash`, `user_id`, `workspace_id`, `expires_at`, `revoked_at` | El espacio sale de aquí |
| `api_token` | `token_hash`, `workspace_id`, `user_id`, `name`, `scope`, `expires_at`, `revoked_at`, `last_used_at` | `scope` solo admite `read`. El valor se muestra una vez |

### Permisos de base de datos

| Rol | Uso | Alcance |
|---|---|---|
| `app` | API | Sujeto a RLS. Lee filas propias y compartidas; solo escribe filas de su espacio |
| `identity_resolver` | Dueño, sin inicio de sesión, de funciones `SECURITY DEFINER` acotadas | Busca usuario con sus membresías, sesión o token antes de conocer el espacio. Es la única excepción a RLS para la API |
| `migrator` | Migraciones, datos compartidos y usuario inicial | No lo usa la API |
| `backup` | Solo el script de respaldo | Solo lectura con `BYPASSRLS` y secreto propio. La restauración usa el superusuario, en un contenedor que termina al acabar |

Después de resolver la membresía, la API fija el espacio y crea la sesión bajo RLS.

## Catálogo

| Entidad | Campos principales | Reglas |
|---|---|---|
| `institution` | `code`, `name`, `country` | Compartida. Incluye `BANAMEX` |
| `instrument` | `workspace_id` nulo o propio, `name`, `type`, `isin` | `type = ETF`. Nulo significa compartido y de solo lectura |
| `listing` | `workspace_id` nulo o propio, `instrument_id`, `market`, `ticker`, `currency` | `market`: `SIC`, `BMV`, `US`. `currency`: `MXN` o `USD`. Único por espacio, mercado y ticker |
| `price` | `workspace_id` nulo o propio, `listing_id`, `price_date`, `value`, `currency`, `source`, `kind`, `recorded_at` | `value > 0`. `kind`: `close`, `manual`. La moneda debe ser la del listado |
| `fx_rate` | `workspace_id` nulo o propio, `base`, `quote`, `rate_date`, `rate`, `source`, `recorded_at` | `rate > 0`. `base = USD` y `quote = MXN`: MXN por 1 USD |

Un precio o tipo de cambio corregido se agrega como registro nuevo. Para una misma fecha se usa el de mayor `recorded_at`, y el del espacio tiene prioridad sobre el compartido. En esta entrega, el FIX obtenido de Banxico se guarda en el espacio que lo solicita.

## Cuentas (P)

| Entidad | Campos principales | Reglas |
|---|---|---|
| `account` | `institution_id`, `alias`, `last4`, `opened_on`, `status` | Solo se guardan los últimos 4 dígitos, nunca el número completo |

Una cuenta puede tener efectivo en MXN y USD.

## Libro contable (P, solo inserción)

### `transaction`

| Campo | Regla |
|---|---|
| `account_id` | Llave foránea compuesta con `workspace_id` |
| `type` | Ver tabla de tipos |
| `trade_date`, `settlement_date` | Liquidación mayor o igual a operación |
| `sequence` | Orden de registro. Desempata dentro del mismo día |
| `fx_to_base`, `fx_date`, `fx_source` | MXN por USD, su fecha y su fuente. Van juntos. Obligatorios en compras y ventas en USD, y en saldos iniciales en USD con costo conocido |
| `split_from`, `split_to` | Razón del split, ambos mayores que 0. Obligatorios en `SPLIT` y nulos en los demás tipos |
| `reverses_id` | Solo para `REVERSAL`. Único: un movimiento se revierte una vez |
| `replaces_id` | Movimiento corregido al que sustituye |
| `source`, `source_ref`, `connector_version` | En esta entrega `source = manual` y los otros dos son nulos |
| `note`, `recorded_by`, `recorded_at` | La nota se trata como dato no confiable |

### `transaction_leg`

| Campo | Regla |
|---|---|
| `transaction_id` | Encabezado |
| `kind` | `SECURITY` o `CASH` |
| `category` | `principal`, `fee`, `vat`, `withholding`, `income`, `transfer`, `conversion`, `opening`, `split` |
| `listing_id`, `quantity` | Obligatorios en `SECURITY` |
| `currency`, `amount` | Obligatorios en `CASH`. Entrada positiva, salida negativa |
| `cost_amount` | Solo en saldo inicial de títulos, en la moneda del listado. Nulo significa costo desconocido |

### Tipos y partidas

| Tipo | Títulos | Efectivo |
|---|---|---|
| `OPENING` | `+cantidad` con costo opcional | `+saldo` |
| `BUY` | `+cantidad` | `−principal`, `−fee`, `−vat` |
| `SELL` | `−cantidad` | `+principal`, `−fee`, `−vat`, `−withholding` |
| `DIVIDEND` | Listado de referencia, cantidad 0 | `+income`, `−withholding` |
| `FEE` | | `−fee`, `−vat` |
| `TAX` | | `−withholding` |
| `DEPOSIT`, `WITHDRAWAL` | | `±transfer` |
| `FX_CONVERSION` | | `−conversion` en origen, `+conversion` en destino, `−fee` opcional |
| `SPLIT` | Listado de referencia, cantidad 0. Los títulos se calculan con la razón | |
| `REVERSAL` | Partidas opuestas | Partidas opuestas |

### Invariantes

1. El rol de la aplicación no tiene `UPDATE` ni `DELETE` en estas tablas; un disparador también lo impide.
2. Una reversa contiene exactamente las partidas opuestas y conserva las fechas del original.
3. La posición de una cuenta y listado nunca es negativa en ninguna fecha.
4. La moneda del principal de una compra o venta es la del listado.
5. El efectivo puede quedar negativo, pero genera una advertencia en la vista previa.
6. Un split se aplica al inicio de su fecha, antes de las demás operaciones del día: `cantidad × split_to / split_from`. Por eso un movimiento anterior registrado después también se ajusta.

### `transaction_evidence`

Enlace de solo inserción entre `transaction_id` y `evidence_id`, único por par. Un movimiento admite varias evidencias y una evidencia puede respaldar varios movimientos.

## Borradores (P)

`transaction_draft`: `account_id`, `payload`, `effect`, `warnings`, `possible_duplicates`, `status`, `transaction_id`, `expires_at`.

```text
pending ──confirmar──▶ confirmed
   ├──────descartar──▶ discarded
   └──────24 horas───▶ expired
```

Un posible duplicado requiere `accept_duplicates = true` al confirmar. Coincide cuando son iguales cuenta, tipo, fecha, listado, cantidad e importe.

## Conciliación (P)

| Entidad | Campos principales |
|---|---|
| `reconciliation` | `account_id`, `as_of`, `status`, `observed_at`, `evidence_id` |
| `reconciliation_item` | `kind`, `listing_id` o `currency`, `observed`, `calculated`, `difference` |

`kind`: `SECURITY`, `CASH_TOTAL`, `CASH_AVAILABLE`. El efectivo total usa la fecha de operación. El disponible suma las entradas hasta su liquidación y aparta las salidas desde la operación, para no mostrar como libre el dinero comprometido en una compra. Toda posición calculada que el usuario no capture aparece como diferencia.

```text
balanced ◀──todo dentro de la tolerancia── [captura] ──alguna diferencia──▶ differences
balanced ──movimiento nuevo con fecha ≤ as_of──▶ needs_review ──recalcular──▶ balanced | differences
differences ──registrar faltante y recalcular──▶ balanced | differences
```

`difference` es `observed − calculated`; lo no capturado cuenta como cero. El disponible es opcional y solo se compara si se captura. El estado de una cuenta es el de su conciliación con `as_of` más reciente. Al recalcular se conserva lo observado.

Cada `reconciliation_item` lleva `listing_id` si es `SECURITY`, o `currency` si es de efectivo, nunca ambos. `evidence_id` es opcional y una evidencia puede servir a varias conciliaciones.

Tolerancia: títulos exactos; efectivo con diferencia absoluta máxima de 0.01.

## Evidencia y auditoría (P)

- `evidence`: `sha256`, `media_type`, `size_bytes`, `original_name`.
- `audit_event`, solo inserción: `actor_type` (`user`, `api_token`, `system`), `actor_id`, `action`, `target`, `outcome`, `occurred_at`. No guarda importes, contraseñas, tokens ni el correo de un acceso fallido. Un acceso fallido sin espacio conocido se guarda con `workspace_id` nulo; la API puede insertarlo, pero ningún espacio puede leerlo.

## Valores calculados

No se almacenan. Se obtienen recorriendo los movimientos vigentes por `trade_date` y `sequence`; un movimiento revertido y su reversa se excluyen de todos los cálculos.

| Valor | Regla |
|---|---|
| Costo de compra | `principal + fee + vat` |
| Costo vendido | `costo_total × cantidad_vendida / cantidad` |
| Ganancia realizada | `ingreso neto de fee y vat − costo vendido`. La retención se muestra aparte |
| Split | Cambia la cantidad y conserva el costo total |
| Ganancia no realizada | `valor − costo`, o ausente si se desconoce el costo |
| Efectos en MXN | Fórmulas de [research.md, R6](./research.md), para posiciones abiertas y ventas |
| Rendimiento | Ganancia no realizada en MXN y su porcentaje sobre el costo en MXN. Ausente si falta costo, precio o tipo de cambio, o si el costo es 0. Lo realizado y los dividendos se muestran aparte |
| Total del portafolio | Suma de lo valuable, con `complete` y la lista `missing`. Incluye efectivo, salvo al filtrar por mercado |
| Precio antiguo | Se marca `stale` si tiene más de 7 días naturales |
