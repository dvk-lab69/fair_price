"""
Configuration — loads settings from .env file.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# Telegram
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
SUBSCRIBERS_FILE: str = os.getenv("SUBSCRIBERS_FILE", "subscribers.json")

# Screener thresholds
MIN_GAP_PCT: float = float(os.getenv("MIN_GAP_PCT", "5.0"))
MIN_VOLUME_USD: float = float(os.getenv("MIN_VOLUME_USD", "500000"))
MIN_OPEN_INTEREST: float = float(os.getenv("MIN_OPEN_INTEREST", "200000"))

# Alert cooldown (seconds) — don't re-alert the same pair within this window
ALERT_COOLDOWN_SEC: int = int(os.getenv("ALERT_COOLDOWN_SEC", "600"))

# Liquidity cache refresh interval (seconds)
LIQUIDITY_REFRESH_SEC: int = 3600  # 1 hour

# MEXC WebSocket
MEXC_WS_URL: str = "wss://contract.mexc.com/edge"
MEXC_FUTURES_LINK: str = "https://futures.mexc.com/exchange/{symbol}"

# Exchange API endpoints for liquidity check
EXCHANGE_ENDPOINTS: dict[str, str] = {
    "Binance": "https://api.binance.com/api/v3/exchangeInfo",
    "Bybit": "https://api.bybit.com/v5/market/instruments-info?category=spot",
    "OKX": "https://www.okx.com/api/v5/public/instruments?instType=SPOT",
    "KuCoin": "https://api.kucoin.com/api/v2/symbols",
    "Gate.io": "https://api.gateio.ws/api/v4/spot/currency_pairs",
    "HTX": "https://api.htx.com/v1/common/symbols",
}
