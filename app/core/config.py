from __future__ import annotations

import json
from pathlib import Path
from typing import TypeGuard

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.weight import ObjectiveWeightConfig

LEADERBOARD_PAGE_TTL_SECONDS = 300
ADVANCEMENT_TTL_SECONDS = 600
ADVANCEMENT_DEFINITIONS_TTL_SECONDS = 3600
OBJECTIVES_TTL_SECONDS = 3600
PLAYER_HEAD_TTL_SECONDS = 21600


class Settings(BaseSettings):
    monumenta_api_url: str = "https://api.playmonumenta.com"
    player_head_base_url: str = "https://minotar.net"
    player_head_cache_dir: str = "data/heads"
    player_head_cache_max_files: int = 5000
    cors_origins: str = "*"
    snapshot_dir: str = "data/snapshots"
    snapshot_refresh_seconds: int = 0
    snapshot_keep: int = 3
    log_level: str = "INFO"
    leaderboard_config_path: str = "config/leaderboards.json"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


def get_settings() -> Settings:
    return Settings()


def load_weight_config(path: str | Path) -> dict[str, ObjectiveWeightConfig]:
    config_path = Path(path)
    try:
        raw: object = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(
            f"Could not read leaderboard config at {config_path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in leaderboard config at {config_path}: {exc}"
        ) from exc

    if not isinstance(raw, dict):
        raise TypeError(
            f"Leaderboard config at {config_path} must be a JSON object."
        )

    result: dict[str, ObjectiveWeightConfig] = {}
    for objective, entry in raw.items():
        if not isinstance(objective, str) or not isinstance(entry, dict):
            raise TypeError(
                f"Leaderboard config at {config_path} has an invalid entry "
                f"for objective {objective!r}."
            )
        minutes = entry.get("estimatedTimePerCompletionMinutes")
        group_size = entry.get("groupSize")
        if not _is_positive_int(minutes) or not _is_positive_int(group_size):
            raise ValueError(
                f"Objective {objective!r} in {config_path} must define positive "
                "integer estimatedTimePerCompletionMinutes and groupSize."
            )
        result[objective] = ObjectiveWeightConfig(
            objective=objective,
            estimated_time_per_completion_minutes=minutes,
            group_size=group_size,
        )
    return result


def _is_positive_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
