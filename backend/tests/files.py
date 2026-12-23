"""Archivos mínimos con firma real, para probar evidencias."""

import uuid

API = "/api/v1"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 20
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 20
PDF = b"%PDF-1.7\n" + b"\x00" * 20


def unique(content: bytes = PNG) -> bytes:
    return content + uuid.uuid4().bytes


def upload(ws, content: bytes, name="captura.png", declared="image/png"):
    return ws.client.post(f"{API}/evidence", files={"file": (name, content, declared)})


def evidence(ws) -> str:
    response = upload(ws, unique())
    assert response.status_code == 201, response.text
    return response.json()["id"]
