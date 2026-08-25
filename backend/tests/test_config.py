from __future__ import annotations

import json

from app.config import Settings, load_runtime_config, save_runtime_config


def test_settings_strip_provider_url_slashes(tmp_path):
    settings = Settings(data_dir=tmp_path, main_model_base_url="https://chat.example.com/v1/")
    assert settings.main_model_base_url == "https://chat.example.com/v1"


def test_settings_expose_data_paths(tmp_path):
    settings = Settings(data_dir=tmp_path)
    assert settings.sqlite_file == tmp_path / "chat.db"
    assert settings.conversations_dir == tmp_path / "conversations"
    assert settings.workspaces_dir == tmp_path / "workspaces"


def test_runtime_config_round_trips(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("WENSHU_RUNTIME_CONFIG_FILE", str(config_file))
    settings = Settings(
        data_dir=tmp_path,
        main_model_id="chat-test",
        main_model_base_url="https://chat.example.com",
    )

    save_runtime_config(settings, {"main_model_api_key": "sk-saved"})

    persisted = json.loads(config_file.read_text(encoding="utf-8"))
    assert persisted["main_model_id"] == "chat-test"
    assert persisted["main_model_base_url"] == "https://chat.example.com"
    assert persisted["main_model_api_key"] == "sk-saved"
    assert config_file.stat().st_mode & 0o777 == 0o600

    loaded = load_runtime_config()
    assert loaded["main_model_id"] == "chat-test"
    assert loaded["main_model_api_key"] == "sk-saved"


def test_runtime_config_does_not_copy_environment_secrets(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("WENSHU_RUNTIME_CONFIG_FILE", str(config_file))
    settings = Settings(data_dir=tmp_path, main_model_api_key="environment-key")

    save_runtime_config(settings, {"main_model_api_key": None})

    persisted = json.loads(config_file.read_text(encoding="utf-8"))
    assert "main_model_api_key" not in persisted


def test_runtime_config_replaces_secret_then_keeps_it(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("WENSHU_RUNTIME_CONFIG_FILE", str(config_file))
    settings = Settings(data_dir=tmp_path, main_model_id="chat-test")

    save_runtime_config(settings, {"main_model_api_key": "sk-new"})
    save_runtime_config(settings, {"main_model_api_key": None})

    assert load_runtime_config()["main_model_api_key"] == "sk-new"


def test_runtime_config_migrates_legacy_deepseek_fields(tmp_path, monkeypatch):
    config_file = tmp_path / "runtime-config.json"
    monkeypatch.setenv("WENSHU_RUNTIME_CONFIG_FILE", str(config_file))
    config_file.write_text(
        json.dumps(
            {
                "deepseek_base_url": "https://legacy.example.com/",
                "deepseek_model": "legacy-chat",
                "deepseek_api_key": "sk-legacy",
            }
        ),
        encoding="utf-8",
    )

    loaded = load_runtime_config()
    assert loaded["main_model_base_url"] == "https://legacy.example.com"
    assert loaded["main_model_id"] == "legacy-chat"
    assert loaded["main_model_api_key"] == "sk-legacy"
