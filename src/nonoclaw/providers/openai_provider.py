from __future__ import annotations

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI


def create_model() -> ChatOpenAI:
    load_dotenv()
    api_key = os.getenv("API_KEY") or os.getenv("OPENAI_API_KEY")
    model = os.getenv("MODEL") or os.getenv("OPENAI_MODEL")
    base_url = os.getenv("BASE_URL") or os.getenv("OPENAI_BASE_URL")
    if not api_key:
        raise ValueError("Set API_KEY or OPENAI_API_KEY in the environment or .env")
    if not model:
        raise ValueError("Set MODEL or OPENAI_MODEL in the environment or .env")
    kwargs = {"api_key": api_key, "model": model}
    if base_url:
        kwargs["base_url"] = base_url
    return ChatOpenAI(**kwargs)
