#!/usr/bin/env python3
"""
FastAPI Web Server for Trading System
Provides RESTful API endpoints for web management interface
"""

from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import Dict, List, Any, Optional, Union
import uvicorn
import logging
from datetime import datetime
import math
import time
from pathlib import Path

from ..backtest.price_strategies import STRATEGIES, run_price_backtest
from ..market_data import MarketData, is_crypto, normalize_symbol, risk_summary, technical_summary
from ..utils.exceptions import DataFetchError, ValidationError

# Import our trading system modules
try:
    from ..backtest import BacktestEngine, PerformanceAnalyzer
    from ..factors import FactorCalculator, FactorScreener, FactorBacktest
    from ..strategies import StrategyRegistry
    from ..ai import LLMIntegration, NLPProcessor, SentimentFactorCalculator
    from ..fetchers import YahooFetcher, BinanceFetcher
    from ..storage import DatabaseManager
except ImportError as e:
    logging.error(f"Failed to import trading modules: {e}")

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"

# Pydantic models for API requests/responses
class StrategyRequest(BaseModel):
    strategy_name: str
    symbols: List[str]
    parameters: Dict[str, Any] = {}
    start_date: str
    end_date: str
    initial_capital: float = 100000.0

class BacktestRequest(BaseModel):
    strategy_config: StrategyRequest
    commission_rate: float = 0.001
    rebalance_frequency: Optional[str] = None  # default: the strategy's own

class FactorAnalysisRequest(BaseModel):
    symbols: List[str]
    factors: List[str]
    start_date: str
    end_date: str

class AIAnalysisRequest(BaseModel):
    text: str = ""
    analysis_type: str = "sentiment"  # sentiment, technical, fundamental, risk
    symbol: Optional[str] = None  # for every type except sentiment

class SystemStatusResponse(BaseModel):
    status: str
    uptime: str
    active_strategies: int
    total_trades: int
    system_metrics: Dict[str, Any]

def _clean(value: Any) -> Any:
    """Replace NaN and infinity, which JSON cannot hold, with None"""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    return value


def _http_error(error: Exception) -> HTTPException:
    if isinstance(error, HTTPException):
        return error
    if isinstance(error, ValidationError):
        return HTTPException(status_code=400, detail=str(error))
    if isinstance(error, DataFetchError):
        return HTTPException(status_code=502, detail=str(error))
    logging.getLogger(__name__).exception("Request failed")
    return HTTPException(status_code=500, detail="Internal error. See the server log.")


def _parse_date(text: str, name: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(f"{name} must be a date such as 2025-01-31")


class APIServer:
    """FastAPI server for trading system web interface"""
    
    def __init__(self, host: str = "0.0.0.0", port: int = 8000):
        self.host = host
        self.port = port
        self.app = FastAPI(
            title="Trading System API",
            description="RESTful API for trading system management",
            version="1.0.0"
        )
        self.logger = logging.getLogger(__name__)
        self.market = MarketData()
        self.started = time.monotonic()
        # Result of the latest backtest. The portfolio and trades pages show it.
        self.last_backtest: Optional[Dict[str, Any]] = None
        
        # Initialize trading system components
        self._initialize_components()
        
        # Setup CORS
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],  # In production, specify actual origins
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        
        # Setup routes
        self._setup_routes()
        
        # Mount static files for frontend
        self.app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    
    def _initialize_components(self):
        """Initialize trading system components"""
        # Build each component on its own, so that a missing API key or network
        # access only disables that component instead of all the ones after it.
        components = {
            'backtest_engine': lambda: BacktestEngine(),
            'performance_analyzer': lambda: PerformanceAnalyzer(),
            'factor_calculator': lambda: FactorCalculator(),
            'factor_screener': lambda: FactorScreener(),
            'factor_backtest': lambda: FactorBacktest(),
            'strategy_registry': lambda: StrategyRegistry(),
            'llm_integration': lambda: LLMIntegration(),
            'nlp_processor': lambda: NLPProcessor(),
            'sentiment_calculator': lambda: SentimentFactorCalculator(),
            'yahoo_fetcher': lambda: YahooFetcher(),
            'binance_fetcher': lambda: BinanceFetcher(),
            'db_manager': lambda: DatabaseManager(),
        }
        for name, build in components.items():
            try:
                setattr(self, name, build())
            except Exception as e:
                setattr(self, name, None)
                self.logger.warning(f"Component {name} unavailable: {e}")

    def _setup_routes(self):
        """Setup API routes"""
        
        @self.app.get("/", response_class=HTMLResponse)
        async def root():
            """Serve the main dashboard page"""
            return (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        
        @self.app.get("/api/health")
        async def health_check():
            """Health check endpoint"""
            return {"status": "healthy", "timestamp": datetime.now().isoformat()}
        
        # The routes below are plain functions, so that FastAPI runs them in
        # worker threads and a slow price download does not block other requests.

        @self.app.get("/api/system/status")
        def get_system_status():
            """Get system status"""
            minutes = int(time.monotonic() - self.started) // 60
            backtest = self.last_backtest
            return SystemStatusResponse(
                status="running",
                uptime=f"{minutes // 60} hours, {minutes % 60} minutes",
                active_strategies=len(STRATEGIES),
                total_trades=backtest["total_trades"] if backtest else 0,
                system_metrics={}
            )

        @self.app.get("/api/strategies")
        def get_available_strategies():
            """Get the strategies that the backtest can run"""
            return {"strategies": [
                {"id": key, "name": s["name"], "description": s["description"],
                 "defaults": s["defaults"]}
                for key, s in STRATEGIES.items()
            ]}

        @self.app.post("/api/backtest/run")
        def run_backtest(request: BacktestRequest):
            """Run a strategy on real daily prices"""
            config = request.strategy_config
            try:
                parameters = dict(config.parameters)
                if request.rebalance_frequency:
                    parameters["rebalance"] = request.rebalance_frequency
                raw = run_price_backtest(
                    self.market, config.strategy_name, config.symbols,
                    _parse_date(config.start_date, "Start date"),
                    _parse_date(config.end_date, "End date"),
                    config.initial_capital, request.commission_rate, parameters)
                self.last_backtest = self._summarize_backtest(raw)
                return {"status": "success", "results": self.last_backtest}
            except Exception as e:
                raise _http_error(e)

        @self.app.get("/api/backtest/latest")
        def get_latest_backtest():
            """Get the latest backtest, or null when none was run"""
            return {"results": self.last_backtest}

        @self.app.post("/api/factors/analyze")
        def analyze_factors(request: FactorAnalysisRequest):
            """Get current factor values for each symbol"""
            try:
                start = _parse_date(request.start_date, "Start date")
                end = _parse_date(request.end_date, "End date")
                rows = []
                for symbol in request.symbols[:20]:
                    prices = self.market.get_prices(symbol, start, end)
                    risk = risk_summary(prices, 365 if is_crypto(normalize_symbol(symbol)) else 252)
                    values = {"momentum": risk["period_return"], "volatility": risk["volatility"],
                              "value": None, "size": None}
                    if {"value", "size"} & set(request.factors) and not is_crypto(normalize_symbol(symbol)):
                        info = self.market.get_fundamentals(symbol)
                        pe = info.get("pe_ratio")
                        values["value"] = 1 / pe if pe else None  # earnings yield
                        values["size"] = info.get("market_cap")
                    unknown = set(request.factors) - set(values)
                    if unknown:
                        raise ValidationError(f"Unknown factors: {', '.join(sorted(unknown))}. "
                                              f"Use {', '.join(values)}")
                    rows.append({"symbol": normalize_symbol(symbol),
                                 **{f: values[f] for f in request.factors}})
                return {"status": "success", "results": _clean({"factors": request.factors, "values": rows})}
            except Exception as e:
                raise _http_error(e)

        @self.app.post("/api/ai/analyze")
        def analyze(request: AIAnalysisRequest):
            """Analyze the sentiment of a text, or real figures of a symbol"""
            try:
                kind = request.analysis_type
                if kind == "sentiment":
                    if self.nlp_processor is None:
                        raise HTTPException(status_code=503, detail="Text analysis is not available")
                    processed = self.nlp_processor.preprocess_text(request.text)
                    result = {
                        "sentiment": processed.sentiment_label,
                        "confidence": processed.sentiment_score,
                        "keywords": processed.keywords[:5],
                        "topics": processed.topics
                    }
                elif kind in ("technical", "risk", "fundamental"):
                    symbol = normalize_symbol(request.symbol or "")
                    if kind == "fundamental":
                        figures = self.market.get_fundamentals(symbol)
                        as_of = datetime.now().strftime("%Y-%m-%d")
                    else:
                        prices = self.market.get_period(symbol, "1y")
                        as_of = prices.index[-1].strftime("%Y-%m-%d")
                        figures = (technical_summary(prices) if kind == "technical" else
                                   risk_summary(prices, 365 if is_crypto(symbol) else 252))
                    result = {"symbol": symbol, "as_of": as_of, "figures": figures}
                else:
                    raise ValidationError("Analysis type must be sentiment, technical, fundamental or risk")
                return {"status": "success", "results": _clean(result)}
            except Exception as e:
                raise _http_error(e)

        @self.app.get("/api/market/data/{symbol}")
        def get_market_data(symbol: str, period: str = "1y"):
            """Get real price bars. Times are UTC for crypto, exchange time for stocks."""
            try:
                symbol = normalize_symbol(symbol)
                prices = self.market.get_period(symbol, period)
                return {
                    "symbol": symbol,
                    "source": "Binance US" if is_crypto(symbol) else "Yahoo Finance",
                    "data": _clean([
                        {"date": day.isoformat(), "open": row.open, "high": row.high,
                         "low": row.low, "close": row.close, "volume": row.volume}
                        for day, row in zip(prices.index, prices.itertuples(index=False))
                    ])
                }
            except Exception as e:
                raise _http_error(e)

        @self.app.get("/api/portfolio/status")
        def get_portfolio_status():
            """Get the final holdings of the latest backtest"""
            backtest = self.last_backtest
            if backtest is None:
                return {"source": None}
            return {"source": "backtest", **{
                key: backtest[key] for key in
                ("strategy_name", "start_date", "end_date", "total_value", "cash",
                 "positions", "daily_pnl", "total_pnl")}}

        @self.app.get("/api/trades/recent")
        def get_recent_trades(limit: Union[int, None] = 20):
            """Get the last trades of the latest backtest, newest first"""
            trades = self.last_backtest["trades"] if self.last_backtest else []
            count = max(0, min(limit or 20, 500))
            return {"trades": trades[::-1][:count]}

    @staticmethod
    def _summarize_backtest(raw: Dict[str, Any]) -> Dict[str, Any]:
        """Turn a backtest result into plain values for JSON"""
        curve = raw["equity_curve"]["total_value"]
        benchmark = raw["benchmark_curve"]["total_value"]
        prices = raw["last_prices"]
        positions = [
            {"symbol": p.symbol, "quantity": float(p.quantity),
             "value": float(p.quantity * prices[p.symbol]),
             "pnl": float(p.quantity * (prices[p.symbol] - p.avg_price))}
            for p in raw["final_positions"].values()
        ]
        final_value = float(curve.iloc[-1])
        numbers = {key: None if raw[key] is None else float(raw[key]) for key in (
            "total_return", "annualized_return", "volatility", "sharpe_ratio",
            "max_drawdown", "win_rate", "profit_factor", "benchmark_return")}
        return _clean({
            **numbers,
            "strategy_name": raw["strategy_name"],
            "symbols": raw["symbols"],
            "parameters": raw["parameters"],
            "start_date": curve.index[0].strftime("%Y-%m-%d"),
            "end_date": curve.index[-1].strftime("%Y-%m-%d"),
            "initial_capital": float(raw["initial_capital"]),
            "total_trades": raw["total_trades"],
            "total_value": final_value,
            "cash": final_value - sum(p["value"] for p in positions),
            "positions": positions,
            "daily_pnl": final_value - float(curve.iloc[-2]),
            "total_pnl": final_value - float(raw["initial_capital"]),
            "equity_curve": [
                {"date": day.strftime("%Y-%m-%d"), "value": float(value),
                 "benchmark": float(benchmark[day])}
                for day, value in curve.items()
            ],
            "trades": [
                {"id": t.order_id, "timestamp": t.timestamp.strftime("%Y-%m-%d"),
                 "symbol": t.symbol, "side": t.side, "quantity": float(t.quantity),
                 "price": float(t.price), "pnl": None if t.pnl is None else float(t.pnl)}
                for t in raw["trades"]
            ],
        })

    def run(self, debug: bool = False):
        """Run the FastAPI server"""
        uvicorn.run(
            self.app,
            host=self.host,
            port=self.port,
            log_level="debug" if debug else "info"
        )

def create_app() -> FastAPI:
    """App factory for uvicorn"""
    return APIServer().app

def main():
    """Main function to run the API server"""
    server = APIServer()
    server.run(debug=True)

if __name__ == "__main__":
    main() 