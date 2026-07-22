from __future__ import annotations

from nonoclaw.providers import openai_provider


def test_create_model_uses_repository_environment(monkeypatch) -> None:
    captured: dict = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(openai_provider, "ChatOpenAI", FakeChatOpenAI)
    monkeypatch.setattr(openai_provider, "load_dotenv", lambda: None)
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setenv("MODEL", "test-model")
    monkeypatch.setenv("BASE_URL", "https://example.invalid/v1")

    model = openai_provider.create_model()

    assert isinstance(model, FakeChatOpenAI)
    assert captured == {
        "api_key": "test-key",
        "model": "test-model",
        "base_url": "https://example.invalid/v1",
    }
