import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import httpx
import msal

from .auth import get_token
from .config import Settings

logger = logging.getLogger(__name__)

PRESENCE_URL = "https://graph.microsoft.com/v1.0/me/presence"


@dataclass
class PresenceState:
    availability: str = "Unknown"
    activity: str = "Unknown"
    out_of_office_message: Optional[str] = None
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        return {
            "availability": self.availability,
            "activity": self.activity,
            "out_of_office": self.out_of_office_message,
            "last_updated": self.last_updated.isoformat(),
        }


class PresencePoller:
    def __init__(self, msal_app: msal.PublicClientApplication, settings: Settings) -> None:
        self._app = msal_app
        self._settings = settings
        self._state = PresenceState()
        self._authenticated = False
        self._last_poll: Optional[datetime] = None

    @property
    def state(self) -> PresenceState:
        return self._state

    @property
    def authenticated(self) -> bool:
        return self._authenticated

    @property
    def last_poll(self) -> Optional[datetime]:
        return self._last_poll

    async def _get_token_async(self) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, get_token, self._app)

    async def run(self) -> None:
        retry_delay = 5
        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                try:
                    token = await self._get_token_async()
                    self._authenticated = True

                    response = await client.get(
                        PRESENCE_URL,
                        headers={"Authorization": f"Bearer {token}"},
                    )

                    if response.status_code == 429:
                        retry_after = int(response.headers.get("Retry-After", "60"))
                        logger.warning("Rate limited by Graph API; retrying in %ds", retry_after)
                        await asyncio.sleep(retry_after)
                        continue

                    response.raise_for_status()
                    data = response.json()

                    new_availability = data.get("availability", "Unknown")
                    new_activity = data.get("activity", "Unknown")
                    oof = data.get("outOfOfficeSettings") or {}
                    oof_message = oof.get("message") if oof.get("isOutOfOffice") else None

                    if (
                        new_availability != self._state.availability
                        or new_activity != self._state.activity
                    ):
                        logger.info(
                            "Presence changed: %s/%s → %s/%s",
                            self._state.availability,
                            self._state.activity,
                            new_availability,
                            new_activity,
                        )

                    self._state = PresenceState(
                        availability=new_availability,
                        activity=new_activity,
                        out_of_office_message=oof_message,
                        last_updated=datetime.now(timezone.utc),
                    )
                    self._last_poll = self._state.last_updated
                    retry_delay = 5

                    await asyncio.sleep(self._settings.poll_interval_seconds)

                except asyncio.CancelledError:
                    logger.info("Poller shutting down")
                    raise
                except httpx.HTTPStatusError as exc:
                    logger.error("Graph API error %d: %s", exc.response.status_code, exc.response.text[:200])
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 300)
                except Exception as exc:
                    logger.error("Poll error: %s", exc)
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 300)
