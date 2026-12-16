from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

from relay.db import DATABASE_PATH, create_db_engine, run_migrations
from relay.routers import devices, hubs


def create_app(database_path: Path = DATABASE_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        run_migrations(database_path)
        app.state.engine = create_db_engine(database_path)
        try:
            yield
        finally:
            app.state.engine.dispose()

    app = FastAPI(title="Equilibrium Push Relay", lifespan=lifespan)

    app.include_router(hubs.router)
    app.include_router(devices.router)

    @app.get("/health")
    def health(request: Request, response: Response) -> dict:
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            response.status_code = 503
            return {"ok": False, "error": "Database unavailable."}
        return {"ok": True}

    return app
