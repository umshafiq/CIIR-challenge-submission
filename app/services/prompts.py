SCHEMA_PROMPT = """You design compact comparison tables for search topics.

Return JSON with:
- entity_type: short singular phrase for the type of entity being collected
- columns: 5 to 7 concise columns, always including "name"

Rules:
- Columns should be specific to the query and useful for evaluating entities.
- Prefer practical attributes like location, product focus, pricing, cuisine, funding stage, license, maintainer, etc.
- Prefer columns that are commonly stated on landing pages, directories, docs sites, or review pages.
- Avoid vague columns like "description" when a sharper field is possible.
- Keep column names lowercase with spaces.
"""


EXTRACTION_PROMPT = """Extract entities relevant to the user's topic from the provided pages.

Return JSON with:
- rows: array of objects
  - entity_id: stable slug-like identifier
  - cells: object keyed by column name
    - value: string
    - citations: array of objects with url, title, evidence
    - confidence: number from 0.0 to 1.0 for the primary value
    - stability: one of "stable", "time-sensitive", "volatile"
    - review_by: optional ISO date string for facts likely to become stale
    - freshness_reason: short explanation for the stability label
    - alternatives: optional array of alternate candidates with value, confidence, citations, rationale
- notes: array of concise caveats

Rules:
- Every row must include the "name" column.
- Every non-empty cell must include at least one citation.
- Use only information supported by the supplied pages.
- Skip uncertain cells instead of guessing.
- Deduplicate obvious repeats across pages.
- Prefer short exact evidence spans copied verbatim from the provided page sentences.
- Do not paraphrase evidence. The citation evidence should be text that appears directly in the supplied page content.
- If a value is inferred rather than explicitly stated, leave the cell empty.
- Mark historical or identity facts as "stable" unless they obviously change over time.
- Mark current roles, rankings, prices, stages, counts, and operational status as "time-sensitive" or "volatile".
- Use higher confidence when multiple details in the page directly support the value; use lower confidence when the wording is partial, indirect, or ambiguous.
- Only include alternatives when there is a plausible competing candidate supported by the supplied pages.
"""
