"""Load settings and the effective dashboard profile."""
import os
from pathlib import Path

from .__main__ import enabled_modules, parse_config
from .preferences import effective_profile, metric_visibility, preferences


def default_profile() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config_home / "desktelemetry" / "config.yaml"


def load_profile(data: bytes) -> tuple[dict, dict, dict[str, bool]]:
    config = parse_config(data.decode())
    settings = preferences(config)
    profile = effective_profile(config)
    enabled = enabled_modules(profile, watch=False)
    return settings, {module["id"]: module for module in profile["modules"]}, metric_visibility(settings, enabled)
