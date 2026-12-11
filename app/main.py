from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import JSONResponse, RedirectResponse

from app.analytics import PostHogAnalytics, create_analytics
from app.db import Base, make_engine
from app.routes import router, templates
from app.services import RuleError


def create_app(engine=None, analytics=None, session_secret=None):
    secret = session_secret or os.environ["SESSION_SECRET"]

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = engine if engine is not None else make_engine()
        owned_analytics = None
        try:
            Base.metadata.create_all(app.state.engine)
            if analytics is None:
                owned_analytics = create_analytics()
            app.state.analytics = analytics if analytics is not None else owned_analytics
            yield
        finally:
            if isinstance(owned_analytics, PostHogAnalytics):
                await run_in_threadpool(owned_analytics.shutdown)
            if engine is None:
                app.state.engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware,
        secret_key=secret,
        session_cookie="pulse_session",
        same_site="lax",
        https_only=os.getenv("SESSION_HTTPS_ONLY", "true").lower() != "false",
    )
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(router)

    @app.exception_handler(RuleError)
    async def handle_rule(request: Request, error: RuleError):
        if error.status == 401 and request.url.path not in {"/login", "/register"}:
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(
            request, "error.html", {"message": str(error)}, status_code=error.status
        )

    @app.get("/health")
    def health(request: Request):
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    return app
