# Feature Specification: Órdenes supervisadas de ETF

**Feature Branch**: `003-ordenes-etf`

**Created**: 2026-12-24

**Status**: Draft

**Input**: User description: "Que Claude prepare órdenes de compra y venta de ETF en Banamex según mis reglas, y que solo se realicen con mi autorización."

## Clarifications

### Session 2026-12-24

- Q: ¿Existe una API oficial de Banamex para enviar órdenes? → A: Aún no hay respuesta. El envío queda deshabilitado: el usuario captura en Bancanet la orden aprobada.
- Q: ¿Cómo se autoriza? → A: Orden por orden. Cambiar cualquier término invalida la aprobación.
- Q: ¿Cómo se confirma la identidad al aprobar? → A: Con un código temporal de 6 dígitos de una aplicación de autenticación.
- Q: ¿Desde dónde se aprueba? → A: Solo desde la Mac en esta entrega.
- Q: ¿Qué reglas se siguen? → A: Distribución objetivo, aportación periódica y rebalanceo con ventas (respuesta del 2026-12-22).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Preparar, aprobar y registrar una orden (Priority: P1)

Como inversionista, quiero preparar una orden de ETF, revisar su costo y sus límites, aprobarla con mi código y registrar lo que Banamex ejecutó, para que ninguna operación ocurra sin mi autorización ni quede fuera de mi historial.

**Why this priority**: es el recorrido completo y seguro de una orden. Las reglas y Claude solo agregan formas de prepararla.

**Independent Test**: preparar una compra, aprobarla, registrar una ejecución parcial y después el resto, y comprobar que efectivo, títulos y estado coinciden con un cálculo hecho a mano.

**Acceptance Scenarios**:

1. **Given** una cuenta con efectivo disponible, **When** preparo una compra de 19 títulos con precio límite de 500.00, comisión de 0.25 % e IVA de 16 %, **Then** veo un importe de 9,500.00, comisión de 23.75, IVA de 3.80, total de 9,527.55 y el efectivo que quedaría.
2. **Given** una orden preparada, **When** la apruebo con un código válido, **Then** queda aprobada con fecha, persona y términos exactos, y veo los datos para capturarla en Bancanet.
3. **Given** una orden aprobada, **When** cambio el ETF, la cuenta, la operación, la cantidad, el precio límite o la vigencia, **Then** la aprobación se invalida y debo aprobarla de nuevo.
4. **Given** una orden aprobada, **When** indico que la capturé en Bancanet, **Then** aparece como pendiente de ejecución y su efectivo o sus títulos siguen apartados.
5. **Given** una orden capturada, **When** registro que se ejecutaron 10 de 19 títulos, **Then** reviso y confirmo ese movimiento con la vista previa habitual, y la orden queda como parcial con 9 títulos pendientes.
6. **Given** una ejecución con precio o cantidad fuera de lo aprobado, **When** la registro, **Then** el hecho se puede registrar y la diferencia queda señalada.
7. **Given** una venta mayor a los títulos disponibles o una compra mayor al efectivo disponible, **When** intento aprobarla, **Then** se rechaza y se explica el faltante.
8. **Given** el paro general activado, **When** alguien intenta preparar o aprobar una orden, **Then** se rechaza, y las aprobadas sin capturar pierden su aprobación.

---

### User Story 2 - Definir límites y reglas (Priority: P1)

Como inversionista, quiero definir qué ETF se pueden operar y cuánto como máximo, para acotar el daño de cualquier error.

**Why this priority**: los límites deben existir antes de que cualquiera, incluido Claude, prepare órdenes reales.

**Independent Test**: fijar límites y comprobar que se rechaza una orden que rebasa cada uno, también cuando varias órdenes lo rebasan juntas.

**Acceptance Scenarios**:

1. **Given** ningún límite configurado, **When** intento preparar una orden real, **Then** se rechaza y se me pide configurarlos.
2. **Given** una lista de ETF permitidos, **When** preparo una orden de otro ETF, **Then** se rechaza.
3. **Given** un máximo por orden y por mes, **When** una orden rebasa cualquiera, contando las que están en curso, **Then** se rechaza y veo cuánto queda disponible.
4. **Given** límites vigentes, **When** los amplío, **Then** se me pide el código de 6 dígitos y el cambio queda auditado.
5. **Given** una distribución objetivo, **When** la suma de porcentajes no es 100, **Then** no se puede guardar.

---

### User Story 3 - Practicar sin dinero (Priority: P1)

Como inversionista, quiero recorrer todo el proceso en modo de práctica, para comprobar las reglas y mi forma de aprobar antes de operar con dinero real.

**Why this priority**: la constitución exige probar en simulación toda función con dinero real, y sin práctica no se habilitan las órdenes reales.

**Independent Test**: completar una compra y una venta de práctica y comprobar que el portafolio, el efectivo y los límites reales no cambian.

**Acceptance Scenarios**:

1. **Given** el modo de práctica, **When** ejecuto una orden, **Then** su resultado se simula y no llega al historial real.
2. **Given** órdenes de práctica y reales, **When** las consulto, **Then** se distinguen siempre, también en las respuestas a Claude.
3. **Given** que no he completado una compra y una venta de práctica, **When** intento habilitar las órdenes reales, **Then** se me pide completarlas.

---

### User Story 4 - Generar propuestas con mis reglas (Priority: P2)

Como inversionista, quiero que la aplicación calcule qué órdenes me acercan a mi distribución objetivo con mi aportación o mediante ventas, para no hacer las cuentas a mano.

**Why this priority**: es la estrategia que pidió el usuario y necesita las historias 1 y 2.

**Independent Test**: comparar las propuestas de aportación y de rebalanceo con casos calculados a mano.

**Acceptance Scenarios**:

1. **Given** 100 títulos del ETF A a 500.00 y 200 del ETF B a 250.00, un objetivo de 60 % y 40 %, y una aportación de 10,000.00 con los costos del ejemplo anterior, **When** genero la propuesta, **Then** recibo una compra de 19 títulos de A por 9,527.55, ninguna de B y un sobrante de 472.45.
2. **Given** un ETF que se desvía más que mi tolerancia y el rebalanceo con ventas habilitado, **When** genero la propuesta, **Then** veo las ventas y compras necesarias, la ganancia o pérdida estimada y su efecto fiscal, identificado como estimado.
3. **Given** el rebalanceo con ventas deshabilitado, **When** genero una propuesta, **Then** nunca incluye ventas.
4. **Given** un precio o tipo de cambio faltante o antiguo, **When** genero la propuesta, **Then** no se calcula y se indica qué dato actualizar.
5. **Given** una aportación periódica, **When** abro la aplicación y ya corresponde, **Then** veo un aviso para generar la propuesta, y nada se prepara solo.
6. **Given** una propuesta, **When** la acepto, **Then** cada orden se aprueba por separado.

---

### User Story 5 - Pedirle a Claude que prepare órdenes (Priority: P2)

Como inversionista, quiero pedirle a Claude que prepare órdenes según mis reglas o mis instrucciones, y aprobarlas yo en el dashboard.

**Why this priority**: es el uso que pidió el usuario, sobre controles que ya deben funcionar.

**Independent Test**: pedir a Claude una propuesta y una orden puntual, comparar sus cifras con el dashboard e intentar desde Claude aprobar, ampliar límites y desactivar el paro, que deben ser rechazados.

**Acceptance Scenarios**:

1. **Given** un acceso con permiso para preparar, **When** pido la propuesta de mi aportación, **Then** Claude muestra las mismas órdenes que el dashboard y quedan pendientes de aprobación.
2. **Given** un acceso de solo lectura, **When** Claude intenta preparar una orden, **Then** se rechaza y queda auditado.
3. **Given** cualquier acceso de Claude, **When** intenta aprobar, marcar como capturada, registrar una ejecución, cambiar límites o reglas, o tocar el paro general, **Then** se rechaza y queda auditado.
4. **Given** una orden preparada por Claude, **When** la abro en el dashboard, **Then** veo que la preparó Claude, el motivo que dio y las reglas que cumple.
5. **Given** una petición repetida con el mismo identificador, **When** Claude la envía otra vez, **Then** no se crea una segunda orden.

### Edge Cases

- Dos órdenes usan el mismo efectivo o los mismos títulos: lo apartado por la primera no está disponible para la segunda.
- La orden vence sin ejecutarse: libera lo apartado. Si ya estaba capturada en Bancanet, pide confirmar allí lo ocurrido antes de cerrarla.
- El usuario cancela en Bancanet una orden con ejecución parcial: se conserva lo ejecutado y se libera el resto.
- El precio, el efectivo o los límites cambian entre la preparación y la aprobación: todo se vuelve a validar al aprobar.
- El código es incorrecto varias veces: la aprobación se bloquea por un tiempo y queda auditada. Un código ya usado no sirve otra vez.
- Se pierde el teléfono con el código: existe un medio de recuperación de un solo uso que el usuario guardó al activarlo.
- La aprobación se envía dos veces: solo se registra una.
- Un split ocurre con una orden en curso: la orden pide revisión y no se ajusta sola.
- La ejecución ya se había capturado a mano en Movimientos: se avisa del posible duplicado y se puede ligar a la orden.
- La aportación supera el efectivo disponible o lo que queda del límite mensual: la propuesta se reduce y explica por qué.
- Se restaura un respaldo: hay paro, y el usuario activa de nuevo su segundo factor.
- La aportación no alcanza para un título completo: la propuesta queda vacía y lo explica.
- El motivo o una nota contiene instrucciones: se trata solo como texto.
- El paro general se activa con órdenes ya capturadas en Bancanet: se listan para que el usuario las cancele allí, porque la aplicación no puede hacerlo.

## Requirements *(mandatory)*

### Functional Requirements

**Órdenes**

- **FR-001**: El sistema MUST permitir preparar órdenes de compra y venta de ETF con cuenta, ETF y mercado, cantidad entera, precio límite, moneda y vigencia. MUST NOT aceptar órdenes sin precio límite.
- **FR-002**: El sistema MUST mostrar importe, comisión, IVA, total, efectivo o títulos resultantes y límites consumidos antes de aprobar.
- **FR-003**: El sistema MUST apartar el efectivo de las compras y los títulos de las ventas aprobadas hasta que se ejecuten, cancelen o venzan.
- **FR-004**: Cada orden MUST tener un identificador único y un historial de estados que no se edita ni se borra. Repetir una petición MUST NOT duplicar una orden.
- **FR-005**: El sistema MUST distinguir los estados preparada, aprobada, capturada, parcial, ejecutada, cancelada, rechazada y vencida, y MUST NOT dar por ejecutada una orden sin que el usuario registre el resultado.
- **FR-006**: El registro de una ejecución MUST usar la vista previa y confirmación del historial y quedar ligado a su orden, aunque difiera de lo aprobado, y señalar esa diferencia.

**Autorización**

- **FR-007**: Cada orden MUST aprobarse de forma individual por el usuario en el dashboard, con su sesión y un código temporal de 6 dígitos.
- **FR-008**: La aprobación MUST cubrir los términos exactos y MUST invalidarse si cambia cualquiera o si termina su vigencia.
- **FR-009**: El sistema MUST volver a validar fondos, títulos, precios y límites al aprobar.
- **FR-010**: Un código MUST servir una sola vez. Los intentos fallidos repetidos, también de contraseña o recuperación, MUST bloquear temporalmente ese medio.
- **FR-011**: El usuario MUST poder activar, recuperar y reemplazar su segundo factor sin exponer su clave en registros, respuestas a Claude ni pantallas posteriores.

**Límites y reglas**

- **FR-012**: El sistema MUST exigir ETF permitidos, máximo por orden y máximo mensual antes de habilitar órdenes reales, y MUST contar las órdenes en curso.
- **FR-013**: Ampliar límites, agregar ETF permitidos, habilitar órdenes reales y quitar el paro general MUST requerir el código de 6 dígitos. Activar el paro o reducir límites MUST NOT requerirlo.
- **FR-014**: El paro general MUST impedir preparar y aprobar órdenes e invalidar las aprobadas sin capturar.
- **FR-015**: El usuario MUST poder definir distribución objetivo, tolerancia, aportación periódica y si se permiten ventas. El sistema MUST NOT sugerir ETF ni porcentajes.
- **FR-016**: El sistema MUST calcular las propuestas con títulos enteros, sin rebasar el efectivo ni los límites, y explicar cada orden y el sobrante.
- **FR-017**: El sistema MUST NOT generar propuestas con precios o tipos de cambio faltantes o más antiguos que el máximo definido por el usuario.
- **FR-018**: Las ventas MUST mostrar la ganancia o pérdida estimada con el costo registrado. El impuesto estimado MUST indicar tasa, país, vigencia y fuente, o mostrarse como faltante.

**Claude, práctica y seguridad**

- **FR-019**: Claude MUST poder consultar reglas, límites y órdenes y, solo con un acceso que el usuario habilite para ello, preparar órdenes. Los accesos existentes MUST seguir siendo de solo lectura.
- **FR-020**: Claude MUST NOT aprobar, marcar como capturadas ni registrar ejecuciones, ni modificar reglas, límites, accesos, segundo factor o paro general.
- **FR-021**: El sistema MUST identificar quién preparó cada orden y su motivo, tratado como texto no confiable.
- **FR-022**: El modo de práctica MUST recorrer el mismo proceso sin afectar historial, efectivo, títulos ni límites reales, y MUST distinguirse siempre.
- **FR-023**: El sistema MUST exigir una compra y una venta de práctica completas antes de habilitar órdenes reales.
- **FR-024**: El sistema MUST NOT enviar órdenes a Banamex, ni solicitar o guardar sus credenciales. El envío MUST permanecer deshabilitado hasta contar con documentación oficial y autorización contractual.
- **FR-025**: Órdenes, aprobaciones, reglas y límites MUST quedar separados por espacio de trabajo, auditados e incluidos en los respaldos.

### Key Entities

- **Orden**: intención de comprar o vender un ETF con términos exactos, origen, motivo, modo real o de práctica y estado.
- **Aprobación**: autorización de una persona sobre los términos exactos de una orden, con fecha, vigencia y resultado.
- **Ejecución**: resultado que reportó Banamex, ligado a la orden y a su movimiento en el historial.
- **Límites**: ETF permitidos y montos máximos por orden y por mes, con sus versiones.
- **Reglas de inversión**: distribución objetivo, tolerancia, aportación periódica y permiso de ventas.
- **Propuesta**: conjunto de órdenes calculado con las reglas y los datos de una fecha; no autoriza nada.
- **Segundo factor**: medio de confirmación del usuario y sus códigos de recuperación.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El usuario revisa y aprueba una orden ya preparada en menos de 1 minuto.
- **SC-002**: Los importes y propuestas coinciden con los casos calculados a mano, con una tolerancia máxima de 0.01 en importes y ninguna en títulos.
- **SC-003**: En las pruebas, ninguna orden llega a aprobada sin una sesión del usuario y un código válido.
- **SC-004**: El 100 % de los cambios a los términos de una orden aprobada invalida su aprobación.
- **SC-005**: Ningún intento desde Claude de aprobar o modificar controles, y ningún acceso entre espacios, tiene éxito en las pruebas.
- **SC-006**: El 100 % de las órdenes que rebasan un límite, solas o en conjunto y también al llegar al mismo tiempo, se rechaza.
- **SC-007**: Enviar varias veces la misma petición produce una sola orden y una sola aprobación.
- **SC-008**: Las órdenes de práctica no cambian ninguna cifra real del portafolio.
- **SC-009**: Un respaldo restaurado reproduce exactamente órdenes, aprobaciones, reglas y límites, y ninguna aprobación ni segundo factor anterior queda vigente después de restaurarlo.
- **SC-010**: La lista de órdenes y una propuesta se muestran en menos de 3 segundos con 5,000 movimientos y 500 órdenes.

## Assumptions

- El usuario captura en Bancanet las órdenes aprobadas y después registra el resultado.
- Solo hay órdenes con precio límite y títulos enteros, vigentes por un día hábil salvo que el usuario indique otra fecha.
- Comisión e IVA los configura el usuario por cuenta, según su contrato con Banamex.
- La distribución objetivo se aplica al valor de los ETF incluidos en ella, sin contar BIM, otros ETF ni efectivo distinto de la aportación.
- La aportación se asigna primero al ETF con mayor faltante respecto a su objetivo. No se compran ETF que ya lo rebasan.
- El mismo ETF en el SIC y en Estados Unidos cuenta como uno para la distribución. El usuario elige en qué mercado se opera cada uno.
- Los límites se expresan en MXN y las órdenes en USD usan el tipo de cambio registrado.
- El máximo mensual suma compras y ventas del mes calendario: lo ejecutado más lo que está en curso.
- Una orden está en curso cuando está aprobada, capturada o parcial; cuenta solo su cantidad pendiente.
- Los precios se capturan a mano, así que una propuesta requiere actualizarlos antes.
- Las propuestas aplican reglas del usuario. No son asesoría financiera ni fiscal.

### Fuera de alcance

- Envío, consulta y cancelación automática de órdenes, mientras no exista una API oficial.
- Aprobación desde el teléfono y operación con la Mac apagada: entrega 4.
- Aprobación por plan o mandato general.
- Órdenes a mercado, ventas en corto, margen, derivados y fracciones de título.
- Acciones, fondos y renta fija.
- Recomendaciones de ETF, momento de compra o porcentajes.
