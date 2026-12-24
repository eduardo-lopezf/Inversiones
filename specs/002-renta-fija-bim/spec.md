# Feature Specification: Renta fija en BIM

**Feature Branch**: `002-renta-fija-bim`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Consultar mis inversiones de BIM: contratos PRLV y CEDE, históricos, vencimientos, intereses y retenciones, desde el dashboard y desde Claude en solo lectura."

## Clarifications

### Session 2026-12-23

- Q: ¿Cómo entran los datos? → A: Captura manual con el PDF como evidencia. La lectura automática de PDF se agrega cuando existan muestras sin datos personales.
- Q: ¿A dónde llegan los intereses y el capital? → A: A una cuenta en BIM, donde quedan como efectivo.
- Q: ¿Qué sucede al vencimiento? → A: El contrato se paga y termina. Si el usuario reinvierte, contrata otra inversión.
- Q: ¿Desde cuándo se quiere el histórico? → A: Todo el historial, según los documentos que se conserven.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar mis contratos y lo que pagaron (Priority: P1)

Como inversionista, quiero registrar cada PRLV y CEDE con su capital, tasa y fechas, y después los intereses, retenciones y vencimientos que BIM realmente pagó, para tener el historial completo de mi renta fija.

**Why this priority**: sin contratos ni pagos no hay nada que consultar, conciliar o proyectar.

**Independent Test**: capturar un PRLV ya vencido y un CEDE vigente con tres pagos mensuales, y comprobar que el capital invertido, el efectivo, los intereses y las retenciones coinciden con un cálculo hecho a mano.

**Acceptance Scenarios**:

1. **Given** efectivo suficiente en la cuenta de BIM, **When** registro un PRLV, **Then** veo antes de confirmar que el efectivo baja y el capital invertido sube por el mismo importe.
2. **Given** un PRLV de 100,000.00 al 10 % anual a 91 días, con interés sobre 360 días y retención anual de 0.90 % del capital sobre 365 días, **When** consulto su proyección, **Then** veo un interés bruto de 2,527.78, una retención de 224.38 y un neto de 2,303.40, identificados como estimados.
3. **Given** un CEDE con pagos mensuales, **When** abro el contrato, **Then** veo cada fecha de pago con lo esperado, lo pagado o su falta de registro.
4. **Given** un pago esperado, **When** capturo un importe distinto según el estado de cuenta, **Then** se registra el importe del documento y se muestra la diferencia con lo esperado.
5. **Given** un PRLV que venció, **When** registro su pago, **Then** el capital y el interés neto pasan a efectivo y el contrato queda como terminado.
6. **Given** un contrato de años anteriores con todos sus pagos, **When** lo capturo, **Then** puedo revisar y confirmar el contrato y sus pagos en una sola vista previa.
7. **Given** un pago confirmado con un error, **When** lo corrijo, **Then** el original se conserva y la corrección queda enlazada a él.
8. **Given** un contrato ya registrado, **When** capturo otro con la misma cuenta, fecha, capital, tasa y plazo, **Then** recibo un aviso de posible duplicado.

---

### User Story 2 - Conciliar contra el estado de cuenta (Priority: P1)

Como inversionista, quiero comparar el capital de cada contrato y el efectivo que muestra mi estado de cuenta de BIM con lo que tengo registrado, para saber si falta algo.

**Why this priority**: es la prueba de que el historial es correcto, sobre todo al capturar varios años.

**Independent Test**: conciliar una cuenta que cuadra y otra a la que le falta un pago mensual de un CEDE, y verificar que solo la segunda muestra una diferencia por el importe neto exacto.

**Acceptance Scenarios**:

1. **Given** un registro completo, **When** capturo los saldos del estado de cuenta a su fecha de corte, **Then** la conciliación aparece como cuadrada.
2. **Given** un pago sin registrar, **When** concilio, **Then** veo la diferencia y puedo registrar el pago desde ahí.
3. **Given** un contrato que aparece en el estado de cuenta y no en mi registro, **When** concilio, **Then** puedo señalarlo como diferencia y registrarlo.
4. **Given** un estado de cuenta en PDF, **When** lo adjunto, **Then** queda como evidencia de esa conciliación.

---

### User Story 3 - Consultar vencimientos, intereses y retenciones (Priority: P2)

Como inversionista, quiero ver qué vence pronto, cuánto he cobrado, cuánto me retuvieron y cuánto espero recibir, para planear mi liquidez y revisar mi constancia fiscal.

**Why this priority**: es la razón principal por la que se pidió integrar BIM.

**Independent Test**: con contratos conocidos de dos años, comparar contra un cálculo manual el calendario, los totales por año y el portafolio consolidado con Banamex.

**Acceptance Scenarios**:

1. **Given** varios contratos vigentes, **When** abro el calendario, **Then** veo por fecha los pagos y vencimientos futuros, con su importe estimado.
2. **Given** pagos de un año, **When** consulto ese ejercicio, **Then** veo intereses brutos, retención de ISR y neto, por contrato y en total.
3. **Given** los importes de mi constancia fiscal de un año, **When** los capturo, **Then** veo la diferencia contra lo registrado en intereses y retenciones.
4. **Given** cuentas en Banamex y BIM, **When** abro el portafolio, **Then** el total en MXN incluye ambas y distingue ETF, renta fija y efectivo.
5. **Given** un contrato vigente, **When** veo su valor, **Then** distingo el capital del interés devengado estimado, que no se suma al total del portafolio.
6. **Given** un contrato con fecha de vencimiento pasada y sin pago registrado, **When** abro el portafolio, **Then** veo un aviso y el contrato no se da por pagado.

---

### User Story 4 - Preguntarle a Claude por BIM (Priority: P2)

Como inversionista, quiero preguntarle a Claude por mis contratos, vencimientos, intereses y retenciones, y recibir las mismas cifras que en el dashboard.

**Why this priority**: es el uso conversacional que pidió el usuario, sobre datos que ya existen.

**Independent Test**: hacer diez preguntas de referencia sobre BIM, comparar cada cifra con el dashboard e intentar una modificación, que debe ser rechazada.

**Acceptance Scenarios**:

1. **Given** contratos vigentes, **When** pregunto qué vence en los próximos 90 días, **Then** recibo los mismos contratos e importes que muestra el calendario.
2. **Given** pagos registrados, **When** pregunto cuánto ISR me retuvieron en un año, **Then** la cifra coincide con el dashboard.
3. **Given** una proyección, **When** Claude la recibe, **Then** llega identificada como estimada y con los supuestos usados.
4. **Given** acceso de solo lectura, **When** se intenta registrar o corregir un contrato desde Claude, **Then** el sistema lo rechaza y lo audita.

---

### User Story 5 - Leer los PDF de BIM (Priority: P3)

Como inversionista, quiero entregar un estado de cuenta o contrato en PDF y revisar los registros propuestos, para no capturarlos a mano.

**Why this priority**: ahorra trabajo, pero depende de conocer el formato real y no bloquea lo demás.

**Independent Test**: procesar muestras anonimizadas y comparar cada registro propuesto con el documento.

**Acceptance Scenarios**:

1. **Given** un PDF reconocido, **When** lo entrego, **Then** veo los registros propuestos y nada se guarda en el historial hasta que confirmo.
2. **Given** un dato ilegible, **When** se procesa el PDF, **Then** aparece como pendiente de capturar, nunca inventado.
3. **Given** un documento ya procesado, **When** lo entrego otra vez, **Then** se avisa y no se duplican registros.
4. **Given** un PDF con formato desconocido, **When** lo entrego, **Then** se rechaza con una explicación y puedo usarlo como evidencia.

### Edge Cases

- El vencimiento o pago cae en día inhábil: el pago se registra con su fecha real y conserva la fecha programada.
- Un contrato cruza de un año a otro: la retención estimada usa la tasa vigente de cada año para los días que le corresponden.
- No existe la tasa de retención de un año: la proyección muestra el interés bruto e indica que falta la retención.
- El último periodo de un CEDE tiene más o menos días que los demás.
- Faltan documentos antiguos: el usuario puede empezar un contrato ya iniciado con su capital a una fecha de corte, y el historial anterior aparece como incompleto.
- BIM paga antes del vencimiento o devuelve capital de forma parcial: se registra lo ocurrido, el capital restante queda correcto y, si ya no queda capital, los pagos posteriores dejan de esperarse.
- Al vencer se registra solo el interés: el capital sigue pendiente y el contrato aparece como vencido.
- Se registra un pago con fecha anterior a una conciliación cuadrada: esa conciliación pasa a "por revisar".
- Se registra un contrato sin efectivo suficiente en esa fecha, por ejemplo porque falta el depósito que lo pagó: el sistema lo advierte y muestra el faltante antes de confirmar.
- Se intenta registrar una devolución mayor al capital vigente del contrato: el sistema la rechaza.
- Un documento contiene texto con instrucciones: se trata solo como dato.

## Requirements *(mandatory)*

### Functional Requirements

**Contratos y pagos**

- **FR-001**: El sistema MUST permitir registrar cuentas de BIM en MXN con su efectivo.
- **FR-002**: El sistema MUST permitir registrar contratos PRLV y CEDE con capital, tasa anual fija, fecha de inicio, fecha de vencimiento, base de días y, en el CEDE, fechas de pago.
- **FR-003**: El sistema MUST registrar la contratación, el pago de intereses, la retención de ISR y la devolución total o parcial de capital, cada uno ligado a su contrato.
- **FR-004**: El sistema MUST proponer el calendario de pagos de cada contrato y permitir ajustar sus fechas a las del documento.
- **FR-005**: El sistema MUST usar los importes del documento como hechos y MUST NOT registrar un pago solo porque llegó su fecha.
- **FR-006**: El sistema MUST mostrar la diferencia entre cada pago esperado y el registrado.
- **FR-007**: El sistema MUST mostrar una vista previa y pedir confirmación antes de registrar, y permitir confirmar juntos un contrato y sus pagos históricos: se registran todos o ninguno.
- **FR-008**: El sistema MUST conservar lo confirmado, corregir los movimientos solo mediante reversas enlazadas y las condiciones del contrato mediante versiones, y advertir posibles duplicados.
- **FR-009**: El sistema MUST permitir iniciar un contrato a una fecha de corte y señalar que su historial previo está incompleto.
- **FR-010**: Los usuarios MUST poder adjuntar contratos, estados de cuenta y constancias como evidencia.

**Cálculo**

- **FR-011**: El sistema MUST calcular interés bruto, retención y neto esperados según la tasa, los días y la base del contrato, e identificarlos como estimados.
- **FR-012**: El sistema MUST conservar la tasa de retención de ISR por año, con su fuente, y MUST NOT suponer una tasa faltante.
- **FR-013**: El sistema MUST mostrar por separado el capital vigente y el interés devengado estimado. Este último MUST NOT sumarse al total del portafolio.

**Conciliación y consulta**

- **FR-014**: El sistema MUST conciliar el capital por contrato y el efectivo contra el estado de cuenta, y mostrar cada diferencia.
- **FR-015**: El sistema MUST mostrar un calendario de pagos y vencimientos futuros, y advertir siempre sobre lo vencido sin registrar, aunque quede fuera del periodo consultado.
- **FR-016**: El sistema MUST mostrar intereses, retenciones y netos por periodo, año y contrato, y permitir exportarlos.
- **FR-017**: El sistema MUST permitir comparar un año contra los importes de su constancia fiscal.
- **FR-018**: El portafolio MUST consolidar Banamex y BIM en MXN y distinguir ETF, renta fija y efectivo.
- **FR-019**: Claude MUST poder consultar contratos, calendario, intereses, retenciones y conciliación en solo lectura, con las mismas cifras que el dashboard y sin números de cuenta o contrato completos.
- **FR-020**: Los datos de BIM MUST quedar separados por espacio de trabajo, auditados e incluidos en los respaldos, igual que los de Banamex.
- **FR-021**: El sistema MUST NOT solicitar ni guardar credenciales de BIM, ni contratar, renovar o cancelar inversiones.

**Lectura de documentos**

- **FR-022**: El sistema MUST convertir un PDF reconocido en registros propuestos que sigan la misma vista previa y confirmación que la captura manual.
- **FR-023**: El sistema MUST señalar los datos que no pudo leer, reconocer documentos repetidos y rechazar formatos desconocidos.

### Key Entities

- **Contrato de renta fija**: PRLV o CEDE de una cuenta, con capital, tasa, base de días, inicio, vencimiento, estado e identificador enmascarado.
- **Pago esperado**: fecha programada e importes estimados de un contrato; no afecta saldos.
- **Movimiento de renta fija**: hecho confirmado de contratación, interés, retención o devolución de capital.
- **Tasa de retención**: porcentaje anual sobre el capital, con país, año y fuente.
- **Constancia anual**: intereses y retenciones que reporta BIM para un ejercicio.
- **Conciliación**: saldos del estado de cuenta, incluido el capital por contrato, comparados con el registro.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El usuario registra un PRLV vencido con su pago en menos de 2 minutos.
- **SC-002**: El usuario registra un CEDE con doce pagos mensuales en menos de 5 minutos.
- **SC-003**: Los importes calculados coinciden con los casos de referencia hechos a mano, con una tolerancia máxima de 0.01.
- **SC-004**: El 100 % de los pagos y contratos omitidos en las pruebas de conciliación se detecta con su importe correcto.
- **SC-005**: Las diez preguntas de referencia a Claude devuelven las mismas cifras que el dashboard.
- **SC-006**: Ningún intento de modificación desde Claude y ningún acceso entre espacios tiene éxito en las pruebas.
- **SC-007**: El portafolio de Banamex conserva exactamente las mismas cifras después de agregar BIM.
- **SC-008**: Un respaldo restaurado reproduce exactamente los contratos, pagos y saldos.
- **SC-009**: En las muestras anonimizadas, todo dato leído de un PDF es correcto o aparece como pendiente; ninguno es incorrecto sin aviso.
- **SC-010**: El portafolio con 5,000 movimientos y 100 contratos se muestra en menos de 3 segundos.

## Assumptions

- Todos los contratos de BIM son en MXN y a tasa fija.
- El PRLV paga capital e intereses al vencimiento. El CEDE paga intereses cada mes y el capital al vencimiento.
- La base de días y las fechas exactas salen de cada contrato. Se propone una base de 360 días para el interés y 365 para la retención estimada, ambas por confirmar con un documento real.
- La retención de ISR se estima como un porcentaje anual del capital que cambia cada año. Las tasas se verificarán en la Ley de Ingresos publicada en el DOF antes de incluirlas. La retención real es siempre la del documento.
- La reinversión se registra como un contrato nuevo pagado con el efectivo de la cuenta.
- El usuario dispone de estados de cuenta en PDF, contratos o comprobantes y constancias fiscales.
- La historia 5 depende de muestras sin datos personales. Las demás se entregan sin esperarla.
- Los resultados fiscales son informativos y no sustituyen la constancia ni la declaración.

### Fuera de alcance

- Conexión directa con BIM, mientras no exista un acceso oficial.
- Contratar, renovar o cancelar inversiones, y renovaciones automáticas.
- Cálculo de interés real, ajuste por inflación y declaración anual.
- Recomendaciones y comparación de tasas de mercado.
- Lectura de documentos escaneados como imagen.
- Órdenes de ETF en Banamex: funcionalidad posterior.
