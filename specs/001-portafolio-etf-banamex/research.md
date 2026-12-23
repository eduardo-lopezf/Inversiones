# Research: Portafolio de ETF en Banamex

**Fecha**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

Versiones consultadas ese día en PyPI, npm y endoflife.date. Se fijarán en archivos de bloqueo.

## R1. Plataforma

- **Decision**: Python 3.14, FastAPI 0.168, SQLAlchemy 2.1, Alembic 1.20, Pydantic 2.14, psycopg 3.3, PostgreSQL 18, Vue 3.5, TypeScript 6 y Vite 8. TypeScript 7 queda pendiente: `vue-tsc` 3.4 todavía no funciona con esa versión.
- **Rationale**: son versiones con soporte vigente. PostgreSQL 18 ya tiene varias correcciones; la 19 acaba de salir (19.0).
- **Alternatives considered**: PostgreSQL 17, válido pero con menos vida útil; SQLite, sin aislamiento por filas; Nuxt, porque no se necesita renderizado en servidor.

## R2. Contenedores

- **Decision**: dos servicios, `database` y `app`. `app` sirve la API y el dashboard ya compilado. Las migraciones corren como tarea de una sola ejecución. Solo se publica `127.0.0.1:8420`; la base no publica puerto.
- **Rationale**: un solo origen evita CORS, simplifica las cookies y reduce piezas.
- **Alternatives considered**: contenedor aparte para el frontend, sin beneficio con un usuario; worker, Redis o Celery, innecesarios porque no hay tareas pesadas.

## R3. Libro contable

- **Decision**: cada movimiento tiene un encabezado y una o más partidas (`legs`) con signo, de títulos o de efectivo. Posiciones, efectivo y costo se calculan al consultar; no se guardan.
- **Rationale**: una sola fuente de verdad. Recorrer 5,000 movimientos cabe en el objetivo de 3 segundos y se comprueba con una prueba. El libro se lee por columnas, no como objetos del ORM, que duplicaban el tiempo.
- **Alternatives considered**: tabla de posiciones, que puede desincronizarse; contabilidad completa de partida doble, con más complejidad de la que pide la especificación.

## R4. Correcciones y movimientos con fecha anterior

- **Decision**: corregir crea en una misma transacción una reversa, con la fecha de operación del original, y el movimiento nuevo. Todo registro nuevo vuelve a validar la línea de tiempo completa de la cuenta. Si afecta una fecha ya conciliada, esa conciliación pasa a `needs_review`.
- **Rationale**: conserva el historial y evita ventas en corto causadas por cambios retroactivos.
- **Alternatives considered**: editar con bitácora, prohibido por el Principio I.

## R5. Borrador y confirmación

- **Decision**: toda captura crea un borrador con su efecto calculado. Confirmar bloquea la cuenta, valida otra vez y registra. Confirmar dos veces devuelve el mismo movimiento.
- **Rationale**: cumple FR-004 y FR-006, y es la misma puerta que usarán después los conectores de BIM y las propuestas de Claude.
- **Alternatives considered**: vista previa solo en el navegador, que duplicaría lógica financiera.

## R6. Costo y efecto cambiario

- **Decision**: costo promedio por cuenta y listado. Comisión e IVA aumentan el costo en compras y reducen el ingreso en ventas. Para posiciones abiertas en USD:
  - `efecto_cambiario = costo_usd × (tc_actual − tc_costo)`
  - `efecto_activo = (valor_usd − costo_usd) × tc_actual`
  - `tc_costo = costo_mxn / costo_usd`

  Para ventas en USD, con el tipo de cambio de la venta:
  - `efecto_cambiario = costo_vendido_usd × (tc_venta − tc_costo)`
  - `efecto_activo = (ingreso_neto_usd − costo_vendido_usd) × tc_venta`

  El rendimiento de esta entrega es la ganancia no realizada en MXN y su porcentaje sobre el costo en MXN. TWR y XIRR quedan para analítica.
- **Rationale**: ambos efectos suman exactamente la ganancia total en MXN, sin residuo.
- **Alternatives considered**: mostrar el término cruzado aparte, más exacto pero difícil de leer; FIFO, que se puede agregar porque los movimientos conservan el detalle.

## R7. Decimales

- **Decision**: `NUMERIC(28,10)` en la base, `Decimal` en Python y cadenas en JSON. Se redondea solo al presentar, con mitad hacia arriba. El navegador da formato y no calcula.
- **Efectivo en centavos**: el importe bruto de una operación (títulos × precio) se redondea a 2 decimales al registrarla, porque así se mueve el dinero en la cuenta. Comisiones, IVA, retenciones y transferencias admiten como máximo 2 decimales.
- **Rationale**: evita errores de punto flotante en toda la ruta.
- **Alternatives considered**: enteros en centavos, insuficientes para precios y títulos fraccionarios.

## R8. Aislamiento por espacio

- **Decision**: `workspace_id` en cada tabla privada y en sus llaves foráneas compuestas, más Row-Level Security con `ENABLE` y `FORCE`. El espacio se fija por transacción con `set_config('app.workspace_id', …, true)`. La aplicación usa un rol sin propiedad de tablas, sin `SUPERUSER` y sin `BYPASSRLS`; las migraciones y el respaldo usan otros. Los roles se crean al iniciar la base. La consulta previa a conocer el espacio pasa por funciones `SECURITY DEFINER` acotadas. Permisos en [data-model.md](./data-model.md).
- **Rationale**: la [documentación de PostgreSQL](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) indica que dueños, superusuarios y roles con `BYPASSRLS` evitan las políticas normalmente. Sin espacio fijado, el resultado debe ser cero filas.
- **Alternatives considered**: solo filtros en código, donde un olvido expone datos; una base por cliente, prematuro.

## R9. Acceso y secretos

- **Decision**: contraseña local con Argon2id y sesión opaca en cookie `HttpOnly`, `SameSite=Strict`, con verificación de origen en cada escritura. Los tokens de API se guardan como hash, vencen, se pueden revocar y solo admiten el alcance `read`. Los secretos viven en el Keychain; un script los entrega a Compose como secretos y el MCP lee su token desde ahí.
- **Rationale**: los contenedores no pueden leer el Keychain, y el backend debe imponer el límite aunque el MCP falle.
- **Alternatives considered**: archivo `.env` con secretos, fácil de filtrar; OIDC, reservado para la etapa SaaS.

## R10. MCP

- **Decision**: proceso en el host por STDIO, con el SDK oficial `mcp` 2.4, que solo llama a la API con `GET`. Usa un paquete Python separado del backend.
- **Rationale**: Claude Code inicia el proceso directamente y no hay otro puerto abierto. El Python 3.11 instalado cumple el mínimo del SDK.
- **Alternatives considered**: MCP dentro del contenedor, con un arranque más frágil; HTTP con OAuth, reservado para operar desde un servidor.

## R11. Tipo de cambio

- **Decision**: FIX de Banxico, serie `SF43718`, con token opcional guardado en el Keychain y enviado en el encabezado `Bmx-Token`. El dashboard lo solicita al abrir el portafolio, como máximo una vez al día, y el usuario puede pedirlo cuando quiera. La primera consulta cubre desde 10 días antes del primer movimiento; las siguientes repiten la última semana por si hubo correcciones. Repetir la consulta no duplica datos y un error no bloquea el portafolio. Si falta, se permite captura manual.
- **Rationale**: es la fuente oficial. La [documentación del SIE](https://www.banxico.org.mx/SieAPIRest/service/v1/doc/consultaDatosSerieOp) publica límites muy superiores a este uso.
- **Alternatives considered**: solo captura manual, que queda como respaldo.
- **Pendiente antes de SaaS**: revisar la "Salvedad de uso" para redistribución.

## R12. Precios de ETF

- **Decision**: captura manual del precio de cierre, con fecha y fuente, detrás de una interfaz de proveedor. Las condiciones de uso de cada fuente, incluidas Banxico y la captura manual, se registran en `docs/data-sources.md`; una fuente sin registro no se habilita.
- **Rationale**: la [lista de precios 2026 de la BMV](https://bmv.com.mx/work/models/Grupo_BMV/Resource/1192/10/images/LISTA%20DE%20PRECIOS%20BASES%20DE%20DATOS%202026.pdf) muestra cierres diarios del SIC en 1,900 USD, y cobra aparte la redistribución. No se confirmó una fuente con licencia adecuada para uso personal.
- **Alternatives considered**: fuentes no oficiales, sin condiciones claras; estimar SIC como precio en USD por tipo de cambio, que podría agregarse identificado como estimado.

## R13. Evidencias

- **Decision**: PNG, JPEG o PDF de hasta 10 MB, verificados por contenido, guardados en un volumen, en una carpeta por espacio y con nombre igual a su SHA-256. No se analizan ni se exponen al MCP.
- **Rationale**: cumple FR-010 y evita que una imagen con instrucciones o datos personales llegue a Claude.
- **Alternatives considered**: guardarlos en la base, que hace más pesados los respaldos y consultas.

## R14. Respaldos

- **Decision**: un script genera un archivo con el volcado de la base y las evidencias, cifrado con `age` desde el contenedor. El volcado usa el rol `backup`, porque RLS impediría que el rol de la aplicación lo hiciera completo. La llave privada queda en el Keychain y el usuario guarda una copia fuera de la Mac. El archivo incluye la huella de cada tabla, tomada en la misma instantánea que el volcado. La restauración usa una base aparte, compara las huellas y solo entonces la pone en uso. Revoca sesiones y tokens, para que no reviva un acceso ya revocado.
- **Rationale**: cifrado autenticado y sin instalar nada en la Mac. Sin la copia externa de la llave, perder la Mac haría inútil el respaldo.
- **Alternatives considered**: `openssl enc`, sin autenticación de integridad; depender solo de Time Machine.

## R15. Pruebas

- **Decision**: pytest con PostgreSQL real, Hypothesis para las propiedades del libro, Vitest para componentes y Playwright para los cuatro recorridos.
- **Rationale**: el aislamiento y los permisos no se pueden comprobar con una base simulada.
- **Alternatives considered**: SQLite en pruebas, que no tiene RLS.

## R16. Código de terceros

- **Decision**: backend y modelo de datos propios, adaptando piezas concretas con licencia permisiva:

| Origen (commit) | Licencia | Pieza | Uso |
|---|---|---|---|
| Fintrack (`7e340e3`) | MIT | `backend/apps/portfolio/services.py` (`_process_wac`) y `tests/test_fifo.py` | Costo promedio y casos de prueba, separando por cuenta y listado |
| Fintrack (`7e340e3`) | MIT | `backend/apps/core/authentication.py` | Reglas del token de solo lectura |
| Fintrack (`7e340e3`) | MIT | `mcp/fintrack_mcp/client.py` | Base del cliente MCP |
| Suivi-Bourse (`cf63343`) | MIT | `packages/app/src/application/access_tokens.py` | Hash, vencimiento y último uso de tokens |
| Alpaca MCP (`9daa38c`) | MIT | `src/alpaca_mcp_server/security.py` y su prueba | Sobre de datos no confiables |

  Cada archivo adaptado indica origen y commit, y `THIRD_PARTY_NOTICES.md` conserva el aviso de licencia. Lo tomado de Open Stocks MCP sigue además las condiciones de Apache-2.0. LibreFolio es AGPL y no se copia ni se traduce.
- **Rationale**: ahorra trabajo en piezas aisladas y mantiene abierta la opción de SaaS.
- **Alternatives considered**: partir de un proyecto completo, descartado porque ninguno separa listados SIC y EE. UU. con conciliación.
