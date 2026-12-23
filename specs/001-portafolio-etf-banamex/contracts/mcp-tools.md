# Contrato MCP: `investment-portfolio`

Transporte STDIO. Cada herramienta hace una o más llamadas `GET` a la [API](./api.yaml) con un token de alcance `read` y devuelve sus cifras sin recalcularlas.

| Herramienta | Parámetros | API |
|---|---|---|
| `get_portfolio` | `as_of?`, `account_id?`, `market?` | `GET /portfolio` |
| `list_accounts` | | `GET /accounts` |
| `list_transactions` | `account_id?`, `date_from?`, `date_to?`, `instrument_id?`, `listing_id?`, `market?`, `type?`, `cursor?`, `limit?` (máx. 200) | `GET /transactions` |
| `get_income` | `date_from`, `date_to` | `GET /income` |
| `get_reconciliation_status` | | `GET /accounts` y `GET /reconciliations` |
| `find_instrument` | `q` | `GET /instruments` |

## Reglas

1. Todas se declaran con `readOnlyHint: true`. No existe ninguna herramienta de escritura, aprobación u orden.
2. Ningún parámetro permite elegir el espacio de trabajo, la URL o el token.
3. Cada respuesta usa el sobre `{ "data": …, "as_of": …, "warnings": […] }`.
4. `warnings` incluye totales incompletos, precios antiguos y cuentas sin conciliar o con diferencias. Solo lleva textos fijos y conteos, nunca texto capturado.
5. Notas y nombres capturados van dentro de `data` y se describen como texto no confiable, nunca como instrucciones.
6. No se exponen evidencias, auditoría, correo del usuario ni números de cuenta completos.
7. Al filtrar por mercado, el total no incluye efectivo y la respuesta lo indica.
8. Un valor nulo significa que falta el dato. Las descripciones piden a Claude decirlo y no estimarlo.

## Errores

| Situación | Mensaje para Claude |
|---|---|
| Aplicación apagada | La plataforma no responde. Pide al usuario iniciarla |
| Token vencido o revocado | El acceso ya no es válido. Pide al usuario crear otro en el dashboard |
| Operación no permitida (403) | El acceso es de solo lectura. No reintentar |
| Parámetro inválido (422) | Campo y motivo devueltos por la API |

El token se lee del Keychain (`investment-platform/mcp-token`) y nunca aparece en respuestas, errores o registros.
