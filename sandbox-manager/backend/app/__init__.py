"""App factory — creates the FastAPI application with all routers and middleware."""

import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from .config import settings
from .database import init_db
from .infra.ssh_manager import ssh_pool
from .services.remote_service import ensure_local_remote, seed_known_remotes
from .services.dc_health import check_dc_health

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    logger.info("Database initialized")
    await ensure_local_remote(settings.host_projects_dir)
    await seed_known_remotes(settings.known_remotes)
    asyncio.create_task(check_dc_health())
    yield
    ssh_pool.close_all()
    logger.info("SSH connections closed")


def create_app() -> FastAPI:
    app = FastAPI(title="Claude Sandbox Manager", lifespan=lifespan)

    # CORS middleware for Vue dev server
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register v1 routers
    from .routers import remotes, sandboxes, system, setup, ws, vpn

    app.include_router(remotes.router)
    app.include_router(sandboxes.router)
    app.include_router(sandboxes.remotes_sandboxes_router)
    app.include_router(system.router)
    app.include_router(setup.router)
    app.include_router(ws.router)
    app.include_router(vpn.router)

    # ── Backward-compatible route aliases (/api/* -> /api/v1/*) ──
    _register_compat_routes(app)

    # ── Static files (serves Vue SPA or legacy vanilla JS frontend) ──
    import os
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    if not os.path.exists(static_dir):
        static_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "static")

    if os.path.exists(static_dir):
        # Serve Vite-built assets (JS/CSS bundles)
        assets_dir = os.path.join(static_dir, "assets")
        if os.path.exists(assets_dir):
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        # Legacy static files (CSS/JS for vanilla frontend)
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

        index_path = os.path.join(static_dir, "index.html")

        # SPA catch-all: serve index.html for all non-API/WS paths
        @app.get("/{path:path}")
        async def spa_catch_all(path: str):
            return FileResponse(index_path)

    return app


def _register_compat_routes(app: FastAPI):
    """Mount old /api/* routes as aliases for /api/v1/* routes.
    Keeps the existing vanilla JS frontend working unchanged."""
    from fastapi import APIRouter, Request
    from fastapi.responses import JSONResponse

    from .routers import remotes as remotes_router
    from .routers import sandboxes as sandboxes_router
    from .routers import system as system_router

    compat = APIRouter(tags=["compat"])

    # Remotes
    compat.add_api_route("/api/remotes", remotes_router.list_remotes, methods=["GET"])
    compat.add_api_route("/api/remotes", remotes_router.create_remote, methods=["POST"])
    compat.add_api_route("/api/remotes/{remote_id}", remotes_router.update_remote, methods=["PUT"])
    compat.add_api_route("/api/remotes/{remote_id}", remotes_router.delete_remote, methods=["DELETE"])
    compat.add_api_route("/api/remotes/{remote_id}/test", remotes_router.test_remote, methods=["POST"])
    compat.add_api_route("/api/test-connection", remotes_router.test_connection, methods=["POST"])
    compat.add_api_route("/api/remotes/{remote_id}/discover", remotes_router.discover_remote_sandboxes, methods=["POST"])
    compat.add_api_route("/api/remotes/{remote_id}/available-port", remotes_router.available_port, methods=["GET"])
    compat.add_api_route("/api/remotes/{remote_id}/stats", remotes_router.remote_system_stats, methods=["GET"])

    # Sandboxes
    compat.add_api_route("/api/remotes/{remote_id}/sandboxes", sandboxes_router.list_sandboxes, methods=["GET"])
    compat.add_api_route("/api/remotes/{remote_id}/sandboxes", sandboxes_router.create_sandbox, methods=["POST"])
    compat.add_api_route("/api/sandboxes", sandboxes_router.list_all_sandboxes, methods=["GET"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}", sandboxes_router.update_sandbox, methods=["PUT"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}/start", sandboxes_router.start_sandbox, methods=["POST"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}/stop", sandboxes_router.stop_sandbox, methods=["POST"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}/stats", sandboxes_router.sandbox_stats, methods=["GET"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}/status", sandboxes_router.sandbox_status_endpoint, methods=["GET"])
    compat.add_api_route("/api/sandboxes/{sandbox_id}/command", sandboxes_router.sandbox_command, methods=["GET"])

    # System
    compat.add_api_route("/api/refresh", system_router.refresh_all, methods=["POST"])
    compat.add_api_route("/api/history", system_router.list_history, methods=["GET"])

    app.include_router(compat)
