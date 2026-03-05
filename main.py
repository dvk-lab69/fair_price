#!/usr/bin/env python3
"""
MEXC Futures Price Gap Screener — main entry point.

Usage:
    python main.py

Launches:
1. Liquidity cache (loads coin lists from 6 CEXes)
2. MEXC REST cache (OI + funding rate, refreshes every 30s)
3. Liquidity refresh loop (hourly)
4. MEXC WebSocket connection (real-time tickers)
5. Telegram Bot polling (handles /start, /stop commands)
6. Gap engine (screens for price gaps ≥5%, sends Telegram alerts to subscribers)
"""
import asyncio
import logging
import signal
import sys

from src.config import (
    MIN_GAP_PCT,
    MIN_VOLUME_USD,
    MIN_OPEN_INTEREST,
    ALERT_COOLDOWN_SEC,
    TELEGRAM_BOT_TOKEN,
)
from src.liquidity_cache import LiquidityCache
from src.mexc_rest import MexcRestCache
from src.telegram_bot import TelegramAlertBot
from src.gap_engine import GapEngine
from src.mexc_ws import MexcWebSocket

# ── Logging setup ────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
# Make httpx and telegram logging less verbose
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)

logger = logging.getLogger("main")


async def main() -> None:
    """Application entry point."""

    # ── Print configuration ──────────────────────────────────────
    logger.info("=" * 60)
    logger.info("MEXC Futures Price Gap Screener")
    logger.info("=" * 60)
    logger.info("Min gap:          %.1f%%", MIN_GAP_PCT)
    logger.info("Min volume 24h:   $%s", f"{MIN_VOLUME_USD:,.0f}")
    logger.info("Min open interest: $%s", f"{MIN_OPEN_INTEREST:,.0f}")
    logger.info("Alert cooldown:   %ds", ALERT_COOLDOWN_SEC)
    logger.info(
        "Telegram:         %s",
        "configured ✅" if TELEGRAM_BOT_TOKEN else "NOT configured ⚠️",
    )
    logger.info("=" * 60)

    # ── Init components ──────────────────────────────────────────
    liq_cache = LiquidityCache()
    rest_cache = MexcRestCache()
    alert_bot = TelegramAlertBot()
    engine = GapEngine(liq_cache, rest_cache, alert_bot)
    ws_client = MexcWebSocket(engine)

    # ── Load caches ──────────────────────────────────────────────
    logger.info("Loading liquidity cache from 6 exchanges...")
    await liq_cache.load()

    logger.info("Loading MEXC REST data (OI, funding rates)...")
    await rest_cache.load()

    # ── Start Telegram Polling ───────────────────────────────────
    if TELEGRAM_BOT_TOKEN:
        await alert_bot.start_polling()

    # ── Start background tasks ───────────────────────────────────
    tasks = [
        asyncio.create_task(liq_cache.run_refresh_loop(), name="liq-refresh"),
        asyncio.create_task(rest_cache.run_refresh_loop(), name="rest-refresh"),
        asyncio.create_task(ws_client.run(), name="mexc-ws"),
        asyncio.create_task(_stats_loop(engine), name="stats"),
    ]

    # ── Graceful shutdown ────────────────────────────────────────
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(
            sig,
            lambda: asyncio.create_task(_shutdown(ws_client, alert_bot, tasks)),
        )

    logger.info("🚀 Screener is running. Press Ctrl+C to stop.")

    # Wait for all tasks (they run indefinitely)
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        logger.info("Tasks cancelled. Shutting down.")


async def _stats_loop(engine: GapEngine) -> None:
    """Periodically log engine stats."""
    while True:
        await asyncio.sleep(300)  # every 5 minutes
        stats = engine.get_stats()
        logger.info(
            "📊 Stats: %d ticks processed, %d alerts sent, %d active cooldowns",
            stats["ticks_processed"],
            stats["alerts_sent"],
            stats["active_cooldowns"],
        )


async def _shutdown(ws_client: MexcWebSocket, alert_bot: TelegramAlertBot, tasks: list) -> None:
    """Graceful shutdown handler."""
    logger.info("Shutting down...")
    ws_client.stop()
    if alert_bot.app:
        await alert_bot.stop()
        
    for task in tasks:
        task.cancel()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bye.")
        sys.exit(0)
