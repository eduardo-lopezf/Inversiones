# Contrato MCP: herramientas de renta fija

Se agregan al servidor `investment-portfolio`. Siguen todas las [reglas y errores de 001](../../001-portafolio-etf-banamex/contracts/mcp-tools.md): solo `GET`, sin recalcular y con el mismo sobre.

| Herramienta | Parámetros | API |
|---|---|---|
| `list_contracts` | `as_of?`, `account_id?`, `status?` | `GET /contracts` |
| `get_payment_calendar` | `date_from`, `date_to` | `GET /payment-calendar` |
| `get_interest` | `date_from`, `date_to` | `GET /interest` |

Herramientas que cambian: `list_transactions` acepta `contract_id`, y `get_portfolio` y `get_reconciliation_status` incluyen los contratos.

## Reglas adicionales

1. Las descripciones distinguen `estimate`, que es un cálculo, de `paid`, que es un hecho. Claude debe presentar lo primero como estimado.
2. `list_contracts` incluye las condiciones usadas: tasa, bases de días y fechas.
3. `get_payment_calendar` devuelve siempre los pagos vencidos sin registrar en `overdue`, aunque queden fuera del periodo.
4. `warnings` agrega conteos de contratos vencidos sin pago, contratos con historial incompleto y años sin tasa de retención.
5. El alias de un contrato es texto capturado: va dentro de `data`, nunca en `warnings`.
6. No se exponen constancias, evidencias ni números de contrato completos.
7. El token solo gana acceso a `/contracts`, `/payment-calendar` e `/interest`. Todo lo demás se sigue rechazando y auditando.
8. Los avisos de conciliación hablan de "la institución", no de Bancanet, porque cuentan cuentas de cualquiera. Al filtrar por mercado, el aviso dice que el total no incluye efectivo ni renta fija.
