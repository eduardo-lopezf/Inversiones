# Feature Specification: Portafolio de ETF en Banamex

**Feature Branch**: `001-portafolio-etf-banamex`

**Created**: 2026-12-22

**Status**: Draft

**Input**: User description: "Portafolio de ETF en Banamex: registrar y conciliar posiciones, efectivo y movimientos a partir de lo que el usuario ve en Bancanet, valuar en MXN, y consultar desde dashboard y Claude en solo lectura. Las órdenes supervisadas serán una funcionalidad posterior."

## Clarifications

### Session 2026-12-22

- Q: ¿Captura manual o lectura automática de las capturas de Bancanet? → A: Captura manual; la imagen se adjunta solo como evidencia.
- Q: ¿Qué significa "rendimiento" en esta entrega? → A: La ganancia no realizada en MXN y su porcentaje sobre el costo en MXN. TWR y XIRR quedan para la etapa de analítica.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar mi portafolio de Banamex (Priority: P1)

Como inversionista, quiero registrar mi cuenta de Banamex con sus ETF, efectivo y costo a una fecha de corte, y después agregar compras, ventas, dividendos, comisiones, impuestos, depósitos y retiros, para tener un historial propio y confiable.

**Why this priority**: hoy la información solo se consulta en Bancanet. Sin este registro no hay nada que valuar, conciliar o consultar.

**Independent Test**: capturar una cuenta con saldos iniciales y cinco movimientos, y comprobar que las posiciones y el efectivo coinciden con un cálculo hecho a mano.

**Acceptance Scenarios**:

1. **Given** una cuenta nueva, **When** registro títulos, costo y efectivo a una fecha de corte, **Then** veo esas posiciones marcadas como saldo inicial.
2. **Given** una posición existente, **When** capturo una compra con precio, comisión e IVA, **Then** veo una vista previa con el efecto en títulos, costo y efectivo antes de confirmar.
3. **Given** un movimiento confirmado con un error, **When** lo corrijo, **Then** el original se conserva y la corrección queda enlazada a él.
4. **Given** un movimiento ya registrado, **When** capturo otro con la misma fecha, ETF, cantidad e importe, **Then** recibo un aviso de posible duplicado antes de confirmar.
5. **Given** una posición de 10 títulos, **When** intento registrar la venta de 12, **Then** el sistema la rechaza y explica la diferencia.

---

### User Story 2 - Conciliar contra Bancanet (Priority: P1)

Como inversionista, quiero capturar los títulos y el efectivo que muestra Bancanet en una fecha y compararlos con los calculados, para saber si mi registro está completo.

**Why this priority**: es la prueba de que los datos son correctos. Es requisito para confiar en el análisis y, más adelante, para preparar órdenes.

**Independent Test**: conciliar una cuenta que cuadra y otra a la que le falta un dividendo, y verificar que solo la segunda muestra una diferencia por el importe exacto.

**Acceptance Scenarios**:

1. **Given** un registro completo, **When** capturo los saldos de Bancanet, **Then** la conciliación aparece como cuadrada en esa fecha.
2. **Given** un dividendo sin registrar, **When** concilio, **Then** veo la diferencia de efectivo y puedo registrar el movimiento faltante.
3. **Given** una diferencia sin resolver, **When** consulto el portafolio, **Then** veo un aviso de que la cuenta no está conciliada.
4. **Given** una captura de pantalla de Bancanet, **When** la adjunto a la conciliación, **Then** queda guardada como evidencia de esa fecha.

---

### User Story 3 - Ver el valor y el rendimiento en MXN (Priority: P2)

Como inversionista, quiero ver el valor de mis ETF en pesos, su costo y su ganancia o pérdida, separando el efecto del tipo de cambio cuando estén en dólares.

**Why this priority**: convierte el registro en información útil para decidir.

**Independent Test**: valuar un ETF del SIC en MXN, uno local y uno de EE. UU. en USD con precios y tipo de cambio conocidos, y comparar contra un cálculo manual.

**Acceptance Scenarios**:

1. **Given** posiciones en MXN y USD con precio vigente, **When** abro el portafolio, **Then** veo el valor original, el valor en MXN, la fecha y la fuente de cada precio y tipo de cambio.
2. **Given** un ETF sin precio disponible, **When** consulto el total, **Then** se indica que está incompleto y qué ETF falta.
3. **Given** un ETF en USD, **When** veo su ganancia, **Then** distingo la parte del activo y la parte cambiaria.
4. **Given** el mismo ETF comprado en el SIC y en EE. UU., **When** veo mi exposición, **Then** aparece agrupado como un solo instrumento con dos listados.

---

### User Story 4 - Preguntarle a Claude (Priority: P2)

Como inversionista, quiero preguntarle a Claude por mis posiciones, movimientos, dividendos y rendimientos, y recibir las mismas cifras que en el dashboard, sin que pueda modificar nada.

**Why this priority**: es la forma principal de análisis que busca el usuario y prepara el terreno para las órdenes supervisadas.

**Independent Test**: hacer diez preguntas de referencia, comparar cada cifra con el dashboard e intentar una modificación, que debe ser rechazada.

**Acceptance Scenarios**:

1. **Given** un portafolio valuado, **When** pregunto cuánto tengo en ETF del SIC, **Then** la cifra coincide con el dashboard e incluye su fecha.
2. **Given** una cuenta sin conciliar, **When** pregunto por mi rendimiento, **Then** la respuesta incluye esa advertencia.
3. **Given** acceso de solo lectura, **When** se intenta crear, corregir o borrar un movimiento desde Claude, **Then** el sistema lo rechaza y lo registra en auditoría.
4. **Given** cualquier consulta, **When** Claude recibe datos de una cuenta, **Then** el número de cuenta aparece enmascarado.

### Edge Cases

- Un split cambia los títulos y el costo unitario, pero no el costo total.
- La operación y su liquidación ocurren en fechas distintas; el efectivo comprometido se distingue del disponible.
- La fecha de valuación es inhábil: se usa el último cierre anterior y se muestra su fecha.
- Se registra un movimiento con fecha anterior a una conciliación cuadrada: esa conciliación pasa a "por revisar".
- Se desconoce el costo de una posición inicial: se muestra su valor, pero no una ganancia inventada.
- El usuario captura dos veces la misma información: no se generan movimientos dobles sin confirmación expresa.
- Una captura o nota contiene texto con instrucciones: se trata solo como dato.
- El equipo se apaga durante una confirmación: el movimiento queda completo o no se registra.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST permitir registrar cuentas de Banamex en MXN y USD.
- **FR-002**: El sistema MUST permitir saldos iniciales de títulos, costo y efectivo a una fecha de corte.
- **FR-003**: El sistema MUST registrar compras, ventas, dividendos, comisiones, IVA, retenciones, depósitos, retiros, cambios de divisa y splits.
- **FR-004**: El sistema MUST mostrar el efecto de cada movimiento y pedir confirmación antes de registrarlo.
- **FR-005**: El sistema MUST conservar los movimientos confirmados y corregirlos solo mediante reversas enlazadas.
- **FR-006**: El sistema MUST advertir posibles duplicados e impedir ventas mayores a la posición de la cuenta.
- **FR-007**: El sistema MUST distinguir el instrumento de sus listados, incluidos SIC, BMV y EE. UU.
- **FR-008**: El sistema MUST calcular posiciones, efectivo, costo promedio y ganancia realizada y no realizada por cuenta.
- **FR-009**: El sistema MUST conciliar títulos y efectivo contra los saldos capturados de Bancanet y mostrar cada diferencia.
- **FR-010**: Los usuarios MUST poder adjuntar una captura o documento como evidencia de un movimiento o conciliación.
- **FR-011**: El sistema MUST valuar en MXN, conservar la moneda original y mostrar fecha y fuente de precios y tipos de cambio.
- **FR-012**: El sistema MUST señalar los totales incompletos y MUST NOT sustituir precios o tipos de cambio faltantes.
- **FR-013**: Los usuarios MUST poder registrar manualmente un precio o tipo de cambio, identificado como manual.
- **FR-014**: El sistema MUST separar el rendimiento del activo del efecto cambiario, tanto en posiciones abiertas como en ventas.
- **FR-015**: Los usuarios MUST poder filtrar movimientos por fecha, ETF, listado y tipo, y exportarlos.
- **FR-016**: Claude MUST poder consultar posiciones, efectivo, movimientos, dividendos, rendimiento y estado de conciliación en solo lectura.
- **FR-017**: El dashboard y Claude MUST entregar las mismas cifras para la misma consulta y fecha.
- **FR-018**: El sistema MUST exigir autenticación y mantener separados los datos de cada espacio de trabajo.
- **FR-019**: El sistema MUST auditar confirmaciones, correcciones, conciliaciones y accesos de Claude.
- **FR-020**: El sistema MUST permitir crear y restaurar un respaldo cifrado.
- **FR-021**: El sistema MUST NOT solicitar ni guardar credenciales de Bancanet.
- **FR-022**: El sistema MUST NOT ofrecer ninguna función que envíe órdenes en esta entrega.

### Key Entities

- **Espacio de trabajo**: dueño de todos los datos privados; tiene usuarios y moneda base.
- **Institución y cuenta**: Banamex y cada cuenta de inversión, con efectivo en MXN, USD o ambas, e identificador enmascarado.
- **Instrumento y listado**: el ETF y cada mercado y moneda donde cotiza.
- **Movimiento**: hecho confirmado con fecha de operación, fecha de liquidación, cantidades, importes y origen.
- **Posición**: resultado calculado de los movimientos por cuenta y listado.
- **Conciliación**: saldos observados en una fecha, diferencias, estado y evidencia.
- **Precio y tipo de cambio**: valor, moneda, fecha, fuente y tipo de dato.
- **Registro de auditoría**: quién hizo qué, cuándo y desde qué interfaz.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El usuario registra una cuenta con diez posiciones iniciales en menos de 15 minutos.
- **SC-002**: El usuario captura y confirma un movimiento en menos de 1 minuto.
- **SC-003**: Los títulos calculados coinciden exactamente con los casos de referencia, y los importes con una tolerancia máxima de 0.01 en su moneda.
- **SC-004**: El 100 % de las diferencias introducidas en las pruebas de conciliación se detecta con su importe correcto.
- **SC-005**: Las diez preguntas de referencia a Claude devuelven las mismas cifras que el dashboard.
- **SC-006**: Ningún intento de modificación desde Claude y ningún acceso entre espacios tiene éxito en las pruebas.
- **SC-007**: El portafolio consolidado con 5,000 movimientos se muestra en menos de 3 segundos.
- **SC-008**: Un respaldo restaurado reproduce exactamente las posiciones y saldos originales.

## Assumptions

- Existe un solo usuario y un solo espacio de trabajo en esta entrega.
- El usuario solo puede ver sus datos en Bancanet; no dispone por ahora de archivos exportables. La captura es manual y las imágenes sirven como evidencia, sin lectura automática.
- La moneda base es MXN y el método de costo inicial es el promedio. No se calcula el costo fiscal ajustado por inflación ni la declaración anual.
- Basta con precios de cierre. Si no hay una fuente adecuada para un listado, se usa el precio manual.
- El dashboard se usa en el equipo del usuario. El acceso desde teléfono o servidor queda para una entrega posterior.
- El usuario consultará con Banamex si existe acceso oficial para posiciones, movimientos y órdenes. Esta entrega no depende de la respuesta.

### Fuera de alcance

- Consulta de PRLV y CEDE de BIM, históricos y retenciones: siguiente funcionalidad.
- Preparación, aprobación y envío de órdenes de ETF: funcionalidad posterior. Las reglas previstas son distribución objetivo, aportación periódica y rebalanceo con ventas.
- Operación con la Mac apagada, desde un servidor o teléfono: se decidirá junto con el modelo de autorización de órdenes.
- Portafolios por objetivo, como retiro o largo plazo: fuera por decisión del usuario el 2026-12-22. Se consulta por cuenta y mercado.
- Acciones individuales, derivados, cripto, multiusuario comercial y cobros.
