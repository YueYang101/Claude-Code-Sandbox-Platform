"""Pydantic models for the layered setup system."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel


class CheckStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


class CheckItem(BaseModel):
    name: str
    label: str
    status: CheckStatus
    message: str = ""


class LevelResult(BaseModel):
    level: int
    title: str
    checks: list[CheckItem]
    overall: CheckStatus
    can_proceed: bool


class ProvisionRequest(BaseModel):
    name: str
    ssh_port: int = 2222
    container_user: str = "sandbox"
    template_id: Optional[int] = None
