// Trading System Dashboard - Main JavaScript Application

class TradingDashboard {
    constructor() {
        this.apiBaseUrl = '/api';
        this.currentPage = 'dashboard';
        this.charts = {};
        this.candlestickChart = null;
        this.init();
    }

    init() {
        this.dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
        Chart.defaults.color = this.dark ? '#cccccc' : '#495057';
        Chart.defaults.borderColor = this.dark ? '#404040' : '#e9ecef';
        this.setupEventListeners();
        this.setDefaultDates();
        this.loadStrategies();
        this.loadDashboardData();
        this.setupCharts();
    }

    setupEventListeners() {
        // Navigation
        document.querySelectorAll('[data-page]').forEach(link => {
            link.addEventListener('click', (e) => {
                e.preventDefault();
                this.navigateToPage(link.getAttribute('data-page'));
            });
        });

        // Strategy form
        document.getElementById('strategy-form')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.saveStrategy();
        });

        // Backtest form
        document.getElementById('backtest-form')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.runBacktest();
        });

        // Sentiment analysis form
        document.getElementById('sentiment-form')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.analyzeSentiment();
        });

        // Market analysis form
        document.getElementById('market-analysis-form')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.analyzeMarket();
        });

        // Chart controls
        document.getElementById('load-chart-btn')?.addEventListener('click', () => {
            this.loadCandlestickChart();
        });

        // Technical indicators
        document.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
            checkbox.addEventListener('change', () => {
                this.updateChartIndicators();
            });
        });

        // Auto-refresh dashboard every 30 seconds
        setInterval(() => {
            if (this.currentPage === 'dashboard') {
                this.loadDashboardData();
            }
        }, 30000);
    }

    setDefaultDates() {
        // Local date. toISOString would give the UTC date, which is tomorrow in a US evening
        const day = d => [d.getFullYear(), d.getMonth() + 1, d.getDate()]
            .map(n => String(n).padStart(2, '0')).join('-');
        const end = new Date();
        const start = new Date(end);
        start.setFullYear(start.getFullYear() - 1);
        document.getElementById('backtest-start').value = day(start);
        document.getElementById('backtest-end').value = day(end);
    }

    // Returns the parsed answer, or throws an error with the server's message
    async request(path, body) {
        const options = body === undefined ? {} : {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        };
        const response = await fetch(`${this.apiBaseUrl}${path}`, options);
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            const detail = typeof data.detail === 'string' ? data.detail : 'Request failed';
            throw new Error(detail);
        }
        return data;
    }

    escape(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    money(value) {
        return `${value < 0 ? '-' : ''}$${Math.abs(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }

    percent(value) {
        return value === null || value === undefined ? 'n/a' : `${(value * 100).toFixed(2)}%`;
    }

    metric(label, value) {
        return `
            <div class="metric">
                <label>${label}</label>
                <span>${value}</span>
            </div>`;
    }

    navigateToPage(page) {
        // Hide all pages
        document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
        
        // Show target page
        document.getElementById(`${page}-page`).classList.add('active');
        
        // Update navigation
        document.querySelectorAll('.nav-link').forEach(link => link.classList.remove('active'));
        document.querySelector(`[data-page="${page}"]`).classList.add('active');
        
        this.currentPage = page;
        
        // Load page-specific data
        switch (page) {
            case 'dashboard':
                this.loadDashboardData();
                break;
            case 'strategies':
                this.loadStrategies();
                break;
            case 'portfolio':
                this.loadPortfolioData();
                break;
            case 'charts':
                this.initCandlestickChart();
                this.loadCandlestickChart();
                break;
        }
    }

    async loadDashboardData() {
        try {
            const [status, latest, recent] = await Promise.all([
                this.request('/system/status'),
                this.request('/backtest/latest'),
                this.request('/trades/recent?limit=10')
            ]);
            document.getElementById('system-status').textContent = status.status;
            document.getElementById('active-strategies').textContent = status.active_strategies;
            this.showLatestBacktest(latest.results);

            const tradesTable = document.getElementById('recent-trades');
            tradesTable.innerHTML = '';
            recent.trades.forEach(trade => tradesTable.appendChild(this.createTradeRow(trade)));
        } catch (error) {
            console.error('Failed to load dashboard data:', error);
            this.showError('Failed to load dashboard data');
        }
    }

    showLatestBacktest(results) {
        const summary = document.getElementById('recent-activity');
        if (!results) {
            document.getElementById('total-trades').textContent = '-';
            document.getElementById('portfolio-value').textContent = '-';
            summary.innerHTML = '<p class="text-muted mb-0">No backtest yet. Run one on the Analysis tab.</p>';
            return;
        }
        document.getElementById('total-trades').textContent = results.total_trades.toLocaleString();
        document.getElementById('portfolio-value').textContent = this.money(results.total_value);
        summary.innerHTML =
            this.metric('Strategy', `${results.strategy_name}: ${results.symbols.join(', ')}`) +
            this.metric('Period', `${results.start_date} to ${results.end_date}`) +
            this.metric('Return', this.percent(results.total_return)) +
            this.metric('Buy and hold', this.percent(results.benchmark_return));

        ['equity', 'allocation'].forEach(name => {
            document.getElementById(`${name}-empty`).style.display = 'none';
            document.getElementById(`${name}-box`).style.display = 'block';
        });
        const equity = this.charts.equity;
        equity.data.labels = results.equity_curve.map(d => d.date);
        equity.data.datasets[0].data = results.equity_curve.map(d => d.value);
        equity.data.datasets[1].data = results.equity_curve.map(d => d.benchmark);
        equity.update();
        const allocation = this.charts.allocation;
        allocation.data.labels = [...results.positions.map(p => p.symbol), 'Cash'];
        allocation.data.datasets[0].data = [...results.positions.map(p => p.value), Math.max(results.cash, 0)];
        allocation.update();
    }

    createTradeRow(trade) {
        const row = document.createElement('tr');
        row.className = 'fade-in';
        
        const sideClass = trade.side === 'buy' ? 'text-success' : 'text-danger';
        const sideIcon = trade.side === 'buy' ? 'bx bx-up-arrow-alt' : 'bx bx-down-arrow-alt';
        
        row.innerHTML = `
            <td>${trade.timestamp}</td>
            <td><strong>${trade.symbol}</strong></td>
            <td><i class="${sideIcon} ${sideClass}"></i> ${trade.side.toUpperCase()}</td>
            <td>$${trade.price.toFixed(2)}</td>
            <td>${trade.pnl === null ? '' : this.money(trade.pnl)}</td>
        `;
        
        return row;
    }

    setupCharts() {
        this.setupEquityChart();
        this.setupAllocationChart();
    }

    setupEquityChart() {
        const ctx = document.getElementById('equity-chart')?.getContext('2d');
        if (!ctx) return;
        
        this.charts.equity = new Chart(ctx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Strategy',
                    pointRadius: 0,
                    data: [],
                    borderColor: '#1f77b4',
                    backgroundColor: 'rgba(31, 119, 180, 0.1)',
                    borderWidth: 2,
                    fill: true
                }, {
                    label: 'Buy and hold',
                    data: [],
                    borderColor: '#ff7f0e',
                    borderDash: [6, 4],
                    borderWidth: 2,
                    pointRadius: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Date'
                        }
                    },
                    y: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Value ($)'
                        }
                    }
                }
            }
        });
    }

    setupAllocationChart() {
        const ctx = document.getElementById('allocation-chart')?.getContext('2d');
        if (!ctx) return;
        
        this.charts.allocation = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: [],
                datasets: [{
                    data: [],
                    backgroundColor: [
                        '#FF6384', '#36A2EB', '#FFCE56', 
                        '#4BC0C0', '#9966FF', '#FF9F40'
                    ],
                    borderWidth: 2,
                    borderColor: this.dark ? '#2d2d2d' : '#fff'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            padding: 20,
                            usePointStyle: true
                        }
                    }
                }
            }
        });
    }

    async loadStrategies() {
        try {
            const data = await this.request('/strategies');
            const list = document.getElementById('strategies-list');
            list.innerHTML = '';
            data.strategies.forEach(strategy => list.appendChild(this.createStrategyCard(strategy)));

            const select = document.getElementById('backtest-strategy');
            if (!select.options.length) {
                data.strategies.forEach(strategy => select.add(new Option(strategy.name, strategy.id)));
            }
        } catch (error) {
            console.error('Failed to load strategies:', error);
            this.showError('Failed to load strategies');
        }
    }

    createStrategyCard(strategy) {
        const col = document.createElement('div');
        col.className = 'col-md-6 mb-4';
        col.innerHTML = `
            <div class="card strategy-card">
                <div class="card-body">
                    <h5 class="card-title">${strategy.name}</h5>
                    <p class="card-text">${strategy.description}</p>
                </div>
            </div>
        `;
        return col;
    }

    saveStrategy() {
        this.showError('Saving strategies is not supported by the server yet');
    }

    async runBacktest() {
        try {
            this.showLoading('Running backtest on real prices...');
            const result = await this.request('/backtest/run', {
                strategy_config: {
                    strategy_name: document.getElementById('backtest-strategy').value,
                    symbols: document.getElementById('backtest-symbols').value.split(',').map(t => t.trim()).filter(Boolean),
                    start_date: document.getElementById('backtest-start').value,
                    end_date: document.getElementById('backtest-end').value,
                    initial_capital: parseFloat(document.getElementById('backtest-capital').value)
                },
                commission_rate: 0.001
            });
            this.displayBacktestResults(result.results);
        } catch (error) {
            console.error('Failed to run backtest:', error);
            this.showError(error.message);
        } finally {
            this.hideLoading();
        }
    }

    displayBacktestResults(results) {
        const resultsDiv = document.getElementById('backtest-results');
        resultsDiv.style.display = 'block';
        const ratio = v => v === null ? 'n/a' : v.toFixed(2);
        resultsDiv.innerHTML = `
            <h6>${results.strategy_name}: ${results.symbols.join(', ')}, ${results.start_date} to ${results.end_date}</h6>
            <div class="row">
                <div class="col-md-6">
                    ${this.metric('Total Return', this.percent(results.total_return))}
                    ${this.metric('Buy and Hold Return', this.percent(results.benchmark_return))}
                    ${this.metric('Max Drawdown', this.percent(results.max_drawdown))}
                    ${this.metric('Volatility (yearly)', this.percent(results.volatility))}
                </div>
                <div class="col-md-6">
                    ${this.metric('Final Value', this.money(results.total_value))}
                    ${this.metric('Sharpe Ratio', ratio(results.sharpe_ratio))}
                    ${this.metric('Win Rate (closed trades)', this.percent(results.win_rate))}
                    ${this.metric('Total Trades', results.total_trades)}
                </div>
            </div>
            <p class="text-muted mb-0">Real daily closes, 0.1% commission, no slippage or taxes. Past results do not predict future results.</p>
        `;
    }

    async analyzeSentiment() {
        const text = document.getElementById('sentiment-text').value;
        
        if (!text.trim()) {
            this.showError('Please enter text to analyze');
            return;
        }
        
        try {
            this.showLoading('Analyzing sentiment...');
            
            const response = await fetch(`${this.apiBaseUrl}/ai/analyze`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    text: text,
                    analysis_type: 'sentiment'
                })
            });
            
            const result = await response.json();
            
            if (result.status === 'success') {
                this.displaySentimentResults(result.results);
            } else {
                this.showError(result.detail || result.message || 'Request failed');
            }
            
        } catch (error) {
            console.error('Failed to analyze sentiment:', error);
            this.showError('Failed to analyze sentiment');
        } finally {
            this.hideLoading();
        }
    }

    displaySentimentResults(results, targetId = 'sentiment-results') {
        const resultsDiv = document.getElementById(targetId);
        resultsDiv.style.display = 'block';
        
        const sentimentClass = results.sentiment === 'positive' ? 'text-success' : 
                              results.sentiment === 'negative' ? 'text-danger' : 'text-warning';
        
        resultsDiv.innerHTML = `
            <div class="alert alert-info">
                <h6>Analysis Results</h6>
                <div class="metric">
                    <label>Sentiment</label>
                    <span class="${sentimentClass}">${results.sentiment.toUpperCase()}</span>
                </div>
                <div class="metric">
                    <label>Confidence</label>
                    <span>${(results.confidence * 100).toFixed(1)}%</span>
                </div>
                <div class="metric">
                    <label>Keywords</label>
                    <span>${results.keywords.join(', ')}</span>
                </div>
            </div>
        `;
    }

    async analyzeMarket() {
        const symbol = document.getElementById('market-symbol').value.trim();
        const analysisType = document.getElementById('analysis-type').value;

        if (!symbol) {
            this.showError('Please enter a symbol');
            return;
        }

        try {
            this.showLoading('Analyzing market...');
            const result = await this.request('/ai/analyze', { analysis_type: analysisType, symbol: symbol });
            this.displayMarketResults(result.results);
        } catch (error) {
            console.error('Failed to analyze market:', error);
            this.showError(error.message);
        } finally {
            this.hideLoading();
        }
    }

    displayMarketResults(results) {
        const number = v => v.toFixed(2);
        const labels = {
            price: ['Price', v => this.money(v)],
            sma_20: ['20-day average', v => this.money(v)],
            sma_50: ['50-day average', v => this.money(v)],
            rsi_14: ['RSI 14', number],
            macd: ['MACD', number],
            macd_signal: ['MACD signal', number],
            volatility: ['Volatility (yearly)', v => this.percent(v)],
            max_drawdown: ['Max drawdown (1 year)', v => this.percent(v)],
            var_95: ['1-day loss exceeded on 5% of days', v => this.percent(v)],
            worst_day: ['Worst day (1 year)', v => this.percent(v)],
            period_return: ['Return (1 year)', v => this.percent(v)],
            name: ['Company', v => this.escape(v)],
            sector: ['Sector', v => this.escape(v)],
            industry: ['Industry', v => this.escape(v)],
            market_cap: ['Market cap', v => `$${(v / 1e9).toFixed(1)}B`],
            pe_ratio: ['P/E ratio', number],
            dividend_yield: ['Dividend yield', v => `${v.toFixed(2)}%`],
            beta: ['Beta', number]
        };
        const rows = Object.entries(results.figures).map(([key, value]) => {
            const [label, format] = labels[key] || [this.escape(key), v => this.escape(String(v))];
            return this.metric(label, value === null ? 'n/a' : format(value));
        }).join('');

        const resultsDiv = document.getElementById('market-results');
        resultsDiv.style.display = 'block';
        resultsDiv.innerHTML = `<h6>${results.symbol}, ${results.as_of}</h6>${rows}`;
    }

    async loadPortfolioData() {
        try {
            this.updatePortfolioDisplay(await this.request('/portfolio/status'));
        } catch (error) {
            console.error('Failed to load portfolio data:', error);
            this.showError('Failed to load portfolio data');
        }
    }

    updatePortfolioDisplay(data) {
        const overview = document.getElementById('portfolio-overview');
        const metrics = document.getElementById('performance-metrics');
        if (!data.source) {
            overview.innerHTML = '<p class="text-muted mb-0">No backtest yet. Run one on the Analysis tab.</p>';
            metrics.innerHTML = '';
            return;
        }
        const rows = data.positions.map(p => `
            <tr>
                <td><strong>${p.symbol}</strong></td>
                <td>${p.quantity.toFixed(4)}</td>
                <td>${this.money(p.value)}</td>
                <td class="${p.pnl >= 0 ? 'text-success' : 'text-danger'}">${this.money(p.pnl)}</td>
                <td>${(p.value / data.total_value * 100).toFixed(1)}%</td>
            </tr>`).join('');

        overview.innerHTML = `
            <p>Simulated holdings of the ${data.strategy_name} backtest on ${data.end_date}.</p>
            <div class="table-responsive">
                <table class="table table-sm">
                    <thead>
                        <tr><th>Symbol</th><th>Quantity</th><th>Value</th><th>Open P&amp;L</th><th>Weight</th></tr>
                    </thead>
                    <tbody>${rows || '<tr><td colspan="5">All cash</td></tr>'}</tbody>
                </table>
            </div>`;

        metrics.innerHTML =
            this.metric('Total Value', this.money(data.total_value)) +
            this.metric('Cash', this.money(data.cash)) +
            this.metric('Last Day P&amp;L', this.money(data.daily_pnl)) +
            this.metric('Total P&amp;L', this.money(data.total_pnl));
    }

    // K线图相关方法
    initCandlestickChart() {
        const container = document.getElementById('candlestick-chart');
        if (!container) return;
        
        // 清除现有图表
        container.innerHTML = '';
        
        // 创建TradingView Lightweight Charts
        this.candlestickChart = LightweightCharts.createChart(container, {
            width: container.clientWidth,
            height: 400,
            layout: {
                background: { color: this.dark ? '#2d2d2d' : '#ffffff' },
                textColor: this.dark ? '#cccccc' : '#333',
            },
            grid: {
                vertLines: {
                    color: this.dark ? '#404040' : '#f0f0f0',
                },
                horzLines: {
                    color: this.dark ? '#404040' : '#f0f0f0',
                },
            },
            crosshair: {
                mode: LightweightCharts.CrosshairMode.Normal,
            },
            rightPriceScale: {
                borderColor: '#cccccc',
            },
            timeScale: {
                borderColor: '#cccccc',
                timeVisible: true,
                secondsVisible: false,
            },
        });
        
        // 添加K线图系列
        this.candlestickSeries = this.candlestickChart.addCandlestickSeries({
            upColor: '#26a69a',
            downColor: '#ef5350',
            borderVisible: false,
            wickUpColor: '#26a69a',
            wickDownColor: '#ef5350',
        });
        
        // 添加移动平均线
        this.smaSeries = this.candlestickChart.addLineSeries({
            color: '#2196F3',
            lineWidth: 2,
            title: 'SMA 20',
        });
        
        this.emaSeries = this.candlestickChart.addLineSeries({
            color: '#FF9800',
            lineWidth: 2,
            title: 'EMA 20',
        });
        
        // 响应式调整
        window.addEventListener('resize', () => {
            this.candlestickChart.applyOptions({
                width: container.clientWidth,
            });
        });
    }

    async loadCandlestickChart() {
        const symbol = document.getElementById('symbol-input').value.trim() || 'AAPL';
        const timeframe = document.getElementById('timeframe-select').value;

        try {
            this.showLoading('Loading chart data...');
            const result = await this.request(`/market/data/${encodeURIComponent(symbol)}?period=${timeframe}`);
            // Times have no zone. Read them as UTC, so that the axis shows them unchanged.
            const bars = result.data.map(bar => ({ ...bar, time: Date.parse(`${bar.date}Z`) / 1000 }));
            this.candlestickSeries.setData(bars);
            this.addMovingAverages(bars);
            this.candlestickChart.timeScale().fitContent();
            this.updateChartInfo(bars, result);
            await this.updateIndicators(result.symbol);
        } catch (error) {
            console.error('Failed to load chart data:', error);
            this.showError(error.message);
        } finally {
            this.hideLoading();
        }
    }

    async updateIndicators(symbol) {
        const result = await this.request('/ai/analyze', { analysis_type: 'technical', symbol: symbol });
        const show = (id, value) => {
            document.getElementById(id).textContent = value === null ? 'n/a' : value.toFixed(2);
        };
        show('rsi-value', result.results.figures.rsi_14);
        show('macd-value', result.results.figures.macd);
    }

    addMovingAverages(data) {
        if (!this.smaSeries || !this.emaSeries) return;
        
        // 计算SMA 20
        const smaData = [];
        const period = 20;
        
        for (let i = period - 1; i < data.length; i++) {
            const sum = data.slice(i - period + 1, i + 1).reduce((acc, item) => acc + item.close, 0);
            const sma = sum / period;
            smaData.push({
                time: data[i].time,
                value: sma,
            });
        }
        
        // 计算EMA 20
        const emaData = [];
        const multiplier = 2 / (period + 1);
        let ema = data[0].close;
        
        for (let i = 0; i < data.length; i++) {
            ema = (data[i].close * multiplier) + (ema * (1 - multiplier));
            emaData.push({
                time: data[i].time,
                value: ema,
            });
        }
        
        // 更新移动平均线
        this.smaSeries.setData(smaData);
        this.emaSeries.setData(emaData);
    }

    updateChartInfo(bars, result) {
        const price = bars[bars.length - 1].close;
        const first = bars[0].open;
        const change = price - first;

        document.getElementById('current-symbol').textContent = `${result.symbol} (${result.source})`;
        document.getElementById('current-price').textContent = this.money(price);
        document.getElementById('price-change').textContent = `${change >= 0 ? '+' : ''}${this.money(change)} (${(change / first * 100).toFixed(2)}%) over the period shown`;
        document.getElementById('price-change').className = change >= 0 ? 'text-success' : 'text-danger';
        document.getElementById('current-volume').textContent = bars[bars.length - 1].volume.toLocaleString();
    }

    updateChartIndicators() {
        // 根据复选框状态显示/隐藏技术指标
        const showSMA = document.getElementById('show-sma').checked;
        const showEMA = document.getElementById('show-ema').checked;
        
        if (this.smaSeries) {
            this.smaSeries.applyOptions({
                visible: showSMA,
            });
        }
        
        if (this.emaSeries) {
            this.emaSeries.applyOptions({
                visible: showEMA,
            });
        }
    }

    // Utility methods
    showSuccess(message) {
        this.showNotification(message, 'success');
    }

    showError(message) {
        this.showNotification(message, 'danger');
    }

    showNotification(message, type) {
        const alertDiv = document.createElement('div');
        alertDiv.className = `alert alert-${type} alert-dismissible fade show position-fixed`;
        alertDiv.style.cssText = 'top: 20px; right: 20px; z-index: 9999; min-width: 300px;';
        
        alertDiv.innerHTML = `
            ${this.escape(message)}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        
        document.body.appendChild(alertDiv);
        
        // Auto-remove after 5 seconds
        setTimeout(() => {
            if (alertDiv.parentNode) {
                alertDiv.remove();
            }
        }, 5000);
    }

    showLoading(message) {
        document.getElementById('loading-text').textContent = message;
        document.getElementById('loading-overlay').style.display = 'flex';
    }

    hideLoading() {
        document.getElementById('loading-overlay').style.display = 'none';
    }
}

// Initialize the dashboard when the page loads
document.addEventListener('DOMContentLoaded', () => {
    window.dashboard = new TradingDashboard();
}); 