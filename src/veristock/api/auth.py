"""HTTP transport for the password authentication lifecycle."""

import hmac
import secrets
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..auth import (
    AuthenticationApplication,
    AuthenticationError,
    IdentifierAlreadyExistsError,
    LoginRequest,
    RegistrationError,
    RegistrationRequest,
    TokenError,
)
from ..core.config import Environment
from ..core.errors import BackboneError

router = APIRouter(prefix="/auth", tags=["auth"])
CSRF_HEADER = "X-CSRF-Token"


class CredentialsRequest(BaseModel):
    """Credentials accepted by registration and login endpoints."""

    identifier: str = Field(min_length=1)
    password: str = Field(min_length=1)

    @field_validator("identifier")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        """Normalize email-style identifiers consistently for registration and login."""
        return value.strip().casefold()


class TokenRequest(BaseModel):
    """Refresh token accepted by rotation and logout endpoints."""

    refresh_token: str = Field(min_length=1)


class RegistrationResponseModel(BaseModel):
    """Public registration response."""

    subject: str


class TokenResponseModel(BaseModel):
    """Public access/refresh token response."""

    subject: str
    access_token: str
    refresh_token: str


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.db_session_factory
    async with session_factory() as session:
        yield session


def _application(request: Request, session: AsyncSession) -> AuthenticationApplication:
    factory: Callable[[AsyncSession], AuthenticationApplication] | None = getattr(
        request.app.state, "auth_application_factory", None
    )
    if factory is None:
        raise BackboneError(
            "auth_not_configured",
            "Authentication is not configured",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return factory(session)


@router.post("/register", response_model=RegistrationResponseModel, status_code=201)
async def register(
    request: Request,
    body: CredentialsRequest,
    session: Annotated[AsyncSession, Depends(_session)],
) -> RegistrationResponseModel:
    if not request.app.state.settings.allow_self_registration:
        raise BackboneError(
            "registration_disabled",
            "Self-registration is disabled; request an invitation",
            status.HTTP_403_FORBIDDEN,
        )
    try:
        result = await _application(request, session).register(
            RegistrationRequest(identifier=body.identifier, password=body.password)
        )
        await session.commit()
    except IdentifierAlreadyExistsError as exc:
        await session.rollback()
        raise BackboneError("identifier_exists", "Identifier is already registered", 409) from exc
    except RegistrationError as exc:
        await session.rollback()
        raise BackboneError("registration_error", str(exc)) from exc
    except Exception:
        await session.rollback()
        raise
    return RegistrationResponseModel(subject=result.subject)


@router.post("/login", response_model=TokenResponseModel)
async def login(
    request: Request,
    body: CredentialsRequest,
    session: Annotated[AsyncSession, Depends(_session)],
) -> TokenResponseModel:
    try:
        result = await _application(request, session).login(
            LoginRequest(identifier=body.identifier, password=body.password)
        )
        await session.commit()
    except AuthenticationError as exc:
        await session.rollback()
        raise BackboneError(
            "invalid_credentials", "Invalid credentials", status.HTTP_401_UNAUTHORIZED
        ) from exc
    except Exception:
        await session.rollback()
        raise
    return TokenResponseModel(
        subject=result.subject,
        access_token=result.access_token,
        refresh_token=result.refresh_token,
    )


@router.post("/refresh", response_model=TokenResponseModel)
async def refresh(
    request: Request,
    body: TokenRequest,
    session: Annotated[AsyncSession, Depends(_session)],
) -> TokenResponseModel:
    try:
        result = await _application(request, session).refresh(body.refresh_token)
        await session.commit()
    except TokenError as exc:
        await session.rollback()
        raise BackboneError("invalid_refresh_token", "Invalid refresh token", 401) from exc
    except Exception:
        await session.rollback()
        raise
    return TokenResponseModel(
        subject=result.subject,
        access_token=result.access_token,
        refresh_token=result.refresh_token,
    )


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    body: TokenRequest,
    session: Annotated[AsyncSession, Depends(_session)],
) -> Response:
    try:
        await _application(request, session).logout(body.refresh_token)
        await session.commit()
    except TokenError as exc:
        await session.rollback()
        raise BackboneError("invalid_refresh_token", "Invalid refresh token", 401) from exc
    except Exception:
        await session.rollback()
        raise
    return Response(status_code=204)


class BrowserTokenResponseModel(BaseModel):
    """Browser login/refresh response; refresh token is cookie-only."""

    subject: str
    access_token: str


def _cookie_security(request: Request) -> bool:
    """Use Secure cookies in production; permit HTTP localhost development."""
    return request.app.state.settings.environment is Environment.PRODUCTION


def _refresh_cookie_name(request: Request) -> str:
    """Use the __Host prefix in production to prevent subdomain cookie injection."""
    return "__Host-veristock_refresh" if _cookie_security(request) else "veristock_refresh"


def _csrf_cookie_name(request: Request) -> str:
    """Use a host-only CSRF cookie in production."""
    return "__Host-veristock_csrf" if _cookie_security(request) else "veristock_csrf"


def _set_browser_cookies(
    response: Response, request: Request, refresh_token: str
) -> None:
    """Set the HttpOnly refresh cookie and double-submit CSRF cookie."""
    settings = request.app.state.settings
    secure = _cookie_security(request)
    csrf_token = secrets.token_urlsafe(32)
    response.set_cookie(
        _refresh_cookie_name(request),
        refresh_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=settings.refresh_token_lifetime_seconds,
    )
    response.set_cookie(
        _csrf_cookie_name(request),
        csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=settings.refresh_token_lifetime_seconds,
    )


def _validate_browser_csrf(request: Request) -> None:
    """Validate the double-submit CSRF token for cookie-authenticated actions."""
    cookie_token = request.cookies.get(_csrf_cookie_name(request))
    header_token = request.headers.get(CSRF_HEADER)
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
    ):
        raise BackboneError(
            "csrf_validation_failed",
            "A valid CSRF token is required",
            status.HTTP_403_FORBIDDEN,
        )


def _clear_browser_cookies(response: Response, request: Request) -> None:
    """Clear browser authentication cookies after logout."""
    secure = _cookie_security(request)
    for name, httponly in (
        (_refresh_cookie_name(request), True),
        (_csrf_cookie_name(request), False),
    ):
        response.delete_cookie(
            name,
            path="/",
            secure=secure,
            httponly=httponly,
            samesite="lax",
        )


@router.post("/browser/login", response_model=BrowserTokenResponseModel)
async def browser_login(
    request: Request,
    body: CredentialsRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(_session)],
) -> BrowserTokenResponseModel:
    """Authenticate a browser and keep its refresh token out of JavaScript."""
    try:
        result = await _application(request, session).login(
            LoginRequest(identifier=body.identifier, password=body.password)
        )
        await session.commit()
    except AuthenticationError as exc:
        await session.rollback()
        raise BackboneError(
            "invalid_credentials", "Invalid credentials", status.HTTP_401_UNAUTHORIZED
        ) from exc
    except Exception:
        await session.rollback()
        raise
    _set_browser_cookies(response, request, result.refresh_token)
    return BrowserTokenResponseModel(
        subject=result.subject,
        access_token=result.access_token,
    )


@router.post("/browser/refresh", response_model=BrowserTokenResponseModel)
async def browser_refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(_session)],
) -> BrowserTokenResponseModel:
    """Rotate the HttpOnly refresh cookie after CSRF validation."""
    _validate_browser_csrf(request)
    refresh_token = request.cookies.get(_refresh_cookie_name(request))
    if not refresh_token:
        raise BackboneError(
            "refresh_cookie_missing",
            "Browser refresh session is unavailable",
            status.HTTP_401_UNAUTHORIZED,
        )
    try:
        result = await _application(request, session).refresh(refresh_token)
        await session.commit()
    except TokenError as exc:
        await session.rollback()
        raise BackboneError(
            "invalid_refresh_token", "Invalid refresh token", status.HTTP_401_UNAUTHORIZED
        ) from exc
    except Exception:
        await session.rollback()
        raise

    _set_browser_cookies(response, request, result.refresh_token)
    return BrowserTokenResponseModel(
        subject=result.subject,
        access_token=result.access_token,
    )


@router.post("/browser/logout", status_code=204)
async def browser_logout(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(_session)],
) -> Response:
    """Revoke the HttpOnly refresh cookie and clear browser auth cookies."""
    _validate_browser_csrf(request)
    refresh_token = request.cookies.get(_refresh_cookie_name(request))
    if refresh_token:
        try:
            await _application(request, session).logout(refresh_token)
            await session.commit()
        except TokenError as exc:
            await session.rollback()
            raise BackboneError(
                "invalid_refresh_token", "Invalid refresh token", status.HTTP_401_UNAUTHORIZED
            ) from exc
        except Exception:
            await session.rollback()
            raise
    _clear_browser_cookies(response, request)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
