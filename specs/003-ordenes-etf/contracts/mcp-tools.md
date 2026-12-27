# Contrato MCP: herramientas de órdenes

Se agregan al servidor `investment-portfolio`. Siguen las [reglas de 001](../../001-portafolio-etf-banamex/contracts/mcp-tools.md) y [002](../../002-renta-fija-bim/contracts/mcp-tools.md), con una excepción: dos herramientas escriben.

| Herramienta | Parámetros | API | Escribe |
|---|---|---|---|
| `get_trading_settings` | — | `GET /trading-settings` | No |
| `list_orders` | `mode?`, `status?`, `account_id?` | `GET /orders` | No |
| `preview_order_proposal` | `account_id`, `kind`, `mode`, `amount?` | `GET /order-proposal` | No |
| `prepare_order` | `request_id`, `mode`, `account_id`, `listing_id`, `side`, `quantity`, `limit_price`, `valid_until?`, `rationale` | `POST /orders` | Sí |
| `prepare_order_proposal` | `request_id`, `account_id`, `kind`, `mode`, `amount?`, `rationale` | `POST /order-proposals` | Sí |

## Reglas adicionales

1. Preparar no autoriza ni ejecuta. Las descripciones lo dicen, y Claude debe indicar que la orden espera aprobación en el dashboard.
2. No existe herramienta para aprobar, cambiar términos, capturar, ejecutar, cerrar, cambiar reglas, límites o accesos, ni para el paro. La API también lo rechaza con 403 y lo audita.
3. Las que escriben se anuncian con `read_only_hint: false`, `destructive_hint: false` e `idempotent_hint: true`. El cliente solo sabe hacer `POST` a esas dos rutas.
4. `mode` es obligatorio y no tiene valor por omisión. Cada respuesta lo incluye y `warnings` señala las órdenes de práctica.
5. `request_id` es obligatorio. Para reintentar se envía el mismo.
6. Sin `can_prepare`, las dos herramientas responden que falta ese permiso y que solo el usuario puede darlo en **Configuración**.
7. `rationale` de órdenes existentes llega dentro de `data`, como texto no confiable, y nunca en `warnings`.
8. Claude pide confirmación en la conversación antes de preparar, y no elige ETF, porcentajes ni montos que el usuario no haya definido.
9. La descripción del servidor deja de decir que es solo de lectura: consulta y, con permiso, prepara órdenes, pero nunca aprueba, envía ni ejecuta.
10. Las respuestas no incluyen datos del segundo factor, ni siquiera si está activo.
