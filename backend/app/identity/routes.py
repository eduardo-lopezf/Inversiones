import uuid
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.core.config import settings
from app.identity import service, tokens
from app.identity.dependencies import COOKIE, CurrentContext

router = APIRouter()


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


@router.post("/session", status_code=204)
def login(data: LoginInput, response: Response) -> None:
    token, expires_at = service.login(data.email, data.password)
    response.set_cookie(
        COOKIE, token, expires=expires_at, httponly=True, samesite="strict", secure=settings().cookie_secure
    )


@router.delete("/session", status_code=204)
def logout(ctx: CurrentContext, response: Response) -> None:
    service.logout(ctx)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=settings().cookie_secure)


class TokenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    expires_at: AwareDatetime


class TokenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    scope: str
    created_at: AwareDatetime
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None
    last_used_at: AwareDatetime | None


class TokenCreated(TokenOut):
    # Solo en esta respuesta: después se conserva su hash
    token: str


@router.get("/api-tokens")
def list_tokens(ctx: CurrentContext) -> list[TokenOut]:
    return [TokenOut.model_validate(t) for t in tokens.every(ctx)]


@router.post("/api-tokens", status_code=201)
def create_token(ctx: CurrentContext, data: TokenInput) -> TokenCreated:
    row, value = tokens.create(ctx, data.name, data.expires_at)
    return TokenCreated(**TokenOut.model_validate(row).model_dump(), token=value)


@router.delete("/api-tokens/{id}", status_code=204)
def revoke_token(ctx: CurrentContext, id: uuid.UUID) -> None:
    tokens.revoke(ctx, id)
