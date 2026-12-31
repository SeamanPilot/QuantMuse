"""
Backtests on real daily closes.

Rules that every strategy here follows:
- A decision for a day uses closes up to the day before. The trade fills at
  that day's close, so no strategy sees a price before it could trade on it.
- Long only, no borrowing. Unused cash earns nothing.
- Commission is charged on every trade. Slippage and taxes are not modelled.
"""

import math
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

from ..market_data import MarketData, is_crypto, normalize_symbol
from ..utils.exceptions import ValidationError
from .backtest_engine import BacktestEngine

MAX_SYMBOLS = 20
# Skip rebalancing trades below this share of the portfolio
MIN_TRADE_SHARE = 0.01


def _equal(symbols: List[str], total: int) -> Dict[str, float]:
    return {symbol: 1.0 / total for symbol in symbols}


def buy_and_hold(history: pd.DataFrame, held: set, params: Dict[str, Any]) -> Dict[str, float]:
    return _equal(list(history.columns), len(history.columns))


def momentum(history: pd.DataFrame, held: set, params: Dict[str, Any]) -> Dict[str, float]:
    past_return = history.iloc[-1] / history.iloc[-1 - params['lookback']] - 1
    chosen = past_return[past_return > params['threshold']].index
    return _equal(list(chosen), len(history.columns))


def mean_reversion(history: pd.DataFrame, held: set, params: Dict[str, Any]) -> Dict[str, float]:
    window = history.iloc[-params['lookback']:]
    deviation = (window.iloc[-1] - window.mean()) / window.std()
    chosen = [s for s in history.columns
              if deviation[s] < -params['threshold'] or (s in held and deviation[s] < 0)]
    return _equal(chosen, len(history.columns))


def risk_parity(history: pd.DataFrame, held: set, params: Dict[str, Any]) -> Dict[str, float]:
    volatility = history.iloc[-1 - params['lookback']:].pct_change().std()
    volatility = volatility[volatility > 0]
    if volatility.empty:
        return {}
    inverse = 1 / volatility
    return (inverse / inverse.sum()).to_dict()


STRATEGIES: Dict[str, Dict[str, Any]] = {
    'momentum': {
        'name': 'Momentum',
        'description': 'Holds symbols that rose more than the threshold over the lookback period.',
        'function': momentum,
        'defaults': {'lookback': 60, 'threshold': 0.0, 'rebalance': 'weekly'},
    },
    'mean-reversion': {
        'name': 'Mean Reversion',
        'description': 'Buys symbols that fell far below their average. Sells when they return to it.',
        'function': mean_reversion,
        'defaults': {'lookback': 20, 'threshold': 2.0, 'rebalance': 'daily'},
    },
    'risk-parity': {
        'name': 'Risk Parity',
        'description': 'Holds every symbol. Gives less volatile symbols a larger share.',
        'function': risk_parity,
        'defaults': {'lookback': 60, 'threshold': 0.0, 'rebalance': 'monthly'},
    },
    'buy-and-hold': {
        'name': 'Buy and Hold',
        'description': 'Buys equal shares of every symbol on the first day and keeps them.',
        'function': buy_and_hold,
        'defaults': {'lookback': 1, 'threshold': 0.0, 'rebalance': 'never'},
    },
}

REBALANCE_KEYS: Dict[str, Callable] = {
    'daily': lambda day: day,
    'weekly': lambda day: day.to_period('W'),
    'monthly': lambda day: day.to_period('M'),
    'quarterly': lambda day: day.to_period('Q'),
    'never': lambda day: 0,
}


def _number(value: Any, name: str, low: float, high: float) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number")
    if not math.isfinite(value) or not low <= value <= high:
        raise ValidationError(f"{name} must be between {low:g} and {high:g}")
    return value


def simulate(closes: pd.DataFrame, start: datetime, strategy: str,
             params: Dict[str, Any], initial_capital: float,
             commission_rate: float) -> Dict[str, Any]:
    """
    Run one strategy on daily closes.

    closes holds one column per symbol, and also the days before start that
    the lookback needs.
    """
    decide = STRATEGIES[strategy]['function']
    period_of = REBALANCE_KEYS[params['rebalance']]
    max_weight = params.get('max_weight', 1.0)
    first = int(closes.index.searchsorted(pd.Timestamp(start)))
    needed = params['lookback'] + 1
    if len(closes) - first < 2:
        raise ValidationError("Not enough trading days between the start and end date")
    if first < needed:
        raise ValidationError(
            f"Not enough price history before {start:%Y-%m-%d} for a lookback of {params['lookback']} days")

    def trade(data: pd.DataFrame, engine: BacktestEngine) -> None:
        last_period = None
        for i in range(first, len(data)):
            day, prices = data.index[i], data.iloc[i]
            engine.mark_to_market(prices.to_dict(), day)
            period = period_of(day)
            if period == last_period:
                continue
            last_period = period

            weights = decide(data.iloc[:i], set(engine.positions), params)
            equity = engine.equity_curve[-1]['total_value']
            orders = []
            for symbol in data.columns:
                target = min(weights.get(symbol, 0.0), max_weight) * equity
                position = engine.positions.get(symbol)
                quantity = position.quantity if position else 0.0
                change = target - quantity * prices[symbol]
                if target == 0 and quantity:
                    orders.append((symbol, -quantity))
                elif abs(change) >= MIN_TRADE_SHARE * equity:
                    orders.append((symbol, change / prices[symbol]))

            # Sell first, so that the cash is there for the buys
            for symbol, quantity in sorted(orders, key=lambda order: order[1]):
                price = prices[symbol]
                if quantity < 0:
                    engine.place_order(symbol, 'sell', -quantity, price, day)
                else:
                    affordable = engine.current_capital / (price * (1 + commission_rate))
                    quantity = min(quantity, affordable * (1 - 1e-9))
                    if quantity * price >= 0.01:
                        engine.place_order(symbol, 'buy', quantity, price, day)

    days_per_year = 365 if all(is_crypto(s) for s in closes.columns) else 252
    engine = BacktestEngine(initial_capital, commission_rate, days_per_year)
    return engine.run_backtest(closes, trade)


def run_price_backtest(market: MarketData, strategy: str, symbols: List[str],
                       start: datetime, end: datetime,
                       initial_capital: float = 100000.0,
                       commission_rate: float = 0.001,
                       parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Fetch real prices, run the strategy, and run buy and hold to compare"""
    if strategy not in STRATEGIES:
        raise ValidationError(f"Unknown strategy. Use one of {', '.join(STRATEGIES)}")
    symbols = list(dict.fromkeys(normalize_symbol(s) for s in symbols if s.strip()))
    if not symbols:
        raise ValidationError("Enter at least one symbol")
    if len(symbols) > MAX_SYMBOLS:
        raise ValidationError(f"Use at most {MAX_SYMBOLS} symbols")
    if start >= end:
        raise ValidationError("The start date must be before the end date")
    if start > datetime.now():
        raise ValidationError("The start date is in the future")
    initial_capital = _number(initial_capital, 'Initial capital', 1, 1e12)
    commission_rate = _number(commission_rate, 'Commission rate', 0, 0.1)

    params = {**STRATEGIES[strategy]['defaults'], **(parameters or {})}
    params['lookback'] = int(_number(params['lookback'], 'Lookback', 1, 504))
    if strategy in ('mean-reversion', 'risk-parity') and params['lookback'] < 5:
        raise ValidationError("Lookback must be at least 5 days for this strategy")
    params['threshold'] = _number(params['threshold'], 'Threshold', -1, 10)
    params['max_weight'] = _number(params.get('max_weight', 1.0), 'Position size', 0.01, 1)
    if params['rebalance'] not in REBALANCE_KEYS:
        raise ValidationError(f"Rebalance must be one of {', '.join(REBALANCE_KEYS)}")

    # Trading days are about 5 in 7 calendar days, plus room for holidays
    warmup = timedelta(days=int(params['lookback'] * 1.6) + 15)
    closes = market.get_closes(symbols, start - warmup, end)
    results = simulate(closes, start, strategy, params, initial_capital, commission_rate)
    hold = {**STRATEGIES['buy-and-hold']['defaults'], 'max_weight': 1.0}
    benchmark = simulate(closes, start, 'buy-and-hold', hold, initial_capital, commission_rate)

    results.update({
        'strategy': strategy,
        'strategy_name': STRATEGIES[strategy]['name'],
        'symbols': symbols,
        'parameters': params,
        'last_prices': closes.iloc[-1].to_dict(),
        'benchmark_return': benchmark['total_return'],
        'benchmark_curve': benchmark['equity_curve'],
    })
    return results
