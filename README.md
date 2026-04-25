# MEXC Futures Price Gap Screener

A high-performance crypto screener that monitors MEXC Futures in real-time via WebSocket and alerts on significant price gaps (premium or discount) between the Last Price and the Fair Price. Built for traders looking for arbitrage opportunities or market inefficiencies.

## Features

- **Real-time Monitoring**: Connects to the MEXC Futures WebSocket stream for instant price updates.
- **Liquidity Filters**: Filters out illiquid pairs by checking Open Interest, 24h Volume, and cross-exchange listings (Binance, Bybit, OKX, KuCoin, Gate.io, HTX).
- **Telegram Integration**: Sends instant formatted alerts to Telegram subscribers with actionable links.
- **Cooldown Mechanism**: Prevents alert spam by enforcing a cooldown period for each symbol.
- **New Listing Filter**: Ignores recently listed spot and futures pairs to avoid extreme volatility noise.

## Prerequisites

- Python 3.10+
- A Telegram Bot Token (from [@BotFather](https://t.me/BotFather))

## Installation

1. Clone the repository or navigate to the project directory:
   ```bash
   cd mexc-screener
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Set up your environment variables by creating a `.env` file (you can copy from `.env.example`):
   ```bash
   cp .env.example .env
   ```
   Edit the `.env` file to add your Telegram Bot Token and adjust screening parameters as needed.

## Configuration (.env)

| Variable | Description | Default |
|----------|-------------|---------|
| `TELEGRAM_BOT_TOKEN` | Your Telegram Bot token for sending alerts. | (required) |
| `MIN_GAP_PCT` | Minimum price gap percentage to trigger an alert. | `5.0` |
| `MIN_VOLUME_USD` | Minimum 24h USD volume required. | `500000` |
| `MIN_OPEN_INTEREST`| Minimum Open Interest required. | `200000` |
| `ALERT_COOLDOWN_SEC` | Time in seconds before alerting the same symbol again. | `600` |

## Usage

Run the screener:
```bash
python main.py
```

Once running, send `/start` to your Telegram bot to subscribe to alerts. Use `/stop` to unsubscribe.

## Architecture

1. **Liquidity Cache**: Periodically fetches and caches listed coins from 6 major CEXes.
2. **MEXC REST Cache**: Periodically fetches Open Interest and Funding Rates from MEXC REST API (data not available via WebSocket).
3. **MEXC WebSocket**: Listens to the `push.tickers` channel for real-time price updates.
4. **Gap Engine**: Processes incoming ticks, calculates the price gap, verifies liquidity constraints, and triggers alerts.
5. **Telegram Bot**: Handles user subscriptions and sends asynchronous alerts.
