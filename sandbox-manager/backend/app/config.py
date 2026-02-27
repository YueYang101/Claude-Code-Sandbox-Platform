"""Application configuration via pydantic-settings."""

import json
import os
from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import Field


class RemoteSeed(dict):
    """A known remote host configuration for seeding."""
    pass


class Settings(BaseSettings):
    db_path: str = Field(default="/data/sandbox-manager.db", alias="DB_PATH")
    host_projects_dir: str = Field(
        default=os.path.expanduser("~/projects"), alias="HOST_PROJECTS_DIR"
    )
    container_projects_dir: Optional[str] = Field(
        default=None, alias="CONTAINER_PROJECTS_DIR"
    )
    cors_origins: list[str] = Field(
        default=["http://localhost:5173", "http://localhost:8080"],
    )
    known_remotes_json: str = Field(default="[]", alias="KNOWN_REMOTES")

    @property
    def known_remotes(self) -> list[dict]:
        try:
            return json.loads(self.known_remotes_json)
        except (json.JSONDecodeError, TypeError):
            return []

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
