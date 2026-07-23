from __future__ import annotations

from nonoclaw.tools import web_search_tool


def test_web_search_reports_missing_api_key(monkeypatch) -> None:
    monkeypatch.setattr(web_search_tool, "load_dotenv", lambda: None)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    result = web_search_tool.search_web("Amiya Arknights")

    assert result == {"ok": False, "error": "missing TAVILY_API_KEY"}


def test_web_search_normalizes_tavily_results(monkeypatch) -> None:
    class FakeTavilyClient:
        def __init__(self, api_key: str) -> None:
            assert api_key == "test-key"

        def search(self, **kwargs):
            assert kwargs["query"] == "Amiya Arknights"
            assert kwargs["max_results"] == 2
            return {
                "answer": "Amiya leads Rhodes Island.",
                "results": [
                    {
                        "title": "Official profile",
                        "url": "https://example.com/amiya",
                        "content": "Profile content",
                        "score": 0.9,
                        "raw_content": "ignored",
                    }
                ],
            }

    monkeypatch.setattr(web_search_tool, "load_dotenv", lambda: None)
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(web_search_tool, "TavilyClient", FakeTavilyClient)

    result = web_search_tool.search_web("Amiya Arknights", max_results=2)

    assert result == {
        "ok": True,
        "query": "Amiya Arknights",
        "answer": "Amiya leads Rhodes Island.",
        "results": [
            {
                "title": "Official profile",
                "url": "https://example.com/amiya",
                "content": "Profile content",
                "score": 0.9,
            }
        ],
    }
