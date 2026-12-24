# Research: Renta fija en BIM

**Fecha**: 2026-12-23 | **Spec**: [spec.md](./spec.md)

La plataforma, los roles, el aislamiento, los borradores y los respaldos ya están decididos en la [investigación de 001](../001-portafolio-etf-banamex/research.md) y no cambian. Aquí solo está lo nuevo.

## R1. Los contratos en el libro contable

- **Decision**: agregar un tipo de partida, `CONTRACT`, y dos tipos de movimiento propios, `PLACEMENT` y `REDEMPTION`, más `INTEREST`. El movimiento lleva `contract_id`. El capital vigente es la suma de las partidas `CONTRACT`, igual que los títulos salen de las partidas `SECURITY`.
- **Rationale**: capital y efectivo se mueven juntos en un solo hecho, así que no pueden contradecirse. Las reversas, la conciliación, la auditoría y el respaldo funcionan igual. El cálculo de costo de los ETF ignora los movimientos sin títulos, por lo que sus cifras no cambian (SC-007).
- **Alternatives considered**:
  - Tablas propias de pagos fuera del libro: se podría registrar un interés y olvidar el efectivo. Incumple el Principio I.
  - Tratar el contrato como un ETF con precio 1 y cantidad igual al capital: evita cambiar el libro, pero exige mercado y ticker ficticios y contamina costo, precios y exposición.

El cambio es por un **tipo de producto**, no por una institución: después de él, agregar otro banco con PRLV o CEDE no toca el libro. Se justifica en el plan.

## R2. Condiciones del contrato

- **Decision**: separar el contrato, que nunca cambia, de sus condiciones, que se guardan por versiones de solo inserción e incluyen el nombre y la terminación del número. El capital no es una condición: sale del libro. Un contrato revertido por completo libera su nombre.
- **Rationale**: corregir una tasa mal capturada no debe obligar a revertir doce pagos correctos. Al no repetir el capital, no hay dos cifras que puedan diferir.
- **Alternatives considered**: condiciones editables, que pierden el historial; copiar las condiciones en cada movimiento, redundante.

## R3. Calendario de pagos

- **Decision**: las condiciones guardan la lista de fechas programadas. La última es el vencimiento. En un PRLV es la única. En un CEDE se propone el mismo día de cada mes, o el último día si el mes es más corto, y el usuario puede ajustarla. Cada pago registrado indica a qué fecha programada corresponde, y conserva su fecha real.
- **Rationale**: BIM decide las fechas exactas y los días inhábiles; adivinar un calendario bancario daría fechas falsas. Con fechas explícitas, el cálculo de días es exacto.
- **Alternatives considered**: periodos fijos de 28 o 30 días, sin confirmar en el contrato; calendario de días inhábiles, que exige mantenimiento anual para un beneficio menor.

## R4. Interés y retención estimados

- **Decision**: para cada periodo, desde la fecha programada anterior, incluida, hasta la siguiente, excluida:
  - `interés = Σ capital del día × tasa anual / base de interés`
  - `retención = Σ capital del día × tasa de ISR del año de ese día / base de retención`
  - Se redondea a centavos una sola vez, al final de cada importe.
  - Si el contrato se registró a una fecha de corte, los días previos de ese periodo usan el capital del corte: BIM paga el periodo completo, no solo los días posteriores.
  - Un periodo sin capital al llegar su fecha no se espera ni se marca vencido.
  - Bases propuestas: 360 y 365. Ambas se guardan en las condiciones y se pueden cambiar.
- **Rationale**: sumar por día resuelve devoluciones parciales y contratos que cruzan de año. La ley fija la retención como porcentaje anual del capital, no del interés.
- **Por verificar con un documento real de BIM**: ambas bases, y si el banco aplica a todo el periodo la tasa vigente en la fecha de pago en lugar de repartirla por año. Si difiere, cambia una función y su prueba. Los importes registrados no se afectan, porque vienen del documento.
- **Alternatives considered**: no estimar la retención, insuficiente para FR-011; copiar las funciones de LibreFolio, prohibido por su licencia AGPL.

## R5. Tasas de retención de ISR

- **Decision**: tabla por país y año con la fuente. Se usa el país fiscal del espacio. Se cargan solo las verificadas en la ley. El usuario puede agregar otra, que queda en su espacio.

  | Año | Tasa anual sobre el capital | Fuente |
  |---|---|---|
  | 2026 | 0.90 % | [Ley de Ingresos 2026](https://www.diputados.gob.mx/LeyesBiblio/pdf/LIF_2026.pdf) |
  | 2027 | 0.68 % | [Ley de Ingresos 2027](https://www.diputados.gob.mx/LeyesBiblio/pdf/LIF_2027.pdf), artículo 24 |

- **Rationale**: una tasa solo sirve para estimar. En contratos anteriores se registra la retención real, y su comparación indica "sin tasa" hasta que exista. Los años anteriores se agregarán cuando se verifique la ley de cada uno.
- **Alternatives considered**: usar la del último año disponible, prohibido por FR-012; una tabla fija en el código, que obliga a actualizar la aplicación cada enero.

## R6. Captura de un contrato con su historia

- **Decision**: un solo borrador con condiciones, contratación o saldo inicial, y hasta 120 pagos. Usa la misma tabla, vigencia y bloqueo de cuenta que los demás borradores, y se confirma completo en una transacción. Los pagos sueltos y las correcciones usan las rutas que ya existen.
- **Rationale**: cumple FR-007 y SC-002 sin otra puerta al libro.
- **Alternatives considered**: un borrador por movimiento, con trece confirmaciones por CEDE y riesgo de dejarlo a medias.

La tabla de pagos llega prellenada con lo estimado, pero **cada fila debe marcarse como pagada** para registrarse. Así un estimado no se convierte en hecho por descuido (FR-005).

## R7. Valor en el portafolio

- **Decision**: el contrato vale su capital vigente. El interés devengado se calcula desde la última fecha programada hasta la consulta, se muestra aparte y no se suma. Un contrato vencido sin pago conserva su capital y muestra un aviso.
- **Rationale**: es lo que piden FR-013 y FR-015, y evita contar como propio un dinero que todavía no se recibe.
- **Alternatives considered**: valor de mercado, sin sentido para depósitos que no se venden.

## R8. Conciliación

- **Decision**: agregar al formulario el capital observado por contrato. Un contrato que aparece en el estado de cuenta y no en el registro se anota con una referencia corta y siempre es una diferencia. Después de registrarlo se hace otra conciliación. Tolerancia: 0.01.
- **Rationale**: lo observado no se modifica, regla vigente desde 001. Enlazar después la nota con el contrato exigiría editarla.
- **Alternatives considered**: emparejar automáticamente por importe, con riesgo de unir contratos distintos del mismo capital.

## R9. Constancia fiscal

- **Decision**: guardar por cuenta y año los intereses nominales y la retención que reporta BIM, y compararlos con los pagos cuya fecha real cae en ese año. Capturar de nuevo agrega un registro; vale el más reciente.
- **Rationale**: es un dato observado, como un saldo de conciliación, y no afecta el libro.
- **Límite conocido**: si la cuenta de efectivo de BIM también paga intereses, la constancia los incluirá y aparecerá una diferencia. Hay que confirmarlo con el usuario.

## R10. API y contratos

- **Decision**: `contracts/api.yaml` de esta carpeta contiene solo lo nuevo y se combina con el de 001: los objetos se unen, las listas se concatenan y repetir un valor simple es un error. Las pruebas validan contra el resultado.
- **Rationale**: conserva cerrada la especificación de 001 y deja un solo contrato efectivo, sin copiar 670 líneas.
- **Alternatives considered**: editar el contrato de 001, que mezcla entregas; duplicarlo, que permite que se separen.

## R11. Lectura de PDF

- **Decision**: no se construye hasta tener muestras. El diseño queda acotado en [connector.md](./contracts/connector.md). Candidato: `pypdf`, con licencia BSD, en un proceso aparte con límites de tiempo y memoria. Se elegirá con las muestras.
- **Rationale**: un lector escrito sin ver el formato tendría que rehacerse. Un PDF es entrada no confiable, así que no debe leerse dentro del proceso de la API.
- **Alternatives considered**: que Claude lea el PDF, descartado porque enviaría datos personales fuera de la Mac; OCR, fuera de alcance.

## R12. Código reutilizable

Ninguna pieza nueva. Fintrack y Suivi-Bourse no manejan depósitos a plazo, y LibreFolio es AGPL. La renta fija se escribe desde cero.
