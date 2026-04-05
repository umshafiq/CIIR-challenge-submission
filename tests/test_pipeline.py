from __future__ import annotations

import unittest

from app.models import Cell, Citation, EntityRow, ExtractionResponse, PageDocument, SearchResult, TopicSchema
from app.services.pipeline import SearchPipeline
from app.settings import Settings


class FakeSearchProvider:
    async def search(self, query: str, limit: int):
        return [
            SearchResult(title="Acme AI", url="https://example.com/acme", snippet="Healthcare automation"),
            SearchResult(title="Beta Health", url="https://example.com/beta", snippet="Clinical copilots"),
        ]


class FakeLLMClient:
    async def plan_schema(self, query: str, search_context: str):
        return TopicSchema(
            query=query,
            entity_type="company",
            columns=["name", "location", "focus", "website"],
        )

    async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]):
        return ExtractionResponse(
            schema=schema,
            rows=[
                EntityRow(
                    entity_id="acme-ai",
                    cells={
                        "name": Cell(value="Acme AI", citations=[Citation(url="https://example.com/acme", title="Acme AI", evidence="Acme AI")]),
                        "focus": Cell(value="Healthcare automation", citations=[Citation(url="https://example.com/acme", title="Acme AI", evidence="Healthcare automation")]),
                    },
                ),
                EntityRow(
                    entity_id="acme-ai",
                    cells={
                        "name": Cell(value="Acme AI", citations=[Citation(url="https://example.com/acme", title="Acme AI", evidence="Acme AI")]),
                        "website": Cell(value="https://example.com/acme", citations=[Citation(url="https://example.com/acme", title="Acme AI", evidence="https://example.com/acme")]),
                    },
                ),
            ],
        )


class SearchPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_pipeline_normalizes_columns_and_merges_duplicate_rows(self):
        settings = Settings(max_search_results=2, max_pages_to_scrape=0)
        pipeline = SearchPipeline(settings=settings, search_provider=FakeSearchProvider(), llm_client=FakeLLMClient())

        result = await pipeline.run("AI startups in healthcare")

        self.assertEqual(result.topic_schema.columns, ["name", "location", "focus", "website"])
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0].cells["name"].value, "Acme AI")
        self.assertEqual(result.rows[0].cells["focus"].value, "Healthcare automation")
        self.assertEqual(result.rows[0].cells["website"].value, "https://example.com/acme")
        self.assertEqual(result.rows[0].cells["location"].value, "")
        self.assertEqual(result.rows[0].cells["name"].stability, "stable")
        self.assertEqual(result.rows[0].cells["website"].stability, "stable")
        self.assertEqual(result.rows[0].cells["location"].stability, "unknown")
        self.assertGreater(result.rows[0].cells["website"].confidence, result.rows[0].cells["focus"].confidence)

    async def test_pipeline_merges_by_website_and_prefers_richer_descriptive_value(self):
        class RicherLLMClient:
            async def plan_schema(self, query: str, search_context: str):
                return TopicSchema(query=query, entity_type="company", columns=["name", "focus", "website"])

            async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]):
                return ExtractionResponse(
                    schema=schema,
                    rows=[
                        EntityRow(
                            entity_id="hippocratic-ai",
                            cells={
                                "name": Cell(value="Hippocratic AI", citations=[Citation(url="https://hippocraticai.com", title="Hippocratic AI", evidence="Hippocratic AI")]),
                                "focus": Cell(value="Healthcare agents", citations=[Citation(url="https://hippocraticai.com", title="Hippocratic AI", evidence="Healthcare agents")]),
                                "website": Cell(value="https://hippocraticai.com", citations=[Citation(url="https://hippocraticai.com", title="Hippocratic AI", evidence="https://hippocraticai.com")]),
                            },
                        ),
                        EntityRow(
                            entity_id="hippocratic",
                            cells={
                                "name": Cell(value="Hippocratic", citations=[Citation(url="https://hippocraticai.com/", title="Hippocratic AI", evidence="Hippocratic")]),
                                "focus": Cell(value="Safety-first language model agents for healthcare workflows", citations=[Citation(url="https://hippocraticai.com/", title="Hippocratic AI", evidence="Safety-first language model agents for healthcare workflows")]),
                                "website": Cell(value="https://hippocraticai.com/", citations=[Citation(url="https://hippocraticai.com/", title="Hippocratic AI", evidence="https://hippocraticai.com/")]),
                            },
                        ),
                    ],
                )

        settings = Settings(max_search_results=2, max_pages_to_scrape=0)
        pipeline = SearchPipeline(settings=settings, search_provider=FakeSearchProvider(), llm_client=RicherLLMClient())

        result = await pipeline.run("AI startups in healthcare")

        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0].cells["focus"].value, "Safety-first language model agents for healthcare workflows")
        self.assertEqual(len(result.rows[0].cells["focus"].citations), 2)
        self.assertEqual(result.rows[0].cells["focus"].stability, "time-sensitive")

    async def test_pipeline_drops_cells_with_unsupported_citations(self):
        class VerifyingSearchProvider:
            async def search(self, query: str, limit: int):
                return [
                    SearchResult(
                        title="Gamma Health",
                        url="https://example.com/gamma",
                        snippet="AI documentation tools for clinics",
                    )
                ]

        class UnsupportedCitationLLMClient:
            async def plan_schema(self, query: str, search_context: str):
                return TopicSchema(query=query, entity_type="company", columns=["name", "focus", "website"])

            async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]):
                return ExtractionResponse(
                    schema=schema,
                    rows=[
                        EntityRow(
                            entity_id="gamma-health",
                            cells={
                                "name": Cell(
                                    value="Gamma Health",
                                    citations=[
                                        Citation(
                                            url="https://example.com/gamma",
                                            title="Gamma Health",
                                            evidence="Gamma Health. AI documentation tools for clinics",
                                        )
                                    ],
                                ),
                                "focus": Cell(
                                    value="Hospital revenue cycle optimization",
                                    citations=[
                                        Citation(
                                            url="https://example.com/gamma",
                                            title="Gamma Health",
                                            evidence="Gamma Health. AI documentation tools for clinics",
                                        )
                                    ],
                                ),
                                "website": Cell(
                                    value="https://gammahealth.ai",
                                    citations=[
                                        Citation(
                                            url="https://example.com/gamma",
                                            title="Gamma Health",
                                            evidence="Gamma Health. AI documentation tools for clinics",
                                        )
                                    ],
                                ),
                            },
                        )
                    ],
                )

        settings = Settings(max_search_results=1, max_pages_to_scrape=1, search_provider="mock")
        pipeline = SearchPipeline(
            settings=settings,
            search_provider=VerifyingSearchProvider(),
            llm_client=UnsupportedCitationLLMClient(),
        )

        result = await pipeline.run("AI startups in healthcare")

        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0].cells["name"].value, "Gamma Health")
        self.assertEqual(result.rows[0].cells["focus"].value, "")
        self.assertEqual(result.rows[0].cells["website"].value, "")
        self.assertEqual(result.metadata["dropped_cell_count"], 2)
        self.assertTrue(any("Verification removed 2 cell value(s)" in note for note in result.metadata["notes"]))

    async def test_pipeline_marks_volatile_fields_for_earlier_review(self):
        class VolatileSearchProvider:
            async def search(self, query: str, limit: int):
                return [
                    SearchResult(
                        title="Example Nation",
                        url="https://example.com/nation",
                        snippet="Example Nation president Jane Doe and population 25 million.",
                    )
                ]

        class VolatileLLMClient:
            async def plan_schema(self, query: str, search_context: str):
                return TopicSchema(query=query, entity_type="country", columns=["name", "president", "population"])

            async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]):
                return ExtractionResponse(
                    schema=schema,
                    rows=[
                        EntityRow(
                            entity_id="example-nation",
                            cells={
                                "name": Cell(
                                    value="Example Nation",
                                    citations=[
                                        Citation(
                                            url="https://example.com/nation",
                                            title="Example Nation",
                                            evidence="Example Nation. Example Nation president Jane Doe and population 25 million.",
                                        )
                                    ],
                                ),
                                "president": Cell(
                                    value="Jane Doe",
                                    citations=[
                                        Citation(
                                            url="https://example.com/nation",
                                            title="Example Nation",
                                            evidence="Example Nation president Jane Doe and population 25 million.",
                                        )
                                    ],
                                ),
                                "population": Cell(
                                    value="25 million",
                                    citations=[
                                        Citation(
                                            url="https://example.com/nation",
                                            title="Example Nation",
                                            evidence="Example Nation president Jane Doe and population 25 million.",
                                        )
                                    ],
                                ),
                            },
                        )
                    ],
                )

        settings = Settings(max_search_results=1, max_pages_to_scrape=1, search_provider="mock")
        pipeline = SearchPipeline(
            settings=settings,
            search_provider=VolatileSearchProvider(),
            llm_client=VolatileLLMClient(),
        )

        result = await pipeline.run("current president of Example Nation")

        self.assertEqual(result.rows[0].cells["president"].stability, "volatile")
        self.assertEqual(result.rows[0].cells["population"].stability, "time-sensitive")
        self.assertIsNotNone(result.rows[0].cells["president"].review_by)

    async def test_pipeline_keeps_supported_alternative_candidates(self):
        class AlternativeSearchProvider:
            async def search(self, query: str, limit: int):
                return [
                    SearchResult(
                        title="Omega Database",
                        url="https://example.com/omega",
                        snippet="Omega Database can be deployed as managed service or self-hosted software.",
                    )
                ]

        class AlternativeLLMClient:
            async def plan_schema(self, query: str, search_context: str):
                return TopicSchema(query=query, entity_type="database", columns=["name", "deployment model"])

            async def extract_entities(self, query: str, schema: TopicSchema, pages: list[PageDocument]):
                return ExtractionResponse(
                    schema=schema,
                    rows=[
                        EntityRow(
                            entity_id="omega-database",
                            cells={
                                "name": Cell(
                                    value="Omega Database",
                                    citations=[
                                        Citation(
                                            url="https://example.com/omega",
                                            title="Omega Database",
                                            evidence="Omega Database. Omega Database can be deployed as managed service or self-hosted software.",
                                        )
                                    ],
                                    confidence=0.92,
                                ),
                                "deployment model": Cell(
                                    value="managed service",
                                    citations=[
                                        Citation(
                                            url="https://example.com/omega",
                                            title="Omega Database",
                                            evidence="Omega Database can be deployed as managed service or self-hosted software.",
                                        )
                                    ],
                                    confidence=0.64,
                                    alternatives=[
                                        {
                                            "value": "self-hosted",
                                            "confidence": 0.58,
                                            "citations": [
                                                {
                                                    "url": "https://example.com/omega",
                                                    "title": "Omega Database",
                                                    "evidence": "Omega Database can be deployed as managed service or self-hosted software.",
                                                }
                                            ],
                                            "rationale": "Page mentions a second deployment option.",
                                        }
                                    ],
                                ),
                            },
                        )
                    ],
                )

        settings = Settings(max_search_results=1, max_pages_to_scrape=1, search_provider="mock")
        pipeline = SearchPipeline(
            settings=settings,
            search_provider=AlternativeSearchProvider(),
            llm_client=AlternativeLLMClient(),
        )

        result = await pipeline.run("deployment options for Omega Database")

        deployment = result.rows[0].cells["deployment model"]
        self.assertEqual(deployment.value, "managed service")
        self.assertEqual(len(deployment.alternatives), 1)
        self.assertEqual(deployment.alternatives[0].value, "self-hosted")
        self.assertGreater(deployment.confidence, 0.5)


if __name__ == "__main__":
    unittest.main()
