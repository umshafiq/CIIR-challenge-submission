from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class SearchResult(BaseModel):
    title: str
    url: HttpUrl
    snippet: str = ""


class PageDocument(BaseModel):
    url: HttpUrl
    title: str
    text: str
    excerpt: str = ""
    sentences: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    url: HttpUrl
    title: str
    evidence: str


class CellCandidate(BaseModel):
    value: str
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[Citation] = Field(default_factory=list)
    rationale: str | None = None


class Cell(BaseModel):
    value: str
    citations: list[Citation] = Field(default_factory=list)
    stability: Literal["unknown", "stable", "time-sensitive", "volatile"] = "unknown"
    review_by: str | None = None
    freshness_reason: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    alternatives: list[CellCandidate] = Field(default_factory=list)


class EntityRow(BaseModel):
    entity_id: str
    cells: dict[str, Cell]


class TopicSchema(BaseModel):
    query: str
    columns: list[str]
    entity_type: str


class ExtractionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    topic_schema: TopicSchema = Field(alias="schema")
    rows: list[EntityRow]
    notes: list[str] = Field(default_factory=list)


class RunRequest(BaseModel):
    query: str = Field(min_length=3)
    max_results: int | None = Field(default=None, ge=1, le=12)


class RunResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    topic_schema: TopicSchema = Field(alias="schema")
    rows: list[EntityRow]
    search_results: list[SearchResult]
    pages: list[PageDocument]
    metadata: dict[str, Any]
