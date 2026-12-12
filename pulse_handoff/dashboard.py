"""Local, read-only view of completed Pulse reviews."""

from pathlib import Path
import re
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from pulse_handoff import storage


GITHUB_PATH = re.compile(
    r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/"
    r"(?:pull/[1-9][0-9]*|issues/[1-9][0-9]*|"
    r"(?:releases/tag|blob|commit)/[A-Za-z0-9._~%/-]+)"
)


def source_link(value):
    if not isinstance(value, str) or len(value) > 2_500 or any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 or char == "\\" for char in value
    ):
        return None
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    if (url.scheme == "https" and url.netloc == "github.com" and GITHUB_PATH.fullmatch(url.path)
            and all(part not in {".", ".."} for part in url.path.split("/"))
            and not url.query and not url.fragment):
        return value
    return None


def source_rows(citations):
    if not isinstance(citations, dict):
        return [], True
    rows = []
    for evidence_id, refs in citations.items():
        if not isinstance(refs, list):
            continue
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            if len(rows) == 30:
                return rows, True
            kind = ref.get("type")
            link = source_link(ref.get("url")) if kind == "github" else None
            if kind == "posthog":
                label = f"PostHog project {ref.get('project_id', '')}"
            elif kind == "postgresql":
                label = str(ref.get("relation", "PostgreSQL"))
            else:
                label = link or "Source link unavailable"
            rows.append((evidence_id[:40], label[:320], link))
    return rows, False


def create_app(settings=None):
    if settings is None:
        settings = storage.from_env("dashboard")
    web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    web.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app_dir = Path(__file__).resolve().parents[1] / "app"
    templates = Jinja2Templates(directory=[Path(__file__).with_name("templates"), app_dir / "templates"])
    web.mount("/static", StaticFiles(directory=app_dir / "static"), name="static")

    @web.middleware("http")
    async def protect_response(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        return response

    @web.exception_handler(psycopg.Error)
    async def unavailable(request, _):
        return templates.TemplateResponse(request, "handoff-error.html", status_code=503)

    @web.get("/")
    def index(request: Request, page: Annotated[int, Query(ge=1, le=storage.MAX_PAGE)] = 1):
        records = storage.reviews(settings, page)
        return templates.TemplateResponse(request, "handoff-index.html", {
            "records": records[:storage.PAGE_SIZE], "page": page,
            "next_page": page < storage.MAX_PAGE and len(records) > storage.PAGE_SIZE,
        })

    @web.get("/reviews/{review_id}")
    def detail(request: Request, review_id: UUID):
        result = storage.review(settings, review_id)
        if result is None:
            raise HTTPException(404, "Review not found.")
        if not isinstance(result["claims"], list):
            result["claims"] = None
        groups = [("Original citations", source_rows(result["original_citations"])),
                  ("Review citations", source_rows(result["review_citations"]))]
        if result["correction_id"]:
            groups.append(("Correction citations", source_rows(result["correction_citations"])))
        return templates.TemplateResponse(request, "handoff-detail.html", {"record": result, "groups": groups})

    return web
