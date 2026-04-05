from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(slots=True)
class Settings:
    app_name: str = "TraceTable"
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    search_provider: str = os.getenv("SEARCH_PROVIDER", "mock")
    brave_api_key: str | None = os.getenv("BRAVE_API_KEY")
    serpapi_api_key: str | None = os.getenv("SERPAPI_API_KEY")
    llm_mode: str = os.getenv("LLM_MODE", "mock")
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4.1-mini")
    llm_api_key: str | None = os.getenv("LLM_API_KEY")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    max_search_results: int = int(os.getenv("MAX_SEARCH_RESULTS", "8"))
    max_pages_to_scrape: int = int(os.getenv("MAX_PAGES_TO_SCRAPE", "6"))
    page_char_limit: int = int(os.getenv("PAGE_CHAR_LIMIT", "9000"))
    request_timeout_seconds: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "20"))


settings = Settings()
