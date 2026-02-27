"""Pydantic models for sandboxes."""

from typing import Optional
from pydantic import BaseModel


class SandboxCreate(BaseModel):
    name: str
    ssh_port: int = 2222
    container_user: str = "root"


class SandboxUpdate(BaseModel):
    container_user: Optional[str] = None
    ssh_port: Optional[int] = None


class SandboxOut(BaseModel):
    id: int
    remote_id: int
    name: str
    ssh_port: int
    container_user: str = "root"
    status: str
    last_seen: Optional[str] = None
    # Joined fields (no password!)
    remote_name: Optional[str] = None
    remote_host: Optional[str] = None
    remote_is_local: Optional[int] = 0
