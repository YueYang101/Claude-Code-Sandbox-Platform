"""Pydantic models for stats."""

from pydantic import BaseModel


class StatsOut(BaseModel):
    cpu_percent: float = 0.0
    mem_usage: str = ""
    mem_limit: str = ""
    mem_percent: float = 0.0
    net_io: str = ""
    block_io: str = ""
    pids: int = 0


class SystemStats(BaseModel):
    cpu_count: int = 0
    cpu_percent: float = 0.0
    mem_total_mb: int = 0
    mem_used_mb: int = 0
    mem_percent: float = 0.0
    disk_total_gb: int = 0
    disk_used_gb: int = 0
    disk_percent: float = 0.0
    uptime: str = ""
    gpu_name: str = ""
    gpu_utilization: float = 0
    gpu_memory_used_mb: int = 0
    gpu_memory_total_mb: int = 0
    gpu_temp_c: float = 0
