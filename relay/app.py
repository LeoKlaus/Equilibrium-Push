import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

from relay import limits
from relay.apns import ApnsClient, ApnsSender
from relay.cleanup import cleanup_loop
from relay.config import apns_config_from_env
from relay.db import DATABASE_PATH, create_db_engine, run_migrations
from relay.ratelimit import RateLimiter
from relay.routers import devices, hubs, notify


def _log_to_stderr() -> None:
    """Uvicorn only configures its own loggers; without this the relay's INFO lines are dropped."""
    logger = logging.getLogger("relay")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def create_app(database_path: Path = DATABASE_PATH, apns: ApnsSender | None = None) -> FastAPI:
    """`apns` is a testing hook: None builds the real client from the environment, if it's configured."""

    _log_to_stderr()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        run_migrations(database_path)
        app.state.engine = create_db_engine(database_path)

        sender = apns
        if sender is None and (config := apns_config_from_env()):
            sender = ApnsClient(config.key_id, config.team_id, config.bundle_id, config.key_path.read_text())
        app.state.apns = sender
        cleanup = asyncio.create_task(cleanup_loop(app.state.engine))
        try:
            yield
        finally:
            cleanup.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleanup
            if sender is not None:
                await sender.aclose()
            app.state.engine.dispose()

    app = FastAPI(title="Equilibrium Push Relay", lifespan=lifespan)
    app.state.signup_limiter = RateLimiter(limits.SIGNUPS_PER_HOUR, 3600)
    app.state.notify_limiter = RateLimiter(limits.NOTIFIES_PER_MINUTE, 60)
    app.include_router(hubs.router)
    app.include_router(devices.router)
    app.include_router(notify.router)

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
