# Plataforma de inversiones

Aplicación local para registrar, conciliar, valuar y consultar inversiones en ETF, desde un dashboard y desde Claude en solo lectura. Es [la primera entrega](specs/001-portafolio-etf-banamex/tasks.md) y no envía órdenes ni guarda accesos bancarios.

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

1. Captura en **Capturar** cada movimiento que veas en Bancanet. Nada se registra hasta que confirmas la vista previa.
2. En **Cuentas y ETF**, captura los precios. El tipo de cambio puede llegar de Banxico.
3. En **Conciliar**, compara tu registro con lo que muestra Bancanet.
4. Crea un respaldo.

Para corregir un movimiento, usa **Corregir** en **Movimientos**: el original se conserva.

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

Claude solo puede consultar, y cada consulta queda en **Actividad reciente**. Lo que consulta se envía a Anthropic. Para quitarle el acceso, revoca el token.

## Pruebas

```bash
./scripts/test.sh
```

Usa instalaciones desechables y separadas; nunca toca la de uso diario.

GitHub Actions las ejecuta en cada pull request y en cada push a `main`, salvo la de respaldos: necesita el Keychain de macOS. Si cambias los respaldos, ejecútalas en tu Mac.

## Documentos

- [Especificación](specs/001-portafolio-etf-banamex/spec.md), [plan](specs/001-portafolio-etf-banamex/plan.md) y [modelo de datos](specs/001-portafolio-etf-banamex/data-model.md)
- [Condiciones de uso de precios y tipos de cambio](docs/data-sources.md)
- [Constitución del proyecto](.specify/memory/constitution.md)
- [Avisos de terceros](THIRD_PARTY_NOTICES.md)
