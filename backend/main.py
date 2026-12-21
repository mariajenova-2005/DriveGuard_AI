"""FastAPI entry point.   uvicorn backend.main:app --reload"""
from __future__ import annotations

import asyncio
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.accounts import router as accounts_router
from backend.api.routes import router
from backend.database.session import init_db
from backend.runtime import PipelineRuntime
from backend.websocket.manager import manager
from config import ROOT, Settings

# Windows registries sometimes map .js to text/plain, which breaks module scripts and WebAssembly
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/wasm", ".wasm")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(settings.database_url)
        manager.bind_loop(asyncio.get_running_loop())
        if settings.autostart in ("simulate", "camera"):
            try:
                app.state.runtime.start(settings.autostart)
            except Exception as exc:
                print("[startup] autostart failed:", exc)
        yield
        app.state.runtime.stop()

    app = FastAPI(title="DriveGuard AI", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.runtime = PipelineRuntime(settings)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.include_router(router)
    app.include_router(accounts_router)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        q = manager.subscribe()
        latest = app.state.runtime.latest
        try:
            if latest:
                await ws.send_json(latest)
            while True:
                await ws.send_text(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            manager.unsubscribe(q)

    dist = ROOT / "frontend" / "dist"
    if dist.exists():                                  # single-container deployment: serve the built dashboard
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app


app = create_app()
