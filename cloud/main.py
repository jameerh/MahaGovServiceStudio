from __future__ import annotations

import os
from typing import Callable

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from cloud.auth import (
    JWT_ALGORITHM,
    JWT_SECRET,
    InMemoryAuthStore,
    PostgresAuthStore,
    bearer_scheme,
    create_access_token,
    get_jwt_secret,
)
from cloud.schemas import (
    DeviceRegisterRequest,
    HealthResponse,
    LoginRequest,
    RefreshRequest,
    SyncAckRequest,
    SyncAckResponse,
    SyncPullResponse,
    SyncPushRequest,
    SyncPushResponse,
    TokenResponse,
    UserRole,
)
from cloud.sync_engine import SyncEngine


def create_app(auth_store: InMemoryAuthStore | PostgresAuthStore | None = None, sync_engine: SyncEngine | None = None) -> FastAPI:
    app = FastAPI(title="MahaGov Services Studio Cloud API", version="0.3.0-dev")
    if auth_store is not None:
        store = auth_store
    elif os.environ.get("MAHAGOV_PG_URL"):
        get_jwt_secret(require_env=True)
        store = PostgresAuthStore(os.environ["MAHAGOV_PG_URL"])
    else:
        store = InMemoryAuthStore()
    engine = sync_engine or SyncEngine()
    app.state.auth_store = store
    app.state.sync_engine = engine

    def get_current_claims(
        creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> dict:
        if not creds:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token.")
        try:
            claims = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.") from exc
        if not store.is_device_active(claims.get("device_id", "")):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device is revoked.")
        return claims

    def require_roles(*allowed: UserRole) -> Callable:
        allowed_values = {r.value for r in allowed}

        def _dep(claims: dict = Depends(get_current_claims)) -> dict:
            if claims.get("role") not in allowed_values:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role permissions.")
            return claims

        return _dep

    @app.get("/api/v1/health", response_model=HealthResponse)
    async def health():
        return HealthResponse(status="ok", database="ready")

    @app.post("/api/v1/auth/login", response_model=TokenResponse)
    async def login(req: LoginRequest):
        user = store.authenticate(req.username, req.password)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
        store.register_device(user["user_id"], req.device_id, req.device_name, req.platform)
        access = create_access_token(user["user_id"], user["role"], req.device_id)
        refresh = store.issue_refresh_token(user["user_id"], req.device_id)
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            role=user["role"],
            device_id=req.device_id,
        )

    @app.post("/api/v1/auth/refresh", response_model=TokenResponse)
    async def refresh(req: RefreshRequest):
        user, new_refresh = store.rotate_refresh_token(req.refresh_token, req.device_id)
        access = create_access_token(user["user_id"], user["role"], req.device_id)
        return TokenResponse(
            access_token=access,
            refresh_token=new_refresh,
            role=user["role"],
            device_id=req.device_id,
        )

    @app.post("/api/v1/devices/register")
    async def register_device(
        req: DeviceRegisterRequest,
        claims: dict = Depends(get_current_claims),
    ):
        dev = store.register_device(claims["sub"], req.device_id, req.device_name, req.platform)
        return {"device_id": dev["device_id"], "status": "active"}

    @app.post("/api/v1/devices/{device_id}/revoke")
    async def revoke_device(
        device_id: str,
        claims: dict = Depends(require_roles(UserRole.ADMIN)),
    ):
        if not store.revoke_device(device_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")
        return {"device_id": device_id, "status": "revoked"}

    # Role-protected verification endpoints for V3-G1 RBAC
    @app.get("/api/v1/rbac/viewer")
    async def rbac_viewer(claims: dict = Depends(require_roles(UserRole.VIEWER, UserRole.EDITOR, UserRole.REVIEWER, UserRole.ADMIN))):
        return {"role": claims["role"]}

    @app.get("/api/v1/rbac/editor")
    async def rbac_editor(claims: dict = Depends(require_roles(UserRole.EDITOR, UserRole.REVIEWER, UserRole.ADMIN))):
        return {"role": claims["role"]}

    @app.get("/api/v1/rbac/reviewer")
    async def rbac_reviewer(claims: dict = Depends(require_roles(UserRole.REVIEWER, UserRole.ADMIN))):
        return {"role": claims["role"]}

    @app.get("/api/v1/rbac/admin")
    async def rbac_admin(claims: dict = Depends(require_roles(UserRole.ADMIN))):
        return {"role": claims["role"]}

    @app.post("/api/v1/sync/push", response_model=SyncPushResponse)
    async def sync_push(
        req: SyncPushRequest,
        claims: dict = Depends(require_roles(UserRole.EDITOR, UserRole.REVIEWER, UserRole.ADMIN)),
    ):
        results = engine.push(claims["device_id"], req.operations)
        return SyncPushResponse(results=results)

    @app.get("/api/v1/sync/pull", response_model=SyncPullResponse)
    async def sync_pull(
        cursor: int = 0,
        limit: int = 200,
        claims: dict = Depends(require_roles(UserRole.VIEWER, UserRole.EDITOR, UserRole.REVIEWER, UserRole.ADMIN)),
    ):
        return engine.pull(cursor=cursor, limit=limit)

    @app.post("/api/v1/sync/ack", response_model=SyncAckResponse)
    async def sync_ack(
        req: SyncAckRequest,
        claims: dict = Depends(require_roles(UserRole.VIEWER, UserRole.EDITOR, UserRole.REVIEWER, UserRole.ADMIN)),
    ):
        acked = engine.ack(claims["device_id"], req.cursor)
        return SyncAckResponse(device_id=claims["device_id"], last_acked_revision=acked)

    return app


app = create_app()
