# TraceTable

TraceTable is a research prototype for the "Agentic Search Challenge." It takes a topic query such as "AI startups in healthcare" or "open source database tools" and produces a structured table of entities with cell-level supporting evidence pulled from web pages.

The project is intentionally built as an inspectable pipeline rather than a pure summarization demo. The goal is to explore a practical question: how far can a lightweight search-scrape-extract system go toward producing useful structured outputs that a user can audit?

## Project framing

This repository should be read as an end-to-end prototype with a clear development arc:

1. Start from the minimum viable challenge submission: accept a query, search the web, scrape pages, extract entities with an LLM, and return a structured table.
2. Push beyond the baseline by making the schema query-specific instead of fixed.
3. Make the output more inspectable by attaching evidence at the cell level rather than only at the row level.
4. Keep the system modular enough to swap search providers and LLM backends without changing the pipeline shape.

The current implementation is strongest as a foundation for further iteration. It demonstrates the right architecture and some useful ideas, while still leaving clear room for improvements in retrieval quality, extraction robustness, and citation precision.

## What the system currently does

- Accepts a topic query and optional result limit
- Retrieves search results through a provider abstraction
- Scrapes and cleans page text from retrieved URLs
- Plans a compact schema for the topic instead of using one fixed set of columns
- Extracts structured rows with an LLM or a local mock implementation
- Returns rows with per-cell citations and evidence snippets
- Deduplicates overlapping rows and normalizes missing columns
- Exposes the pipeline through a small FastAPI app and simple browser UI

## Why this design

The challenge is not just to "search and summarize." The more interesting problem is how to produce a table that is both useful and inspectable. This prototype is organized around three design choices:

1. Query-specific schema generation

Different topics should induce different tables. "AI startups in healthcare" should not use the same columns as "Brooklyn pizza places" or "open source database tools." The pipeline therefore plans a compact schema from the query and search context before extraction.

2. Cell-level evidence

Attaching evidence only at the row level makes auditing difficult. TraceTable instead stores citations on each populated cell. In the current implementation, that evidence is sentence- or snippet-level rather than span-exact, but the model is designed around the idea that structured outputs should remain inspectable.

3. Provider-based architecture

Search and LLM access are abstracted behind adapters. This keeps the core pipeline stable while allowing the system to run in different modes:

- mock search and mock extraction for offline demos
- DuckDuckGo HTML fallback for zero-key experimentation
- Brave Search or SerpAPI for stronger retrieval
- OpenAI-compatible chat completions for live extraction

## Architecture

```text
Query
  -> Search provider
  -> Search result snippets
  -> Schema planning
  -> Page scraping and sentence extraction
  -> LLM-based entity extraction
  -> Row merge and normalization
  -> Structured table with cell citations
```

## Project structure

```text
app/
  main.py
  models.py
  settings.py
  services/
    llm.py
    pipeline.py
    prompts.py
    scraper.py
    search.py
static/
  app.js
  styles.css
templates/
  index.html
tests/
  test_pipeline.py
```

## Setup

1. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

2. Install dependencies

```bash
pip install -r requirements.txt
```

3. Choose a runtime mode

Mock mode requires no keys and is useful for local validation:

```bash
export LLM_MODE=mock
export SEARCH_PROVIDER=mock
```

Live mode uses an OpenAI-compatible API:

```bash
export LLM_MODE=live
export LLM_API_KEY=your_key_here
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_MODEL=gpt-4.1-mini
```

Optional search providers:

```bash
export SEARCH_PROVIDER=duckduckgo_html
```

```bash
export SEARCH_PROVIDER=brave
export BRAVE_API_KEY=your_brave_key
```

```bash
export SEARCH_PROVIDER=serpapi
export SERPAPI_API_KEY=your_serpapi_key
```

4. Run the app

```bash
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000`.

## API

`POST /api/run`

Request body:

```json
{
  "query": "AI startups in healthcare",
  "max_results": 6
}
```

Example response shape:

```json
{
  "schema": {
    "query": "AI startups in healthcare",
    "entity_type": "company",
    "columns": ["name", "location", "focus", "stage", "notable detail", "website"]
  },
  "rows": [
    {
      "entity_id": "example-company",
      "cells": {
        "name": {
          "value": "Example Company",
          "citations": [
            {
              "url": "https://example.com",
              "title": "Example Company",
              "evidence": "Evidence snippet"
            }
          ]
        }
      }
    }
  ]
}
```

## Development arc

This project evolved in three stages.

### Stage 1: Basic end-to-end pipeline

The first target was simply to satisfy the challenge requirements with a small but runnable system:

- accept a query
- search the web
- scrape the returned pages
- ask an LLM for structured output
- render the result through an API and UI

This stage established the basic execution flow and the project structure.

### Stage 2: Make the output inspectable

A basic pipeline can return plausible rows, but those rows are hard to trust if they are not auditable. The next step was to make evidence part of the data model itself by attaching citations to cells rather than only to rows or the whole response.

That decision shaped the rest of the system:

- the scraper preserves sentence-like text chunks
- the extraction response includes citations for populated cells
- the UI can surface the evidence directly when the table is inspected

### Stage 3: Make the pipeline adaptable

Once the basic shape was working, the next concern was flexibility:

- different queries should produce different schemas
- different environments should use different search providers
- the project should still run locally without API keys

That led to the current provider-based design and mock mode. It makes the repository easier to demo, test locally, and extend, even though the live path is still stronger than the mock path in realistic settings.

## Current strengths

- Clean separation between search, scraping, extraction, and response assembly
- Query-specific schema planning instead of one hard-coded table template
- Cell-level evidence model, which is more useful for inspection than row-level citation only
- Small, understandable codebase that can be extended without major restructuring
- Offline-friendly mock mode that keeps the full app runnable without secrets

## Trade-offs

- The scraper favors simplicity and broad compatibility over site-specific parsing accuracy.
- The evidence model favors inspectability over exact provenance; snippets are stored, but exact DOM spans are not.
- The system keeps the live LLM path simple by using OpenAI-compatible chat completions rather than provider-specific integrations.
- Deduplication is intentionally conservative and lightweight rather than using embeddings or a heavier entity-resolution stage.
- The mock path is useful for development and demos, but it is not representative of realistic output quality.

## Limitations

The current system has several important limitations, and they matter directly to how the output should be interpreted.

1. Citation precision is limited

Each populated cell includes supporting evidence, but the evidence is currently a sentence or snippet rather than an exact DOM span, token offset, or formally verified support span. This makes the output inspectable, but not fully provenance-complete.

2. Extraction is not independently verified

The live LLM path asks the model to return structured rows and citations, but the pipeline does not yet run a second verification pass to confirm that every cited snippet truly supports the extracted value.

3. Scraping is intentionally shallow

The scraper removes scripts and extracts visible text, which works on many pages but degrades on:

- JavaScript-heavy sites
- sites with aggressive anti-bot controls
- directory pages with noisy layout text
- pages where the useful data is structured but not well expressed in free text

4. Search quality dominates output quality

The downstream extraction can only be as good as the retrieved pages. Poor query phrasing or weak search results will lead to weak tables even if the extraction step behaves correctly.

5. Deduplication is heuristic

Rows are merged using normalized names and website matching. This helps with obvious duplicates, but it is not a robust entity-resolution system.

6. Evaluation is still limited

The tests currently focus on row normalization and merging behavior. They do not yet provide broad end-to-end evaluation of retrieval quality, extraction accuracy, or citation support quality.

## Future work

The most important next steps are not cosmetic. They are about making the output more reliable, more reproducible, and easier to evaluate.

### Retrieval and scraping

- Add result reranking before extraction
- Support multiple pages per entity rather than one-pass extraction from a small page set
- Add optional site-specific parsing for common page types
- Introduce caching for fetched pages and search results

### Extraction quality

- Add a verification pass that checks whether each cell value is actually supported by its cited text
- Add confidence scoring for cells and citations
- Use a second pass for entity resolution and stronger deduplication
- Expand prompts to better distinguish canonical attributes from marketing language

### Provenance and reproducibility

- Store content hashes for pages and prompts
- Make citation spans more exact
- Record intermediate artifacts for debugging and offline analysis
- Add export formats such as CSV and JSONL for downstream inspection

### Product and systems work

- Stream pipeline progress to the frontend
- Add background job handling for slower live runs
- Improve failure handling around timeouts, blocked pages, and partial extraction
- Add richer output inspection in the UI

### Research direction

The more interesting longer-term question is how to turn this from a plausible extractor into a defensible one. That likely means:

- treating extraction and verification as separate stages
- comparing multiple sources before filling a cell
- ranking evidence quality instead of accepting the first plausible snippet
- measuring precision and support quality on a small benchmark of topic queries

## Evaluation

This prototype does not yet include a formal evaluation harness, but the evaluation problem is central to whether systems like this are actually useful.

There are at least three practical ways to evaluate a system like TraceTable.

### 1. Curated real-web benchmark

Build a small benchmark of topic queries and expected tables using real web pages. For each query:

- define a target schema or acceptable schema family
- collect a small set of gold entities
- label a subset of cell values with supporting evidence
- measure precision of extracted rows, cells, and citations

This is the most realistic evaluation, but also the most labor-intensive because the gold data needs human review.

### 2. Synthetic document generation

A useful 2026-style evaluation approach is to generate synthetic source pages specifically for structured extraction. For example, a generator could create landing pages, directory pages, comparison pages, and noisy blog posts with controlled facts embedded in them.

That makes it possible to evaluate:

- whether the system extracts the right values
- whether it attaches the right evidence
- whether it marks volatile facts as needing earlier review
- whether it keeps uncertainty localized when multiple plausible values exist

Synthetic pages are especially useful for edge cases that are hard to collect reliably from the live web, such as:

- conflicting values across sources
- stale facts mixed with current facts
- partial mentions that should lower confidence
- near-duplicate entities that should or should not be merged

The main weakness of synthetic evaluation is that generated pages may be cleaner or more regular than real websites, so this should complement rather than replace real-web testing.

### 3. Perturbation and robustness testing

Another useful approach is to take known pages or synthetic pages and systematically perturb them:

- rewrite the wording while preserving facts
- inject irrelevant boilerplate
- remove one supporting sentence
- change a volatile field such as price, CEO, or ranking
- add competing candidates for the same field

This helps measure whether the system is robust to phrasing changes, clutter, ambiguity, and stale data.

## Suggested evaluation metrics

Even a lightweight evaluation suite could report:

- row precision and recall
- cell precision and recall
- citation support rate
- unsupported-cell rejection rate
- duplicate-merge accuracy
- calibration quality for confidence scores
- calibration quality for freshness labels and review dates

For this project, the most important first metric is probably citation support rate: how often does a returned cell have evidence that actually supports the value?

## Testing

Run:

```bash
python3 -m unittest discover -s tests -v
```

The current tests cover duplicate-row merging and schema normalization. Broader evaluation of live retrieval and citation quality is still future work.
