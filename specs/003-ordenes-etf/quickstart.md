# Quickstart: validar las órdenes de ETF

Usa solo datos ficticios. Las pruebas corren en la instalación desechable de `./scripts/test.sh`. Campos y reglas: [data-model.md](./data-model.md). API: [contracts/api.yaml](./contracts/api.yaml).

## Caso de referencia

Cuenta de Banamex en MXN con saldo inicial de efectivo de **10,000.00** y dos ETF del SIC:

| ETF | Títulos | Costo | Precio |
|---|---|---|---|
| A | 100 | 45,000.00 | 500.00 |
| B | 200 | 40,000.00 | 250.00 |

Comisión 0.25 %, IVA 16 %, objetivo 60 % A y 40 % B, tolerancia de 5 puntos, máximo por orden de 10,000.00 y mensual de 15,000.00. Tasa de impuesto ficticia para B: 10 %.

### Costos

| Orden | Importe | Comisión | IVA | Total |
|---|---|---|---|---|
| Compra de 19 A a 500.00 | 9,500.00 | 23.75 | 3.80 | 9,527.55 |
| Venta de 40 B a 250.00 | 10,000.00 | 25.00 | 4.00 | 9,971.00 |

### Aportación de 10,000.00

Valor con aportación: 110,000.00. Faltante de A: 66,000 − 50,000 = 16,000.00. B excede su objetivo por 6,000.00. Costo por título de A: 501.45.
**Resultado**: 19 títulos de A, ninguno de B, sobrante de **472.45**.

**Con límite mensual**: si ya se consumieron 9,500.00 y quedan 5,500.00, resultan 11 títulos por 5,515.95 y un sobrante de **4,484.05**.
**Con menos efectivo**: si solo hay 5,014.50 disponibles, la aportación efectiva es esa y resultan 10 títulos, sin sobrante.
En ambos casos la propuesta explica la reducción.

### Rebalanceo

Valor: 100,000.00. A y B se desvían 10 puntos. B excede 10,000.00: se venden **40 títulos**.
Ganancia estimada: 9,971.00 − 8,000.00 = **1,971.00**. Impuesto estimado: **197.10**.
Compras previstas con 9,971.00: valor 99,971.00, faltante de A 9,982.60, **19 títulos** por 9,527.55 y sobrante de **443.45**.

### Ejecución en partes de la compra

| Paso | Total | Títulos de A | Efectivo | Apartado | Estado |
|---|---|---|---|---|---|
| Aprobada | — | 100 | 10,000.00 | 9,527.55 | `approved` |
| 10 a 500.00 | 5,014.50 | 110 | 4,985.50 | 4,513.05 | `partial` |
| 9 a 499.80 | 4,511.25 | 119 | 474.25 | 0.00 | `filled` |

### Límites

Con la compra aprobada se consumen 9,500.00 del mes y quedan 5,500.00. La venta de 40 B, por 10,000.00, cumple el máximo por orden y se rechaza por el mensual. Una orden de 10 títulos a 50.00 USD con tipo de cambio de 18.00 consume 9,000.00.

### Código temporal

Vectores del RFC 6238 con la clave `12345678901234567890`:

| Tiempo | Código |
|---|---|
| 59 | 287082 |
| 1111111109 | 081804 |
| 1234567890 | 005924 |
| 20000000000 | 353130 |

## Escenarios

### 1. Activar el segundo factor
Activarlo con una aplicación de autenticación, guardar los códigos de recuperación, usar un código dos veces y fallar cinco.
Fallar también con códigos de recuperación y con la contraseña.
**Esperado**: el segundo uso se rechaza, cada fallo cuenta aunque la operación se revierta y queda auditado, el quinto bloquea 15 minutos aunque se reinicie la aplicación, y la clave no aparece en la base, los registros ni el respaldo.

### 2. Practicar
Completar una compra y una venta de práctica, y comparar el portafolio antes y después.
**Esperado**: idéntico. Antes de completarlas, habilitar órdenes reales se rechaza.

### 3. Orden real completa
Recorrer la ejecución en partes del caso de referencia y corregir después el segundo movimiento.
**Esperado**: las cifras de la tabla. Al revertir, la orden vuelve a `partial` con 9 pendientes. Un movimiento capturado sin orden se puede ligar al corregirlo.

### 4. Lo que invalida una aprobación
Cambiar por separado cuenta, ETF, operación, cantidad, precio y vigencia; dejarla vencer; activar el paro y quitarlo.
**Esperado**: en todos los casos pide aprobarla de nuevo.

### 5. Concurrencia
Aprobar a la vez dos órdenes que juntas rebasan el efectivo, y otras dos que rebasan el límite mensual. Enviar diez veces la misma petición.
**Esperado**: una aprobada y una rechazada en cada par; una sola orden.

### 6. Reglas
Generar la aportación y el rebalanceo del caso de referencia; repetir con un precio antiguo y con ventas deshabilitadas.
**Esperado**: las cifras del caso; con un precio antiguo no se calcula; sin ventas permitidas no hay rebalanceo.

### 7. Claude
Preparar una orden y una propuesta con y sin permiso, e intentar todas las demás escrituras.
**Esperado**: mismas cifras que el dashboard, órdenes en espera de aprobación, y 403 auditado en el resto.

### 8. Restaurar
Respaldar con una orden aprobada y restaurar.
**Esperado**: datos idénticos en la comprobación; después de sustituir la base, hay paro, la aprobación no vale y hay que activar otro segundo factor.

## Por medir con el usuario

- Revisar y aprobar una orden preparada: menos de 1 minuto (SC-001).
