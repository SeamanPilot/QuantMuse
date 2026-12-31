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
        this.setupEventListeners();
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
            const response = await fetch(`${this.apiBaseUrl}/system/status`);
            const data = await response.json();
            
            this.updateDashboardMetrics(data);
            this.loadRecentActivity();
            this.loadRecentTrades();
            
        } catch (error) {
            console.error('Failed to load dashboard data:', error);
            this.showError('Failed to load dashboard data');
        }
    }

    updateDashboardMetrics(data) {
        // Update system status
        document.getElementById('system-status').textContent = data.status;
        document.getElementById('active-strategies').textContent = data.active_strategies;
        document.getElementById('total-trades').textContent = data.total_trades.toLocaleString();
    }

    loadRecentActivity() {
        // The server has no activity feed yet
        document.getElementById('recent-activity').innerHTML =
            '<p class="text-muted mb-0">No activity feed available yet.</p>';
    }

    async loadRecentTrades() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/trades/recent?limit=10`);
            const data = await response.json();
            
            const tradesTable = document.getElementById('recent-trades');
            tradesTable.innerHTML = '';
            
            data.trades.forEach(trade => {
                const row = this.createTradeRow(trade);
                tradesTable.appendChild(row);
            });
            
        } catch (error) {
            console.error('Failed to load recent trades:', error);
        }
    }

    createTradeRow(trade) {
        const row = document.createElement('tr');
        row.className = 'fade-in';
        
        const sideClass = trade.side === 'buy' ? 'text-success' : 'text-danger';
        const sideIcon = trade.side === 'buy' ? 'bx bx-up-arrow-alt' : 'bx bx-down-arrow-alt';
        
        row.innerHTML = `
            <td>${this.formatTime(trade.timestamp)}</td>
            <td><strong>${trade.symbol}</strong></td>
            <td><i class="${sideIcon} ${sideClass}"></i> ${trade.side.toUpperCase()}</td>
            <td>$${trade.price.toFixed(2)}</td>
            <td>${trade.status}</td>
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
                    label: 'Portfolio Value',
                    data: [],
                    borderColor: '#1f77b4',
                    backgroundColor: 'rgba(31, 119, 180, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.1
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    }
                },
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
        
        this.loadEquityData();
    }

    setupAllocationChart() {
        const ctx = document.getElementById('allocation-chart')?.getContext('2d');
        if (!ctx) return;
        
        this.charts.allocation = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: ['AAPL', 'GOOGL', 'MSFT', 'TSLA', 'AMZN', 'Cash'],
                datasets: [{
                    data: [12, 4, 16, 24, 16, 20],
                    backgroundColor: [
                        '#FF6384', '#36A2EB', '#FFCE56', 
                        '#4BC0C0', '#9966FF', '#FF9F40'
                    ],
                    borderWidth: 2,
                    borderColor: '#fff'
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

    async loadEquityData() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/market/data/AAPL`);
            const data = await response.json();
            
            if (this.charts.equity) {
                this.charts.equity.data.labels = data.data.map(d => d.date);
                this.charts.equity.data.datasets[0].data = data.data.map(d => d.price * 1000); // Scale for demo
                this.charts.equity.update();
            }
            
        } catch (error) {
            console.error('Failed to load equity data:', error);
        }
    }

    async loadStrategies() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/strategies`);
            const data = await response.json();
            
            const strategiesGrid = document.getElementById('strategies-list');
            strategiesGrid.innerHTML = '';
            
            data.strategies.forEach(strategy => {
                const card = this.createStrategyCard(strategy);
                strategiesGrid.appendChild(card);
            });
            
        } catch (error) {
            console.error('Failed to load strategies:', error);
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
        const backtestData = {
            strategy_config: {
                strategy_name: document.getElementById('backtest-strategy').value,
                symbols: [],
                start_date: document.getElementById('backtest-start').value,
                end_date: document.getElementById('backtest-end').value,
                initial_capital: parseFloat(document.getElementById('backtest-capital').value)
            },
            commission_rate: 0.001
        };
        
        try {
            this.showLoading('Running backtest...');
            
            const response = await fetch(`${this.apiBaseUrl}/backtest/run`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(backtestData)
            });
            
            const result = await response.json();
            
            if (result.status === 'success') {
                this.displayBacktestResults(result.results);
            } else {
                this.showError(result.detail || result.message || 'Request failed');
            }
            
        } catch (error) {
            console.error('Failed to run backtest:', error);
            this.showError('Failed to run backtest');
        } finally {
            this.hideLoading();
        }
    }

    displayBacktestResults(results) {
        const resultsDiv = document.getElementById('backtest-results');
        resultsDiv.style.display = 'block';
        
        resultsDiv.innerHTML = `
            <div class="row">
                <div class="col-md-6">
                    <h6>Performance Summary</h6>
                    <div class="metric">
                        <label>Total Return</label>
                        <span>${(results.total_return * 100).toFixed(2)}%</span>
                    </div>
                    <div class="metric">
                        <label>Sharpe Ratio</label>
                        <span>${results.sharpe_ratio.toFixed(2)}</span>
                    </div>
                    <div class="metric">
                        <label>Max Drawdown</label>
                        <span>${(results.max_drawdown * 100).toFixed(2)}%</span>
                    </div>
                    <div class="metric">
                        <label>Win Rate</label>
                        <span>${(results.win_rate * 100).toFixed(1)}%</span>
                    </div>
                </div>
                <div class="col-md-6">
                    <h6>Trade Summary</h6>
                    <div class="metric">
                        <label>Total Trades</label>
                        <span>${results.total_trades}</span>
                    </div>
                    <div class="metric">
                        <label>Strategy</label>
                        <span>${results.strategy_name}</span>
                    </div>
                </div>
            </div>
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
        const symbol = document.getElementById('market-symbol').value;
        const analysisType = document.getElementById('analysis-type').value;
        
        if (!symbol.trim()) {
            this.showError('Please enter a symbol');
            return;
        }
        
        try {
            this.showLoading('Analyzing market...');
            
            const response = await fetch(`${this.apiBaseUrl}/ai/analyze`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    text: `Analyze ${symbol} for ${analysisType} analysis`,
                    analysis_type: analysisType
                })
            });
            
            const result = await response.json();
            
            if (result.status === 'success') {
                if (analysisType === 'sentiment') {
                    this.displaySentimentResults(result.results, 'market-results');
                } else {
                    this.displayMarketResults(result.results, symbol);
                }
            } else {
                this.showError(result.detail || result.message || 'Request failed');
            }
            
        } catch (error) {
            console.error('Failed to analyze market:', error);
            this.showError('Failed to analyze market');
        } finally {
            this.hideLoading();
        }
    }

    displayMarketResults(results, symbol) {
        const resultsDiv = document.getElementById('market-results');
        resultsDiv.style.display = 'block';
        
        resultsDiv.innerHTML = `
            <div class="alert alert-info">
                <h6>${symbol} Analysis Results</h6>
                <div class="metric">
                    <label>Analysis</label>
                    <span>${results.analysis}</span>
                </div>
                <div class="metric">
                    <label>Confidence</label>
                    <span>${(results.confidence * 100).toFixed(1)}%</span>
                </div>
                <div class="metric">
                    <label>Recommendations</label>
                    <ul>
                        ${results.recommendations.map(rec => `<li>${rec}</li>`).join('')}
                    </ul>
                </div>
            </div>
        `;
    }

    async loadPortfolioData() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/portfolio/status`);
            const data = await response.json();
            
            this.updatePortfolioDisplay(data);
            
        } catch (error) {
            console.error('Failed to load portfolio data:', error);
        }
    }

    updatePortfolioDisplay(data) {
        const money = v => `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString()}`;
        const metric = (label, value) => `
            <div class="metric">
                <label>${label}</label>
                <span>${value}</span>
            </div>`;

        const rows = data.positions.map(p => `
            <tr>
                <td><strong>${p.symbol}</strong></td>
                <td>${p.quantity}</td>
                <td>${money(p.value)}</td>
                <td class="${p.pnl >= 0 ? 'text-success' : 'text-danger'}">${money(p.pnl)}</td>
                <td>${(p.value / data.total_value * 100).toFixed(1)}%</td>
            </tr>`).join('');

        document.getElementById('portfolio-overview').innerHTML = `
            <div class="table-responsive">
                <table class="table table-sm">
                    <thead>
                        <tr><th>Symbol</th><th>Quantity</th><th>Value</th><th>P&L</th><th>Weight</th></tr>
                    </thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>`;

        document.getElementById('performance-metrics').innerHTML =
            metric('Total Value', money(data.total_value)) +
            metric('Cash', money(data.cash)) +
            metric('Daily P&L', money(data.daily_pnl)) +
            metric('Total P&L', money(data.total_pnl));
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
                backgroundColor: '#ffffff',
                textColor: '#333',
            },
            grid: {
                vertLines: {
                    color: '#f0f0f0',
                },
                horzLines: {
                    color: '#f0f0f0',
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
        const symbol = document.getElementById('symbol-input').value || 'AAPL';
        const timeframe = document.getElementById('timeframe-select').value;
        
        try {
            this.showLoading('Loading chart data...');
            
            const response = await fetch(`${this.apiBaseUrl}/market/data/${symbol}?period=${timeframe}`);
            const data = await response.json();
            
            if (data.data && data.data.length > 0) {
                this.updateCandlestickChart(data.data, symbol);
                this.updateChartInfo(data.data, symbol);
            } else {
                this.showError('No data available for this symbol');
            }
            
        } catch (error) {
            console.error('Failed to load chart data:', error);
            this.showError('Failed to load chart data');
        } finally {
            this.hideLoading();
        }
    }

    updateCandlestickChart(data, symbol) {
        if (!this.candlestickSeries) return;
        
        // 转换数据格式
        const candlestickData = data.map(item => ({
            time: new Date(item.date).getTime() / 1000,
            open: item.price * 0.99, // 模拟OHLC数据
            high: item.price * 1.02,
            low: item.price * 0.98,
            close: item.price,
        }));
        
        // 更新K线图
        this.candlestickSeries.setData(candlestickData);
        
        // 计算并添加移动平均线
        this.addMovingAverages(candlestickData);
        
        // 更新图表标题
        document.getElementById('current-symbol').textContent = symbol;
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

    updateChartInfo(data, symbol) {
        const price = data[data.length - 1].price;
        const previous = data.length > 1 ? data[data.length - 2].price : price;
        const change = price - previous;

        document.getElementById('current-price').textContent = `$${price.toFixed(2)}`;
        document.getElementById('price-change').textContent = `${change >= 0 ? '+' : '-'}$${Math.abs(change).toFixed(2)} (${(change / previous * 100).toFixed(2)}%)`;
        document.getElementById('price-change').className = change >= 0 ? 'text-success' : 'text-danger';
        // The API returns no volume
        document.getElementById('current-volume').textContent = '-';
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
    formatTime(timestamp) {
        const date = new Date(timestamp);
        return date.toLocaleString();
    }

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
            ${message}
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