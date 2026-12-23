from typing import Annotated

from fastapi import Depends, Request

from app.core.errors import Problem
from app.identity import service
from app.identity.context import Context

COOKIE = "session"


def current_context(request: Request) -> Context:
    # tokens.TokenGate ya comprobó que esta operación está permitida
    if ctx := getattr(request.state, "context", None):
        return ctx
    token = request.cookies.get(COOKIE)
    ctx = service.resolve(token) if token else None
    if ctx is None:
        raise Problem(401, "unauthenticated", "Inicia sesión para continuar")
    return ctx


CurrentContext = Annotated[Context, Depends(current_context)]
