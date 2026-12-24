# Quickstart: validar la renta fija de BIM

Guía para comprobar la entrega. La preparación y las pruebas son las de [001](../001-portafolio-etf-banamex/quickstart.md). Usa solo datos ficticios.

## Caso de referencia

Cuenta de BIM en MXN. Base de interés 360, base de retención 365 y tasa de ISR 0.90 %.

- **PRLV**: 100,000.00 al 10 %, del 2026-01-15 al 2026-04-16, 91 días.
- **CEDE**: 120,000.00 al 9 %, desde el 2026-01-15, con pago el día 15 de cada mes.

| Fecha | Movimiento | Bruto | Retención | Neto | Efectivo | Capital vigente |
|---|---|---|---|---|---|---|
| 2026-01-15 | Depósito de 250,000.00 | | | | 250,000.00 | 0.00 |
| 2026-01-15 | Contratación del PRLV | | | | 150,000.00 | 100,000.00 |
| 2026-01-15 | Contratación del CEDE | | | | 30,000.00 | 220,000.00 |
| 2026-02-15 | Interés del CEDE, 31 días | 930.00 | 91.73 | 838.27 | 30,838.27 | 220,000.00 |
| 2026-03-15 | Interés del CEDE, 28 días | 840.00 | 82.85 | 757.15 | 31,595.42 | 220,000.00 |
| 2026-04-15 | Interés del CEDE, 31 días | 930.00 | 91.73 | 838.27 | 32,433.69 | 220,000.00 |
| 2026-04-16 | Vencimiento del PRLV | 2,527.78 | 224.38 | 2,303.40 | 134,737.09 | 120,000.00 |

Total del portafolio al 2026-04-16: **254,737.09**. Intereses de 2026: bruto 5,227.78, retención 490.69 y neto 4,737.09.

### Comprobaciones aparte

| Caso | Resultado esperado |
|---|---|
| CEDE al 2026-04-30 | Interés devengado estimado de 450.00, fuera del total |
| Mismo PRLV, del 2026-11-16 al 2027-02-15 | Retención de 197.26: 46 días al 0.90 % y 45 al 0.68 % |
| Igual, sin tasa para 2027 | Bruto de 2,527.78, retención y neto ausentes, y aviso de 2027 |
| Mismo CEDE registrado con corte al 2026-02-28 | El pago del 2026-03-15 espera 840.00 y 82.85, como si se hubiera registrado desde el inicio |
| Devolución de todo el CEDE el 2026-02-25 | Desde el 2026-03-15 las fechas quedan canceladas y no hay avisos de vencidos |
| Vencimiento del PRLV con solo su interés registrado | El calendario sigue mostrando 100,000.00 por cobrar y el contrato aparece vencido |
| Devolución de 40,000.00 del CEDE el 2026-01-25 | Interés de febrero de 720.00 y retención de 71.01 |

## Recorridos

### 1. Registro

1. Crear la cuenta de BIM y registrar el depósito.
2. Capturar el PRLV con su vencimiento y el CEDE con sus tres pagos, cada uno en una sola vista previa.
3. Intentar devolver más capital del vigente, repetir un contrato y corregir la tasa del CEDE.

**Esperado**: las cifras de la tabla. El exceso se rechaza, el duplicado avisa, un contrato revertido libera su nombre y cambiar la tasa no altera los pagos registrados.

### 2. Conciliación

1. Conciliar al 2026-04-16 sin haber registrado el interés de marzo.
2. Registrarlo desde la diferencia y recalcular.

**Esperado**: diferencia de efectivo de 757.15 y después cuenta cuadrada. Un contrato que solo está en el estado de cuenta aparece como diferencia por su capital.

### 3. Consulta

1. Abrir el calendario de los próximos 90 días y el resumen de 2026.
2. Capturar una constancia con 5,227.78 y 500.00.
3. Abrir el portafolio con una cuenta de Banamex y otra de BIM.

**Esperado**: la constancia muestra una diferencia de 9.31 en la retención. El total suma ambas cuentas y separa ETF, renta fija y efectivo. Las cifras de Banamex son idénticas a las que tenía antes de agregar BIM.

### 4. Claude

Hacer diez preguntas de referencia e intentar registrar un contrato con el token.

**Esperado**: mismas cifras que el dashboard, estimados identificados, avisos que no mencionan Bancanet y escritura rechazada con 403 y auditada.

### 5. PDF

Pendiente de muestras. Se valida con la batería común de conectores.

## Por medir con el usuario

- Un PRLV vencido con su pago: menos de 2 minutos (SC-001).
- Un CEDE con doce pagos: menos de 5 minutos (SC-002).
