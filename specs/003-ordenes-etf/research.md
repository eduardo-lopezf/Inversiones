# Research: Órdenes supervisadas de ETF

**Fecha**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

La plataforma, los roles, el aislamiento, los borradores y los respaldos ya están decididos en la [investigación de 001](../001-portafolio-etf-banamex/research.md). Aquí solo está lo nuevo.

## R1. Dónde vive una orden

- **Decision**: un módulo `trading` separado. Una orden no es un movimiento y nunca toca el libro. Lo ejecutado entra al libro como `BUY` o `SELL` por el borrador de siempre, con `order_id`. Los títulos ejecutados se suman desde esos movimientos vigentes, no se guardan en la orden.
- **Rationale**: conserva el Principio I. Si se corrige una ejecución con una reversa, la orden se actualiza sola.
- **Alternatives considered**: guardar la cantidad ejecutada en la orden, que puede contradecir al libro; registrar la orden como movimiento pendiente, que obliga a todo el libro a distinguir hechos de intenciones.

## R2. Estado de una orden

- **Decision**: solo se guardan hechos de solo inserción: versiones de términos, aprobaciones, captura y cierre. El estado se calcula con ellos, lo ejecutado, la vigencia y el paro general. Una función pura lo decide.
- **Rationale**: una aprobación deja de valer en cuanto cambia un término, vence el plazo o se activa el paro, sin depender de que un proceso actualice filas. No existe una columna `aprobada` que alguien pueda modificar.
- **Alternatives considered**: columna de estado editable, con riesgo de quedar atrasada; tarea programada para vencer órdenes, otro servicio sin necesidad.

## R3. Segundo factor

- **Decision**: TOTP (RFC 6238) con SHA-1, 6 dígitos y 30 segundos, que aceptan las aplicaciones comunes. Se tolera un intervalo de diferencia. Se implementa con la biblioteca estándar y se prueba con los vectores del RFC.
- **Un código, un uso**: se guarda el último intervalo aceptado y solo se admite uno mayor, dentro de la misma transacción que aprueba. Si la orden no pasa la validación, el código no se gasta.
- **Intentos**: 5 fallos bloquean 15 minutos. El conteo se guarda en la base, para que reiniciar la aplicación no lo borre, y **en una transacción propia**: revertir la aprobación no debe revertir el fallo. Los códigos de recuperación usan el mismo conteo. La contraseña usa el limitador del inicio de sesión.
- **La clave no se guarda**: se deriva con HMAC-SHA-256 de una llave maestra en el Keychain y un número aleatorio por activación. La base y sus respaldos solo contienen ese número, inútil sin la llave.
- **Recuperación**: diez códigos aleatorios de un solo uso, guardados como hash. Con la contraseña y uno de ellos se activa otro factor. Si se pierde todo, un comando local lo reinicia, activa el paro y lo audita.
- **Alternatives considered**: Touch ID o passkey, más resistente a páginas falsas, pero el usuario eligió el código; guardar la clave cifrada, que exige una biblioteca de cifrado para el mismo resultado; un paquete TOTP, por unas 20 líneas.

**Límite conocido**: protege contra Claude por MCP, contra un token robado y contra una sesión abierta. **No protege contra un programa con control total de la Mac**, que podría leer el Keychain y la base. Hoy el daño se limita al registro, porque la aplicación no envía órdenes y capturarlas en Bancanet requiere al usuario. Antes de habilitar un envío real, la verificación MUST salir de esta Mac.

## R4. Código QR

- **Decision**: agregar [`segno`](https://pypi.org/project/segno/), sin dependencias propias, para generar la matriz del QR en el backend. El dashboard la dibuja. La clave también se muestra como texto, solo durante la activación.
- **Rationale**: escribir 32 caracteres a mano en el teléfono es la parte más propensa a error. Un servicio externo de QR recibiría la clave.
- **Alternatives considered**: solo texto; escribir un generador de QR propio.

Antes de incluirla se confirma su licencia en el paquete descargado, porque PyPI no la declara en el campo consultado.

## R5. Aprobar exactamente lo que se vio

- **Decision**: la solicitud de aprobación lleva el identificador de la versión de términos que mostró la pantalla. Si ya hay otra, se rechaza. Todo se valida de nuevo con la cuenta bloqueada: paro, vigencia, límites, efectivo o títulos, precio de referencia y splits.
- **Capturar**: la solicitud también lleva la versión de términos que se vio. Los datos para Bancanet se muestran solo mientras la aprobación sea válida y las validaciones sigan pasando.
- **Rationale**: evita aprobar una orden que cambió entre la pantalla y el clic.

## R6. Concurrencia e idempotencia

- **Decision**: preparar, aprobar, capturar, cerrar, cambiar límites, y confirmar o corregir una ejecución, toman primero un bloqueo de órdenes del espacio y después el de la cuenta, siempre en ese orden. `request_id` es único por espacio, en una tabla común para órdenes y propuestas: repetirlo con el mismo contenido devuelve la misma orden; con otro contenido, 409. Aprobar dos veces devuelve la aprobación vigente.
- **Rationale**: dos órdenes simultáneas no pueden gastar el mismo efectivo ni el mismo límite (SC-006), y un orden fijo evita bloqueos mutuos.

## R7. Límites

- **Decision**: versiones de solo inserción con máximo por orden, máximo mensual, antigüedad máxima de precio y listados permitidos. Se mide `cantidad × precio`, sin costos, en MXN. El mes suma lo ejecutado según su fecha de operación y lo pendiente de las órdenes en curso. El servidor decide si un cambio amplía algo y, en ese caso, exige el código.
- **Rationale**: un número simple que el usuario puede comprobar. El cliente no declara si está ampliando.
- **Alternatives considered**: límites por ETF o por día; se agregan si hacen falta.

## R8. Reglas y propuestas

- **Decision**: reglas por cuenta, con una moneda de operación. Función pura y determinista:
  1. Valor de cada ETF incluido, sumando sus listados en la cuenta y convertido a la moneda de las reglas.
  2. **Aportación**: `faltante = objetivo × (valor + aportación) − valor del ETF`. En orden de mayor faltante, se compran los títulos enteros que quepan en el faltante, el dinero restante con costos, el límite por orden y lo que queda del límite mensual. La aportación efectiva es el menor entre el importe pedido y el efectivo disponible después de apartados.
  3. **Rebalanceo**: si algún ETF se desvía más que la tolerancia, se venden los títulos enteros que excedan el objetivo de cada ETF sobreponderado, sin rebasar los títulos disponibles en el listado elegido ni los límites por orden y mensual. Las compras se muestran como siguiente paso.
- **Compras después de ventas**: el dinero de una venta no está disponible hasta que liquida. La propuesta de rebalanceo prepara solo las ventas y calcula las compras previstas; cuando el efectivo esté disponible, se genera la aportación con él.
- **Reducciones**: si algo recorta la propuesta, `notes` dice qué fue.
- **Precio límite**: el último precio registrado. El usuario puede cambiarlo antes de aprobar.
- **Rationale**: el resultado se puede verificar a mano y es idéntico en el dashboard y con Claude.
- **Alternatives considered**: optimización matemática, difícil de explicar; combinar monedas, que exige órdenes de cambio de divisa; que Claude calcule, prohibido por el Principio VII.

La aportación periódica guarda días del mes, de 1 a 28 y máximo cuatro, lo que cubre mensual y quincenal. Al abrir la aplicación se avisa si, desde la última fecha programada y posterior a la captura de las reglas, no hay una propuesta de aportación **real**. Una de práctica no quita el aviso. Nada corre en segundo plano.

## R9. Impuesto estimado de una venta

- **Decision**: la ganancia estimada es el neto de la venta menos el costo promedio registrado. El impuesto usa una tasa que el usuario registra por listado, con país fiscal, vigencia y fuente. No se incluye ninguna. Sin tasa, el impuesto aparece como faltante; con pérdida, es cero.
- **Rationale**: el tratamiento cambia según el tipo de ETF, el mercado y la situación de cada persona. Suponer uno daría una cifra falsa. No considera el ajuste por inflación del costo, y la pantalla lo dice.
- **Alternatives considered**: incluir una tasa general para SIC y BMV, incorrecta para algunos ETF.

## R10. Modo de práctica

- **Decision**: cada orden nace como `real` o `practice` y no cambia. La práctica parte del libro real en memoria, le suma un efectivo ficticio y las ejecuciones de práctica, y usa las mismas funciones de costo y efectivo. Sus ejecuciones viven en una tabla propia que el cálculo real nunca lee. Los límites se aplican igual, contados aparte.
- **Reinicio**: la práctica se puede reiniciar. También se pide cuando un movimiento real hace imposible la secuencia de práctica.
- **Rationale**: se prueba el mismo código que se usará con dinero real (constitución, flujo de desarrollo) y el aislamiento se demuestra con una prueba: el portafolio no cambia (SC-008).
- **Alternatives considered**: otro espacio de trabajo de práctica, que obliga a capturar todo dos veces; una marca en los movimientos reales, donde olvidar un filtro contamina el libro.

## R11. Permiso de Claude

- **Decision**: agregar `can_prepare` a los tokens, falso para los existentes. Con él se permiten exactamente dos escrituras: `POST /orders` y `POST /order-proposals`. La lista de rutas permitidas sigue siendo cerrada. Máximo 20 órdenes pendientes preparadas con tokens por espacio; las del usuario no cuentan.
- **Rationale**: todo lo demás, incluida cualquier ruta futura, se rechaza por omisión y se audita. El tope evita que un error llene la pantalla de aprobación, sin impedir que el usuario prepare la suya.
- **Alternatives considered**: un segundo servidor MCP, que duplica instalación; ampliar `scope`, que redefine el contrato de 001.

## R12. Restauración de un respaldo

- **Decision**: al restaurar, además de revocar sesiones y tokens, se activa el paro en cada espacio y se anula todo segundo factor. Para quitar el paro hay que activar otro.
- **Rationale**: una aprobación o un límite ya retirado no debe revivir. Tampoco el factor de un teléfono perdido ni un código de recuperación ya usado.

## R13. Envío a Banamex

- **Decision**: no se construye. No hay cliente, credenciales, ruta ni interruptor para habilitarlo. Cuando exista documentación oficial será otra especificación, y partirá del estado `aprobada`.
- **Rationale**: Principio V. Un interruptor de una función inexistente solo sugiere que se puede activar.

## R14. Código reutilizable

- Suivi-Bourse, `packages/app/src/application/proposals.py`, y Fintrack, `backend/apps/portfolio/sale_simulation.py`, ambos MIT, se revisan como referencia del flujo de propuestas y de la simulación de ventas. Si se adapta algo, conserva su aviso.
- Alpaca MCP Server, MIT: solo la idea del identificador de cliente contra duplicados, aquí obligatorio.
