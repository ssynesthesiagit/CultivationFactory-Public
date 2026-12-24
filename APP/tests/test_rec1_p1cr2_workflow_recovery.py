from __future__ import annotations

from ai_provider.secrets import APIProviderSecretStore, InMemorySecretStore


def test_provider_credentials_are_keyed_by_selected_profile() -> None:
    store = InMemorySecretStore()
    store.set("openai-secret-123", "openai")
    store.set("deepseek-secret-123", "deepseek")
    store.set("custom-secret-123", "custom")
    assert store.get("openai") == "openai-secret-123"
    assert store.get("deepseek") == "deepseek-secret-123"
    assert store.get("custom") == "custom-secret-123"
    assert store.delete("deepseek") is True
    assert store.get("deepseek") is None
    assert store.get("openai") == "openai-secret-123"
    assert store.get("custom") == "custom-secret-123"


def test_provider_environment_fallback_is_selected_profile_only(monkeypatch, tmp_path) -> None:
    store = APIProviderSecretStore(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-env-123")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-env-123")
    monkeypatch.setenv("API_PROVIDER_API_KEY", "generic-legacy-123")
    assert store.get("openai") == "openai-env-123"
    assert store.get("deepseek") == "deepseek-env-123"
    assert store.get("custom") is None
    assert store.status("custom")["present"] is False
