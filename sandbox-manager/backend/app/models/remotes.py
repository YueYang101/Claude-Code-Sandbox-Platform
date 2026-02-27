"""Pydantic models for remote hosts."""

from typing import Optional
from pydantic import BaseModel


class RemoteCreate(BaseModel):
    name: str
    host: str = ""
    user: str = ""
    password: str = ""
    projects_dir: str = "~/Desktop/Projects"
    sandboxes_dir: Optional[str] = None
    is_local: bool = False


class RemoteUpdate(BaseModel):
    name: Optional[str] = None
    host: Optional[str] = None
    user: Optional[str] = None
    password: Optional[str] = None
    projects_dir: Optional[str] = None
    sandboxes_dir: Optional[str] = None


class RemoteHostCreate(BaseModel):
    host: str
    user: str = ""
    password: str = ""
    label: str = ""


class RemoteHostOut(BaseModel):
    id: int
    remote_id: int
    host: str
    user: str
    has_password: bool = False
    label: str = ""
    is_reachable: bool = False
    last_checked: Optional[str] = None
    priority: int = 0


class RemoteOut(BaseModel):
    id: int
    name: str
    host: str
    user: str
    has_password: bool = False
    projects_dir: str
    sandboxes_dir: Optional[str] = None
    is_local: int = 0
    created_at: str
    hosts: list[RemoteHostOut] = []


class TestConnectionRequest(BaseModel):
    host: str = ""
    user: str = ""
    password: str = ""
    is_local: bool = False
