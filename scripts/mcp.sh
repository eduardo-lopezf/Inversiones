#!/bin/bash
# Servidor MCP: consulta y, con permiso, prepara órdenes. Nunca aprueba. Lo inicia Claude Code; la salida estándar es solo para el protocolo.
set -euo pipefail
# Claude puede iniciarlo sin la ruta donde está uv
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/../mcp"
exec uv run -q --frozen --no-dev python -m investment_mcp.server
