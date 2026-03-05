"""
MEXC REST client — fetches data not available on WebSocket.

The WS ticker stream doesn't include `holdVol` (OI) or `fundingRate`.
This module periodically fetches them via REST and stores in memory
for the gap engine to use.
"""
import asyncio
import logging
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)

# MEXC Futures REST endpoints
TICKER_URL = "https://contract.mexc.com/api/v1/contract/ticker"
DETAIL_URL = "https://contract.mexc.com/api/v1/contract/detail"

REFRESH_INTERVAL = 30  # seconds


class MexcRestCache:
    """Periodically fetches and caches OI, funding rate, and contract details."""

    def __init__(self) -> None:
        # symbol -> {holdVol, fundingRate}
        self._ticker_data: dict[str, dict[str, float]] = {}
        self._loaded = False

    async def load(self) -> None:
        """Initial load."""
        try:
            await self._refresh()
            self._loaded = True
            logger.info(
                "MEXC REST cache loaded: %d contracts", len(self._ticker_data)
            )
        except Exception:
            logger.warning(
                "MEXC REST initial load failed — will retry in background. "
                "OI/funding data unavailable until first successful refresh."
            )
            self._loaded = True  # don't block startup

    async def run_refresh_loop(self) -> None:
        """Background refresh loop."""
        while True:
            await asyncio.sleep(REFRESH_INTERVAL)
            try:
                await self._refresh()
            except Exception:
                logger.exception("MEXC REST refresh failed")

    def get_extra_data(self, symbol: str) -> dict[str, float]:
        """Get OI and funding rate for a symbol. O(1)."""
        return self._ticker_data.get(symbol, {})

    async def _refresh(self) -> None:
        """Fetch all tickers and contract details concurrently."""
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            fetch_ticker = session.get(TICKER_URL)
            fetch_detail = session.get(DETAIL_URL)

            resp_ticker, resp_detail = await asyncio.gather(fetch_ticker, fetch_detail)

            resp_ticker.raise_for_status()
            resp_detail.raise_for_status()

            body_ticker = await resp_ticker.json()
            body_detail = await resp_detail.json()

        data_list_ticker = body_ticker.get("data", [])
        data_list_detail = body_detail.get("data", [])
        
        # Build map of createTime for each symbol
        create_times = {}
        for item in data_list_detail:
            symbol = item.get("symbol", "")
            if symbol:
                create_times[symbol] = int(item.get("createTime", 0))

        new_cache: dict[str, dict[str, float]] = {}

        for item in data_list_ticker:
            symbol = item.get("symbol", "")
            if not symbol:
                continue
            new_cache[symbol] = {
                "holdVol": float(item.get("holdVol", 0)),
                "fundingRate": float(item.get("fundingRate", 0)),
                "createTime": float(create_times.get(symbol, 0)),
            }

        if new_cache:
            self._ticker_data = new_cache
