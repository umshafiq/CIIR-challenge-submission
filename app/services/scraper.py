from __future__ import annotations

import re

import httpx
from bs4 import BeautifulSoup

from app.models import PageDocument, SearchResult
from app.settings import Settings


def _clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _sentence_split(text: str) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+", text)
    sentences = []
    for chunk in chunks:
        cleaned = chunk.strip()
        if len(cleaned) >= 30:
            sentences.append(cleaned[:280])
        if len(sentences) >= 40:
            break
    return sentences


def _extract_title(soup: BeautifulSoup) -> str:
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    h1 = soup.find("h1")
    return h1.get_text(" ", strip=True) if h1 else "Untitled page"


async def scrape_result(result: SearchResult, settings: Settings) -> PageDocument:
    headers = {"User-Agent": "Mozilla/5.0 TraceTable/1.0"}
    async with httpx.AsyncClient(follow_redirects=True, timeout=settings.request_timeout_seconds, headers=headers) as client:
        response = await client.get(str(result.url))
        response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = _clean_text(soup.get_text(" ", strip=True))
    excerpt = text[:400]
    return PageDocument(
        url=result.url,
        title=_extract_title(soup) or result.title,
        text=text[: settings.page_char_limit],
        excerpt=excerpt,
        sentences=_sentence_split(text[: settings.page_char_limit]),
    )
