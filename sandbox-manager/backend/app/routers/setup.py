"""Layered setup endpoints (L1-L4)."""

import logging
from fastapi import APIRouter

from ..models.setup import LevelResult, ProvisionRequest
from ..services.remote_service import get_remote
from ..services import setup_service, activity_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/setup", tags=["setup"])


@router.post("/{remote_id}/check/system", response_model=LevelResult)
async def check_system(remote_id: int):
    """L1: System health check — SSH, OS, RAM, disk, CPU."""
    remote = await get_remote(remote_id)
    return await setup_service.check_system(remote)


@router.post("/{remote_id}/check/docker", response_model=LevelResult)
async def check_docker(remote_id: int):
    """L2: Docker check — installed, running, compose, permissions."""
    remote = await get_remote(remote_id)
    return await setup_service.check_docker(remote)


@router.post("/{remote_id}/install/docker")
async def install_docker(remote_id: int):
    """L2: One-click Docker install."""
    remote = await get_remote(remote_id)
    result = await setup_service.install_docker(remote)
    if result["success"]:
        await activity_service.record("install_docker", "remote", remote_id, remote["name"])
    return result


@router.post("/{remote_id}/check/claude", response_model=LevelResult)
async def check_claude(remote_id: int, sandbox_name: str = None):
    """L4: Claude CLI readiness check."""
    remote = await get_remote(remote_id)
    return await setup_service.check_claude(remote, sandbox_name)


@router.post("/{remote_id}/provision/claude")
async def provision_claude(remote_id: int):
    """L4: Install Claude CLI if missing."""
    remote = await get_remote(remote_id)
    result = await setup_service.install_claude(remote)
    if result["success"]:
        await activity_service.record("install_claude", "remote", remote_id, remote["name"])
    return result
