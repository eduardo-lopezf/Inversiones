import asyncio
import json

import httpx
import pytest
from mcp import Client

from investment_mcp import client
from investment_mcp.server import build

TOKEN = "inv_ficticio"


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(client, "read_token", lambda: TOKEN)


def call(server, tool, **arguments):
    """Usa el protocolo completo, como Claude. Devuelve el resultado de la herramienta."""

    async def run():
        async with Client(server) as session:
            return await session.call_tool(tool, arguments)

    return asyncio.run(run())


def content(result):
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


class FakeApi:
    """Responde por ruta y recuerda cada solicitud."""

    def __init__(self, **replies):
        self.replies, self.requests = replies, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies[request.url.path.rsplit("/", 1)[-1]]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    def call(self, tool, **arguments):
        return call(build(httpx.MockTransport(self)), tool, **arguments)
