"""Dinnerdesk API + static UI. Bind 127.0.0.1 only; share through ngrok."""

from __future__ import annotations

import os
import logging
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.domain.ingredient_photos import photo_directory, photo_file
from app.domain.recipe_photos import photo_allowed
from app.admin_routes import router as admin_router
from app.auth_routes import router as auth_router
from app.catalog_sync_routes import router as catalog_sync_router
from app.assets import food_dir
from app.db.database import connect, init_db
from app.ingredient_admin_routes import router as ingredient_admin_router
from app.perf import server_timing, start_request
from app.recipe_draft_routes import router as recipe_draft_router
from app.routes import router, schedule_suggestion_refresh, start_suggestion_refresher
from app.taste_lab import router as taste_router

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "dist"
FOOD = food_dir()
DEV_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


def _food_roots() -> list[Path]:
    return [food_dir()]


def _food_file(name: str) -> Path | None:
    """Resolve a food photo under the gallery roots. Basename only; no path traversal."""
    if not name or name.startswith(".") or "/" in name or "\\" in name:
        return None
    # Path.name strips any accidental directory pieces; require an exact basename match.
    name = Path(name).name
    if not name or name.startswith(".") or not photo_allowed(name):
        return None
    for root in _food_roots():
        if not root.is_dir():
            continue
        root = root.resolve()
        candidate = (root / name).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if not candidate.is_file():
            continue
        head = candidate.read_bytes()[:24]
        if head.startswith(b"version https://git-lfs"):
            continue
        return candidate
    return None


def _configure_logging() -> None:
    # Uvicorn configures only its own loggers, which leaves app INFO logs (the request
    # and suggestion timings) with nowhere to go. A no-op if a handler is already set.
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_app() -> FastAPI:
    _configure_logging()
    photo_directory()  # Reject invalid configured galleries before accepting requests.
    app = FastAPI(
        title="Dinnerdesk",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(DEV_ORIGINS),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Dinnerdesk-App"],
        allow_credentials=True,
    )
    app.include_router(router, prefix="/api")
    app.include_router(taste_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(catalog_sync_router, prefix="/api")
    app.include_router(recipe_draft_router, prefix="/api")
    app.include_router(ingredient_admin_router, prefix="/api")
    app.include_router(admin_router)

    perf_log = logging.getLogger("dinnerdesk.perf")

    @app.middleware("http")
    async def time_api(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        stats = start_request()
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["Server-Timing"] = server_timing(stats, (time.perf_counter() - started) * 1000)
            return response
        finally:
            perf_log.info(
                "%s %s %d %.1fms queries=%d db=%.1fms",
                request.method, request.url.path, status,
                (time.perf_counter() - started) * 1000, stats.queries, stats.db_ms,
            )

    @app.middleware("http")
    async def refresh_suggestion_after_writes(request: Request, call_next):
        response = await call_next(request)
        household_id = getattr(request.state, "household_id", None)
        if (household_id is not None and request.method in {"POST", "PUT", "PATCH", "DELETE"}
                and request.url.path.startswith("/api/") and response.status_code < 400):
            schedule_suggestion_refresh(household_id)
        return response

    @app.middleware("http")
    async def no_cache_api(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict):
            return JSONResponse(exc.detail, status_code=exc.status_code)
        return JSONResponse(
            {"error": "http", "detail": str(exc.detail)},
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def hidden_error(_request: Request, _exc: Exception):
        logging.getLogger(__name__).error("Request failed", exc_info=_exc)
        return JSONResponse(
            {"error": "server_error", "detail": "unexpected"},
            status_code=500,
        )

    @app.get("/api/health")
    def health():
        return {"ok": True}

    # Every /api request no route takes ends here (#2). Without this the website's GET catch-all
    # below matched the path, so a POST/PUT/PATCH/DELETE to a missing route came back as a bare
    # 405, and a method a route doesn't take was indistinguishable from a route that's gone.
    # Registered after every API router, so real routes always win. Logged with the app build
    # (X-Dinnerdesk-App) so a server/app version mismatch shows up in the server log.
    api_log = logging.getLogger("dinnerdesk.api")

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   include_in_schema=False)
    def unknown_api(path: str, request: Request):
        full = f"/api/{path}"
        # Newer FastAPI versions keep included routers as wrapper objects. Inspect
        # their declared routes too; never mistake the website catch-all for an API.
        candidates = [(route, full) for route in app.routes
                      if getattr(route, "path", "").startswith("/api/")]
        candidates.extend((route, f"/{path}")
                          for api_router in (router, taste_router, auth_router)
                          for route in api_router.routes)
        allowed = sorted({
            method
            for route, route_path in candidates
            if getattr(route, "name", None) != "unknown_api" and getattr(route, "methods", None)
            and getattr(route, "path_regex", None) and route.path_regex.match(route_path)
            for method in route.methods if method != "HEAD"
        })
        build = request.headers.get("x-dinnerdesk-app", "unknown")
        status = 405 if allowed else 404
        api_log.warning("Rejected API request: %s %s -> %s (allowed: %s; app: %s)",
                        request.method, full, status, ",".join(allowed) or "none", build)
        if allowed:
            return JSONResponse(
                {"error": "method_not_allowed", "detail": "route", "method": request.method,
                 "path": full, "allowed": allowed},
                status_code=405, headers={"Allow": ", ".join(allowed)})
        return JSONResponse(
            {"error": "not_found", "detail": "route", "method": request.method, "path": full},
            status_code=404)

    @app.get("/food/{name}")
    def food_file(name: str):
        # Explicit route so the SPA catch-all cannot return index.html for photos.
        path = _food_file(name)
        if path is None:
            raise HTTPException(404, {"error": "not_found", "detail": "photo"})
        return FileResponse(path)

    @app.get("/grocery-food/{name}")
    def grocery_food_file(name: str):
        path = photo_file(name)
        if path is None:
            raise HTTPException(404, {"error": "not_found", "detail": "ingredient photo"})
        return FileResponse(path)

    taste_web = ROOT / "tastelab" / "web"
    if taste_web.is_dir():
        app.mount("/tastelab", StaticFiles(directory=taste_web, html=True), name="tastelab")

    if DIST.is_dir():
        assets = DIST / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            if path.startswith("api/") or path.startswith("food/"):
                raise HTTPException(404, {"error": "not_found", "detail": "route"})
            target = (DIST / path).resolve()
            if path and target.is_relative_to(DIST.resolve()) and target.is_file():
                return FileResponse(target)
            return FileResponse(
                DIST / "index.html",
                headers={"Cache-Control": "no-store"},
            )

    @app.on_event("startup")
    def startup():
        conn = connect()
        init_db(conn)
        # Tests drain refreshes themselves, so no thread outlives a test's schema.
        if os.environ.get("DINNERDESK_REFRESH_SUGGESTIONS", "1") == "1":
            start_suggestion_refresher(conn)
        conn.close()
        # Catalog imports are deliberate CLI operations, never startup work.

    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "8000")),
        reload=False,
    )


if __name__ == "__main__":
    run()
