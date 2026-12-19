from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import Settings, load_weight_config

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_load_repo_leaderboard_config() -> None:
    config = load_weight_config(REPO_ROOT / "config" / "leaderboards.json")

    assert len(config) == 11
    assert config["Zenith"].estimated_time_per_completion_minutes == 15
    assert config["Zenith"].group_size == 4
    assert config["TwistedXWins"].group_size == 2
    assert config["MasqueradersRuin"].group_size == 6
    assert config["SKRCombatRooms"].group_size == 1


def test_load_weight_config_rejects_invalid_values(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(
        json.dumps({"Bad": {"estimatedTimePerCompletionMinutes": 0, "groupSize": 4}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="positive integer"):
        load_weight_config(path)


def test_load_weight_config_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Could not read"):
        load_weight_config(tmp_path / "missing.json")


def test_settings_defaults_and_cors_parsing() -> None:
    settings = Settings()
    assert settings.cors_origin_list() == ["*"]

    parsed = Settings(cors_origins="https://a.example, https://b.example")
    assert parsed.cors_origin_list() == ["https://a.example", "https://b.example"]
