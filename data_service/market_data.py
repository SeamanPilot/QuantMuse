"""
Real market data for the web API and the dashboard.

Crypto pairs such as BTCUSD or ETHUSDT come from Binance US.
Every other symbol comes from Yahoo Finance. Yahoo prices are adjusted
for splits and dividends.
"""

import logging
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from .utils.exceptions import DataFetchError, ValidationError

SYMBOL_PATTERN = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$")
CRYPTO_PATTERN = re.compile(r"^[A-Z0-9]{2,10}(USDT|USDC|USD)$")
PRICE_COLUMNS = ['open', 'high', 'low', 'close', 'volume']

# Longer holes in daily bars mean missing data. The longest market closure
# in recent decades, September 2001, left 7 days between two bars.
MAX_GAP_DAYS = 10

# period -> (days to fetch, bar interval)
PERIODS = {
    '1d': (7, '5m'),
    '1w': (7, '1h'),
    '1m': (31, '1d'),
    '3m': (92, '1d'),
    '6m': (183, '1d'),
    '1y': (365, '1d'),
}


def normalize_symbol(symbol: str) -> str:
    """Return the symbol in upper case, or raise ValidationError"""
    symbol = symbol.strip().upper()
    if not SYMBOL_PATTERN.match(symbol):
        raise ValidationError(f"Invalid symbol: {symbol[:20]!r}")
    return symbol


def is_crypto(symbol: str) -> bool:
    """True for exchange pairs such as BTCUSD"""
    return bool(CRYPTO_PATTERN.match(symbol)) and len(symbol) >= 6


class MarketData:
    """Fetches real prices and keeps them for a few minutes"""

    def __init__(self, yahoo=None, binance=None, cache_seconds: int = 300,
                 max_entries: int = 128):
        self._yahoo = yahoo
        self._binance = binance
        self._cache_seconds = cache_seconds
        self._max_entries = max_entries
        self._cache: "OrderedDict[tuple, tuple]" = OrderedDict()
        self._lock = threading.Lock()
        self.logger = logging.getLogger(__name__)

    def _yahoo_fetcher(self):
        if self._yahoo is None:
            from .fetchers.yahoo_fetcher import YahooFetcher
            self._yahoo = YahooFetcher()
        return self._yahoo

    def _binance_fetcher(self):
        # Created on first use, because the client calls the exchange at once
        if self._binance is None:
            from .fetchers.binance_fetcher import BinanceFetcher
            self._binance = BinanceFetcher()
        return self._binance

    def _cached(self, key: tuple, load):
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.monotonic() - hit[0] < self._cache_seconds:
                return hit[1]
        value = load()
        with self._lock:
            self._cache[key] = (time.monotonic(), value)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)
        return value

    def get_prices(self, symbol: str, start: datetime, end: datetime,
                   interval: str = '1d') -> pd.DataFrame:
        """
        Get OHLCV bars, oldest first, for start <= day <= end.

        The index has no time zone: UTC for crypto, exchange time for stocks.
        """
        symbol = normalize_symbol(symbol)
        key = ('prices', symbol, start.date(), end.date(), interval)
        return self._cached(
            key, lambda: self._load_prices(symbol, start, end, interval)
        ).copy()

    def _load_prices(self, symbol, start, end, interval):
        # Both providers get whole days. Yahoo leaves out the end day itself.
        first = datetime.combine(start.date(), datetime.min.time())
        last = datetime.combine(end.date(), datetime.min.time()) + timedelta(days=1)
        try:
            if is_crypto(symbol):
                df = self._load_binance(symbol, first, last, interval)
            else:
                df = self._yahoo_fetcher().fetch_historical_data(
                    symbol, start_time=first, end_time=last, interval=interval)
        except Exception as e:
            raise DataFetchError(f"Could not load prices for {symbol}: {e}") from e

        if df is None or df.empty:
            raise DataFetchError(
                f"No price data for {symbol} between {first:%Y-%m-%d} and {end:%Y-%m-%d}")

        df = df[PRICE_COLUMNS].astype(float)
        if df.index.tz is not None:
            df.index = df.index.tz_localize(None)
        if interval == '1d':
            df.index = df.index.normalize()
        df = df[~df.index.duplicated(keep='last')].sort_index()
        df = df.dropna(subset=['open', 'high', 'low', 'close'])
        df.index.name = 'date'
        df = df[df.index < last]
        if interval == '1d':
            self._check_gaps(symbol, df, min(last, datetime.now()))
        return df

    @staticmethod
    def _check_gaps(symbol: str, df: pd.DataFrame, end: datetime) -> None:
        """Raise ValidationError when daily bars have a long hole or stop early"""
        if df.empty:
            raise DataFetchError(f"No price data for {symbol}")
        limit = pd.Timedelta(days=MAX_GAP_DAYS)
        hint = (f" {symbol}T may have prices for these dates."
                if is_crypto(symbol) and symbol.endswith('USD') else "")
        steps = df.index.to_series().diff()
        if (steps > limit).any():
            after = steps[steps > limit].index[-1]
            before = df.index[df.index.get_loc(after) - 1]
            raise ValidationError(
                f"{symbol} has no prices between {before:%Y-%m-%d} and {after:%Y-%m-%d}. "
                f"Choose dates outside this gap.{hint}")
        if end - df.index[-1] > limit:
            raise ValidationError(
                f"{symbol} has no prices after {df.index[-1]:%Y-%m-%d}. "
                f"Choose an earlier end date.{hint}")

    def _load_binance(self, symbol, first, last, interval):
        # The exchange returns at most 1000 bars a call
        parts: List[pd.DataFrame] = []
        utc = 'UTC'
        cursor = pd.Timestamp(first, tz=utc)
        stop = pd.Timestamp(last, tz=utc)
        while cursor < stop:
            part = self._binance_fetcher().fetch_historical_data(
                symbol=symbol, interval=interval,
                start_time=cursor.to_pydatetime(),
                end_time=stop.to_pydatetime(), limit=1000)
            if part.empty:
                break
            parts.append(part)
            if len(part) < 1000:
                break
            cursor = pd.Timestamp(part.index[-1]).tz_localize(utc) + pd.Timedelta(milliseconds=1)
        return pd.concat(parts) if parts else pd.DataFrame()

    def get_period(self, symbol: str, period: str = '1y') -> pd.DataFrame:
        """Get the bars for a chart period such as '1d' or '1y'"""
        if period not in PERIODS:
            raise ValidationError(f"Unknown period: {period[:10]!r}. Use one of {', '.join(PERIODS)}")
        days, interval = PERIODS[period]
        end = datetime.now()
        if is_crypto(normalize_symbol(symbol)):
            # Crypto bars are in UTC, where the next day may have started
            end = datetime.now(timezone.utc).replace(tzinfo=None)
        df = self.get_prices(symbol, end - timedelta(days=days), end, interval)
        if period == '1d':
            if is_crypto(normalize_symbol(symbol)):
                # Crypto trades all day, and just after midnight UTC a
                # calendar day would hold only a few bars
                df = df[df.index > df.index[-1] - timedelta(days=1)]
            else:
                # Latest session, so that weekends and holidays still show a day
                df = df[df.index.normalize() == df.index[-1].normalize()]
        return df

    def get_closes(self, symbols: List[str], start: datetime,
                   end: datetime) -> pd.DataFrame:
        """Daily closes, one column per symbol, for days that all symbols have"""
        closes = {}
        for symbol in symbols:
            symbol = normalize_symbol(symbol)
            closes[symbol] = self.get_prices(symbol, start, end)['close']
        return pd.DataFrame(closes).dropna()

    def get_fundamentals(self, symbol: str) -> Dict[str, Any]:
        """Current company figures from Yahoo"""
        symbol = normalize_symbol(symbol)
        if is_crypto(symbol):
            raise ValidationError(f"{symbol} is a crypto pair and has no company figures")
        try:
            return dict(self._cached(
                ('info', symbol),
                lambda: self._yahoo_fetcher().get_company_info(symbol)))
        except Exception as e:
            raise DataFetchError(f"Could not load company figures for {symbol}: {e}") from e


def technical_summary(prices: pd.DataFrame) -> Dict[str, Optional[float]]:
    """Latest indicator values, computed from daily bars"""
    from .processors import DataProcessor
    indicators = DataProcessor()._calculate_indicators(prices)
    close = prices['close']

    def last(series):
        value = series.iloc[-1]
        return None if pd.isna(value) else float(value)

    return {
        'price': float(close.iloc[-1]),
        'sma_20': last(indicators['MA20']),
        'sma_50': last(close.rolling(50).mean()),
        'rsi_14': last(indicators['RSI']),
        'macd': last(indicators['MACD']),
        'macd_signal': last(indicators['Signal']),
    }


def risk_summary(prices: pd.DataFrame, days_per_year: int = 252) -> Dict[str, float]:
    """Risk figures, computed from daily closes"""
    close = prices['close']
    returns = close.pct_change().dropna()
    if len(returns) < 20:
        raise ValidationError("Not enough price history for a risk summary")
    return {
        'volatility': float(returns.std() * days_per_year ** 0.5),
        'max_drawdown': float((close / close.cummax() - 1).min()),
        'var_95': float(returns.quantile(0.05)),
        'worst_day': float(returns.min()),
        'period_return': float(close.iloc[-1] / close.iloc[0] - 1),
    }
