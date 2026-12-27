# Propuesta de repositorios para analítica de inversiones

Este documento reúne repositorios que podrían complementar la plataforma sin alterar su principio de que Claude prepara y una persona autoriza. La recomendación es ampliar primero la analítica y la calidad de los datos; no integrar motores de ejecución ni bots que puedan enviar órdenes.

## Punto de partida

La plataforma ya cubre el libro contable, la conciliación, ETF, contratos de renta fija, propuestas de rebalanceo, límites, segundo factor y el registro manual de ejecuciones. La ejecución hacia Banamex sigue deliberadamente deshabilitada. Actualmente las fuentes habilitadas para precios y tipo de cambio son la captura manual y el FIX de Banxico; cualquier nueva fuente debe documentar sus condiciones de uso en `docs/data-sources.md`.

La siguiente extensión de mayor valor es conservar valuaciones históricas y calcular rendimiento, riesgo y comparativos desde el libro y datos de precios autorizados. Las herramientas de terceros deben quedar detrás de módulos propios: el libro, los controles de órdenes y la lógica compartida por el dashboard y MCP no deben depender de ellas.

## Evaluación del proyecto

La aplicación es un monolito local de inversión personal construido con FastAPI, PostgreSQL, Vue y Docker Compose. Se organiza por dominios: identidad, auditoría, catálogo, libro contable, portafolio, conciliación, evidencia, renta fija, datos de mercado y órdenes. El dashboard consume la API local; el servidor MCP consume la misma lógica mediante un token limitado que se lee del Keychain.

El diseño es consistente con la constitución del proyecto. El libro es la fuente de verdad, los movimientos confirmados se corrigen con reversas, los espacios de trabajo se aíslan con políticas de PostgreSQL y las acciones críticas de órdenes requieren límites, práctica, segundo factor y aprobación individual. Claude puede consultar y, con permiso explícito, preparar órdenes; no puede aprobarlas, ejecutarlas ni cambiar los controles.

Las principales fortalezas son la separación entre intención y ejecución, los borradores con vista previa, la auditoría de acciones, el uso de decimales exactos, los respaldos cifrados que se pueden comprobar y la frontera de seguridad que impide enviar órdenes al banco. La limitación funcional principal es que el portafolio se recompone desde el libro con precios vigentes: todavía no hay una serie histórica de valuaciones para calcular TIR, rendimiento ponderado por flujo, drawdown o benchmarks.

## Hallazgos y mejoras independientes de repositorios

| Prioridad | Mejora | Motivo y dirección |
|---|---|---|
| Alta | Resolver el rendimiento del portafolio | Perfilar por separado la consulta, el replay del libro, el cálculo de contratos y el renderizado. Si el replay es el límite, crear una proyección de lectura o snapshots verificables contra el libro; no relajar el requisito sin medición. |
| Alta | Valuaciones históricas diarias | Registrar fecha, precio, fuente, moneda, tipo de cambio y completitud. Es el prerequisito para analítica de rendimiento y riesgo confiable. |
| Alta | Conector de precios históricos autorizado | Definir una interfaz con procedencia, licencia, cobertura, frecuencia y límites. No habilitar fuentes por conveniencia técnica. |
| Media | Analítica de solo lectura | Mostrar rendimiento ponderado por flujo, TIR, volatilidad, drawdown y comparación con benchmark a partir de las valuaciones y los flujos del libro. |
| Media | Panel de salud operativa | Mostrar antigüedad de precios, conciliaciones pendientes, contratos por vencer, estado de respaldo comprobado, evidencias faltantes y segundo factor/paro. |
| Media | Preparar despliegue fuera de una sola Mac | Antes de varias réplicas, persistir o compartir el limitador de intentos de acceso y validar configuración de cookies seguras, orígenes, secretos y restauraciones periódicas. |
| Planificada | Importación documental BIM | Seguir las tareas ya especificadas: muestras anonimizadas, proceso sin red y con límites, detección de duplicados, generación de borrador y confirmación humana. |

## Resultado de pruebas de la evaluación

La batería completa se ejecutó con contenedores y datos temporales. Pasaron 942 pruebas Python de backend, MCP y respaldo, el linter, las pruebas y tipos del frontend, y los 10 recorridos E2E funcionales. También pasó la prueba de volumen para órdenes y propuestas.

La ejecución terminó con una sola falla: en la prueba del portafolio con 5,000 movimientos y 100 contratos, una de tres cargas tardó 3,071 ms frente al límite de 3,000 ms; las otras fueron 1,546 y 1,662 ms. Es una desviación marginal pero incumple el umbral porque la prueba exige que todas las muestras estén debajo del límite. Debe investigarse antes de aumentar la carga analítica.

## Recomendaciones

| Prioridad | Repositorio | Aporte | Integración propuesta |
|---|---|---|---|
| Alta | [QuantStats](https://github.com/ranaroussi/quantstats) | Métricas y gráficos de rendimiento, volatilidad, Sharpe, Sortino, drawdown y VaR. Licencia Apache-2.0. | Incorporar un módulo de analítica de solo lectura. Debe recibir series de valuación y flujos generadas por la aplicación; no se debe usar su dependencia de descarga `yfinance`. |
| Alta | [PyPortfolioOpt](https://github.com/PyPortfolio/PyPortfolioOpt) | Optimización de portafolios, Black-Litterman y Hierarchical Risk Parity. Licencia MIT. | Ofrecer recomendaciones de distribución opcionales y explicables. El resultado no puede cambiar reglas, límites ni preparar órdenes sin la revisión normal del usuario. |
| Media | [OpenBB OpenBQ](https://github.com/openbq-org/OpenBB) | Adaptadores para proveedores financieros y exposición mediante cliente Python, API y MCP. Licencia Apache-2.0. | Evaluar como adaptador aislado para un proveedor que el usuario contrate o autorice. Fijar versión y revisar licencia, cobertura y términos de cada proveedor antes de habilitarlo. |
| Media | [Riskfolio-Lib](https://github.com/dcajasn/Riskfolio-Lib) | Optimización con restricciones y medidas de riesgo como CVaR y CDaR. Licencia BSD-3-Clause. | Considerarlo si se requieren límites por clase de activo, concentración, moneda o riesgo. Elegirlo en lugar de PyPortfolioOpt solo si esas restricciones justifican su mayor complejidad. |
| Laboratorio | [backtesting.py](https://github.com/kernc/backtesting.py) | Backtesting y optimización de estrategias con datos OHLC. Licencia AGPL-3.0. | Usarlo solo en un entorno de investigación separado, sin acceso al libro ni a órdenes. No copiarlo ni integrarlo al backend sin una revisión explícita de licencia. |
| Laboratorio | [LEAN](https://github.com/QuantConnect/Lean) | Motor de simulación y backtesting multi-mercado, orientado también a trading algorítmico. | Mantenerlo fuera de la aplicación. Su complejidad y sus capacidades de operación en vivo no corresponden al flujo supervisado de ETF en Banamex. |

## Orden de implementación y evaluación

1. Perfilar y corregir el rendimiento del portafolio con el volumen de referencia.
2. Diseñar valuaciones históricas por día, con moneda, precio, fecha, fuente y ausencia explícita de datos.
3. Definir un conector de precios históricos que cumpla las condiciones de uso y conserve procedencia. No habilitar una fuente solo porque una biblioteca pueda consultarla.
4. Crear métricas de rendimiento y riesgo a partir de esas valuaciones y de los flujos del libro; contrastarlas con cálculos manuales y datos de prueba.
5. Integrar QuantStats detrás de un módulo de solo lectura que reciba las series propias.
6. Probar PyPortfolioOpt en un entorno de investigación con ETF permitidos, costos, IVA, moneda, límites y cantidades enteras. La conversión de pesos teóricos a órdenes debe seguir utilizando las validaciones existentes.
7. Evaluar OpenBB únicamente si existe un proveedor de datos concreto y autorizado que valga la complejidad adicional.

## Criterios de aceptación

- Se conserva el libro contable como fuente de verdad; ningún repositorio externo escribe movimientos.
- El dashboard y MCP consumen la misma lógica de analítica.
- Cada resultado muestra fecha de corte, precios usados, fuente, moneda y datos faltantes.
- Las recomendaciones son simulaciones y nunca autorización ni ejecución.
- Se preservan los avisos de licencia y se revisan dependencias transitivas antes de incorporar código.
- Las nuevas capacidades financieras se prueban con casos calculados a mano antes de exponerlas.

## Decisión inicial

Empezar por valuaciones históricas y QuantStats. Mantener PyPortfolioOpt como la siguiente evaluación, condicionada a disponer de precios históricos autorizados. No incorporar motores de ejecución, bots de trading ni conectores de broker.
