import unittest
from datetime import datetime, timezone
from unittest import mock

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from data_service.backtest import BacktestEngine, run_price_backtest
from data_service.backtest.price_strategies import simulate
from data_service.market_data import MarketData, is_crypto
from data_service.utils.exceptions import DataFetchError, ValidationError
from data_service.web.api_server import APIServer

START, END = datetime(2024, 6, 3), datetime(2024, 12, 31)


def bars(first, last, daily_growth=0.001):
    index = pd.bdate_range(first, last, tz='America/New_York')
    close = 100 * (1 + daily_growth) ** np.arange(len(index))
    return pd.DataFrame({'open': close, 'high': close * 1.01, 'low': close * 0.99,
                         'close': close, 'volume': 1000.0}, index=index)


class FakeYahoo:
    growth = {'UP': 0.002, 'DOWN': -0.002, 'FLAT': 0.0005}

    def __init__(self):
        self.calls = 0

    def fetch_historical_data(self, symbol, start_time, end_time, interval='1d'):
        self.calls += 1
        if symbol not in self.growth:
            return pd.DataFrame()
        return bars(start_time, end_time, self.growth[symbol])


class TestEngine(unittest.TestCase):
    def test_value_follows_market_price(self):
        engine = BacktestEngine(1000, commission_rate=0)
        day1, day2 = datetime(2024, 1, 1), datetime(2024, 1, 2)

        def strategy(data, engine):
            engine.mark_to_market({'A': 10}, day1)
            engine.place_order('A', 'buy', 50, 10, day1)
            engine.mark_to_market({'A': 12}, day2)

        result = engine.run_backtest(pd.DataFrame(index=[day1, day2]), strategy)
        self.assertAlmostEqual(result['final_value'], 1100)
        self.assertIsNone(result['win_rate'])

    def test_win_rate_counts_profitable_sells(self):
        engine = BacktestEngine(1000, commission_rate=0)
        day = datetime(2024, 1, 1)

        def strategy(data, engine):
            engine.place_order('A', 'buy', 10, 10, day)
            engine.place_order('A', 'sell', 5, 12, day)
            engine.place_order('A', 'sell', 5, 9, day)

        result = engine.run_backtest(pd.DataFrame(index=[day]), strategy)
        self.assertEqual(result['win_rate'], 0.5)
        self.assertAlmostEqual(result['profit_factor'], 2.0)


class TestPriceBacktest(unittest.TestCase):
    def setUp(self):
        self.yahoo = FakeYahoo()
        self.market = MarketData(yahoo=self.yahoo)

    def run_it(self, strategy, symbols, **kwargs):
        return run_price_backtest(self.market, strategy, symbols, START, END, **kwargs)

    def test_buy_and_hold_matches_price_change(self):
        result = self.run_it('buy-and-hold', ['UP'], commission_rate=0)
        days = len(result['equity_curve'])
        self.assertAlmostEqual(result['total_return'], 1.002 ** (days - 1) - 1, places=6)
        self.assertEqual(result['total_trades'], 1)

    def test_commission_is_charged(self):
        free = self.run_it('buy-and-hold', ['UP'], commission_rate=0)
        paid = self.run_it('buy-and-hold', ['UP'], commission_rate=0.01)
        self.assertAlmostEqual((1 + free['total_return']) / (1 + paid['total_return']), 1.01, places=6)

    def test_momentum_picks_the_rising_symbol(self):
        result = self.run_it('momentum', ['UP', 'DOWN'])
        self.assertEqual({t.symbol for t in result['trades']}, {'UP'})
        self.assertGreater(result['total_return'], result['benchmark_return'])

    def test_decision_does_not_see_the_trading_day(self):
        index = pd.bdate_range('2024-01-01', periods=30)
        prices = pd.Series(100.0, index=index)
        prices.iloc[20:] = 200.0  # jump on day 20
        params = {'lookback': 5, 'threshold': 0.1, 'rebalance': 'daily'}
        result = simulate(prices.to_frame('A'), index[10], 'momentum', params, 1000, 0)
        # Known after the close of day 20, so the first fill is on day 21
        self.assertEqual(result['trades'][0].timestamp, index[21])
        self.assertAlmostEqual(result['total_return'], 0)

    def test_all_strategies_never_borrow(self):
        for strategy in ('momentum', 'mean-reversion', 'risk-parity', 'buy-and-hold'):
            with self.subTest(strategy):
                result = self.run_it(strategy, ['UP', 'DOWN', 'FLAT'])
                self.assertGreaterEqual(result['equity_curve']['cash'].min(), 0)

    def test_position_size_limits_each_symbol(self):
        result = self.run_it('buy-and-hold', ['UP'], parameters={'max_weight': 0.1})
        self.assertLess(result['equity_curve']['positions_value'].iloc[0], 10001)

    def test_bad_input(self):
        with self.assertRaises(ValidationError):
            self.run_it('value', ['UP'])
        with self.assertRaises(ValidationError):
            self.run_it('momentum', [])
        with self.assertRaises(ValidationError):
            self.run_it('momentum', ['../etc'])
        with self.assertRaises(ValidationError):
            self.run_it('momentum', ['UP'], initial_capital=float('nan'))
        with self.assertRaises(DataFetchError):
            self.run_it('momentum', ['NOSUCH'])

    def test_prices_are_cached(self):
        self.run_it('momentum', ['UP'])
        self.run_it('momentum', ['UP'])
        self.assertEqual(self.yahoo.calls, 1)


class TestBinancePaging(unittest.TestCase):
    def test_more_than_1000_bars(self):
        class FakeBinance:
            def fetch_historical_data(self, symbol, interval, start_time, end_time, limit):
                index = pd.date_range(pd.Timestamp(start_time).ceil('D'), end_time, freq='D')[:limit]
                index = index.tz_localize(None)
                return pd.DataFrame({c: 1.0 for c in ('open', 'high', 'low', 'close', 'volume')}, index=index)

        market = MarketData(binance=FakeBinance())
        prices = market.get_prices('btcusd', datetime(2020, 1, 1), datetime(2024, 1, 1))
        self.assertEqual(len(prices), 1462)
        self.assertTrue(prices.index.is_unique)

    def test_period_uses_the_utc_day(self):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):  # 22:46 in New York, 03:46 UTC the next day
                return cls(2026, 12, 31, 3, 46, tzinfo=tz) if tz else cls(2026, 12, 30, 22, 46)

        ends = []

        class FakeBinance:
            def fetch_historical_data(self, symbol, interval, start_time, end_time, limit):
                ends.append(end_time)
                index = pd.date_range('2026-12-30', '2026-12-31 03:45', freq='5min')
                return pd.DataFrame({c: 1.0 for c in ('open', 'high', 'low', 'close', 'volume')}, index=index)

        with mock.patch('data_service.market_data.datetime', Clock):
            prices = MarketData(binance=FakeBinance()).get_period('BTCUSD', '1d')
        self.assertEqual(ends[0], datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(prices.index[-1], pd.Timestamp('2026-12-31 03:45'))
        self.assertEqual(len(prices), 288)  # 24 hours of 5-minute bars

    def test_hole_in_daily_bars_is_refused(self):
        class FakeBinance:
            def fetch_historical_data(self, symbol, interval, start_time, end_time, limit):
                index = pd.date_range('2022-01-01', '2023-07-14').append(
                    pd.date_range('2025-02-19', '2025-12-31'))
                index = index[(index >= start_time.replace(tzinfo=None)) & (index < end_time.replace(tzinfo=None))]
                return pd.DataFrame({c: 1.0 for c in ('open', 'high', 'low', 'close', 'volume')}, index=index)

        market = MarketData(binance=FakeBinance())
        with self.assertRaisesRegex(ValidationError, '2023-07-14 and 2025-02-19.*BTCUSDT'):
            run_price_backtest(market, 'buy-and-hold', ['BTCUSD'], datetime(2022, 6, 1), datetime(2025, 12, 1))
        with self.assertRaisesRegex(ValidationError, 'after 2023-07-14'):
            run_price_backtest(market, 'buy-and-hold', ['BTCUSD'], datetime(2022, 6, 1), datetime(2024, 1, 1))
        run_price_backtest(market, 'buy-and-hold', ['BTCUSD'], datetime(2025, 6, 1), datetime(2025, 12, 1))

    def test_crypto_symbols(self):
        self.assertTrue(is_crypto('BTCUSD'))
        self.assertTrue(is_crypto('ETHUSDT'))
        self.assertFalse(is_crypto('AAPL'))
        self.assertFalse(is_crypto('BTC-USD'))


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = APIServer._initialize_components
        APIServer._initialize_components = lambda self: setattr(self, 'nlp_processor', None)
        cls.server = APIServer()
        cls.server.market = MarketData(yahoo=FakeYahoo())
        cls.client = TestClient(cls.server.app)

    @classmethod
    def tearDownClass(cls):
        APIServer._initialize_components = cls.build

    def body(self, **config):
        return {'strategy_config': {'strategy_name': 'momentum', 'symbols': ['UP', 'DOWN'],
                                    'start_date': '2024-06-03', 'end_date': '2024-12-31', **config}}

    def test_backtest_feeds_portfolio_and_trades(self):
        self.server.last_backtest = None
        self.assertIsNone(self.client.get('/api/portfolio/status').json()['source'])
        self.assertEqual(self.client.get('/api/trades/recent').json()['trades'], [])

        response = self.client.post('/api/backtest/run', json=self.body())
        self.assertEqual(response.status_code, 200, response.text)
        results = response.json()['results']
        portfolio = self.client.get('/api/portfolio/status').json()
        held = sum(p['value'] for p in portfolio['positions'])
        self.assertAlmostEqual(portfolio['cash'] + held, results['total_value'], places=4)
        self.assertTrue(self.client.get('/api/trades/recent').json()['trades'])

    def test_errors_have_clear_status(self):
        post = self.client.post
        self.assertEqual(post('/api/backtest/run', json=self.body(symbols=['NOSUCH'])).status_code, 502)
        self.assertEqual(post('/api/backtest/run', json=self.body(strategy_name='x')).status_code, 400)
        self.assertEqual(post('/api/backtest/run', json=self.body(start_date='soon')).status_code, 400)
        self.assertEqual(self.client.get('/api/market/data/UP?period=9y').status_code, 400)

    def test_market_data_and_analysis(self):
        data = self.client.get('/api/market/data/up').json()
        self.assertEqual(data['symbol'], 'UP')
        self.assertGreater(data['data'][0]['high'], data['data'][0]['close'])
        for kind in ('technical', 'risk'):
            response = self.client.post('/api/ai/analyze', json={'analysis_type': kind, 'symbol': 'UP'})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()['results']['figures'])


if __name__ == '__main__':
    unittest.main()
