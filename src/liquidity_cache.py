"""
Liquidity Cache — loads & caches lists of coins from 6 major CEXes.

At startup:  fetches /exchangeInfo (or equivalent) from each exchange.
In memory:   dict[exchange_name] -> set[base_asset_upper]
Refreshes:   every LIQUIDITY_REFRESH_SEC (default 1 hour).
Lookup:      O(1) — no external API call at alert time.
"""
import asyncio
import logging
from typing import Any

import aiohttp

from src.config import EXCHANGE_ENDPOINTS, LIQUIDITY_REFRESH_SEC

logger = logging.getLogger(__name__)


class LiquidityCache:
    """In-memory cache of coins listed on major centralized exchanges."""

    def __init__(self) -> None:
        # exchange_name -> set of uppercase base assets (e.g. {"BTC", "ETH", ...})
        self._cache: dict[str, set[str]] = {}
        self._loaded = False

    # ── public API ───────────────────────────────────────────────

    async def load(self) -> None:
        """Initial load — must be awaited before the bot starts."""
        await self._refresh()
        self._loaded = True
        total = sum(len(v) for v in self._cache.values())
        logger.info(
            "Liquidity cache loaded: %d exchanges, %d total coins",
            len(self._cache),
            total,
        )

    async def run_refresh_loop(self) -> None:
        """Background task — refreshes the cache every hour."""
        while True:
            await asyncio.sleep(LIQUIDITY_REFRESH_SEC)
            try:
                await self._refresh()
                logger.info("Liquidity cache refreshed.")
            except Exception:
                logger.exception("Failed to refresh liquidity cache")

    def is_listed(self, base_asset: str) -> list[str]:
        """
        Returns list of exchange names where `base_asset` is listed.
        Runs in O(1) per exchange — no network calls.
        """
        base = base_asset.upper()
        return [
            exchange
            for exchange, coins in self._cache.items()
            if base in coins
        ]

    # ── private ──────────────────────────────────────────────────

    async def _refresh(self) -> None:
        """Fetch coin lists from all exchanges concurrently."""
        timeout = aiohttp.ClientTimeout(total=60)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            tasks = {
                name: self._fetch_exchange(session, name, url)
                for name, url in EXCHANGE_ENDPOINTS.items()
            }
            results = await asyncio.gather(
                *tasks.values(), return_exceptions=True
            )
            for name, result in zip(tasks.keys(), results):
                if isinstance(result, Exception):
                    logger.warning(
                        "Failed to load %s: %s", name, result
                    )
                    # keep old data if refresh fails
                else:
                    self._cache[name] = result
                    logger.debug(
                        "%s: %d coins loaded", name, len(result)
                    )

    async def _fetch_exchange(
        self,
        session: aiohttp.ClientSession,
        name: str,
        url: str,
    ) -> set[str]:
        """Fetch and parse coin list from a single exchange."""
        async with session.get(url) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return self._parse_coins(name, data)

    @staticmethod
    def _parse_coins(name: str, data: Any) -> set[str]:
        """Parse exchange-specific JSON into a set of base asset symbols."""
        coins: set[str] = set()

        if name == "Binance":
            # data.symbols[].baseAsset
            for s in data.get("symbols", []):
                if s.get("status") == "TRADING":
                    coins.add(s["baseAsset"].upper())

        elif name == "Bybit":
            # data.result.list[].baseCoin
            for s in data.get("result", {}).get("list", []):
                if s.get("status") == "Trading":
                    coins.add(s["baseCoin"].upper())

        elif name == "OKX":
            # data.data[].baseCcy
            for s in data.get("data", []):
                if s.get("state") == "live":
                    coins.add(s["baseCcy"].upper())

        elif name == "KuCoin":
            # data.data[].baseCurrency
            for s in data.get("data", []):
                if s.get("enableTrading"):
                    coins.add(s["baseCurrency"].upper())

        elif name == "Gate.io":
            # list of objects: [].base
            for s in data:
                if s.get("trade_status") == "tradable":
                    coins.add(s["base"].upper())

        elif name == "HTX":
            # data.data[].base-currency
            for s in data.get("data", []):
                if s.get("state") == "online":
                    coins.add(s["base-currency"].upper())

        return coins
