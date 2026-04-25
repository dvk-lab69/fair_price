"""
Telegram Bot — handles /start, /stop and sends formatted alerts to subscribers.
"""
import json
import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Set

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram.constants import ParseMode
from telegram.request import HTTPXRequest

from src.config import TELEGRAM_BOT_TOKEN, MEXC_FUTURES_LINK, SUBSCRIBERS_FILE

logger = logging.getLogger(__name__)

# UTC+5 timezone (Yekaterinburg)
TZ = timezone(timedelta(hours=5))


def _format_usd(value: float) -> str:
    """Format USD amount in human-readable form: $1.2M, $890K, etc."""
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"${value / 1_000:.0f}K"
    return f"${value:.2f}"


def _format_price(price: float) -> str:
    """Smart price formatting — more decimals for tiny prices."""
    if price == 0:
        return "0"
    if price >= 1:
        return f"{price:,.4f}"
    # count leading zeros after decimal point
    s = f"{price:.15f}"
    decimals = 0
    for ch in s.split(".")[1]:
        if ch == "0":
            decimals += 1
        else:
            break
    precision = max(decimals + 4, 6)
    return f"{price:.{precision}f}"


class TelegramAlertBot:
    """Sends gap alerts via Telegram Bot API and manages subscribers."""

    def __init__(self) -> None:
        self.subscribers: Set[int] = set()
        self.app = None
        self._load_subscribers()

        if not TELEGRAM_BOT_TOKEN:
            logger.warning("TELEGRAM_BOT_TOKEN not set — alerts will only be logged.")
            return

        request = HTTPXRequest(connect_timeout=20, read_timeout=20)
        self.app = Application.builder().token(TELEGRAM_BOT_TOKEN).request(request).build()
        self.app.add_handler(CommandHandler("start", self._start_cmd))
        self.app.add_handler(CommandHandler("stop", self._stop_cmd))

    # ── Database ─────────────────────────────────────────────────────────

    def _load_subscribers(self) -> None:
        """Load subscriber chat IDs from file."""
        try:
            with open(SUBSCRIBERS_FILE, "r") as f:
                data = json.load(f)
                self.subscribers = set(data)
            logger.info("Loaded %d subscribers.", len(self.subscribers))
        except FileNotFoundError:
            self.subscribers = set()
        except Exception as e:
            logger.error("Failed to load subscribers: %s", e)

    def _save_subscribers(self) -> None:
        """Save subscriber chat IDs to file."""
        try:
            with open(SUBSCRIBERS_FILE, "w") as f:
                json.dump(list(self.subscribers), f)
        except Exception as e:
            logger.error("Failed to save subscribers: %s", e)

    # ── Handlers ─────────────────────────────────────────────────────────

    async def _start_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /start command — subscribe to alerts."""
        chat_id = update.effective_chat.id
        if chat_id not in self.subscribers:
            self.subscribers.add(chat_id)
            self._save_subscribers()
            logger.info("New subscriber: %s", chat_id)
            await update.message.reply_text("✅ You have successfully subscribed to MEXC Screener alerts.")
        else:
            await update.message.reply_text("ℹ️ You are already subscribed to alerts.")

    async def _stop_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /stop command — unsubscribe from alerts."""
        chat_id = update.effective_chat.id
        if chat_id in self.subscribers:
            self.subscribers.remove(chat_id)
            self._save_subscribers()
            logger.info("Unsubscribed: %s", chat_id)
            await update.message.reply_text("❌ You have unsubscribed from MEXC Screener alerts.")
        else:
            await update.message.reply_text("ℹ️ You were not subscribed.")

    # ── Application Lifecycle ────────────────────────────────────────────

    async def start_polling(self) -> None:
        """Initialize and start the Telegram bot polling."""
        if not self.app:
            return
        logger.info("Starting Telegram bot polling...")
        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling()

    async def stop(self) -> None:
        """Stop the Telegram bot gracefully."""
        if not self.app:
            return
        logger.info("Stopping Telegram bot...")
        await self.app.updater.stop()
        await self.app.stop()
        await self.app.shutdown()

    # ── Alerting ─────────────────────────────────────────────────────────

    async def send_alert(
        self,
        symbol: str,
        gap_pct: float,
        direction: str,
        last_price: float,
        fair_price: float,
        index_price: float,
        volume_24h_usd: float,
        open_interest: float,
        funding_rate: float,
        listed_on: list[str],
    ) -> None:
        """Format and send an alert message to all subscribers concurrently."""

        dir_label = "premium ↑" if direction == "premium" else "discount ↓"
        dir_emoji = "🔴" if direction == "premium" else "🟢"
        link = MEXC_FUTURES_LINK.format(symbol=symbol)
        now = datetime.now(TZ).strftime("%H:%M:%S")

        text = (
            f'🚨 <a href="{link}"><b>{symbol}</b></a>\n'
            f"\n"
            f"{dir_emoji} Gap: <b>{gap_pct:+.2f}%</b> ({dir_label})\n"
            f"💰 Last:  <code>{_format_price(last_price)}</code>\n"
            f"🎯 Fair:  <code>{_format_price(fair_price)}</code>\n"
            f"📈 Index: <code>{_format_price(index_price)}</code>\n"
            f"\n"
            f"⏱ {now}"
        )

        logger.info(
            "ALERT %s | gap=%.2f%% | dir=%s | vol=%s | OI=%s | subs=%d",
            symbol, gap_pct, direction,
            _format_usd(volume_24h_usd),
            _format_usd(open_interest),
            len(self.subscribers)
        )

        if not self.app or not self.subscribers:
            return

        # Prepare send tasks for all subscribers
        tasks = [
            self._send_single(chat_id, text)
            for chat_id in self.subscribers
        ]
        
        # Execute concurrently
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _send_single(self, chat_id: int, text: str) -> None:
        """Send message to a single user, handle errors (e.g. user blocked bot)."""
        try:
            await self.app.bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning("Failed to send alert to %s: %s", chat_id, e)
            # If forbidden (blocked), consider removing the subscriber
            if "Forbidden" in str(e):
                logger.info("Removing blocked user %s", chat_id)
                self.subscribers.remove(chat_id)
                self._save_subscribers()
