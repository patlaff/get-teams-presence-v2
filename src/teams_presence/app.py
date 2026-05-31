import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .auth import build_msal_app, get_token
from .config import Settings
from .poller import PresencePoller

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

_poller: Optional[PresencePoller] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _poller

    settings = Settings()
    msal_app = build_msal_app(settings)

    logger.info("Authenticating with Microsoft Graph (client_id=%s)...", settings.client_id)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, get_token, msal_app)
    logger.info("Authentication complete. Starting presence poller (interval=%ds).", settings.poll_interval_seconds)

    _poller = PresencePoller(msal_app, settings)
    task = asyncio.create_task(_poller.run())

    yield

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="Teams Presence Poller",
    description="Exposes Microsoft Teams presence as a JSON HTTP endpoint.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/presence", summary="Current Teams presence")
def presence() -> JSONResponse:
    if _poller is None:
        raise HTTPException(status_code=503, detail="Poller not initialised")
    return JSONResponse(_poller.state.to_dict())


@app.get("/health", summary="Service health and poll status")
def health() -> JSONResponse:
    if _poller is None:
        raise HTTPException(status_code=503, detail="Poller not initialised")
    last = _poller.last_poll
    return JSONResponse(
        {
            "status": "ok",
            "authenticated": _poller.authenticated,
            "last_poll": last.isoformat() if last else None,
            "poll_interval_seconds": _poller._settings.poll_interval_seconds,
        }
    )


def run() -> None:
    settings = Settings()
    uvicorn.run(
        "teams_presence.app:app",
        host="0.0.0.0",
        port=settings.port,
        log_level="info",
    )
