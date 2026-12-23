# Implementation Plan: Portafolio de ETF en Banamex

**Branch**: `001-portafolio-etf-banamex` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

Registrar a mano las inversiones en ETF de Banamex, conciliarlas contra Bancanet, valuarlas en MXN y consultarlas desde un dashboard y Claude en solo lectura. Se construye un monolito modular alrededor de un libro contable de solo inserción. Toda captura pasa por un borrador que el usuario confirma, y las posiciones se calculan desde el libro. El MCP es un proceso ligero que solo consulta la API.

## Technical Context

**Language/Version**: Python 3.14 en el backend; Python 3.11 o posterior en el MCP; TypeScript 6

**Primary Dependencies**: FastAPI, SQLAlchemy, Alembic, Pydantic, psycopg, argon2-cffi; Vue 3 y Vite; SDK `mcp`, `httpx` y la utilidad `security` de macOS

**Storage**: PostgreSQL 18 y un volumen para evidencias

**Testing**: pytest con PostgreSQL real, Hypothesis, Vitest y Playwright

**Target Platform**: macOS con Docker, en Intel y Apple Silicon; desplegable en Linux

**Project Type**: aplicación web con servidor MCP local

**Performance Goals**: portafolio con 5,000 movimientos visible en menos de 3 segundos

**Constraints**: decimales exactos, puertos solo en `127.0.0.1`, consulta sin internet con datos ya guardados, sin credenciales bancarias

**Scale/Scope**: un usuario y un espacio, con aislamiento para varios; siete pantallas: acceso, portafolio, movimientos, captura, conciliación, catálogo y precios, y configuración

## Constitution Check

*Revisado antes de la investigación, después del diseño y tras `/speckit-analyze`, que detectó dos incumplimientos ya corregidos: fecha y fuente del tipo de cambio, y condiciones de uso de las fuentes. Resultado: aprobado, sin excepciones.*

| Principio | Cómo se cumple | Resultado |
|---|---|---|
| I. Libro único | Solo inserción, reversas y posiciones calculadas ([modelo](./data-model.md)) | Aprobado |
| II. Exactitud | `NUMERIC` y `Decimal`, cadenas en JSON, nulos explícitos, y tasa, fecha y fuente en cada conversión | Aprobado |
| III. Aislamiento | `workspace_id`, llaves compuestas, RLS y pruebas con dos espacios | Aprobado |
| IV. Autorización humana | No hay órdenes. El MCP no puede confirmar ni aprobar | Aprobado |
| V. Accesos oficiales | Captura manual y API oficial de Banxico | Aprobado |
| VI. Conectores | [Contrato](./contracts/connector.md) que termina en borradores | Aprobado |
| VII. Lógica única y privacidad | El MCP solo llama a la API; cuentas enmascaradas y evidencias excluidas | Aprobado |
| VIII. Pruebas y simplicidad | Casos a mano primero; dos contenedores, sin Redis ni workers | Aprobado |
| Restricciones | Stack definido, sin AGPL, condiciones de cada fuente registradas, respaldo cifrado con restauración probada | Aprobado |

## Project Structure

### Documentation (this feature)

```text
specs/001-portafolio-etf-banamex/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.yaml
│   ├── mcp-tools.md
│   └── connector.md
├── checklists/requirements.md
└── tasks.md             # creado por /speckit-tasks
```

### Source Code (repository root)

```text
backend/
├── app/
│   ├── core/            # configuración, base de datos, decimales, errores
│   ├── identity/        # usuarios, sesiones, tokens, espacios
│   ├── catalog/         # instituciones, instrumentos, listados
│   ├── ledger/          # borradores, movimientos, posiciones, costo
│   ├── reconciliation/
│   ├── market_data/     # precios, tipos de cambio, Banxico
│   ├── portfolio/       # valuación, ingresos, exposición
│   ├── evidence/
│   ├── audit/
│   └── main.py
├── migrations/
└── tests/{unit,integration,contract}/
frontend/
├── src/{views,components,api}/
└── tests/{unit,e2e}/
mcp/
├── investment_mcp/
└── tests/
scripts/                 # setup, up, test, db-init, backup, backup-key, restore, restore-check, mcp, mcp-token
docs/data-sources.md     # condiciones de uso de precios y tipos de cambio
compose.yaml
Dockerfile
THIRD_PARTY_NOTICES.md
```

**Structure Decision**: aplicación web con tres paquetes. Cada módulo del backend contiene su modelo, reglas y rutas. Solo `ledger` escribe en el libro, y las reglas de costo y valuación son funciones puras, sin base de datos ni red. Los módulos de BIM y de órdenes no se crean todavía.

## Orden de construcción

1. Base: contenedores, roles de base de datos, identidad, aislamiento y auditoría.
2. Libro: catálogo, borradores, movimientos, costo y correcciones (historia 1).
3. Conciliación y evidencias (historia 2).
4. Precios, Banxico y valuación (historia 3).
5. Tokens y MCP (historia 4).
6. Respaldo, restauración y prueba de rendimiento. **Obligatorio antes de capturar datos reales.**

## Riesgos

| Riesgo | Mitigación |
|---|---|
| Capturar precios a mano resulta tedioso | Captura en una sola tabla para todos los ETF; interfaz lista para un proveedor |
| Omisiones en la captura | Conciliación con diferencias visibles y aviso permanente |
| Error de costo o redondeo | Caso de referencia, pruebas de propiedades y redondeo solo al presentar |
| Datos financieros enviados a Claude | Token revocable, datos mínimos, sin evidencias ni números de cuenta |
| Banamex no ofrece una API | Esta entrega no depende de ella |

## Complexity Tracking

Sin violaciones que justificar.
