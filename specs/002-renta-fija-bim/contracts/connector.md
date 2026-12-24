# Conector `bim_pdf`

Aplica el [contrato general](../../001-portafolio-etf-banamex/contracts/connector.md). **No se construye hasta tener muestras anonimizadas**; lo que depende del formato se decidirá entonces.

| Campo | Valor |
|---|---|
| `code` | `bim_pdf` |
| `institution_code` | `BIM` |
| `capabilities` | `import_document` |

## Salida

Una lista de `ContractInput` o `TransactionInput` de [api.yaml](./api.yaml), más los campos que no pudo leer. Cada propuesta se convierte en borrador y sigue la confirmación normal.

## Registro de importación

`document_import`, privada: `evidence_id`, `connector_code`, `connector_version`, `document_type`, `status`, `recorded_at`. Única por evidencia, conector y versión. Los movimientos confirmados guardan `source = bim_pdf`, `source_ref` con el identificador de la importación y `connector_version`.

## Garantías adicionales

1. El PDF se lee en un proceso aparte, sin red ni base de datos, con límites de tiempo, memoria y páginas.
2. Un formato no reconocido se rechaza completo. No hay lectura parcial silenciosa.
3. Un importe solo se propone si el documento lo dice. Los totales del documento se comparan con la suma de lo leído, y una diferencia se advierte.
4. El mismo archivo no se importa dos veces: se reconoce por su SHA-256.
5. Un documento sin texto, por ejemplo escaneado, se rechaza con esa explicación.

## Muestras necesarias

Al menos dos estados de cuenta de meses distintos, un contrato o comprobante de cada producto y una constancia. Sin nombre, RFC, domicilio, CLABE ni números de cuenta o contrato. Los importes pueden cambiarse mientras sigan cuadrando.
