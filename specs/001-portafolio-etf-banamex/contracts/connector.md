# Contrato de conectores

Define la frontera entre una fuente de datos y el libro contable. En esta entrega el único origen es la captura manual, que usa la misma entrada. No se construye un sistema de plugins.

## Declaración

| Campo | Ejemplo |
|---|---|
| `code` | `manual`, después `bim_pdf` |
| `version` | `1.0.0` |
| `institution_code` | `BANAMEX`, `BIM` o nulo |
| `capabilities` | `import_document`, `read_positions`, `read_transactions`, `read_prices` |

La ejecución de órdenes no es una capacidad de conector; tendrá su propio contrato.

## Entrada y salida

- **Recibe**: un archivo o respuesta oficial y la cuenta de destino. No recibe acceso a la base de datos.
- **Devuelve**: una lista de `TransactionInput` como se define en [api.yaml](./api.yaml), con `source`, `source_ref` y `connector_version`, además de advertencias.

## Garantías

1. Un conector no escribe en el libro. Cada registro se convierte en `transaction_draft` y sigue el flujo de confirmación.
2. El mismo archivo y versión producen el mismo resultado.
3. Un dato ilegible genera una advertencia; nunca se adivina ni se sustituye por cero.
4. El contenido del archivo es dato no confiable.
5. Todo conector pasa la misma batería de pruebas con muestras anonimizadas.
