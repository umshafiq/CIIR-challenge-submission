from __future__ import annotations

from abc import ABC, abstractmethod
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from app.models import SearchResult
from app.settings import Settings


class SearchProvider(ABC):
    @abstractmethod
    async def search(self, query: str, limit: int) -> list[SearchResult]:
        raise NotImplementedError


class MockSearchProvider(SearchProvider):
    async def search(self, query: str, limit: int) -> list[SearchResult]:
        samples = [
            {
                "title": "Abridge | Clinical conversations, structured",
                "url": "https://www.abridge.com/",
                "snippet": "AI platform focused on turning healthcare conversations into structured clinical documentation.",
            },
            {
                "title": "Hippocratic AI | Safety-first healthcare agents",
                "url": "https://www.hippocraticai.com/",
                "snippet": "Builds large language model agents for patient-facing healthcare workflows and operational support.",
            },
            {
                "title": "PostgreSQL | Open source relational database",
                "url": "https://www.postgresql.org/",
                "snippet": "Mature open source database known for reliability, SQL support, and strong extension ecosystem.",
            },
            {
                "title": "ClickHouse | Real-time analytics database",
                "url": "https://clickhouse.com/",
                "snippet": "Column-oriented open source analytics database designed for high-performance OLAP workloads.",
            },
            {
                "title": "L'Industrie Pizzeria | Brooklyn pizza",
                "url": "https://www.lindustriebk.com/",
                "snippet": "Popular Brooklyn pizzeria known for thin crust slices, burrata, and long lines.",
            },
            {
                "title": "Lucali | Carroll Gardens pizza",
                "url": "https://www.instagram.com/lucali_bk/",
                "snippet": "Beloved Brooklyn pizzeria famous for pies, calzones, and a hard-to-book evening service.",
            },
        ]
        query_terms = {term for term in query.lower().split() if len(term) > 2}
        scored = []
        for sample in samples:
            text = f"{sample['title']} {sample['snippet']}".lower()
            score = sum(term in text for term in query_terms)
            scored.append((score, sample))
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = [sample for score, sample in scored if score > 0][:limit] or [sample for _, sample in scored[:limit]]
        return [SearchResult(**sample) for sample in chosen]


class DuckDuckGoHtmlSearchProvider(SearchProvider):
    async def search(self, query: str, limit: int) -> list[SearchResult]:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        headers = {"User-Agent": "Mozilla/5.0 TraceTable/1.0"}
        async with httpx.AsyncClient(follow_redirects=True, timeout=20.0, headers=headers) as client:
            response = await client.get(url)
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        results: list[SearchResult] = []
        for result in soup.select(".result"):
            link = result.select_one(".result__title a")
            snippet = result.select_one(".result__snippet")
            if not link or not link.get("href"):
                continue
            try:
                results.append(
                    SearchResult(
                        title=link.get_text(" ", strip=True),
                        url=link["href"],
                        snippet=snippet.get_text(" ", strip=True) if snippet else "",
                    )
                )
            except Exception:
                continue
            if len(results) >= limit:
                break
        return results


class BraveSearchProvider(SearchProvider):
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    async def search(self, query: str, limit: int) -> list[SearchResult]:
        headers = {"Accept": "application/json", "X-Subscription-Token": self.api_key}
        params = {"q": query, "count": limit}
        async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
            response = await client.get("https://api.search.brave.com/res/v1/web/search", params=params)
            response.raise_for_status()
        payload = response.json()
        items = payload.get("web", {}).get("results", [])
        return [
            SearchResult(title=item["title"], url=item["url"], snippet=item.get("description", ""))
            for item in items[:limit]
        ]


class SerpApiSearchProvider(SearchProvider):
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    async def search(self, query: str, limit: int) -> list[SearchResult]:
        params = {"engine": "google", "q": query, "api_key": self.api_key, "num": limit}
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get("https://serpapi.com/search.json", params=params)
            response.raise_for_status()
        payload = response.json()
        return [
            SearchResult(title=item["title"], url=item["link"], snippet=item.get("snippet", ""))
            for item in payload.get("organic_results", [])[:limit]
        ]


def build_search_provider(settings: Settings) -> SearchProvider:
    if settings.search_provider == "mock":
        return MockSearchProvider()
    if settings.search_provider == "brave" and settings.brave_api_key:
        return BraveSearchProvider(settings.brave_api_key)
    if settings.search_provider == "serpapi" and settings.serpapi_api_key:
        return SerpApiSearchProvider(settings.serpapi_api_key)
    return DuckDuckGoHtmlSearchProvider()
