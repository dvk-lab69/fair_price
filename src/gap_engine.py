"""
Gap Engine — core screening logic.

For each incoming tick from MEXC WebSocket:
1. Compute gap_pct = |lastPrice - fairPrice| / fairPrice × 100
2. Enrich with OI/funding from REST cache
3. Check liquidity criteria (volume, OI, cross-exchange listing)
4. Deduplicate: don't re-alert the same pair within ALERT_COOLDOWN_SEC
5. Send alert via Telegram
"""
import logging
import time

from src.config import (
    MIN_GAP_PCT,
    MIN_VOLUME_USD,
    MIN_OPEN_INTEREST,
    ALERT_COOLDOWN_SEC,
)
from src.liquidity_cache import LiquidityCache
from src.mexc_rest import MexcRestCache
from src.spot_cache import is_spot_recent
from src.telegram_bot import TelegramAlertBot

logger = logging.getLogger(__name__)


class GapEngine:
    """Processes ticker updates and triggers alerts on price gaps."""

    def __init__(
        self,
        liquidity_cache: LiquidityCache,
        rest_cache: MexcRestCache,
        alert_bot: TelegramAlertBot,
    ) -> None:
        self._liq = liquidity_cache
        self._rest = rest_cache
        self._bot = alert_bot
        # symbol -> last alert timestamp (for cooldown)
        self._last_alert: dict[str, float] = {}
        # stats
        self._ticks_processed: int = 0
        self._alerts_sent: int = 0

    async def process_tick(self, ticker: dict) -> None:
        """
        Process a single ticker update from MEXC WS.

        Expected WS ticker fields:
            symbol, lastPrice, fairPrice, indexPrice,
            volume24 (contracts), amount24 (USD volume)
        """
        self._ticks_processed += 1

        symbol: str = ticker.get("symbol", "")
        last_price = float(ticker.get("lastPrice", 0))
        fair_price = float(ticker.get("fairPrice", 0))
        index_price = float(ticker.get("indexPrice", 0))
        volume_24h_usd = float(ticker.get("amount24", 0))

        if not symbol or fair_price <= 0 or last_price <= 0:
            return

        # ── 1. Compute gap ────────────────────────────────────────
        gap = (last_price - fair_price) / fair_price * 100
        abs_gap = abs(gap)

        if abs_gap < MIN_GAP_PCT:
            return

        # ── 2. Enrich with OI/funding from REST cache ─────────────
        extra = self._rest.get_extra_data(symbol)
        open_interest = extra.get("holdVol", 0)
        funding_rate = extra.get("fundingRate", 0)
        create_time_ms = extra.get("createTime", 0)

        # ── 3. Extract base asset (BTC_USDT -> BTC) ──────────────
        base_asset = symbol.split("_")[0] if "_" in symbol else symbol

        # ── 4. Check liquidity ────────────────────────────────────
        listed_on = self._liq.is_listed(base_asset)

        liquidity_score = 0
        if volume_24h_usd >= MIN_VOLUME_USD:
            liquidity_score += 1
        if open_interest >= MIN_OPEN_INTEREST:
            liquidity_score += 1
        if len(listed_on) >= 1:
            liquidity_score += 1

        # Need at least 2 out of 3
        if liquidity_score < 2:
            return

        # ── 5. Cooldown & Age checks ──────────────────────────────
        now = time.time()
        now_ms = int(now * 1000)
        last_sent = self._last_alert.get(symbol, 0)
        if now - last_sent < ALERT_COOLDOWN_SEC:
            return

        if create_time_ms > 0 and (now_ms - create_time_ms) < 24 * 60 * 60 * 1000:
            logger.info("Ignored %s: futures contract is < 24h old", symbol)
            self._last_alert[symbol] = now
            return

        if await is_spot_recent(symbol):
            logger.info("Ignored %s: spot is < 24h old (or no MEXC spot)", symbol)
            self._last_alert[symbol] = now
            return

        # ── 6. Send alert ─────────────────────────────────────────
        direction = "premium" if gap > 0 else "discount"

        logger.info(
            "🎯 GAP FOUND: %s | gap=%.2f%% | last=%.8f | fair=%.8f | vol=%s | listed=%s",
            symbol, gap, last_price, fair_price,
            f"${volume_24h_usd:,.0f}",
            listed_on,
        )

        await self._bot.send_alert(
            symbol=symbol,
            gap_pct=gap,
            direction=direction,
            last_price=last_price,
            fair_price=fair_price,
            index_price=index_price,
            volume_24h_usd=volume_24h_usd,
            open_interest=open_interest,
            funding_rate=funding_rate,
            listed_on=listed_on,
        )

        self._last_alert[symbol] = now
        self._alerts_sent += 1

    def get_stats(self) -> dict:
        """Return engine statistics."""
        return {
            "ticks_processed": self._ticks_processed,
            "alerts_sent": self._alerts_sent,
            "active_cooldowns": len(self._last_alert),
        }
