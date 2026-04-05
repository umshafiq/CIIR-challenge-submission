from __future__ import annotations

import asyncio
import re
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, timedelta

from app.models import Cell, CellCandidate, Citation, EntityRow, PageDocument, RunResponse, SearchResult
from app.services.llm import LLMClient
from app.services.scraper import scrape_result
from app.services.search import SearchProvider
from app.settings import Settings


@dataclass(slots=True)
class PageLoadResult:
    pages: list[PageDocument]
    failed_urls: list[str]


@dataclass(slots=True)
class VerificationResult:
    rows: list[EntityRow]
    dropped_cells: int
    notes: list[str]


class SearchPipeline:
    def __init__(self, settings: Settings, search_provider: SearchProvider, llm_client: LLMClient) -> None:
        self.settings = settings
        self.search_provider = search_provider
        self.llm_client = llm_client

    async def run(self, query: str, max_results: int | None = None) -> RunResponse:
        limit = min(max_results or self.settings.max_search_results, self.settings.max_search_results)
        search_results = await self.search_provider.search(query, limit=limit)
        search_context = "\n".join(f"- {item.title}: {item.snippet}" for item in search_results[:5])
        schema = await self.llm_client.plan_schema(query, search_context)
        page_load = await self._load_pages(search_results[: self.settings.max_pages_to_scrape])
        pages = page_load.pages
        extraction = await self.llm_client.extract_entities(query, schema, pages)
        verification = _verify_extraction(extraction.rows, pages, schema.columns)
        rows = _normalize_rows(verification.rows, schema.columns)
        notes = list(extraction.notes) + verification.notes
        metadata = {
            "query": query,
            "search_provider": self.settings.search_provider,
            "llm_mode": self.settings.llm_mode,
            "notes": notes,
            "row_count": len(rows),
            "page_count": len(pages),
            "search_result_count": len(search_results),
            "failed_page_count": len(page_load.failed_urls),
            "dropped_cell_count": verification.dropped_cells,
        }
        return RunResponse(
            topic_schema=schema,
            rows=rows,
            search_results=search_results,
            pages=pages,
            metadata=metadata,
        )

    async def _load_pages(self, search_results: list[SearchResult]) -> PageLoadResult:
        if self.settings.search_provider == "mock":
            return PageLoadResult(
                pages=[
                    PageDocument(
                        url=result.url,
                        title=result.title,
                        text=f"{result.title}. {result.snippet} Website: {result.url}",
                        excerpt=result.snippet,
                    )
                    for result in search_results
                ],
                failed_urls=[],
            )
        tasks = [scrape_result(result, self.settings) for result in search_results]
        scraped = await asyncio.gather(*tasks, return_exceptions=True)
        pages = [item for item in scraped if not isinstance(item, Exception)]
        failed_urls = [str(result.url) for result, item in zip(search_results, scraped) if isinstance(item, Exception)]
        return PageLoadResult(pages=pages, failed_urls=failed_urls)


def _verify_extraction(rows: list[EntityRow], pages: list[PageDocument], columns: list[str]) -> VerificationResult:
    if not pages:
        return VerificationResult(
            rows=rows,
            dropped_cells=0,
            notes=["Citation verification was skipped because no page text was available."],
        )
    page_lookup = {str(page.url): page for page in pages}
    verified_rows: list[EntityRow] = []
    dropped_cells = 0

    for row in rows:
        verified_cells: dict[str, Cell] = {}
        for column, cell in row.cells.items():
            if column not in columns:
                continue
            if not cell.value:
                continue
            valid_citations = [citation for citation in cell.citations if _citation_supports_cell(cell.value, citation, page_lookup)]
            if valid_citations:
                valid_alternatives = _verify_alternatives(cell.alternatives, page_lookup)
                verified_cells[column] = Cell(value=cell.value, citations=_dedupe_citations(valid_citations))
                verified_cells[column].confidence = _calibrate_confidence(cell, valid_citations)
                verified_cells[column].alternatives = valid_alternatives
                verified_cells[column].stability = cell.stability
                verified_cells[column].review_by = cell.review_by
                verified_cells[column].freshness_reason = cell.freshness_reason
            else:
                dropped_cells += 1
        name_cell = verified_cells.get("name")
        if not name_cell:
            original_name = row.cells.get("name")
            valid_name_citations = [
                citation for citation in (original_name.citations if original_name else [])
                if original_name and _citation_supports_cell(original_name.value, citation, page_lookup)
            ]
            if original_name and original_name.value and valid_name_citations:
                verified_cells["name"] = Cell(value=original_name.value, citations=_dedupe_citations(valid_name_citations))
                verified_cells["name"].confidence = _calibrate_confidence(original_name, valid_name_citations)
                verified_cells["name"].alternatives = _verify_alternatives(original_name.alternatives, page_lookup)
                verified_cells["name"].stability = original_name.stability
                verified_cells["name"].review_by = original_name.review_by
                verified_cells["name"].freshness_reason = original_name.freshness_reason
        if verified_cells:
            verified_rows.append(EntityRow(entity_id=row.entity_id, cells=verified_cells))

    notes: list[str] = []
    if dropped_cells:
        notes.append(
            f"Verification removed {dropped_cells} cell value(s) whose citations could not be matched back to the scraped page text."
        )
    if not verified_rows and rows:
        notes.append("Verification removed all extracted rows; the current evidence could not support the returned values.")
    return VerificationResult(rows=verified_rows, dropped_cells=dropped_cells, notes=notes)


def _normalize_rows(rows: list[EntityRow], columns: list[str]) -> list[EntityRow]:
    deduped: "OrderedDict[str, EntityRow]" = OrderedDict()
    for row in rows:
        key = _row_key(row)
        matched_key = next((existing_key for existing_key, existing in deduped.items() if _rows_match(existing, row)), None)
        if matched_key:
            deduped[matched_key] = _merge_rows(deduped[matched_key], row, columns)
        elif key not in deduped:
            deduped[key] = row
        else:
            deduped[key] = _merge_rows(deduped[key], row, columns)
    normalized = []
    for row in deduped.values():
        full_cells = {}
        for column in columns:
            full_cells[column] = row.cells.get(column, Cell(value="", citations=[], confidence=0.0))
        normalized.append(EntityRow(entity_id=row.entity_id, cells=_annotate_row_stability(full_cells)))
    return normalized


def _merge_rows(left: EntityRow, right: EntityRow, columns: list[str]) -> EntityRow:
    merged = {}
    for column in columns:
        left_cell = left.cells.get(column)
        right_cell = right.cells.get(column)
        if left_cell and left_cell.value:
            merged[column] = left_cell
            if right_cell and right_cell.value and right_cell.value != left_cell.value:
                chosen_value = _choose_better_value(left_cell.value, right_cell.value, column)
                chosen_cell = left_cell if chosen_value == left_cell.value else right_cell
                merged[column] = Cell(
                    value=chosen_value,
                    citations=_dedupe_citations(left_cell.citations + right_cell.citations),
                    stability=_more_urgent_stability(left_cell.stability, right_cell.stability),
                    review_by=_earlier_review_by(left_cell.review_by, right_cell.review_by),
                    freshness_reason=chosen_cell.freshness_reason or left_cell.freshness_reason or right_cell.freshness_reason,
                    confidence=max(left_cell.confidence, right_cell.confidence),
                    alternatives=_merge_alternatives(left_cell, right_cell, chosen_value),
                )
        elif right_cell:
            merged[column] = right_cell
    return EntityRow(entity_id=left.entity_id, cells=merged)


def _row_key(row: EntityRow) -> str:
    name = row.cells.get("name")
    website = row.cells.get("website")
    if website and website.value:
        return website.value.strip().lower()
    if name and name.value:
        return re.sub(r"[^a-z0-9]+", "", name.value.lower())
    return row.entity_id


def _rows_match(left: EntityRow, right: EntityRow) -> bool:
    left_name = _normalized_name(left)
    right_name = _normalized_name(right)
    if left_name and right_name and (left_name == right_name or left_name in right_name or right_name in left_name):
        return True
    left_website = _normalized_website(left)
    right_website = _normalized_website(right)
    return bool(left_website and right_website and left_website == right_website)


def _normalized_name(row: EntityRow) -> str:
    name = row.cells.get("name")
    return re.sub(r"[^a-z0-9]+", "", name.value.lower()) if name and name.value else ""


def _normalized_website(row: EntityRow) -> str:
    website = row.cells.get("website")
    if not website or not website.value:
        return ""
    value = website.value.lower().strip()
    value = value.removeprefix("https://").removeprefix("http://")
    return value.rstrip("/")


def _choose_better_value(left: str, right: str, column: str) -> str:
    if column in {"notable detail", "focus", "use case"}:
        return right if len(right) > len(left) else left
    if column in {"website", "license", "stage", "price range", "deployment model"}:
        return left
    return right if len(right) > len(left) else left


def _dedupe_citations(citations: list[Citation]) -> list[Citation]:
    seen = set()
    unique = []
    for citation in citations:
        key = (str(citation.url), citation.evidence)
        if key in seen:
            continue
        seen.add(key)
        unique.append(citation)
    return unique


def _citation_supports_cell(value: str, citation: Citation, page_lookup: dict[str, PageDocument]) -> bool:
    page = page_lookup.get(str(citation.url))
    evidence = citation.evidence.strip()
    normalized_value = _normalize_text(value)
    normalized_evidence = _normalize_text(evidence)

    if not page or not evidence or not normalized_value:
        return False
    if normalized_evidence and normalized_evidence not in _normalize_text(page.text):
        return False
    if normalized_value in normalized_evidence:
        return True
    if normalized_value in _normalize_text(page.text):
        return True

    value_tokens = _meaningful_tokens(value)
    evidence_tokens = _meaningful_tokens(evidence)
    page_tokens = _meaningful_tokens(page.text)
    if not value_tokens:
        return False

    overlap_with_evidence = len(value_tokens & evidence_tokens) / len(value_tokens)
    overlap_with_page = len(value_tokens & page_tokens) / len(value_tokens)

    if len(value_tokens) == 1:
        return overlap_with_evidence == 1.0 or overlap_with_page == 1.0
    return overlap_with_evidence >= 0.6 or overlap_with_page >= 0.8


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def _meaningful_tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", value.lower()) if len(token) >= 3}


def _annotate_row_stability(cells: dict[str, Cell]) -> dict[str, Cell]:
    annotated: dict[str, Cell] = {}
    for column, cell in cells.items():
        if not cell.value:
            annotated[column] = cell
            continue
        stability, review_by, reason = _assess_cell_stability(column, cell)
        annotated[column] = Cell(
            value=cell.value,
            citations=cell.citations,
            stability=stability,
            review_by=review_by,
            freshness_reason=reason,
            confidence=_resolved_confidence(column, cell),
            alternatives=cell.alternatives,
        )
    return annotated


def _assess_cell_stability(column: str, cell: Cell) -> tuple[str, str | None, str]:
    base_reason = cell.freshness_reason
    existing_stability = cell.stability if cell.stability != "unknown" else None
    existing_review_by = cell.review_by

    heuristic_stability, heuristic_review_by, heuristic_reason = _heuristic_stability(column, cell.value)

    if existing_stability:
        if _stability_rank(heuristic_stability) > _stability_rank(existing_stability):
            return heuristic_stability, heuristic_review_by, heuristic_reason
        return existing_stability, existing_review_by or heuristic_review_by, base_reason or heuristic_reason

    return heuristic_stability, heuristic_review_by, base_reason or heuristic_reason


def _heuristic_stability(column: str, value: str) -> tuple[str, str | None, str]:
    text = f"{column} {value}".lower()
    column_name = column.lower()

    stable_markers = {
        "name",
        "founder",
        "founded",
        "founded year",
        "origin",
        "inventor",
        "invented by",
        "birthplace",
        "headquarters",
        "location",
        "website",
        "license",
        "cuisine",
        "style",
        "category",
        "entity type",
    }
    volatile_markers = {
        "current",
        "president",
        "ceo",
        "cto",
        "cfo",
        "coo",
        "headcount",
        "employees",
        "price",
        "price range",
        "funding",
        "stage",
        "valuation",
        "rank",
        "ranking",
        "top ",
        "open now",
        "availability",
        "revenue",
        "market cap",
        "stock price",
    }
    time_sensitive_markers = {
        "notable detail",
        "focus",
        "use case",
        "deployment model",
        "maintainer",
        "operational",
        "status",
        "latest",
        "recent",
    }

    if any(marker in text or marker == column_name for marker in volatile_markers):
        return "volatile", _future_date(90), "Likely to change because the value describes a current role, ranking, price, count, or company status."
    if any(marker in text or marker == column_name for marker in time_sensitive_markers):
        return "time-sensitive", _future_date(180), "May become stale because the value describes an evolving product, operational detail, or time-bound summary."
    if any(marker in text or marker == column_name for marker in stable_markers):
        return "stable", None, "Likely to remain valid because the value describes a historical, identity, or canonical attribute."
    return "time-sensitive", _future_date(365), "Defaulted to time-sensitive because freshness is unclear from the extracted field."


def _future_date(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def _stability_rank(value: str) -> int:
    order = {"unknown": 0, "stable": 1, "time-sensitive": 2, "volatile": 3}
    return order.get(value, 0)


def _more_urgent_stability(left: str, right: str) -> str:
    return left if _stability_rank(left) >= _stability_rank(right) else right


def _earlier_review_by(left: str | None, right: str | None) -> str | None:
    if left and right:
        return min(left, right)
    return left or right


def _resolved_confidence(column: str, cell: Cell) -> float:
    if cell.confidence != 0.5:
        return cell.confidence
    if column in {"name", "website"}:
        return 0.9
    if column in {"location", "category", "style", "license"}:
        return 0.72
    if column in {"focus", "use case", "notable detail", "deployment model"}:
        return 0.62
    if column in {"stage", "price range"}:
        return 0.56
    return 0.6


def _calibrate_confidence(cell: Cell, valid_citations: list[Citation]) -> float:
    base = cell.confidence if cell.confidence is not None else 0.5
    citation_bonus = min(0.2, 0.05 * max(len(valid_citations) - 1, 0))
    if cell.stability == "volatile":
        penalty = 0.1
    elif cell.stability == "time-sensitive":
        penalty = 0.04
    else:
        penalty = 0.0
    return max(0.0, min(1.0, base + citation_bonus - penalty))


def _verify_alternatives(alternatives: list[CellCandidate], page_lookup: dict[str, PageDocument]) -> list[CellCandidate]:
    verified: list[CellCandidate] = []
    for candidate in alternatives:
        valid_citations = [
            citation for citation in candidate.citations if _citation_supports_cell(candidate.value, citation, page_lookup)
        ]
        if not valid_citations:
            continue
        verified.append(
            CellCandidate(
                value=candidate.value,
                confidence=max(0.0, min(1.0, candidate.confidence)),
                citations=_dedupe_citations(valid_citations),
                rationale=candidate.rationale,
            )
        )
    verified.sort(key=lambda item: item.confidence, reverse=True)
    return verified[:3]


def _merge_alternatives(left: Cell, right: Cell, chosen_value: str) -> list[CellCandidate]:
    candidates: dict[str, CellCandidate] = {}
    for cell in (left, right):
        if cell.value and cell.value != chosen_value:
            candidates[cell.value] = CellCandidate(
                value=cell.value,
                confidence=cell.confidence,
                citations=cell.citations,
                rationale=cell.freshness_reason,
            )
        for alternative in cell.alternatives:
            if alternative.value == chosen_value:
                continue
            existing = candidates.get(alternative.value)
            if existing is None or alternative.confidence > existing.confidence:
                candidates[alternative.value] = alternative
    merged = sorted(candidates.values(), key=lambda item: item.confidence, reverse=True)
    return merged[:3]
