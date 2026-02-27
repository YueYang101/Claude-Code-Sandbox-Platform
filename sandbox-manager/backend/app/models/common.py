"""Pydantic models for history, commands, and other common types."""

from typing import Optional
from pydantic import BaseModel


class HistoryOut(BaseModel):
    id: int
    sandbox_id: int
    sandbox_name: Optional[str] = None
    remote_host: Optional[str] = None
    workspace_dir: Optional[str] = None
    connected_at: str
    disconnected_at: Optional[str] = None


class CommandOut(BaseModel):
    ssh_command: str
    docker_exec_command: str
