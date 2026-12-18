import os

import pytest
from pydantic import ValidationError

from backend.app.config import REPO_ROOT, Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("KAVACH_"):
            monkeypatch.delenv(key)


def load():
    return Settings(_env_file=None)


def test_defaults_match_env_example_and_resolve_from_repo_root():
    s = load()
    assert s.db_path == REPO_ROOT / "data" / "kavach.sqlite3"
    assert s.policy_path == REPO_ROOT / "backend" / "policies" / "policy.cedar"
    assert (s.cedar_bin, s.model, s.ollama_url) == ("cedar", "gemma4:e2b", "http://127.0.0.1:11434")
    assert (s.ai_timeout, s.max_upload_bytes, s.session_minutes) == (60, 1_048_576, 60)


def test_env_file_example_is_valid():
    s = Settings(_env_file=REPO_ROOT / ".env.example")
    assert s.trust_registry_path == REPO_ROOT / "data" / "trusted_publishers.json"


def test_cedar_bin_path_resolves_from_repo_root(monkeypatch):
    monkeypatch.setenv("KAVACH_CEDAR_BIN", "./tools/cedar/cedar")
    assert load().cedar_bin == str(REPO_ROOT / "tools" / "cedar" / "cedar")


@pytest.mark.parametrize(
    "url", ["http://0.0.0.0:11434", "http://localhost:11434", "https://ollama.com", "http://127.0.0.1:8080"]
)
def test_non_loopback_ollama_url_rejected(monkeypatch, url):
    monkeypatch.setenv("KAVACH_OLLAMA_URL", url)
    with pytest.raises(ValidationError):
        load()


@pytest.mark.parametrize(
    "key,value",
    [("KAVACH_AI_TIMEOUT", "61"), ("KAVACH_MAX_UPLOAD_BYTES", "1048577"), ("KAVACH_SESSION_MINUTES", "0")],
)
def test_limits_cannot_exceed_contract(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        load()


def test_unknown_env_file_key_rejected(tmp_path):
    env = tmp_path / ".env"
    env.write_text("KAVACH_MDOEL=gemma3:1b\n")
    with pytest.raises(ValidationError):
        Settings(_env_file=env)


def test_settings_are_immutable():
    with pytest.raises(ValidationError):
        load().model = "other"
