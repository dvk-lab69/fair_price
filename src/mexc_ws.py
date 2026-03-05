"""
MEXC Futures WebSocket client.

Connects to wss://contract.mexc.com/edge and subscribes to all tickers.
On each tick, calls gap_engine.process_tick().

MEXC requires a manual JSON ping: {"method": "ping"} every ~10 seconds,
otherwise the connection is silently dropped.

Handles:
- Manual JSON ping/pong keepalive (not WS-level)
- Auto-reconnect on disconnect
- Graceful shutdown
"""
import asyncio
import json
import logging

import websockets

from src.config import MEXC_WS_URL
from src.gap_engine import GapEngine

logger = logging.getLogger(__name__)

PING_INTERVAL = 10  # seconds between manual pings
RECONNECT_DELAY = 5


class MexcWebSocket:
    """Persistent WebSocket connection to MEXC Futures."""

    def __init__(self, gap_engine: GapEngine) -> None:
        self._engine = gap_engine
        self._running = False

    async def run(self) -> None:
        """Main loop — connects, subscribes, processes messages. Reconnects on failure."""
        self._running = True
        while self._running:
            try:
                await self._connect_and_listen()
            except Exception as e:
                if not self._running:
                    break
                logger.warning(
                    "WebSocket error: %s. Reconnecting in %ds...",
                    e, RECONNECT_DELAY,
                )
            if self._running:
                await asyncio.sleep(RECONNECT_DELAY)

    def stop(self) -> None:
        """Signal the loop to stop."""
        self._running = False

    async def _connect_and_listen(self) -> None:
        """Single connection lifecycle."""
        logger.info("Connecting to MEXC WS: %s", MEXC_WS_URL)

        # Disable the built-in ping — MEXC uses JSON-level ping
        async with websockets.connect(
            MEXC_WS_URL,
            ping_interval=None,
            ping_timeout=None,
            close_timeout=10,
        ) as ws:
            logger.info("Connected to MEXC WS.")

            # Subscribe to all tickers
            sub_msg = json.dumps({"method": "sub.tickers"})
            await ws.send(sub_msg)
            logger.info("Subscribed to sub.tickers")

            # Start keepalive task
            ping_task = asyncio.create_task(self._ping_loop(ws))

            try:
                async for raw_msg in ws:
                    if not self._running:
                        break
                    await self._handle_message(raw_msg)
            finally:
                ping_task.cancel()

    async def _ping_loop(self, ws) -> None:
        """Send manual JSON ping every PING_INTERVAL seconds."""
        try:
            while True:
                await asyncio.sleep(PING_INTERVAL)
                ping_msg = json.dumps({"method": "ping"})
                await ws.send(ping_msg)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass  # connection closed, will reconnect

    async def _handle_message(self, raw: str) -> None:
        """Parse incoming WS message and route to engine."""
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return

        channel = msg.get("channel", "")

        # MEXC sends ticker data on "push.tickers" channel
        if channel == "push.tickers":
            data = msg.get("data", [])
            if isinstance(data, list):
                for ticker in data:
                    await self._engine.process_tick(ticker)
            elif isinstance(data, dict):
                await self._engine.process_tick(data)

        # Subscription confirmation
        elif channel == "rs.sub.tickers":
            logger.info("Subscription confirmed: sub.tickers")

        # Pong response — ignore silently
        elif channel == "pong":
            pass
