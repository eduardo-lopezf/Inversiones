# Quickstart: validar el portafolio de ETF en Banamex

Guía para comprobar la entrega. Todo lo descrito funciona. Falta medir con el usuario los tiempos de captura (SC-001 y SC-002). Usa solo datos ficticios.

## Requisitos

- Docker con Compose y Python 3.11 o posterior en la Mac.
- Token gratuito de Banxico, opcional. Sin él, el tipo de cambio se captura a mano. Se agrega o cambia con `./scripts/banxico-token.sh`.

## Preparación

```bash
./scripts/setup.sh
```

Crea los secretos en el Keychain y pide el usuario inicial.

```bash
./scripts/up.sh
```

**Esperado**: `http://127.0.0.1:8420` muestra el inicio de sesión y la base de datos no tiene puerto publicado.

## Pruebas automáticas

```bash
./scripts/test.sh
```

Ejecuta en paralelo las pruebas del backend, del MCP y del frontend, y después los recorridos.

## Caso de referencia

### Cuenta en MXN con un ETF del SIC

| Paso | Movimiento | Títulos | Costo total | Efectivo |
|---|---|---|---|---|
| 0 | Saldo inicial: 10 títulos con costo 1,000.00 y 5,000.00 en efectivo | 10 | 1,000.00 | 5,000.00 |
| 1 | Compra 5 a 120.00, comisión 1.50, IVA 0.24 | 15 | 1,601.74 | 4,398.26 |
| 2 | Venta 3 a 130.00, comisión 1.00, IVA 0.16 | 12 | 1,281.392 | 4,787.10 |
| 3 | Dividendo 20.00, retención 2.00 | 12 | 1,281.392 | 4,805.10 |
| 4 | Split 2 por 1 | 24 | 1,281.392 | 4,805.10 |
| 5 | Depósito 1,000.00 | 24 | 1,281.392 | 5,805.10 |

Con precio de 60.00: valor 1,440.00, ganancia realizada 68.492, no realizada 158.608 y rendimiento 12.38 %.

**Comprobación aparte**: después del paso 4, registrar una compra de 1 título con fecha anterior al split debe dar 26 títulos, no 25.

### ETF de EE. UU. en USD

Con 200.00 USD de efectivo inicial, compra de 2 títulos a 100.00 USD y tipo de cambio 18.00. Valuación a 110.00 USD con tipo de cambio 17.50.

| Concepto | MXN |
|---|---|
| Costo | 3,600.00 |
| Valor | 3,850.00 |
| Efecto del activo | 350.00 |
| Efecto cambiario | −100.00 |
| Ganancia total | 250.00 |
| Rendimiento | 6.94 % |

Al vender después 1 título a 110.00 USD, sin comisión y con tipo de cambio 17.50:

| Concepto | MXN |
|---|---|
| Ingreso | 1,925.00 |
| Costo vendido | 1,800.00 |
| Efecto del activo | 175.00 |
| Efecto cambiario | −50.00 |
| Ganancia realizada | 125.00 |

## Recorridos

1. **Registro (historia 1)**: capturar el primer caso. Cada paso muestra vista previa. Vender 25 títulos se rechaza, repetir la compra avisa de duplicado y una corrección conserva el original.
2. **Conciliación (historia 2)**: con el paso 3 sin registrar, conciliar contra 5,787.10 calculado y 5,805.10 observado. La diferencia es 18.00. Al registrar el dividendo y recalcular, queda cuadrada.
3. **Valuación (historia 3)**: comprobar ambas tablas. Quitar el precio de un ETF debe marcar el total como incompleto y nombrarlo.
4. **Claude (historia 4)**: crear un token en el dashboard, guardarlo con `./scripts/mcp-token.sh` y registrar el servidor:

```bash
claude mcp add investment-portfolio -- "$PWD/scripts/mcp.sh"
```

Las diez preguntas de `mcp/tests/reference_questions.yaml` deben coincidir con el dashboard. Un `POST` con ese token responde 403 y aparece en auditoría.

## Respaldo

```bash
./scripts/backup.sh
```

```bash
./scripts/restore-check.sh
```

**Esperado**: la restauración en una base temporal es idéntica al original, incluidas las evidencias. El primer respaldo crea la llave; `./scripts/backup-key.sh` la copia para guardarla fuera de la Mac.

Para recuperar un respaldo sobre la instalación, `./scripts/restore.sh` pide confirmación y antes respalda el estado actual.

Detalles: [modelo de datos](./data-model.md), [API](./contracts/api.yaml) y [MCP](./contracts/mcp-tools.md).
