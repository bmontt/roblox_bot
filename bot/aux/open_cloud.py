from __future__ import annotations

from typing import Optional

import httpx  # type: ignore[import]
import structlog  # type: ignore[import]

log = structlog.get_logger()


class AuxFetcher:
    """Polls Lua-written objectives from a Roblox Open Cloud datastore.

    Returns None (never raises) when the API is unavailable or unconfigured —
    Tier 3 proceeds with CV-only state in that case.

    Configure ROBLOX_API_KEY and ROBLOX_UNIVERSE_ID in .env to enable.
    Leave blank to run without Lua auxiliary state.
    """

    _DATASTORE_URL = (
        "https://apis.roblox.com/datastores/v1"
        "/universes/{universe_id}/standard-datastores"
        "/datastore/entries/entry"
    )

    def __init__(self, api_key: str, universe_id: str) -> None:
        self._api_key = api_key
        self._universe_id = universe_id
        self._enabled = bool(api_key and universe_id)

    async def fetch(self) -> Optional[dict]:
        if not self._enabled:
            return None
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(
                    self._DATASTORE_URL.format(universe_id=self._universe_id),
                    params={"datastoreName": "BotObjectives", "entryKey": "current"},
                    headers={"x-api-key": self._api_key},
                )
                r.raise_for_status()
                return r.json()
        except Exception as exc:
            log.warning("aux_fetch_failed", error=str(exc))
            return None
