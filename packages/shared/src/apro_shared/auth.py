from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated

from apro_contracts import AuthenticatedUser, UserRole
from fastapi import Depends, Header, HTTPException, Request, status

from apro_shared.config import Settings, get_settings


class AuthService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.token_map = self._load_tokens()

    def _load_tokens(self) -> dict[str, AuthenticatedUser]:
        if not self.settings.auth_tokens_json:
            return {}
        payload = json.loads(self.settings.auth_tokens_json)
        return {
            item["token"]: AuthenticatedUser(
                user_id=item["user_id"],
                role=UserRole(item["role"]),
                portfolios=item.get("portfolios", []),
            )
            for item in payload
        }

    def authenticate(self, authorization: str | None) -> AuthenticatedUser:
        if not self.settings.auth_enabled:
            return AuthenticatedUser(
                user_id="anonymous-local",
                role=UserRole.PLATFORM_ENGINEER,
                portfolios=["*"],
            )
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing bearer token",
            )
        token = authorization.removeprefix("Bearer ").strip()
        user = self.token_map.get(token)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid bearer token",
            )
        return user

    def authorize_portfolio(self, user: AuthenticatedUser, portfolio_id: str) -> None:
        if "*" in user.portfolios or portfolio_id in user.portfolios:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User {user.user_id} is not allowed to access portfolio {portfolio_id}",
        )

    def authorize_roles(self, user: AuthenticatedUser, roles: set[UserRole]) -> None:
        if user.role in roles:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role {user.role.value} is not permitted for this action",
        )


def get_auth_service(settings: Settings = Depends(get_settings)) -> AuthService:
    return AuthService(settings)


def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthenticatedUser:
    return auth_service.authenticate(authorization)


def require_roles(*roles: UserRole) -> Callable:
    role_set = set(roles)

    def dependency(
        request: Request,
        user: AuthenticatedUser = Depends(get_current_user),
        auth_service: AuthService = Depends(get_auth_service),
    ) -> AuthenticatedUser:
        auth_service.authorize_roles(user, role_set)
        request.state.user_id = user.user_id
        portfolio_id = request.path_params.get("portfolio_id")
        if portfolio_id:
            auth_service.authorize_portfolio(user, str(portfolio_id))
        return user

    return dependency
