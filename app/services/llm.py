from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.models import ExtractionResponse, PageDocument, TopicSchema
from app.services.prompts import EXTRACTION_PROMPT, SCHEMA_PROMPT
from app.settings import Settings


class LLMClient(ABC):
    @abstractmethod
    async def plan_schema(self, query: str, search_context: str) -> TopicSchema:
        raise NotImplementedError

    @abstractmethod
    async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]) -> ExtractionResponse:
        raise NotImplementedError


class MockLLMClient(LLMClient):
    async def plan_schema(self, query: str, search_context: str) -> TopicSchema:
        q = query.lower()
        context = f"{q} {search_context.lower()}"
        if "pizza" in context or "restaurant" in context or "pizzeria" in context:
            columns = ["name", "location", "style", "price range", "notable detail", "website"]
            entity_type = "restaurant"
        elif "startup" in context or "company" in context or "healthcare" in context:
            columns = ["name", "location", "focus", "stage", "notable detail", "website"]
            entity_type = "company"
        elif "database" in context or "sql" in context or "olap" in context:
            columns = ["name", "category", "use case", "license", "deployment model", "website"]
            entity_type = "database tool"
        else:
            columns = ["name", "category", "use case", "license", "notable detail", "website"]
            entity_type = "entity"
        return TopicSchema(query=query, columns=columns, entity_type=entity_type)

    async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]) -> ExtractionResponse:
        rows: list[dict[str, Any]] = []
        for index, page in enumerate(pages, start=1):
            website = str(page.url)
            name = _extract_entity_name(page.title, page.sentences) or f"{schema.entity_type.title()} {index}"
            cells: dict[str, Any] = {
                "name": {
                    "value": name,
                    "citations": [_citation(page, _best_evidence(page, [name, page.title]))],
                    "confidence": 0.9,
                }
            }
            for column in schema.columns:
                if column == "name":
                    continue
                value = ""
                if column == "website":
                    value = website
                elif column == "location":
                    value = _find_location_like_text(page.text)
                elif column in {"focus", "use case"}:
                    value = _find_focus_like_text(page)
                elif column == "style":
                    value = _find_style_like_text(page.text)
                elif column == "category":
                    value = _find_category_like_text(page.text)
                elif column in {"price range", "stage", "license"}:
                    value = _find_keyword_match(page.text, column)
                elif column == "deployment model":
                    value = _find_keyword_match(page.text, column)
                elif column == "notable detail":
                    value = _best_evidence(page, [name, "platform", "known for", "focus", "database", "pizza"])[:120]
                if value:
                    cells[column] = {
                        "value": value,
                        "citations": [_citation(page, _best_evidence(page, [value, column, name]))],
                        "confidence": _mock_confidence_for_column(column, value),
                    }
            rows.append({"entity_id": _slugify(name), "cells": cells})
        payload = {"schema": schema.model_dump(), "rows": rows, "notes": ["Results generated in mock mode; connect an LLM for higher fidelity extraction."]}
        return ExtractionResponse.model_validate(payload)


class OpenAICompatibleLLMClient(LLMClient):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def plan_schema(self, query: str, search_context: str) -> TopicSchema:
        prompt = {
            "query": query,
            "search_context": search_context,
            "instructions": SCHEMA_PROMPT,
        }
        payload = await self._chat(prompt)
        return TopicSchema(query=query, **payload)

    async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]) -> ExtractionResponse:
        prompt = {
            "query": query,
            "schema": schema.model_dump(),
            "pages": [page.model_dump(include={"url", "title", "excerpt", "sentences"}) for page in pages],
            "instructions": EXTRACTION_PROMPT,
        }
        payload = await self._chat(prompt)
        payload["schema"] = schema.model_dump()
        return ExtractionResponse.model_validate(payload)

    async def _chat(self, prompt: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": "You return strict JSON only. Do not wrap the answer in markdown."},
                {"role": "user", "content": json.dumps(prompt)},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        async with httpx.AsyncClient(timeout=45.0, headers=headers) as client:
            response = await client.post(f"{self.settings.llm_base_url.rstrip('/')}/chat/completions", json=body)
            response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return json.loads(content)


def build_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_mode == "live" and settings.llm_api_key:
        return OpenAICompatibleLLMClient(settings)
    return MockLLMClient()


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "entity"


def _extract_entity_name(title: str, sentences: list[str]) -> str:
    parts = re.split(r"[|\-:]", title)
    for part in parts:
        candidate = part.strip()
        if 2 <= len(candidate) <= 80:
            return candidate
    if sentences:
        return sentences[0][:80]
    return title[:80].strip()


def _find_location_like_text(text: str) -> str:
    match = re.search(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:,\s*[A-Z]{2})?)\b", text)
    return match.group(1) if match else ""


def _find_focus_like_text(page: PageDocument) -> str:
    keywords = ["focus", "builds", "helps", "platform", "database", "analytics", "healthcare", "clinical", "open source"]
    return _best_evidence(page, keywords)[:120]


def _find_style_like_text(text: str) -> str:
    patterns = [
        r"\b(thin crust|neapolitan|new york[- ]style|sicilian|wood-fired|coal-fired)\b",
        r"\b(slice shop|whole pies|tavern-style)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)
    return ""


def _find_category_like_text(text: str) -> str:
    patterns = [
        r"\b(relational database|analytics database|vector database|document database|data warehouse|search engine)\b",
        r"\b(open source database|database platform|developer tool)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)
    return ""


def _find_keyword_match(text: str, column: str) -> str:
    patterns = {
        "price range": r"(\$+\s?(?:-\s?\$+)?)",
        "stage": r"\b(seed|series [a-d]|bootstrapped|public)\b",
        "license": r"\b(MIT|Apache 2\.0|GPLv3|BSD|commercial|open source)\b",
        "deployment model": r"\b(cloud|self-hosted|managed service|hybrid|serverless)\b",
    }
    pattern = patterns.get(column)
    if not pattern:
        return ""
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else ""


def _best_evidence(page: PageDocument, hints: list[str]) -> str:
    hint_terms = [hint.lower() for hint in hints if hint]
    ranked = []
    for sentence in page.sentences or [page.excerpt]:
        lowered = sentence.lower()
        score = sum(term in lowered for term in hint_terms)
        if sentence:
            ranked.append((score, len(sentence), sentence))
    ranked.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    if ranked and ranked[0][0] > 0:
        return ranked[0][2]
    return (page.sentences[0] if page.sentences else page.excerpt)[:220]


def _citation(page: PageDocument, evidence: str) -> dict[str, str]:
    return {
        "url": str(page.url),
        "title": page.title,
        "evidence": evidence[:220],
    }


def _mock_confidence_for_column(column: str, value: str) -> float:
    if not value:
        return 0.0
    if column in {"name", "website"}:
        return 0.95
    if column in {"location", "category", "style", "license"}:
        return 0.78
    if column in {"focus", "use case", "notable detail"}:
        return 0.62
    if column in {"stage", "price range", "deployment model"}:
        return 0.55
    return 0.6
