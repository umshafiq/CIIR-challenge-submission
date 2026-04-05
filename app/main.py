from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.models import RunRequest
from app.services.llm import build_llm_client
from app.services.pipeline import SearchPipeline
from app.services.search import build_search_provider
from app.settings import settings

BASE_DIR = Path(__file__).resolve().parent.parent

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

pipeline = SearchPipeline(
    settings=settings,
    search_provider=build_search_provider(settings),
    llm_client=build_llm_client(settings),
)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"request": request, "app_name": settings.app_name, "default_query": "AI startups in healthcare"},
    )


@app.post("/api/run")
async def run_topic(payload: RunRequest):
    try:
        response = await pipeline.run(payload.query, payload.max_results)
        return response.model_dump(by_alias=True)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
