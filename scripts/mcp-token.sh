#!/bin/bash
# Guarda en el Keychain el token de solo lectura que usa Claude. Se crea en Configuración, dentro de la aplicación.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
read -r -s -p "Pega el token (no se mostrará): " token; echo
case "$token" in
  inv_*[!a-zA-Z0-9_-]* | inv_) echo "El token está incompleto o tiene caracteres de más" >&2; exit 1 ;;
  inv_*) ;;
  *) echo "Ese no es un token de esta aplicación: debe empezar con inv_" >&2; exit 1 ;;
esac
keychain_set mcp-token "$token"
echo "Token guardado en el Keychain. Claude lo usará en su próxima consulta"
