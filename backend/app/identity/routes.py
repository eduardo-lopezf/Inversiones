import uuid
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.core.config import settings
from app.identity import second_factor, service, tokens
from app.identity.dependencies import COOKIE, CurrentContext
from app.identity.second_factor import Code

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
    can_prepare: Annotated[bool, Field(strict=True)] = False


class TokenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    scope: str
    can_prepare: bool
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
    row, value = tokens.create(ctx, data.name, data.expires_at, data.can_prepare)
    return TokenCreated(**TokenOut.model_validate(row).model_dump(), token=value)


@router.delete("/api-tokens/{id}", status_code=204)
def revoke_token(ctx: CurrentContext, id: uuid.UUID) -> None:
    tokens.revoke(ctx, id)


class CodeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    code: Code


class ActivationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    password: str = Field(min_length=1, max_length=1024)
    code: Code | None = None
    recovery_code: str | None = Field(default=None, max_length=40)


class SecondFactorOut(BaseModel):
    active: bool
    activated_at: AwareDatetime | None
    locked_until: AwareDatetime | None
    recovery_codes_left: int


class ActivationOut(BaseModel):
    # Solo en esta respuesta
    secret: str
    qr: list[str]
    expires_at: AwareDatetime


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


@router.get("/second-factor")
def get_second_factor(ctx: CurrentContext) -> SecondFactorOut:
    return SecondFactorOut(**second_factor.state(ctx))


@router.post("/second-factor", status_code=201)
def start_second_factor(ctx: CurrentContext, data: ActivationInput) -> ActivationOut:
    return ActivationOut(**second_factor.start(ctx, data.password, data.code, data.recovery_code))


@router.post("/second-factor/confirm")
def confirm_second_factor(ctx: CurrentContext, data: CodeInput) -> RecoveryCodesOut:
    return RecoveryCodesOut(recovery_codes=second_factor.confirm(ctx, data.code))
