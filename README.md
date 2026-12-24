# Plataforma de inversiones

Aplicación local para registrar, conciliar, valuar y consultar inversiones en ETF y contratos a plazo (PRLV y CEDE), desde un dashboard y desde Claude en solo lectura. No envía órdenes, no contrata inversiones ni guarda accesos bancarios.

> **Antes de capturar datos reales:** crea un respaldo, comprueba que se restaure y guarda la llave fuera de esta Mac. Los tres comandos están en [Respaldos](#respaldos).

## Uso

Requiere Docker, [uv](https://docs.astral.sh/uv/) y Node 24 o posterior.

```bash
./scripts/setup.sh
```

Crea los secretos en el Keychain, prepara la base y pide el usuario inicial. Después:

```bash
./scripts/up.sh
```

La aplicación queda en `http://127.0.0.1:8420`, accesible solo desde esta Mac. `docker compose stop` la detiene sin borrar datos.

## Uso diario

### ETF en Banamex

1. Captura en **Capturar** cada movimiento que veas en Bancanet. Nada se registra hasta que confirmas la vista previa.
2. En **Cuentas y ETF**, captura los precios. El tipo de cambio puede llegar de Banxico.
3. En **Conciliar**, compara tu registro con lo que muestra Bancanet.
4. Crea un respaldo.

Para corregir un movimiento, usa **Corregir** en **Movimientos**: el original se conserva.

### Contratos en BIM

1. En **Cuentas y ETF**, agrega la cuenta con institución BIM. En **Capturar**, registra sus depósitos y retiros.
2. En **Contratos**, captura cada PRLV o CEDE desde su comprobante. La aplicación propone fechas e importes estimados: marca los pagos que ya recibiste y corrige lo que diga distinto tu documento. Solo se registra lo marcado. Si no conoces los pagos anteriores, usa una fecha de corte.
3. Cuando BIM te pague, registra ese pago desde el contrato. Uno vencido aparece como **Falta registrar** hasta que lo hagas.
4. En **Conciliar**, escribe el capital de cada contrato y el efectivo que muestra tu estado de cuenta.
5. En **Intereses**, consulta el calendario de pagos y lo cobrado por año, y compara tu constancia fiscal con tu registro.

El interés devengado y los pagos por llegar son estimados y no se suman al total. Reinvertir es registrar otro contrato. Las tasas de ISR incluidas y sus límites están en [fuentes de datos](docs/data-sources.md).

## Respaldos

```bash
./scripts/backup.sh
```

Guarda en `backups/` un archivo cifrado con la base y las evidencias. `INVERSIONES_BACKUP_DIR` cambia la carpeta. Los respaldos anteriores no se borran solos, y uno que solo esté en esta Mac se pierde con ella: copia el archivo a otro lugar.

```bash
./scripts/restore-check.sh
```

Restaura el respaldo más reciente en una base temporal y comprueba que sea idéntico. No toca tus datos.

```bash
./scripts/backup-key.sh
```

Copia la llave al portapapeles para que la guardes en tu gestor de contraseñas. **Sin la llave, ningún respaldo se puede abrir.** No la guardes junto a los respaldos.

### Recuperar un respaldo

```bash
./scripts/restore.sh backups/ARCHIVO.age
```

Pide confirmación, respalda primero el estado actual y después lo sustituye. Al terminar hay que iniciar sesión con el usuario y la contraseña de ese respaldo, y crear otro token para Claude.

En otra Mac, ejecuta antes `./scripts/setup.sh` con un usuario provisional y `./scripts/backup-key.sh --import` con la llave guardada.

## Consultar desde Claude

En **Configuración**, crea un token y guárdalo en el Keychain:

```bash
./scripts/mcp-token.sh
```

Desde la carpeta del proyecto, registra el servidor en Claude Code:

```bash
claude mcp add investment-portfolio -- "$PWD/scripts/mcp.sh"
```

Claude puede consultar el portafolio, movimientos, dividendos, conciliaciones, contratos, calendario de pagos e intereses. No puede modificar nada, y cada consulta queda en **Actividad reciente**. Lo que consulta se envía a Anthropic. Para quitarle el acceso, revoca el token.

## Pruebas

```bash
./scripts/test.sh
```

Usa instalaciones desechables y separadas; nunca toca la de uso diario.

GitHub Actions las ejecuta en cada pull request y en cada push a `main`, salvo la de respaldos: necesita el Keychain de macOS. Si cambias los respaldos, ejecútalas en tu Mac.

## Documentos

- ETF en Banamex: [especificación](specs/001-portafolio-etf-banamex/spec.md), [plan](specs/001-portafolio-etf-banamex/plan.md) y [modelo de datos](specs/001-portafolio-etf-banamex/data-model.md)
- Contratos en BIM: [especificación](specs/002-renta-fija-bim/spec.md), [plan](specs/002-renta-fija-bim/plan.md) y [modelo de datos](specs/002-renta-fija-bim/data-model.md)
- [Fuentes de precios, tipos de cambio y tasas](docs/data-sources.md)
- [Constitución del proyecto](.specify/memory/constitution.md)
- [Avisos de terceros](THIRD_PARTY_NOTICES.md)
