"""Pydantic models for container listing and registration."""

from typing import Optional
from pydantic import BaseModel


class DockerContainer(BaseModel):
    name: str
    image: str
    status: str          # "Up 3 hours", "Exited (0) 2 days ago"
    state: str           # "running", "exited", "paused"
    ports: str
    cpu_percent: float = 0.0
    mem_usage: str = ""
    mem_percent: float = 0.0
    is_registered: bool = False
    registered_sandbox_id: Optional[int] = None


class ContainerListResponse(BaseModel):
    containers: list[DockerContainer]
    total: int


class RegisterContainerRequest(BaseModel):
    container_name: str
    container_user: str = "root"
    ssh_port: Optional[int] = None  # auto-detect if not provided
