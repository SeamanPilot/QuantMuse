#!/usr/bin/env python3
"""
Trading System Dashboard
A comprehensive Streamlit dashboard for trading system visualization
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta
import logging
import platform
import sys
import os

# Add the parent directory to the path to import our modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

try:
    from data_service.backtest import STRATEGIES, run_price_backtest
    from data_service.dashboard.charts import ChartGenerator
    from data_service.ai import NLPProcessor
    from data_service.market_data import MarketData, is_crypto, normalize_symbol, risk_summary
    from data_service.utils.exceptions import DataFetchError, ValidationError
except ImportError as e:
    st.error(f"Failed to import required modules: {e}")
    st.info("Please install required dependencies: pip install -e .[ai,visualization]")
    st.stop()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REBALANCE_OPTIONS = ["Daily", "Weekly", "Monthly", "Quarterly", "Never"]
TIMEFRAMES = {"1D": "1d", "1W": "1w", "1M": "1m", "3M": "3m", "6M": "6m", "1Y": "1y"}


@st.cache_resource
def get_market() -> MarketData:
    """One price source for all sessions, so that they share its cache"""
    return MarketData()


@st.cache_resource
def get_nlp_processor() -> NLPProcessor:
    """Loading the language models is slow, so do it once"""
    return NLPProcessor()


def ratio(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:.2f}"


def percent(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:.2%}"


class TradingDashboard:
    """Main trading dashboard application"""
    
    def __init__(self):
        self.chart_generator = ChartGenerator()
        self.market = get_market()

    def run(self):
        """Run the dashboard application"""
        st.set_page_config(
            page_title="Trading System Dashboard",
            page_icon="📈",
            layout="wide",
            initial_sidebar_state="expanded"
        )
        
        # Custom CSS
        st.markdown("""
        <style>
        .main-header {
            font-size: 2.5rem;
            color: #1f77b4;
            text-align: center;
            margin-bottom: 2rem;
        }
        .metric-card {
            background-color: #f0f2f6;
            padding: 1rem;
            border-radius: 0.5rem;
            border-left: 4px solid #1f77b4;
        }
        .sidebar .sidebar-content {
            background-color: #f8f9fa;
        }
        </style>
        """, unsafe_allow_html=True)
        
        # Header
        st.markdown('<h1 class="main-header">📈 Trading System Dashboard</h1>', unsafe_allow_html=True)
        
        # Sidebar
        self._create_sidebar()
        
        # Main content
        tab1, tab2, tab3, tab4, tab5 = st.tabs([
            "📊 Performance Analysis", 
            "🎯 Strategy Backtest", 
            "📈 Market Data", 
            "🤖 AI Analysis", 
            "⚙️ System Status"
        ])
        
        with tab1:
            self._show_performance_analysis()
        
        with tab2:
            self._show_strategy_backtest()
        
        with tab3:
            self._show_market_data()
        
        with tab4:
            self._show_ai_analysis()
        
        with tab5:
            self._show_system_status()
    
    def _create_sidebar(self):
        """Create sidebar with controls"""
        st.sidebar.title("🎛️ Dashboard Controls")
        
        # Date range selector
        st.sidebar.subheader("📅 Date Range")
        start_date = st.sidebar.date_input(
            "Start Date",
            value=datetime.now() - timedelta(days=365),
            max_value=datetime.now()
        )
        end_date = st.sidebar.date_input(
            "End Date",
            value=datetime.now(),
            max_value=datetime.now()
        )
        
        # Strategy selector
        st.sidebar.subheader("🎯 Strategy")
        selected_strategy = st.sidebar.selectbox(
            "Select Strategy", list(STRATEGIES), format_func=lambda key: STRATEGIES[key]['name'])
        st.sidebar.caption(STRATEGIES[selected_strategy]['description'])
        
        # Symbols selector
        st.sidebar.subheader("📈 Symbols")
        symbols = st.sidebar.multiselect(
            "Select Symbols",
            ["AAPL", "GOOGL", "MSFT", "TSLA", "AMZN", "NVDA", "META", "NFLX"],
            default=["AAPL", "GOOGL", "MSFT"]
        )
        extra = st.sidebar.text_input("More symbols", placeholder="SPY, BTCUSD")
        symbols = symbols + [t.strip().upper() for t in extra.split(",") if t.strip()]
        
        # Initial capital
        st.sidebar.subheader("💰 Capital")
        initial_capital = st.sidebar.number_input(
            "Initial Capital ($)",
            min_value=1000,
            max_value=1000000,
            value=100000,
            step=10000
        )
        
        # Store in session state
        st.session_state.update({
            'start_date': start_date,
            'end_date': end_date,
            'selected_strategy': selected_strategy,
            'symbols': symbols,
            'initial_capital': initial_capital
        })
    
    def _run_backtest(self, strategy, commission_rate=0.001, parameters=None):
        """Run a backtest with the sidebar settings. Shows the error and returns None on failure."""
        state = st.session_state
        try:
            return run_price_backtest(
                self.market, strategy, state['symbols'],
                datetime.combine(state['start_date'], datetime.min.time()),
                datetime.combine(state['end_date'], datetime.min.time()),
                state['initial_capital'], commission_rate, parameters)
        except (ValidationError, DataFetchError) as e:
            st.error(str(e))
            return None

    def _show_performance_analysis(self):
        """Show performance analysis tab"""
        st.header("📊 Performance Analysis")

        with st.spinner("Loading prices..."):
            results = self._run_backtest(st.session_state['selected_strategy'])
        if results is None:
            return
        st.caption(
            f"Simulated {results['strategy_name']} on real daily closes for {', '.join(results['symbols'])}. "
            "0.1% commission, no slippage or taxes. Not a real account.")

        curve = results['equity_curve']['total_value']
        returns = curve.pct_change().dropna()
        drawdown = curve / curve.cummax() - 1

        # Performance metrics
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Return", percent(results['total_return']),
                    f"{results['total_return'] - results['benchmark_return']:+.2%} vs buy and hold")
        col2.metric("Sharpe Ratio", ratio(results['sharpe_ratio']))
        col3.metric("Max Drawdown", percent(results['max_drawdown']))
        col4.metric("Win Rate", percent(results['win_rate']), help="Share of sells that made money")

        # Charts
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📈 Equity Curve")
            st.plotly_chart(self._equity_figure(results), width="stretch", key="performance_equity")

        with col2:
            st.subheader("📉 Drawdown Analysis")
            st.plotly_chart(self.chart_generator.create_drawdown_chart(drawdown), width="stretch")

        # Additional charts
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📊 Returns Distribution")
            st.plotly_chart(self.chart_generator.create_returns_distribution(returns), width="stretch")

        with col2:
            st.subheader("📈 Rolling Metrics")
            if len(returns) > 60:
                st.plotly_chart(self.chart_generator.create_rolling_metrics(returns, window=60), width="stretch")
            else:
                st.info("Rolling metrics need more than 60 trading days.")

        # Performance table
        st.subheader("📋 Detailed Performance Metrics")
        drop = abs(results['max_drawdown'])
        metrics_df = pd.DataFrame([
            ["Total Return", percent(results['total_return'])],
            ["Buy and Hold Return", percent(results['benchmark_return'])],
            ["Annualized Return", percent(results['annualized_return'])],
            ["Volatility", percent(results['volatility'])],
            ["Sharpe Ratio", ratio(results['sharpe_ratio'])],
            ["Max Drawdown", percent(results['max_drawdown'])],
            ["Calmar Ratio", ratio(results['annualized_return'] / drop if drop else None)],
            ["Win Rate", percent(results['win_rate'])],
            ["Profit Factor", ratio(results['profit_factor'])],
            ["Total Trades", str(results['total_trades'])],
        ], columns=["Metric", "Value"])

        st.dataframe(metrics_df, width="stretch")

    def _show_strategy_backtest(self):
        """Show strategy backtest tab"""
        st.header("🎯 Strategy Backtest")
        st.caption("Uses the symbols, dates and capital from the sidebar.")

        # Strategy configuration
        col1, col2 = st.columns(2)
        parameters = {}

        with col1:
            st.subheader("⚙️ Strategy Parameters")

            strategy = st.selectbox(
                "Strategy Type", list(STRATEGIES), format_func=lambda key: STRATEGIES[key]['name'])
            defaults = STRATEGIES[strategy]['defaults']

            if strategy != 'buy-and-hold':
                parameters['lookback'] = st.slider(
                    "Lookback (trading days)", 5, 252, defaults['lookback'], key=f"lookback_{strategy}")
            if strategy == 'momentum':
                parameters['threshold'] = st.slider("Minimum past return (%)", 0, 50, 0) / 100
            elif strategy == 'mean-reversion':
                parameters['threshold'] = st.slider(
                    "Entry distance below average (standard deviations)", 1.0, 3.0, 2.0, 0.1)

        with col2:
            st.subheader("📊 Backtest Settings")

            commission_rate = st.slider("Commission Rate (%)", 0.0, 1.0, 0.1, 0.01) / 100
            rebalance = st.selectbox(
                "Rebalancing Frequency", REBALANCE_OPTIONS,
                index=REBALANCE_OPTIONS.index(defaults['rebalance'].capitalize()),
                key=f"rebalance_{strategy}")
            parameters['rebalance'] = rebalance.lower()
            parameters['max_weight'] = st.slider("Largest position per symbol (%)", 1, 100, 100) / 100

        # Run backtest button
        if st.button("🚀 Run Backtest", type="primary"):
            with st.spinner("Running backtest..."):
                results = self._run_backtest(strategy, commission_rate, parameters)
            if results is not None:
                self._display_backtest_results(results)

    def _show_market_data(self):
        """Show market data tab"""
        st.header("📈 Market Data")

        # Symbol selector
        symbol = st.selectbox("Select Symbol", st.session_state['symbols'] or ['AAPL'])

        # Timeframe selector
        timeframe = st.selectbox("Timeframe", list(TIMEFRAMES), index=len(TIMEFRAMES) - 1)

        try:
            market_data = self.market.get_period(symbol, TIMEFRAMES[timeframe])
            daily = self.market.get_period(symbol, '1y')
        except (ValidationError, DataFetchError) as e:
            st.error(str(e))
            return
        crypto = is_crypto(normalize_symbol(symbol))
        st.caption(f"Source: {'Binance US, UTC' if crypto else 'Yahoo Finance, exchange time'}. "
                   f"Last bar: {market_data.index[-1]:%Y-%m-%d %H:%M}")

        # Price chart
        st.subheader(f"📊 {symbol} Price Chart")
        price_fig = self.chart_generator.create_real_time_price_chart(market_data, symbol)
        st.plotly_chart(price_fig, width="stretch")

        # Technical indicators
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📈 Technical Indicators")

            # RSI
            rsi_data = self._calculate_rsi(daily['close'])
            rsi_fig = go.Figure()
            rsi_fig.add_trace(go.Scatter(x=daily.index, y=rsi_data, name='RSI'))
            rsi_fig.add_hline(y=70, line_dash="dash", line_color="red", name="Overbought")
            rsi_fig.add_hline(y=30, line_dash="dash", line_color="green", name="Oversold")
            rsi_fig.update_layout(title="RSI (14 days, last year)", height=300)
            st.plotly_chart(rsi_fig, width="stretch")

        with col2:
            st.subheader("📊 Volume Analysis")

            # Volume chart
            volume_fig = go.Figure()
            volume_fig.add_trace(go.Bar(
                x=market_data.index,
                y=market_data['volume'],
                name='Volume',
                marker_color='rgba(0, 128, 255, 0.6)'
            ))
            volume_fig.update_layout(title="Trading Volume", height=300)
            st.plotly_chart(volume_fig, width="stretch")

        # Market statistics
        st.subheader("📋 Market Statistics")
        close = daily['close']
        volatility = close.pct_change().std() * (365 if crypto else 252) ** 0.5

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Last Price", f"${market_data['close'].iloc[-1]:,.2f}")
        col2.metric("Daily Return", percent(close.iloc[-1] / close.iloc[-2] - 1 if len(close) > 1 else None))
        col3.metric("Volatility (1 year)", percent(volatility))
        col4.metric("Avg Daily Volume", f"{daily['volume'].mean():,.0f}")

    def _show_ai_analysis(self):
        """Show AI analysis tab"""
        st.header("🤖 AI Analysis")
        
        # NLP Analysis
        st.subheader("📝 Sentiment Analysis")
        
        # Text input for analysis
        text_input = st.text_area(
            "Enter financial news or text for sentiment analysis:",
            value="Apple's quarterly earnings exceeded expectations, driving stock price higher by 5%! 🚀",
            height=100
        )
        
        if st.button("🔍 Analyze Sentiment"):
            with st.spinner("Analyzing sentiment..."):
                # Process text
                processed = get_nlp_processor().preprocess_text(text_input)
                
                # Display results
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric("Sentiment", processed.sentiment_label)
                
                with col2:
                    st.metric("Confidence", f"{processed.sentiment_score:.3f}")
                
                with col3:
                    st.metric("Keywords", ", ".join(processed.keywords[:3]))
                
                # Show detailed analysis
                st.subheader("📊 Detailed Analysis")
                
                col1, col2 = st.columns(2)
                
                with col1:
                    st.write("**Cleaned Text:**")
                    st.write(processed.cleaned_text)
                    
                    st.write("**Topics:**")
                    st.write(", ".join(processed.topics))
                
                with col2:
                    st.write("**Language:**")
                    st.write(processed.language)
                    
                    st.write("**All Keywords:**")
                    st.write(", ".join(processed.keywords))
        
        # Factor Analysis
        st.subheader("📈 Factor Analysis")
        
        st.caption("Real figures for the symbols and dates in the sidebar. "
                   "Earnings yield and market cap are today's values from Yahoo.")

        if st.button("📊 Analyze Factors"):
            with st.spinner("Analyzing factors..."):
                rows = []
                for symbol in st.session_state['symbols']:
                    try:
                        rows.append(self._factor_row(symbol))
                    except (ValidationError, DataFetchError) as e:
                        st.warning(f"{symbol}: {e}")
                if rows:
                    st.dataframe(pd.DataFrame(rows), width="stretch")

    def _factor_row(self, symbol):
        """Factor values of one symbol"""
        symbol = normalize_symbol(symbol)
        crypto = is_crypto(symbol)
        prices = self.market.get_prices(
            symbol,
            datetime.combine(st.session_state['start_date'], datetime.min.time()),
            datetime.combine(st.session_state['end_date'], datetime.min.time()))
        risk = risk_summary(prices, 365 if crypto else 252)
        info = {} if crypto else self.market.get_fundamentals(symbol)
        pe, size = info.get('pe_ratio'), info.get('market_cap')
        return {
            "Symbol": symbol,
            "Momentum (return)": percent(risk['period_return']),
            "Volatility": percent(risk['volatility']),
            "Max Drawdown": percent(risk['max_drawdown']),
            "Value (earnings yield)": percent(1 / pe if pe else None),
            "Size (market cap)": f"${size / 1e9:,.1f}B" if size else "n/a",
        }

    def _show_system_status(self):
        """Show system status tab"""
        st.header("⚙️ System Status")
        st.write(f"Python {platform.python_version()} on {platform.system()}")

        if os.environ.get("OPENAI_API_KEY"):
            st.success("OpenAI API key: set")
        else:
            st.info("OpenAI API key: not set. LLM features are off.")

        st.subheader("🏥 Data Sources")
        if st.button("Check data sources"):
            for name, symbol in (("Yahoo Finance", "AAPL"), ("Binance US", "BTCUSD")):
                try:
                    prices = self.market.get_period(symbol, '1m')
                    st.success(f"{name}: works. Last {symbol} bar: {prices.index[-1]:%Y-%m-%d}")
                except (ValidationError, DataFetchError) as e:
                    st.error(f"{name}: {e}")

    def _equity_figure(self, results):
        """Equity curve with buy and hold to compare"""
        def frame(curve):
            return pd.DataFrame({'equity': curve['total_value']})
        return self.chart_generator.create_equity_curve(
            frame(results['equity_curve']), frame(results['benchmark_curve']))

    def _calculate_rsi(self, prices, period=14):
        """Calculate RSI indicator"""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    def _display_backtest_results(self, results):
        """Display backtest results"""
        st.success(f"✅ {results['strategy_name']} on real prices for {', '.join(results['symbols'])}")

        # Results summary
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Return", percent(results['total_return']),
                    f"{results['total_return'] - results['benchmark_return']:+.2%} vs buy and hold")
        col2.metric("Sharpe Ratio", ratio(results['sharpe_ratio']))
        col3.metric("Max Drawdown", percent(results['max_drawdown']))
        col4.metric("Win Rate", percent(results['win_rate']), help="Share of sells that made money")

        # Equity curve
        st.subheader("📈 Backtest Results")
        st.plotly_chart(self._equity_figure(results), width="stretch", key="backtest_equity")

        # Trades
        st.subheader("📋 Trades")
        st.dataframe(pd.DataFrame([
            {"Date": t.timestamp.date(), "Symbol": t.symbol, "Side": t.side,
             "Quantity": t.quantity, "Price": t.price, "P&L": t.pnl}
            for t in results['trades']
        ]), width="stretch")

def main():
    """Main function to run the dashboard"""
    try:
        dashboard = TradingDashboard()
        dashboard.run()
    except Exception as e:
        st.error(f"Error running dashboard: {e}")
        logger.exception("Dashboard error")

if __name__ == "__main__":
    main() 