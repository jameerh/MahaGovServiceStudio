from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class UserRole(str, Enum):
    VIEWER = "VIEWER"
    EDITOR = "EDITOR"
    REVIEWER = "REVIEWER"
    ADMIN = "ADMIN"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    device_name: str = Field(default="Windows Desktop")
    platform: str = Field(default="Windows")


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)
    device_id: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: UserRole
    device_id: str


class DeviceRegisterRequest(BaseModel):
    device_id: str = Field(min_length=1)
    device_name: str = Field(min_length=1)
    platform: str = Field(min_length=1)


class HealthResponse(BaseModel):
    status: str
    service: str = "MahaGovServicesStudio-Cloud"
    version: str = "0.3.0-dev"
    database: Optional[str] = None


from typing import Any, Literal


class SyncOperationEnvelope(BaseModel):
    operation_id: str = Field(min_length=1)
    entity_kind: str = Field(min_length=1)
    entity_id: str = Field(min_length=1)
    operation_type: Literal["UPSERT", "CREATE", "DELETE"]
    base_revision: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=1)


class SyncPushRequest(BaseModel):
    operations: list[SyncOperationEnvelope] = Field(default_factory=list)


class SyncPushResultItem(BaseModel):
    operation_id: str
    status: Literal["APPLIED", "CONFLICT", "REPLAYED", "REJECTED"]
    server_revision: Optional[int] = None
    current_entity_revision: Optional[int] = None
    remote_payload: Optional[dict[str, Any]] = None
    detail: Optional[str] = None


class SyncPushResponse(BaseModel):
    results: list[SyncPushResultItem]


class SyncPullOperation(BaseModel):
    operation_id: str
    server_revision: int
    device_id: str
    entity_kind: str
    entity_id: str
    operation_type: str
    payload: dict[str, Any]
    deleted_at: Optional[str] = None
    created_at: str


class SyncPullResponse(BaseModel):
    operations: list[SyncPullOperation]
    next_cursor: int
    has_more: bool


class SyncAckRequest(BaseModel):
    cursor: int = Field(ge=0)


class SyncAckResponse(BaseModel):
    device_id: str
    last_acked_revision: int
