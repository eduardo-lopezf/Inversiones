# Fuentes de precios y tipos de cambio

Cada fuente habilitada en `backend/app/market_data/sources.py` necesita una sección aquí con sus condiciones de uso. Una prueba lo comprueba.

## `manual`

- **Qué es**: precio o tipo de cambio que escribe el usuario, con la fecha y el lugar donde lo vio.
- **Vigencia**: la fecha que indique el usuario. Se marca como antiguo después de 7 días naturales.
- **Condiciones**: depende de dónde se tomó. Se registra para uso personal; no se redistribuye ni se comparte entre espacios.
- **Restricciones**: no debe copiarse de forma masiva de un servicio que lo prohíba.

## `banxico_fix`

- **Qué es**: tipo de cambio FIX, serie `SF43718`, en MXN por USD, de la [API del SIE](https://www.banxico.org.mx/SieAPIRest/service/v1/).
- **Vigencia**: un dato por día hábil bancario. En días sin publicación se usa el anterior.
- **Acceso**: token personal y gratuito. Límite publicado: 200 consultas en 5 minutos y 10,000 por día. La aplicación hace una al día por navegador y las que pida el usuario.
- **Condiciones**: citar la fuente. Cada valor se muestra con "Banxico FIX" y su fecha. Otros sitios del banco piden también [la dirección y la fecha de consulta](https://contigo.banxico.org.mx/aviso-legal.html), y [no autorizan comercializar sus datos](https://educa.banxico.org.mx/terminos-uso.html).
- **Restricciones**: uso personal. El 2026-12-22 no se localizó el texto de condiciones propio del SIE; **debe revisarse antes de ofrecer la aplicación a terceros**.

## Fuentes no habilitadas

- **BMV / SIC**: los cierres diarios son de pago y la redistribución se cobra aparte (research.md, R12).
- **Servicios no oficiales de cotizaciones**: sin condiciones claras de uso.
