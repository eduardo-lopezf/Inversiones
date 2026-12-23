"""Cliente de la API que solo sabe hacer GET.

Adaptado de Fintrack, mcp/fintrack_mcp/client.py (commit 7e340e3, licencia MIT). Cambios: no existen métodos de
escritura, el token se lee del Keychain en cada consulta y solo viaja a 127.0.0.1.
"""

import os
import subprocess
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

SERVICE = "investment-platform/mcp-token"


def read_token() -> str | None:
    """Con la herramienta de macOS que lo guardó, para que el Keychain no pida otro permiso."""
    command = ["/usr/bin/security", "find-generic-password", "-a", "inversiones", "-s", SERVICE, "-w"]
    if keychain := os.environ.get("INVERSIONES_KEYCHAIN"):
        command.append(keychain)
    found = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    return found.stdout.strip() or None if found.returncode == 0 else None


class Client:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        port = int(os.environ.get("APP_PORT") or 8420)
        # Sin proxies del entorno ni redirecciones: el token no sale de esta Mac
        self._http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}/api/v1", timeout=30, trust_env=False, follow_redirects=False,
            transport=transport,
        )

    async def get(self, path: str, **params: Any) -> Any:
        token = read_token()
        if not token:
            raise ToolError("Falta el acceso. Pide al usuario crear un token en Configuración y guardarlo con "
                            "./scripts/mcp-token.sh")
        sent = {k: str(v) for k, v in params.items() if v is not None}
        try:
            response = await self._http.get(path, params=sent, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError:
            raise ToolError("La plataforma no responde. Pide al usuario iniciarla con ./scripts/up.sh") from None
        match response.status_code:
            case 200:
                return response.json()
            case 401:
                raise ToolError("El acceso ya no es válido. Pide al usuario crear otro en Configuración y guardarlo "
                                "con ./scripts/mcp-token.sh")
            case 403:
                raise ToolError("El acceso es de solo lectura. No reintentar.")
            case 404:
                raise ToolError("No existe lo que se consultó. Comprueba el identificador.")
            case 422:
                fields = response.json().get("fields") or {}
                raise ToolError("Parámetro inválido. " + "; ".join(f"{k}: {v}" for k, v in fields.items()))
        raise ToolError(f"La plataforma devolvió un error ({response.status_code}). Inténtalo más tarde.")
