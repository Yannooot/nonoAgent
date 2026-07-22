from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from langchain_core.tools import StructuredTool
from tavily import TavilyClient


def search_web(query: str, max_results: int = 5) -> dict[str, Any]:
    load_dotenv()
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return {"ok": False, "error": "missing TAVILY_API_KEY"}
    try:
        response = TavilyClient(api_key=api_key).search(
            query=query,
            max_results=max_results,
            include_answer=True,
            search_depth="advanced",
        )
    except Exception as exc:
        return {"ok": False, "query": query, "error": str(exc)}

    results = []
    for item in response.get("results", []):
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "title": str(item.get("title", "")),
                "url": str(item.get("url", "")),
                "content": str(item.get("content", "")),
                "score": item.get("score", 0.0),
            }
        )
    return {
        "ok": True,
        "query": query,
        "answer": str(response.get("answer", "")),
        "results": results,
    }


def build_web_search_tool() -> StructuredTool:
    return StructuredTool.from_function(
        search_web,
        name="WebSearchTool",
        description="Search the web with Tavily and return cited source results.",
    )
