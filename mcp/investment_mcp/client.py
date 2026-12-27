"""Cliente de la API que solo sabe consultar y preparar órdenes.

Adaptado de Fintrack, mcp/fintrack_mcp/client.py (commit 7e340e3, licencia MIT). Cambios: la única
escritura es preparar, en dos rutas fijas, el token se lee del Keychain en cada consulta y solo viaja a 127.0.0.1.
"""

import os
import subprocess
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

SERVICE = "investment-platform/mcp-token"
PREPARABLE = {"/orders", "/order-proposals"}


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
        sent = {k: str(v) for k, v in params.items() if v is not None}
        return await self._request("GET", path, params=sent)

    async def prepare(self, path: str, **body: Any) -> Any:
        if path not in PREPARABLE:
            raise ValueError("Ruta no permitida")
        return await self._request("POST", path, json={k: str(v) for k, v in body.items() if v is not None})

    async def _request(self, method: str, path: str, **content: Any) -> Any:
        token = read_token()
        if not token:
            raise ToolError("Falta el acceso. Pide al usuario crear un token en Configuración y guardarlo con "
                            "./scripts/mcp-token.sh")
        try:
            response = await self._http.request(method, path, headers={"Authorization": f"Bearer {token}"}, **content)
        except httpx.ConnectError:
            raise ToolError("La plataforma no responde. Pide al usuario iniciarla con ./scripts/up.sh") from None
        except httpx.HTTPError:
            if method == "POST":
                raise ToolError("La plataforma no responde y no se sabe si se preparó. Reintenta con el mismo "
                                "request_id: no se duplicará.") from None
            raise ToolError("La plataforma no responde. Pide al usuario iniciarla con ./scripts/up.sh") from None
        match response.status_code:
            case 200 | 201:
                return response.json()
            case 401:
                raise ToolError("El acceso ya no es válido. Pide al usuario crear otro en Configuración y guardarlo "
                                "con ./scripts/mcp-token.sh")
            case 403:
                if method == "POST":
                    raise ToolError("Este acceso no tiene permiso para preparar órdenes. Solo el usuario puede darlo, "
                                    "creando otro token en Configuración. No reintentar.")
                raise ToolError("El acceso no permite esta consulta. No reintentar.")
            case 404:
                raise ToolError("No existe lo que se consultó. Comprueba el identificador.")
            case 409 | 422:
                problem = response.json()
                if fields := problem.get("fields"):
                    raise ToolError("Parámetro inválido. " + "; ".join(f"{k}: {v}" for k, v in fields.items()))
                explained = (problem.get("title"), problem.get("detail"))
                raise ToolError(". ".join(text.rstrip(".") for text in explained if text) + ".")
        raise ToolError(f"La plataforma devolvió un error ({response.status_code}). Inténtalo más tarde.")
