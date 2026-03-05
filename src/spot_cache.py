"""
Spot cache/utility for checking if a spot pair is newly listed.
"""
import time
import logging
import aiohttp

logger = logging.getLogger(__name__)

KLINES_URL = "https://api.mexc.com/api/v3/klines"

async def is_spot_recent(symbol: str) -> bool:
    """
    Check if a spot trading pair is a new listing (less than 24h old).
    Returns False if it's older than 24h, or if it doesn't exist on spot.
    """
    now_ms = int(time.time() * 1000)
    day_ago_ms = now_ms - (24 * 60 * 60 * 1000)
    
    # MEXC spot symbols don't use underscores (e.g., BTC_USDT -> BTCUSDT)
    spot_symbol = symbol.replace("_", "")
    
    # Get the earliest 1-minute candle starting from 24h ago
    url = f"{KLINES_URL}?symbol={spot_symbol}&interval=1m&startTime={day_ago_ms}&limit=1"
    
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    # If symbol doesn't exist or API error, assume it's not a
                    # newly listed spot (might be futures-only).
                    return False
                    
                data = await resp.json()
                
        if not data:
            # No trades in the last 24h, likely extremely illiquid
            # We can consider it "recent" to filter it out just in case
            return True
            
        first_candle = data[0]
        first_candle_time = int(first_candle[0])
        
        # If the first candle after "24h ago" is actually 30+ mins later than that,
        # it strongly implies the trading started later (hence it's < 24h old)
        recent_threshold = day_ago_ms + (30 * 60 * 1000)
        
        if first_candle_time > recent_threshold:
            return True
            
        return False
        
    except Exception as e:
        logger.warning("Error checking spot age for %s: %s", spot_symbol, e)
        # Default to False on network errors to not block legitimate alerts
        return False
