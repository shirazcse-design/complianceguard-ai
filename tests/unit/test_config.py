"""Configuration tests. These never load the developer's real .env (`_env_file=None`)."""

from __future__ import annotations

import re

import pytest

from complianceguard.config import LIVE_REQUIRED_KEYS, Settings
from tests.conftest import REPO_ROOT


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in (*LIVE_REQUIRED_KEYS, "CG_ENVIRONMENT"):
        monkeypatch.delenv(key, raising=False)


def test_settings_load_offline_without_credentials():
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert not settings.live_ready
    assert set(settings.missing_live_keys()) == set(LIVE_REQUIRED_KEYS)


def test_secrets_never_rendered(monkeypatch):
    fake = "sk-" + "lf-" + "test-not-a-real-secret"
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", fake)
    settings = Settings(_env_file=None)
    assert settings.langfuse_secret_key is not None
    assert fake not in repr(settings)
    assert fake not in str(settings)
    assert fake not in settings.model_dump_json()
    assert settings.langfuse_secret_key.get_secret_value() == fake


def test_invalid_environment_rejected(monkeypatch):
    monkeypatch.setenv("CG_ENVIRONMENT", "prod-ish")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def _example_keys() -> dict[str, str]:
    pairs = {}
    for line in (REPO_ROOT / ".env.example").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            pairs[key] = value
    return pairs


def test_env_example_lists_all_required_keys():
    assert set(LIVE_REQUIRED_KEYS) <= set(_example_keys())


def test_env_example_contains_only_placeholders():
    for key, value in _example_keys().items():
        if key == "CG_ENVIRONMENT":
            continue
        assert re.fullmatch(r"<[^>]+>", value), f"{key} must be a <placeholder>"


def test_readme_never_overwrites_existing_env():
    readme = (REPO_ROOT / "README.md").read_text()
    unguarded = [
        line
        for line in readme.splitlines()
        if "cp .env.example .env" in line and "[ -f .env ] ||" not in line
    ]
    assert not unguarded, f"unguarded .env copy in README: {unguarded}"
