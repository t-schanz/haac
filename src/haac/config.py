"""Load haac.yaml + .env configuration."""

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel


class HaacConfig(BaseModel):
    ha_url: str = ""
    ha_token: str = ""
    state_dir: Path = Path("state")
    project_dir: Path = Path(".")


def load_config(project_dir: Path | None = None) -> HaacConfig:
    project_dir = Path(project_dir or Path.cwd()).resolve()
    load_dotenv(project_dir / ".env")

    config_path = project_dir / "haac.yaml"
    raw = {}
    if config_path.exists():
        raw = yaml.safe_load(config_path.read_text()) or {}

    state_dir = project_dir / raw.get("state_dir", "state")

    return HaacConfig(
        ha_url=raw.get("ha_url", ""),
        ha_token=os.environ.get("HA_TOKEN", ""),
        state_dir=state_dir,
        project_dir=project_dir,
    )


# Convenience alias
Config = HaacConfig
