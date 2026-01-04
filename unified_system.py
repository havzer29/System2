import http.server
import socketserver
import json
import os
import sys
import io
import hashlib
import logging
import argparse
import textwrap
import math
import numpy as np
import pandas as pd
import subprocess
from threading import Thread
from pathlib import Path
from typing import Callable, Any
from urllib.parse import urlparse
from datetime import datetime
from market_data import get_data_status
from tickers import get_watchlist
from news_storage import fetch_articles
from news_impact_builder import build_impact_for_ticker
from signal_generator import run_ticker_inference, run_system_inference
from portfolio_performance import (
    portfolio_update_on_server_start,
    load_nav_history,
    load_positions_current,
    rebalance_portfolio,
    validate_portfolio_state,
    get_latest_price,
    build_positions_from_signals,
    save_positions_current,
    append_nav_row,
    mark_to_market,
    PORTFOLIO_DIR
)
from tickers import get_watchlist
from monitoring import load_monitoring_history, compute_drift_flags

# --- EMBEDDED WEB ASSETS ---

INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI/DC TRADING TERMINAL</title>
    <link rel="stylesheet" href="style.css">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
</head>
<body>
    <div class="terminal-container">
        <header>
            <div class="logo">ATOMIC <span class="orange">TERMINAL</span> // AI-DC </div>
            <div class="status">
                SYSTEM: <span class="green">ONLINE</span> | LATENCY: 12ms | <span id="clock"></span>
                SYSTEM: <span class="green">ONLINE</span> | LATENCY: 12ms | <span id="clock"></span>
                <button id="perf-button" class="action-btn" onclick="showRealPortfolioPerf()">PERFORMANCE</button>
                <button id="retrain-button" class="action-btn">RETRAIN MODELS</button>
                <span id="retrain-status" class="status-text"></span>
            </div>
        </header>

        <main>
            <!-- MAIN DASHBOARD -->
            <div id="main-dashboard" class="dashboard-view">
                <section class="market-overview">
                    <div class="panel-header">MARKET WATCH</div>
                    <div id="ticker-grid" class="grid-container">
                        <div class="loading">LOADING DATA...</div>
                    </div>
                </section>
                
                <!-- v2.2: LEADERBOARD -->
                <section class="leaderboard-panel">
                    <div class="panel-header">LEADERBOARD IA/DC</div>
                    <div id="leaderboard-container">
                        <table id="leaderboard-table">
                            <thead>
                                <tr>
                                    <th onclick="sortTable('ticker')">TICKER</th>
                                    <th onclick="sortTable('data')">DATA</th>
                                    <th onclick="sortTable('stage')">STAGE</th>
                                    <th onclick="sortTable('prob')">PROB UP</th>
                                    <th onclick="sortTable('sharpe')">SHARPE</th>
                                    <th onclick="sortTable('mdd')">MAX DD</th>
                                    <th onclick="sortTable('drift')">DRIFT</th>
                                </tr>
                            </thead>
                            <tbody id="leaderboard-body">
                                <!-- Rows injected by JS -->
                            </tbody>
                        </table>
                    </div>
                </section>

                <!-- PORTFOLIO SNAPSHOT -->
                <section class="portfolio-panel">
                    <div class="panel-header">PORTFOLIO SNAPSHOT</div>
                    <div id="portfolio-metrics" class="portfolio-metrics">Loading...</div>
                    <div id="portfolio-container" style="overflow-y: auto; max-height: 200px;">
                        <table id="portfolio-table" class="kpi-table">
                            <thead>
                                <tr>
                                    <th>TICKER</th>
                                    <th>SIGNAL</th>
                                    <th>WEIGHT</th>
                                    <th>CONF</th>
                                </tr>
                            </thead>
                            <tbody></tbody>
                        </table>
                    </div>
                </section>

                <section class="news-feed">
                    <div class="panel-header">LIVE NEWS WIRE</div>
                    <div id="news-list" class="news-list">
                    </div>
                </section>
            </div>

            <!-- COMPANY DETAIL VIEW -->
            <section class="company-detail hidden" id="company-detail">
                <div class="panel-header">
                    <span id="detail-ticker">TICKER</span> // COMPANY ANALYSIS
                    <button class="close-btn" onclick="closeDetail()">[← BACK TO MENU]</button>
                </div>
                <div class="detail-content">
                    <div class="detail-row">
                        <div class="detail-card">
                            <h3>SIGNAL</h3>
                            <div id="detail-signal" class="big-value">--</div>
                            <div id="detail-prob">Prob: --</div>
                            <div id="detail-conf">Conf: --</div>
                        </div>
                        <div class="detail-card">
                            <h3>PERFORMANCE (KPI)</h3>
                            <table class="kpi-table">
                                <tr><td>Sharpe:</td><td id="kpi-sharpe">--</td></tr>
                                <tr><td>Vol:</td><td id="kpi-vol">--</td></tr>
                                <tr><td>MaxDD:</td><td id="kpi-mdd">--</td></tr>
                            </table>
                        </div>
                        <div class="detail-card">
                            <h3>MODEL HEALTH <span id="model-health-badge" class="badge">--</span> <span id="model-stage-badge" class="badge"></span></h3>
                            <div id="model-metrics" class="small-text">--</div>
                            <div id="model-health-drift" class="small-text" style="display:none;"></div>
                            <div id="model-period" class="small-text">--</div>
                            <div id="model-health-info" class="small-text" style="color: #888; font-style: italic;"></div>
                            <div id="model-warnings" class="warning-text"></div>
                        </div>
                        <div class="detail-card">
                            <h3>DATA QUALITY <span id="data-quality-badge" class="badge">--</span></h3>
                            <div id="data-quality-status" class="small-text">Status: --</div>
                            <div id="data-quality-price" class="small-text">Last Price: --</div>
                            <div id="data-quality-news" class="small-text">Last News: --</div>
                            <div id="data-quality-warning" class="warning-text" style="display:none;"></div>
                        </div>
                    </div>
                    
                    <div class="detail-row">
                        <div class="detail-card wide">
                            <div class="chart-header">
                                <h3>PRICE HISTORY</h3>
                                <div class="time-range-controls">
                                    <button data-range="1w">1w</button>
                                    <button data-range="5w">5w</button>
                                    <button data-range="12w">12w</button>
                                    <button data-range="30w">30w</button>
                                    <button data-range="1y">1y</button>
                                    <button data-range="2y">2y</button>
                                </div>
                            </div>
                            <div id="price-chart-container" class="chart-placeholder">
                                <div id="price-history-text" class="scroll-text"></div>
                            </div>
                        </div>
                    </div>

                    <div class="detail-row">
                        <div class="detail-card wide">
                            <h3>LATEST NEWS & IMPACT</h3>
                            <div id="detail-news-list" class="news-list small-list"></div>
                            
                            <!-- v2.2: DRIVERS -->
                            <div class="drivers-box">
                                <h4>DRIVERS RÉCENTS</h4>
                                <div id="drivers-content" class="small-text">--</div>
            </section>

            <!-- PORTFOLIO PERF VIEW (Grid Layout) -->
            <section id="portfolio-perf-view" class="dashboard-view hidden">
                 <div class="panel-header">
                    PORTFOLIO PERFORMANCE (REAL MONEY)
                    <span id="pp-status-bar" class="pp-status-bar">DB: -- | Last Fill: -- | Last NAV: --</span>
                    <button class="action-btn" onclick="rebalancePortfolio()" style="margin-right: 10px; background-color: #d9534f; color: white;">[REBALANCE NOW]</button>
                    <button class="close-btn" onclick="closeDetail()">[← BACK TO DASHBOARD]</button>
                </div>

                <!-- LEFT COL: KPI -->
                <div class="pp-col-kpi">
                    <div class="detail-card">
                        <h3>NAV</h3>
                        <div id="pp-nav" class="big-value">--</div>
                    </div>
                    <div class="detail-card">
                        <h3>TOTAL RETURN</h3>
                        <div id="pp-perf" class="big-value">--</div>
                    </div>
                     <div class="detail-card">
                        <h3>METRICS</h3>
                        <table class="kpi-table">
                             <tr><td>Sharpe:</td><td id="pp-sharpe">--</td></tr>
                             <tr><td>Vol:</td><td id="pp-vol">--</td></tr>
                             <tr><td>MaxDD:</td><td id="pp-mdd">--</td></tr>
                        </table>
                    </div>
                     <div class="detail-card">
                        <h3>COSTS (CUM)</h3>
                        <div id="pp-costs" class="big-value" style="color: #ff6666;">--</div>
                    </div>
                    <div class="detail-card">
                        <h3>INFO</h3>
                        <div class="small-text">Valuation: Adj Close</div>
                        <div class="small-text">Exec: Next Open</div>
                    </div>
                </div>

                <!-- MIDDLE COL: NAV CHART -->
                <div class="pp-col-nav detail-card">
                    <h3>NAV HISTORY ($)</h3>
                    <div style="flex: 1; position: relative;">
                         <canvas id="navChart"></canvas>
                         <div id="nav-chart-msg" class="chart-placeholder" style="position:absolute;top:0;left:0;width:100%;height:100%;display:none;">No Data Yet</div>
                    </div>
                </div>

                <!-- RIGHT COL: DD CHART -->
                <div class="pp-col-dd detail-card">
                     <h3>DRAWDOWN (%)</h3>
                     <div style="flex: 1; position: relative;">
                        <canvas id="ddChart"></canvas>
                        <div id="dd-chart-msg" class="chart-placeholder" style="position:absolute;top:0;left:0;width:100%;height:100%;display:none;">No Data Yet</div>
                    </div>
                </div>

                <!-- BOTTOM ROW: TABLES -->
                <div class="pp-row-tables">
                    <!-- POSITIONS -->
                    <div class="pp-table-container">
                         <div class="chart-header" style="margin:5px; border:none;"><h3>POSITIONS (LATEST)</h3></div>
                         <div class="pp-table-scroll">
                             <table id="pp-positions-table" class="kpi-table" style="padding: 5px;">
                                 <thead><th>TICKER</th><th style="text-align:right;">QTY</th><th style="text-align:right;">VAL</th><th style="text-align:right;">ENTRY</th><th style="text-align:right;">LAST</th><th style="text-align:right;">PNL $</th><th style="text-align:right;">PNL %</th></thead>
                                 <tbody></tbody>
                             </table>
                         </div>
                    </div>
                    <!-- ORDERS -->
                     <div class="pp-table-container">
                         <div class="chart-header" style="margin:5px; border:none;"><h3>LATEST ORDERS</h3></div>
                         <div class="pp-table-scroll">
                             <table id="pp-orders-table" class="kpi-table" style="padding: 5px;">
                                 <thead><th>DATE</th><th>TICKER</th><th>SIDE</th><th style="text-align:right;">AMT</th><th style="text-align:right;">PX</th><th>STAT</th></thead>
                                 <tbody></tbody>
                             </table>
                         </div>
                    </div>
                </div>
            </section>

        <footer>
            <div class="command-line">
                <span class="prompt">></span> <input type="text" placeholder="ENTER COMMAND..." disabled>
            </div>
            <div class="">© 2025 ATOMIC SYSTEMS</div>
        </footer>
    </div>
    <script src="script.js"></script>
</body>
</html>"""

STYLE_CSS = """:root {
    --bg-color: #000000;
    --panel-bg: #121212;
    --text-primary: #ff9900;
    --text-secondary: #cccccc;
    --accent-blue: #00aaff;
    --accent-green: #00ff00;
    --accent-red: #ff0000;
    --border-color: #333333;
    --font-mono: 'Courier New', Courier, monospace;
}

body {
    background-color: var(--bg-color);
    color: var(--text-primary);
    font-family: var(--font-mono);
    margin: 0;
    padding: 0;
    height: 100vh;
    overflow: hidden;
}

.terminal-container {
    display: flex;
    flex-direction: column;
    height: 100%;
    padding: 10px;
    box-sizing: border-box;
}

header {
    display: flex;
    justify-content: space-between;
    border-bottom: 2px solid var(--text-primary);
    padding-bottom: 5px;
    margin-bottom: 10px;
    font-weight: bold;
    text-transform: uppercase;
}

.status {
    display: flex;
    align-items: center;
    gap: 10px;
}

.action-btn {
    background: #222;
    border: 1px solid var(--text-primary);
    color: var(--text-primary);
    font-family: var(--font-mono);
    font-size: 0.8em;
    cursor: pointer;
    padding: 2px 5px;
}

.action-btn:hover {
    background: var(--text-primary);
    color: black;
}

.action-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}

.status-text {
    font-size: 0.8em;
    color: var(--accent-blue);
}

.orange { color: var(--text-primary); }
.green { color: var(--accent-green); }
.red { color: var(--accent-red); }
.blue { color: var(--accent-blue); }

main {
    display: flex;
    flex: 1;
    gap: 10px;
    overflow: hidden;
    position: relative;
}

.dashboard-view {
    display: flex;
    flex: 1;
    gap: 10px;
    width: 100%;
}

.panel-header {
    background-color: var(--text-primary);
    color: var(--bg-color);
    padding: 2px 5px;
    font-weight: bold;
    margin-bottom: 5px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.market-overview {
    flex: 2;
    background-color: var(--panel-bg);
    border: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
}

.grid-container {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 10px;
    padding: 10px;
    overflow-y: auto;
}

.ticker-card {
    background-color: #000;
    border: 1px solid var(--border-color);
    padding: 10px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    cursor: pointer;
    transition: background-color 0.2s;
}

.ticker-card:hover {
    background-color: #1a1a1a;
    border-color: var(--text-primary);
}

.ticker-symbol {
    font-size: 1.5em;
    font-weight: bold;
    color: var(--accent-blue);
}

.ticker-signal {
    font-size: 1.2em;
    margin: 5px 0;
}

.ticker-weight {
    font-size: 0.9em;
    color: var(--text-secondary);
}

.news-feed {
    flex: 1;
    background-color: var(--panel-bg);
    border: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
}

.news-list {
    overflow-y: auto;
    padding: 10px;
}

.news-item {
    margin-bottom: 10px;
    border-bottom: 1px solid #333;
    padding-bottom: 5px;
}

.news-time {
    color: var(--accent-blue);
    font-size: 0.8em;
}

.news-title {
    color: var(--text-secondary);
    font-weight: bold;
}

.news-sentiment {
    font-size: 0.8em;
    text-transform: uppercase;
}

/* Company Detail Panel */
.company-detail {
    flex: 1;
    background-color: var(--panel-bg);
    border: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
    width: 100%;
}

.hidden {
    display: none !important;
}

.close-btn {
    background: var(--bg-color);
    border: 1px solid var(--bg-color);
    color: var(--text-primary);
    font-family: var(--font-mono);
    cursor: pointer;
    font-weight: bold;
    padding: 2px 5px;
}

.close-btn:hover {
    background: var(--text-primary);
    color: var(--bg-color);
}

.detail-content {
    padding: 10px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
}

.detail-row {
    display: flex;
    gap: 10px;
}

.detail-card {
    flex: 1;
    background: #000;
    border: 1px solid #333;
    padding: 10px;
}

.detail-card.wide {
    flex: 2;
}

.detail-card h3 {
    margin: 0 0 10px 0;
    font-size: 0.9em;
    color: var(--text-secondary);
    border-bottom: 1px solid #333;
    padding-bottom: 5px;
}

.big-value {
    font-size: 2em;
    font-weight: bold;
}

.kpi-table {
    width: 100%;
    font-size: 0.9em;
}

.kpi-table td {
    padding: 2px 0;
}

.small-text {
    font-size: 0.8em;
    color: #888;
    margin-bottom: 5px;
}

.warning-text {
    font-size: 0.8em;
    color: var(--accent-red);
    margin-top: 5px;
}

.badge {
    font-size: 0.8em;
    padding: 1px 4px;
    border-radius: 2px;
    margin-left: 5px;
}
.badge-ok { background: var(--accent-green); color: black; }
.badge-warning { background: var(--accent-red); color: white; }
.badge-early { background: var(--text-primary); color: black; }
.badge-mature { background: var(--accent-green); color: black; }
.badge-status-OK { background: var(--accent-green); color: black; }
.badge-status-PARTIAL { background: orange; color: black; }
.badge-status-STALE { background: var(--accent-red); color: white; }

.small-list {
    max-height: 150px;
    overflow-y: auto;
}

.chart-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid #333;
    padding-bottom: 5px;
    margin-bottom: 10px;
}

.chart-header h3 {
    border: none;
    margin: 0;
    padding: 0;
}

.time-range-controls button {
    background: #222;
    border: 1px solid #444;
    color: #888;
    font-family: var(--font-mono);
    font-size: 0.8em;
    cursor: pointer;
    margin-left: 2px;
}

.time-range-controls button:hover, .time-range-controls button.active {
    background: var(--text-primary);
    color: black;
    border-color: var(--text-primary);
}

.chart-placeholder {
    height: 150px;
    background: #050505;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #333;
    font-size: 0.8em;
    overflow: hidden;
}

.scroll-text {
    white-space: pre-wrap;
    font-size: 0.7em;
    padding: 5px;
    color: var(--accent-blue);
}

/* PORTFOLIO PERF GRID LAYOUT */
#portfolio-perf-view {
    display: grid;
    grid-template-columns: 240px 1fr 1fr;
    grid-template-rows: 40px auto 1fr; /* Header, Charts, Tables */
    gap: 15px;
    height: 100%;
    padding: 10px;
    box-sizing: border-box;
    overflow: hidden;
}

#portfolio-perf-view .panel-header {
    grid-column: 1 / -1;
    grid-row: 1;
    margin-bottom: 0;
}

.pp-col-kpi {
    grid-column: 1;
    grid-row: 2 / -1;
    display: flex;
    flex-direction: column;
    gap: 10px;
    overflow-y: auto;
}

.pp-col-nav {
    grid-column: 2;
    grid-row: 2;
    min-height: 300px;
    display: flex;
    flex-direction: column;
}

.pp-col-dd {
    grid-column: 3;
    grid-row: 2;
    min-height: 300px;
    display: flex;
    flex-direction: column;
}

.pp-row-tables {
    grid-column: 2 / -1;
    grid-row: 3;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 15px;
    overflow: hidden;
}

.pp-table-container {
    display: flex;
    flex-direction: column;
    height: 100%;
    overflow: hidden;
    background: #000;
    border: 1px solid #333;
}

.pp-table-scroll {
    flex: 1;
    overflow-y: auto;
}

.pp-status-bar {
    font-size: 0.8em; 
    color: #666; 
    margin-left: 20px;
    font-weight: normal;
}
}

.signal-explanation {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid #333;
    font-size: 0.9em;
    color: var(--text-secondary);
}

footer {
    margin-top: 10px;
    border-top: 1px solid var(--border-color);
    padding-top: 5px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.command-line {
    flex: 1;
    display: flex;
    align-items: center;
}

.prompt {
    margin-right: 5px;
    color: var(--accent-green);
}

input {
    background: transparent;
    border: none;
    color: var(--text-primary);
    font-family: var(--font-mono);
    width: 100%;
    outline: none;
}

/* v2.2: Leaderboard & Drivers */
.leaderboard-panel {
    flex: 1;
    background-color: var(--panel-bg);
    border: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

#leaderboard-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.8em;
}

#leaderboard-table th, #leaderboard-table td {
    text-align: left;
    padding: 5px;
    border-bottom: 1px solid #333;
}

#leaderboard-table th {
    color: var(--text-secondary);
    cursor: pointer;
}

#leaderboard-table th:hover {
    color: var(--text-primary);
}

#leaderboard-table tr:hover {
    background-color: #1a1a1a;
    cursor: pointer;
}

.drivers-box {
    margin-top: 10px;
    padding: 5px;
    border: 1px solid #333;
    background: #0a0a0a;
}

.drivers-box h4 {
    margin: 0 0 5px 0;
    font-size: 0.8em;
    color: var(--accent-blue);
}

/* Clickable news title styles */
.news-title {
    text-decoration: none;
    transition: color 0.2s;
}

a.news-title:hover {
    color: var(--accent-blue) !important;
    text-decoration: underline;
}

/* Impact label badges */
.impact-positive { color: var(--accent-green); }
.impact-negative { color: var(--accent-red); }
.impact-neutral { color: var(--text-secondary); }

/* Portfolio Panel */
.portfolio-panel {
    flex: 1;
    background-color: var(--panel-bg);
    border: 1px solid var(--border-color);
    display: flex;
    flex-direction: column;
    max-height: 280px;
    overflow: hidden;
}

.portfolio-metrics {
    padding: 10px;
    font-size: 0.9em;
    color: var(--text-secondary);
    border-bottom: 1px solid #333;
}

#portfolio-table {
    width: 100%;
    font-size: 0.8em;
    border-collapse: collapse;
}

#portfolio-table th, #portfolio-table td {
    text-align: left;
    padding: 4px 8px;
    border-bottom: 1px solid #222;
}

#portfolio-table th {
    color: var(--text-secondary);
    background: #0a0a0a;
}

#portfolio-table tr:hover {
    background-color: #1a1a1a;
}"""

SCRIPT_JS = """let currentCompanyData = null;
let currentRange = '1y';
const MIN_VALID_SAMPLES_FOR_METRICS = 30;

function updateClock() {
    const now = new Date();
    document.getElementById('clock').innerText = now.toISOString().replace('T', ' ').substring(0, 19);
}
setInterval(updateClock, 1000);
updateClock();

async function fetchInference() {
    try {
        // UNIFICATION: Use /api/leaderboard to ensure consistency with table
        const response = await fetch('/api/leaderboard');
        const data = await response.json();
        renderGrid(data);
    } catch (error) {
        console.error('Error fetching inference (grid):', error);
    }
}

async function fetchNews() {
    try {
        const response = await fetch('/api/news');
        const data = await response.json();
        renderNews(data);
    } catch (error) {
        console.error('Error fetching news:', error);
    }
}

function renderGrid(data) {
    const grid = document.getElementById('ticker-grid');
    grid.innerHTML = '';
    
    if (data.length === 0) {
        grid.innerHTML = '<div class="loading">NO DATA AVAILABLE</div>';
        return;
    }

    data.forEach(item => {
        const card = document.createElement('div');
        card.className = 'ticker-card';
        card.onclick = () => showCompanyDetail(item.ticker);
        
        let signalClass = 'white';
        if (item.signal === 'LONG') signalClass = 'green';
        if (item.signal === 'SHORT') signalClass = 'red';
        
        card.innerHTML = `
            <div class="ticker-symbol">
                ${item.ticker} 
                <span class="badge badge-status-${item.data_status}" style="font-size:0.4em; vertical-align:middle;">${item.data_status || ''}</span>
            </div>
            <div class="ticker-signal ${signalClass}">${item.signal}</div>
            <div class="ticker-weight">WT: ${safeMetric(item.weight * 100, 1)}%</div>
            <div class="ticker-weight">CONF: ${safeMetric(item.confidence * 100, 0)}%</div>
        `;
        grid.appendChild(card);
    });
}

function renderNews(data) {
    const list = document.getElementById('news-list');
    list.innerHTML = '';
    
    data.forEach(item => {
        const div = document.createElement('div');
        div.className = 'news-item';
        
        let sentimentClass = 'white';
        if (item.impact_label === 'positive') sentimentClass = 'green';
        if (item.impact_label === 'negative') sentimentClass = 'red';
        
        // Format impact score
        const impScore = item.impact_score != null ? item.impact_score.toFixed(2) : '0.00';
        const impLabel = (item.impact_label || 'neutral').toUpperCase();
        
        // Create elements
        const headerDiv = document.createElement('div');
        headerDiv.className = 'news-time';
        headerDiv.innerText = `${item.published ? item.published.substring(0, 16) : 'N/A'} [${item.ticker}]`;
        
        const titleEl = item.url 
            ? document.createElement('a')
            : document.createElement('div');
        titleEl.className = 'news-title';
        titleEl.textContent = item.title || '(no title)';
        
        if (item.url) {
            titleEl.href = item.url;
            titleEl.target = '_blank';
            titleEl.rel = 'noopener noreferrer';
            titleEl.style.cursor = 'pointer';
        }
        
        const impactDiv = document.createElement('div');
        impactDiv.className = `news-sentiment ${sentimentClass}`;
        impactDiv.innerText = `IMP: ${impScore} (${impLabel})`;
        
        div.appendChild(headerDiv);
        div.appendChild(titleEl);
        div.appendChild(impactDiv);
        list.appendChild(div);
    });
}

function safeMetric(value, decimals = 2) {
    if (value === null || value === undefined || isNaN(value)) return 'N/A';
    return typeof value === 'number' ? value.toFixed(decimals) : value;
}

function filterByRange(data, rangeKey) {
    if (!data) return [];
    const now = new Date();
    let cutoff = null;

    switch (rangeKey) {
        case "1w":
            cutoff = new Date(now);
            cutoff.setDate(now.getDate() - 7);
            break;
        case "5w":
            cutoff = new Date(now);
            cutoff.setDate(now.getDate() - 35);
            break;
        case "12w":
            cutoff = new Date(now);
            cutoff.setDate(now.getDate() - 84);
            break;
        case "30w":
            cutoff = new Date(now);
            cutoff.setDate(now.getDate() - 210);
            break;
        case "1y":
            cutoff = new Date(now);
            cutoff.setFullYear(now.getFullYear() - 1);
            break;
        case "2y":
            cutoff = new Date(now);
            cutoff.setFullYear(now.getFullYear() - 2);
            break;
        default:
            return data;
    }

    return data.filter(d => {
        const dt = new Date(d.date);
        return dt >= cutoff;
    });
}

function updateCharts(company, rangeKey) {
    currentRange = rangeKey;
    
    // Update active button
    document.querySelectorAll('.time-range-controls button').forEach(btn => {
        if (btn.getAttribute('data-range') === rangeKey) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    const filteredPrice = filterByRange(company.price.history, rangeKey);
    
    // For now, just text update
    const priceDiv = document.getElementById('price-history-text');
    if (filteredPrice && filteredPrice.length > 0) {
        priceDiv.innerText = filteredPrice.map(p => `${p.date}: ${p.close.toFixed(2)}`).join('\\n');
    } else {
        priceDiv.innerText = 'No price data for this period.';
    }
}

async function showCompanyDetail(ticker) {
    try {
        const response = await fetch(`/api/company/${encodeURIComponent(ticker)}`);
        const data = await response.json();
        currentCompanyData = data;
        
        document.getElementById('main-dashboard').classList.add('hidden');
        document.getElementById('company-detail').classList.remove('hidden');
        
        document.getElementById('detail-ticker').innerText = ticker;
        
        // Signal
        const sigEl = document.getElementById('detail-signal');
        const sig = data.basic.signal;
        let sigClass = 'white';
        if (sig === 'LONG') sigClass = 'green';
        else if (sig === 'SHORT') sigClass = 'red';
        
        sigEl.innerText = sig;
        sigEl.className = 'big-value ' + sigClass;
        
        document.getElementById('detail-prob').innerText = `Prob: ${(data.basic.probability_up * 100).toFixed(1)}%`;
        
        // Clear previous calibration info if any
        const parent = document.getElementById('detail-prob').parentElement;
        const oldInfo = parent.querySelector('.calibration-info');
        if (oldInfo) oldInfo.remove();

        // Show raw prob, calibration method, and delta if available
        if (data.basic.probability_up_raw !== null && data.basic.probability_up_raw !== undefined) {
            const rawProb = data.basic.probability_up_raw;
            const calibProb = data.basic.probability_up;
            const deltaProb = ((calibProb - rawProb) * 100);
            const deltaStr = deltaProb >= 0 ? `+${deltaProb.toFixed(1)}` : deltaProb.toFixed(1);
            
            const calibInfo = document.createElement('div');
            calibInfo.className = 'small-text calibration-info';
            calibInfo.style.color = '#888';
            calibInfo.style.marginTop = '5px';
            
            let calibMethodText = '';
            if (data.basic.calibration_method && data.basic.calibration_method !== 'none') {
                calibMethodText = ` | Calibration: ${data.basic.calibration_method}`;
            }
            
            calibInfo.innerHTML = `Raw: ${(rawProb * 100).toFixed(1)}% → Calibrated: ${(calibProb * 100).toFixed(1)}% (Δ${deltaStr}%)${calibMethodText}`;
            parent.appendChild(calibInfo);
        } else if (data.basic.calibration_method && data.basic.calibration_method !== 'none') {
            // Show calibration method even if raw prob not available
            const calibInfo = document.createElement('div');
            calibInfo.className = 'small-text calibration-info';
            calibInfo.style.color = '#888';
            calibInfo.style.marginTop = '5px';
            calibInfo.innerText = `Calibration: ${data.basic.calibration_method}`;
            parent.appendChild(calibInfo);
        }

        
        // KPI
        if (data.performance && data.performance.kpi) {
            document.getElementById('kpi-sharpe').innerText = safeMetric(data.performance.kpi.sharpe);
            document.getElementById('kpi-vol').innerText = safeMetric(data.performance.kpi.vol_annualized * 100, 1) + '%';
            document.getElementById('kpi-mdd').innerText = safeMetric(data.performance.kpi.max_drawdown * 100, 1) + '%';
        }
        
        // Model Health
        const health = data.health;
        const metrics = health.metrics;
        const samples = health.samples;
        const stage = health.stage;
        
        // Data Status Warning
        const warningDiv = document.getElementById('model-warnings');
        warningDiv.innerHTML = ''; // Clear previous
        
        if (health.data_status && health.data_status !== 'OK') {
            const dDiv = document.createElement('div');
            dDiv.style.color = 'red';
            dDiv.style.fontWeight = 'bold';
            dDiv.innerText = `DATA STATUS: ${health.data_status}`;
            warningDiv.appendChild(dDiv);
        }

        
        // Badge
        const badge = document.getElementById('model-health-badge');
        if (health.warnings && health.warnings.length > 0) {
            badge.textContent = "WARNING";
            badge.className = "badge badge-warning";
        } else {
            badge.textContent = "OK";
            badge.className = "badge badge-ok";
        }

        // Stage Badge
        const stageBadge = document.getElementById('model-stage-badge');
        if (stage === "early") {
            stageBadge.textContent = "Early data";
            stageBadge.className = "badge badge-early";
        } else if (stage === "mature") {
            stageBadge.textContent = "Mature";
            stageBadge.className = "badge badge-mature";
        } else {
            stageBadge.textContent = "";
            stageBadge.className = "";
        }
        
        // Metrics & Info
        const infoEl = document.getElementById('model-health-info');
        const metricsEl = document.getElementById('model-metrics');
        
        if (stage === "early" || (samples && samples.n_valid < MIN_VALID_SAMPLES_FOR_METRICS)) {
            metricsEl.innerText = `Brier: N/A | AUC: N/A`;
            infoEl.innerText = `Métriques de validation non affichées (n_valid = ${samples ? samples.n_valid : "?"}, seuil = ${MIN_VALID_SAMPLES_FOR_METRICS}).`;
        } else {
            const brierText = safeMetric(metrics.brier, 3);
            const aucText = safeMetric(metrics.auc, 3);
            metricsEl.innerText = `Brier: ${brierText} | AUC: ${aucText}`;
            infoEl.innerText = '';
        }
        
        // Drift
        const bc = metrics.brier_change;
        const ac = metrics.auc_change;
        let driftTextParts = [];
        if (bc && bc.from != null && bc.to != null) {
            driftTextParts.push(`Brier: ${safeMetric(bc.from, 3)} -> ${safeMetric(bc.to, 3)}`);
        }
        if (ac && ac.from != null && ac.to != null) {
            driftTextParts.push(`AUC: ${safeMetric(ac.from, 3)} -> ${safeMetric(ac.to, 3)}`);
        }
        const driftContainer = document.getElementById('model-health-drift');
        if (driftTextParts.length === 0) {
            driftContainer.style.display = 'none';
            driftContainer.textContent = '';
        } else {
            driftContainer.style.display = 'block';
            driftContainer.textContent = driftTextParts.join(' | ');
        }
        
        // Period
        if (data.model.training_period) {
             document.getElementById('model-period').innerText = `${data.model.training_period.start_date || '?'} -> ${data.model.training_period.end_date || '?'}`;
        }
        
        // Warnings
        const warnDiv = document.getElementById('model-warnings');
        if (health.warnings && health.warnings.length > 0) {
            warnDiv.innerHTML = health.warnings.join('<br>');
        } else {
            warnDiv.innerHTML = '';
        }
        
        // Data Quality Section
        const dataQualityBadge = document.getElementById('data-quality-badge');
        const dataQualityStatus = document.getElementById('data-quality-status');
        const dataQualityPrice = document.getElementById('data-quality-price');
        const dataQualityNews = document.getElementById('data-quality-news');
        const dataQualityWarning = document.getElementById('data-quality-warning');
        
        if (health.data_status) {
            // Badge
            dataQualityBadge.textContent = health.data_status;
            if (health.data_status === 'OK') {
                dataQualityBadge.className = 'badge badge-status-OK';
            } else if (health.data_status === 'PARTIAL') {
                dataQualityBadge.className = 'badge badge-status-PARTIAL';
            } else {
                dataQualityBadge.className = 'badge badge-status-STALE';
            }
            
            // Details
            dataQualityStatus.innerText = `Status: ${health.data_status}`;
            dataQualityPrice.innerText = `Last Price: ${health.last_price_date || 'N/A'}`;
            dataQualityNews.innerText = `Last News: ${health.last_news_date || 'N/A'}`;
            
            // Warning for STALE data
            if (health.data_status === 'STALE') {
                dataQualityWarning.style.display = 'block';
                dataQualityWarning.innerText = 'Attention : données potentiellement obsolètes pour ce titre.';
            } else {
                dataQualityWarning.style.display = 'none';
            }
        }
        
        // Initialize Charts
        updateCharts(currentCompanyData, '1y');
        
        // News in company detail
        const newsList = document.getElementById('detail-news-list');
        newsList.innerHTML = '';
        if (data.news && data.news.recent) {
            data.news.recent.forEach(n => {
                const div = document.createElement('div');
                div.className = 'news-item';
                
                let sClass = 'white';
                if (n.sentiment === 'positive') sClass = 'green';
                if (n.sentiment === 'negative') sClass = 'red';
                
                const impScore = n.impact_score != null ? n.impact_score.toFixed(2) : '0.00';
                const dateStr = n.date ? n.date.substring(0, 10) : 'N/A';
                
                // Create elements for clickable title
                const scoreSpan = document.createElement('span');
                scoreSpan.className = sClass;
                scoreSpan.innerText = `[${impScore}] `;
                
                const dateSpan = document.createElement('span');
                dateSpan.innerText = `${dateStr}: `;
                
                const titleEl = n.url ? document.createElement('a') : document.createElement('span');
                titleEl.textContent = n.title || '(no title)';
                
                if (n.url) {
                    titleEl.href = n.url;
                    titleEl.target = '_blank';
                    titleEl.rel = 'noopener noreferrer';
                    titleEl.style.cursor = 'pointer';
                    titleEl.style.color = 'inherit';
                }
                
                div.appendChild(scoreSpan);
                div.appendChild(dateSpan);
                div.appendChild(titleEl);
                newsList.appendChild(div);
            });
            
            const explEl = document.getElementById('signal-explanation');
            if (explEl) {
                explEl.innerText = data.news.signal_explanation || 'No explanation available.';
            }
        }
        
        // Drivers (v2.2)
        const driversDiv = document.getElementById('drivers-content');
        if (data.drivers) {
            const impact = data.drivers.features_summary.impact_score.toFixed(2);
            const vol = (data.drivers.features_summary.vol_20d * 100).toFixed(1);
            const ret = (data.drivers.features_summary.recent_return_5d * 100).toFixed(1);
            
            let html = `<div style="display:flex; gap:10px;">`;
            html += `<div><strong>Impact Score:</strong> ${impact}</div>`;
            html += `<div><strong>Vol 20d:</strong> ${vol} pct</div>`;
            html += `<div><strong>Ret 5d:</strong> ${ret} pct</div>`;
            html += `</div>`;
            
            if (data.drivers.top_news && data.drivers.top_news.length > 0) {
                html += `<div style="margin-top:5px;"><strong>Top News:</strong><br>`;
                data.drivers.top_news.forEach(n => {
                    html += `- ${n.headline} (${n.source})<br>`;
                });
                html += `</div>`;
            }
            driversDiv.innerHTML = html;
        } else {
            driversDiv.innerText = "N/A";
        }
        
    } catch (error) {
        console.error('Error fetching details:', error);
    }
}

function closeDetail() {
    document.getElementById('company-detail').classList.add('hidden');
    document.getElementById('main-dashboard').classList.remove('hidden');
    currentCompanyData = null;
}

// Retrain Button Logic
const retrainButton = document.getElementById("retrain-button");
const retrainStatus = document.getElementById("retrain-status");

if (retrainButton) {
  retrainButton.addEventListener("click", () => {
    retrainButton.disabled = true;
    retrainStatus.textContent = "Retraining started...";

    fetch("/api/retrain", {
      method: "POST",
    })
      .then((resp) => resp.json())
      .then((data) => {
        if (data.status === "started") {
          retrainStatus.textContent = "Retraining pipeline launched.";
        } else {
          retrainStatus.textContent = "Unexpected response from server.";
        }
      })
      .catch((err) => {
        console.error("Retrain error:", err);
        retrainStatus.textContent = "Error launching retrain.";
      })
      .finally(() => {
        setTimeout(() => {
          retrainButton.disabled = false;
          retrainStatus.textContent = "";
        }, 5000);
      });
  });
}

// Event listeners for time range buttons
document.querySelectorAll('.time-range-controls button').forEach(btn => {
    btn.addEventListener('click', () => {
        if (currentCompanyData) {
            updateCharts(currentCompanyData, range);
        }
    });
});

async function fetchLeaderboard() {
    try {
        const response = await fetch('/api/leaderboard');
        const data = await response.json();
        renderLeaderboard(data);
    } catch (error) {
        console.error('Error fetching leaderboard:', error);
    }
}

function renderLeaderboard(data) {
    const tbody = document.getElementById('leaderboard-body');
    tbody.innerHTML = '';
    
    data.forEach(item => {
        const tr = document.createElement('tr');
        tr.onclick = () => showCompanyDetail(item.ticker);
        
        // Data Status Badge
        let dataHtml = item.data_status || 'N/A';
        if (item.data_status === 'OK') dataHtml = '<span class="badge badge-status-OK">OK</span>';
        else if (item.data_status === 'PARTIAL') dataHtml = '<span class="badge badge-status-PARTIAL">PARTIAL</span>';
        else if (item.data_status === 'STALE') dataHtml = '<span class="badge badge-status-STALE">STALE</span>';
        
        // Stage Badge
        let stageHtml = item.stage || 'N/A';
        if (item.stage === 'mature') stageHtml = '<span class="badge badge-mature">MATURE</span>';
        if (item.stage === 'early') stageHtml = '<span class="badge badge-early">EARLY</span>';
        
        // Prob
        let probText = 'N/A';
        if (item.prob_up !== null && item.prob_up !== undefined) {
            probText = (item.prob_up * 100).toFixed(1) + '%';
        }
        
        // Drift
        let driftHtml = item.drift || 'none';
        if (driftHtml === 'warning') driftHtml = '<span class="red">WARNING</span>';
        
        tr.innerHTML = `
            <td><span class="ticker-symbol" style="font-size:1em;">${item.ticker}</span></td>
            <td>${dataHtml}</td>
            <td>${stageHtml}</td>
            <td>${probText}</td>
            <td>${safeMetric(item.sharpe)}</td>
            <td>${safeMetric(item.max_drawdown * 100, 1)}%</td>
            <td>${driftHtml}</td>
        `;
        tbody.appendChild(tr);
    });
}

let sortDirection = 1;
let lastSortCol = null;

function sortTable(col) {
    const table = document.getElementById('leaderboard-table');
    const tbody = document.getElementById('leaderboard-body');
    const rows = Array.from(tbody.querySelectorAll('tr'));
    
    // Toggle direction if same column, else reset to ascending
    if (lastSortCol === col) {
        sortDirection *= -1;
    } else {
        sortDirection = 1;
        lastSortCol = col;
    }
    
    rows.sort((a, b) => {
        let valA, valB;
        
        // Helper to extract text or data
        const getText = (row, index) => row.children[index].innerText.trim();
        
        // Column indices: 0=ticker, 1=data, 2=stage, 3=prob, 4=sharpe, 5=mdd, 6=drift
        switch(col) {
            case 'ticker':
                valA = getText(a, 0);
                valB = getText(b, 0);
                return valA.localeCompare(valB) * sortDirection;
            case 'data':
                valA = getText(a, 1);
                valB = getText(b, 1);
                // Custom sort order: OK < PARTIAL < STALE
                const dataOrder = {'OK': 0, 'PARTIAL': 1, 'STALE': 2, 'N/A': 3};
                return ((dataOrder[valA] ?? 3) - (dataOrder[valB] ?? 3)) * sortDirection;
            case 'stage':
                valA = getText(a, 2);
                valB = getText(b, 2);
                return valA.localeCompare(valB) * sortDirection;
            case 'prob':
                valA = parseFloat(getText(a, 3).replace('%', '')) || -1;
                valB = parseFloat(getText(b, 3).replace('%', '')) || -1;
                return (valA - valB) * sortDirection;
            case 'sharpe':
                valA = parseFloat(getText(a, 4)) || -999;
                valB = parseFloat(getText(b, 4)) || -999;
                return (valA - valB) * sortDirection;
            case 'mdd':
                valA = parseFloat(getText(a, 5).replace('%', '')) || 999;
                valB = parseFloat(getText(b, 5).replace('%', '')) || 999;
                return (valA - valB) * sortDirection;
            case 'drift':
                valA = getText(a, 6);
                valB = getText(b, 6);
                return valA.localeCompare(valB) * sortDirection;
            default:
                return 0;
        }
    });
    
    tbody.innerHTML = '';
    rows.forEach(row => tbody.appendChild(row));
}

async function loadPortfolio() {
    try {
        const resp = await fetch('/api/portfolio');
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        
        const mDiv = document.getElementById('portfolio-metrics');
        if (data.error) {
            mDiv.innerText = 'No portfolio snapshot available.';
            return;
        }

        // Safely format numbers
        const grossPct = data.gross_exposure != null ? (data.gross_exposure * 100).toFixed(1) : 'N/A';
        const netPct = data.net_exposure != null ? (data.net_exposure * 100).toFixed(1) : 'N/A';
        const maxPct = data.max_abs_weight != null ? (data.max_abs_weight * 100).toFixed(1) : 'N/A';
        const actPos = data.active_positions != null ? data.active_positions : 'N/A';
        
        mDiv.innerHTML = `
            <strong>Gross:</strong> ${grossPct}% | 
            <strong>Net:</strong> ${netPct}% | 
            <strong>Active:</strong> ${actPos} | 
            <strong>Max Wt:</strong> ${maxPct}%
        `;

        const tbody = document.querySelector('#portfolio-table tbody');
        tbody.innerHTML = '';
        const tmap = data.tickers || {};
        
        // Sort by absolute weight descending
        const sorted = Object.keys(tmap).sort((a, b) => {
            const wa = Math.abs(tmap[a]?.weight || 0);
            const wb = Math.abs(tmap[b]?.weight || 0);
            return wb - wa;
        });
        
        sorted.forEach(t => {
            const info = tmap[t] || {};
            if (info.error) return; // Skip tickers with errors
            
            const tr = document.createElement('tr');
            
            let signalClass = '';
            if (info.signal === 'LONG') signalClass = 'green';
            else if (info.signal === 'SHORT') signalClass = 'red';
            
            tr.innerHTML = `
                <td>${t}</td>
                <td class="${signalClass}">${info.signal || 'N/A'}</td>
                <td>${info.weight != null ? (info.weight * 100).toFixed(1) + '%' : 'N/A'}</td>
                <td>${info.confidence != null ? (info.confidence * 100).toFixed(0) + '%' : 'N/A'}</td>
            `;
            tbody.appendChild(tr);
        });
    } catch (e) {
        console.error('Error loading portfolio', e);
        document.getElementById('portfolio-metrics').innerText = 'Error loading portfolio.';
    }
}

fetchInference();
fetchNews();
fetchLeaderboard();
loadPortfolio();
setInterval(fetchInference, 30000);
setInterval(fetchNews, 60000);
setInterval(fetchLeaderboard, 60000);
setInterval(fetchLeaderboard, 60000);
// setInterval(loadPortfolio, 60000); // Deprecated legacy portfolio load.

// P1.0: Performance UI Logic
function showRealPortfolioPerf() {
    document.getElementById('main-dashboard').classList.add('hidden');
    document.getElementById('company-detail').classList.add('hidden');
    document.getElementById('portfolio-perf-view').classList.remove('hidden');
    loadRealPortfolioPerf();
}

async function loadRealPortfolioPerf() {
    try {
        const [sumRes, navRes, posRes] = await Promise.all([
             fetch('/api/performance/summary'),
             fetch('/api/performance/nav'),
             fetch('/api/performance/positions')
        ]);
        
        const summary = await sumRes.json();
        const navData = await navRes.json();
        const posData = await posRes.json();
        
        // Render Summary
        document.getElementById('pp-nav').innerText = '$' + safeMetric(summary.nav_current, 0);
        document.getElementById('pp-perf').innerText = safeMetric(summary.cum_pnl_pct * 100, 2) + '%';
        document.getElementById('pp-mdd').innerText = safeMetric(summary.drawdown * 100, 2) + '%';
        // document.getElementById('pp-vol').innerText = ... (requires computation)
        
        document.getElementById('pp-status-bar').innerText = `Last Update: ${summary.last_update_date || 'N/A'} | Positions: ${summary.n_positions}`;
        
        // Render Charts
        if (navData.series && navData.series.length > 0) {
             const dates = navData.series.map(d => d.date);
             const navs = navData.series.map(d => d.nav);
             const dds = navData.series.map(d => d.drawdown * 100);
             
             renderChart('navChart', dates, navs, 'NAV ($)', 'rgb(0, 255, 0)', 'start', false);
             renderChart('ddChart', dates, dds, 'Drawdown (%)', 'rgb(255, 0, 0)', true, true);
        }
        
        // Render Positions
        const tbody = document.querySelector('#pp-positions-table tbody');
        tbody.innerHTML = '';
        if (posData.positions && posData.positions.length > 0) {
             posData.positions.forEach(p => {
                 const tr = document.createElement('tr');
                 let pnlClass = p.pnl >= 0 ? 'green' : 'red';
                 
                 tr.innerHTML = `
                    <td>${p.ticker}</td>
                    <td style="text-align:right;">${safeMetric(p.qty, 2)}</td>
                    <td style="text-align:right;">$${safeMetric(p.market_value, 0)}</td>
                    <td style="text-align:right;">${safeMetric(p.entry_price, 2)}</td>
                    <td style="text-align:right; color:var(--text-secondary);">${safeMetric(p.last_price, 2)}</td>
                    <td style="text-align:right;" class="${pnlClass}">$${safeMetric(p.pnl, 0)}</td>
                    <td style="text-align:right;" class="${pnlClass}">${safeMetric(p.pnl_pct * 100, 1)}%</td>
                 `;
                 tbody.appendChild(tr);
             });
        } else {
             tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;">No active positions.</td></tr>';
        }
        
    } catch(e) {
        console.error("Error loading real perf:", e);
    }
}

function showPortfolioPerf() {
    document.getElementById('main-dashboard').classList.add('hidden');
    document.getElementById('company-detail').classList.add('hidden');
    const view = document.getElementById('portfolio-perf-view');
    view.classList.remove('hidden');
    loadPortfolioPerfData();
}

// Overwrite closeDetail to handle new view
function closeDetail() {
    document.getElementById('company-detail').classList.add('hidden');
    document.getElementById('portfolio-perf-view').classList.add('hidden');
    document.getElementById('main-dashboard').classList.remove('hidden');
}

let navChartInstance = null;
let ddChartInstance = null;

async function loadPortfolioPerfData() {
    try {
        const statusBar = document.getElementById('pp-status-bar');
        
        // Fetch NAV
        const resNav = await fetch('/api/portfolio/nav?window=all');
        const dataNav = await resNav.json();
        
        // Fetch Positions
        const resPos = await fetch('/api/portfolio/positions');
        const dataPos = await resPos.json();
        
        // Fetch Orders
        const resOrd = await fetch('/api/portfolio/orders?limit=50');
        const dataOrd = await resOrd.json();

        // Update Status
        let lastNavDate = "N/A";
        let lastFillDate = "N/A";
        let dbStatus = "OK";
        
        if (dataNav.series && dataNav.series.length > 0) {
            lastNavDate = dataNav.series[dataNav.series.length-1].date;
        }
        if (dataPos.date) {
            lastFillDate = dataPos.date;
        }
        statusBar.innerText = `DB: ${dbStatus} | Last Fill: ${lastFillDate} | Last NAV: ${lastNavDate}`;

        // Update KPI
        if (dataNav.kpis) {
            document.getElementById('pp-nav').innerText = '$' + (dataNav.kpis.nav_last?.toFixed(0) || '0');
            document.getElementById('pp-perf').innerText = (dataNav.kpis.perf_cum != null ? (dataNav.kpis.perf_cum * 100).toFixed(2) + '%' : '--');
            document.getElementById('pp-sharpe').innerText = (dataNav.kpis.sharpe_simple?.toFixed(2) || '--');
            document.getElementById('pp-vol').innerText = (dataNav.kpis.vol != null ? (dataNav.kpis.vol * 100).toFixed(1) + '%' : '--');
            document.getElementById('pp-mdd').innerText = (dataNav.kpis.max_dd != null ? (dataNav.kpis.max_dd * 100).toFixed(1) + '%' : '--');
            document.getElementById('pp-costs').innerText = '$' + (dataNav.kpis.costs_cum?.toFixed(0) || '0');
            
            // Color perf
            const pElem = document.getElementById('pp-perf');
            if (dataNav.kpis.perf_cum > 0) pElem.className = 'big-value green';
            else if (dataNav.kpis.perf_cum < 0) pElem.className = 'big-value red';
            else pElem.className = 'big-value';
        }

        // Render Charts
        const hasData = dataNav.series && dataNav.series.length > 0;
        document.getElementById('nav-chart-msg').style.display = hasData ? 'none' : 'flex';
        document.getElementById('dd-chart-msg').style.display = hasData ? 'none' : 'flex';

        if (hasData) {
            const labels = dataNav.series.map(d => d.date);
            const navs = dataNav.series.map(d => d.nav);
            const dds = dataNav.series.map(d => d.drawdown * 100);

            renderChart('navChart', labels, navs, 'NAV ($)', 'rgb(75, 192, 192)', "start", false);
            renderChart('ddChart', labels, dds, 'Drawdown (%)', 'rgb(255, 99, 132)', true, true);
        } else {
             // Clear charts if no data
             renderChart('navChart', [], [], 'NAV ($)', 'rgb(75, 192, 192)', "start", false);
             renderChart('ddChart', [], [], 'Drawdown (%)', 'rgb(255, 99, 132)', true, true);
        }

        // Positions Table
        const posTbody = document.querySelector('#pp-positions-table tbody');
        posTbody.innerHTML = '';
        if (dataPos.positions && dataPos.positions.length > 0) {
             dataPos.positions.forEach(p => {
                 const tr = document.createElement('tr');
                 tr.innerHTML = `
                    <td>${p.ticker}</td>
                    <td style="text-align:right;">${p.shares.toFixed(2)}</td>
                    <td style="text-align:right;">$${p.market_value.toFixed(0)}</td>
                    <td style="text-align:right;">${p.avg_price.toFixed(2)}</td>
                 `;
                 posTbody.appendChild(tr);
             });
        } else {
            posTbody.innerHTML = '<tr><td colspan="4" style="text-align:center; color:#666;">No active positions.</td></tr>';
        }

        // Orders Table
        const ordTbody = document.querySelector('#pp-orders-table tbody');
        ordTbody.innerHTML = '';
        if (dataOrd.orders && dataOrd.orders.length > 0) {
             dataOrd.orders.forEach(o => {
                 const tr = document.createElement('tr');
                 const color = o.side === 'LONG' ? 'green' : (o.side === 'SHORT' ? 'red' : '');
                 tr.innerHTML = `
                    <td style="font-size:0.9em;">${o.date}</td>
                    <td>${o.ticker}</td>
                    <td class="${color}">${o.side}</td>
                    <td style="text-align:right;">$${Math.abs(o.notional).toFixed(0)}</td>
                    <td style="text-align:right;">${o.exec_price ? o.exec_price.toFixed(2) : '-'}</td>
                    <td>${o.status === 'FILLED' ? '<span class="green">FILLED</span>' : '<span class="orange">'+o.status+'</span>'}</td>
                 `;
                 ordTbody.appendChild(tr);
             });
        } else {
             ordTbody.innerHTML = '<tr><td colspan="6" style="text-align:center; color:#666;">No orders found.</td></tr>';
        }

    } catch (e) {
        console.error("Error loading portfolio perf", e);
        document.getElementById('pp-status-bar').innerText = "DATA ERROR";
    }
}

function renderChart(canvasId, labels, data, label, color, fill, isPct) {
    const ctx = document.getElementById(canvasId).getContext('2d');
    
    if (canvasId === 'navChart' && navChartInstance) {
        navChartInstance.destroy();
    }
    if (canvasId === 'ddChart' && ddChartInstance) {
        ddChartInstance.destroy();
    }

    const config = {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: label,
                data: data,
                borderColor: color,
                backgroundColor: color,
                tension: 0.1,
                fill: fill,
                pointRadius: (data.length > 50 ? 0 : 2)
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            scales: {
                x: { display: true, ticks: { maxTicksLimit: 8 } },
                y: { 
                    display: true,
                    beginAtZero: false, // For NAV to show variation better
                    ticks: {
                        callback: function(value) {
                             return isPct ? value + '%' : '$' + value;
                        }
                    }
                }
            },
            plugins: {
                legend: { display: false }
            }
        }
    };
    
    const chart = new Chart(ctx, config);
    
    if (canvasId === 'navChart') navChartInstance = chart;
    if (canvasId === 'ddChart') ddChartInstance = chart;
}

async function rebalancePortfolio() {
    if (!confirm("Confirm REBALANCE? This will reset positions to current signals and append a new NAV entry locally.")) return;

    try {
        const btn = document.querySelector('button[onclick="rebalancePortfolio()"]');
        if(btn) btn.disabled = true;
        
        const resp = await fetch('/api/performance/rebalance', {
            method: 'POST',
            body: JSON.stringify({ "capital": null }) // Use current NAV
        });
        
        const res = await resp.json();
        
        if (res.status === 'OK' || res.status === 'WARNING') {
            alert("Rebalance Complete!\\n" + (res.warnings.length ? "Warnings: " + res.warnings.join('\\n') : "No warnings."));
            loadRealPortfolioPerf(); // Refresh UI
        } else {
            alert("Rebalance Failed: " + res.message);
        }
    } catch(e) {
        alert("Error during rebalance: " + e);
    } finally {
        const btn = document.querySelector('button[onclick="rebalancePortfolio()"]');
        if(btn) btn.disabled = false;
    }
}

"""

# --- UTILS IO ---

def ensure_outdir_and_write(path: str | Path, write_fn: Callable[[Path, Any], None], *args, **kwargs) -> None:
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        write_fn(p, *args, **kwargs)
    except Exception as e:
        raise e

# --- PORTFOLIO BACKTEST LOGIC ---

def as_utc(ts):
    if ts is None:
        return None
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")

def _find_datetime_col(df: pd.DataFrame) -> str:
    candidates = ["published", "date", "timestamp", "time", "datetime"]
    for c in df.columns:
        lc = str(c).strip().lower()
        if lc in candidates:
            return c
    for c in df.columns:
        try:
            parsed = pd.to_datetime(df[c], errors="coerce", utc=True)
            if parsed.notna().sum() >= max(3, len(df) // 10):
                return c
        except Exception:
            pass
    raise ValueError("Aucune colonne de date/datetime reconnue dans le CSV impact.")

def read_impact_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    if df.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))

    dcol = _find_datetime_col(df)
    try:
        parsed = pd.to_datetime(df[dcol], errors="coerce", utc=True)
    except Exception:
        parsed = pd.to_datetime(df[dcol].astype(str).str.slice(0, 19), errors="coerce", utc=True)

    if parsed.isna().all():
        raise ValueError(f"Impossible de parser la date depuis '{dcol}' dans {path}")

    df = df.loc[parsed.notna()].copy()
    df.index = parsed[parsed.notna()].rename("Date")

    score = None
    if "impact_score" in df.columns:
        score = pd.to_numeric(df["impact_score"], errors="coerce")
    elif "score" in df.columns:
        score = pd.to_numeric(df["score"], errors="coerce")
    else:
        map_txt = {"positif": 1.0, "positive": 1.0, "negatif": -1.0, "négatif": -1.0, "negative": -1.0, "neutre": 0.0, "neutral": 0.0}
        if "impact_label" in df.columns:
            score = df["impact_label"].astype(str).str.lower().map(map_txt)
        if (score is None or score.isna().all()) and "stance_raw" in df.columns:
            score = df["stance_raw"].astype(str).str.lower().map(map_txt)
        if score is None:
            score = pd.Series(0.0, index=df.index)

    if "confidence" in df.columns:
        conf = pd.to_numeric(df["confidence"], errors="coerce").fillna(0.0).clip(0.0, 1.0)
        score = score.fillna(0.0) * conf

    df["score"] = score.fillna(0.0)
    return df.sort_index()

def smooth_and_threshold(sig_like, ema_n: int, eps: float, hold_days: int, agg_window: int) -> pd.Series:
    if isinstance(sig_like, (pd.Series, pd.DataFrame)):
        sig = pd.Series(sig_like.squeeze(), copy=False)
    else:
        sig = pd.Series(sig_like)
    sig = sig.astype(float)
    if len(sig) == 0:
        return sig

    sm = sig.ewm(span=max(1, int(ema_n)), adjust=False, min_periods=1).mean()
    raw = pd.Series(0.0, index=sm.index)
    raw = raw.mask(sm > eps, 1.0)
    raw = raw.mask(sm < -eps, -1.0)

    if hold_days > 1:
        run = raw.replace(0, np.nan)
        run = run.ffill(limit=hold_days - 1).fillna(0.0)
        raw = run

    if agg_window > 1:
        roll = raw.rolling(agg_window, min_periods=1).sum()
        raw = roll.clip(lower=-1.0, upper=1.0).apply(lambda x: -1.0 if x < 0 else (1.0 if x > 0 else 0.0))

    return raw.astype(float)

def build_daily_signal(impact_csv: str | Path,
                       ema_n: int, eps: float, hold_days: int, agg_window: int,
                       since: str | None) -> pd.Series:
    imp = read_impact_csv(impact_csv)
    daily = imp["score"].groupby(pd.Grouper(freq="D")).mean()
    daily.index = pd.to_datetime(daily.index, utc=True)
    sig = smooth_and_threshold(daily, ema_n, eps, hold_days, agg_window)
    if since is not None:
        t0 = as_utc(since)
        sig = sig[sig.index >= t0]
    return sig

# --- EXPANSION LOGIC (REMOVED - USE populate_data.py INSTEAD) ---
# The old expand_database() function that generated dummy news has been removed.
# Use populate_data.py to fetch real news from NewsAPI and populate the database.

# Legacy function kept for compatibility - now does nothing
def expand_database_DEPRECATED():
    """
    DEPRECATED: This function used to generate dummy news data.
    
    Use populate_data.py instead to fetch real news from NewsAPI.
    This function now does nothing to prevent accidental dummy data creation.
    """
    print("⚠️  expand_database() is deprecated and does nothing.")
    print("   Please run: python populate_data.py")
    print("   This will fetch real news from NewsAPI and populate the database.")

def _safe_metric(x):
    if x is None:
        return None
    try:
        if hasattr(x, "__float__"):
            val = float(x)
            if math.isnan(val):
                return None
            return val
    except Exception:
        return None
    return None

MIN_VALID_SAMPLES_FOR_METRICS = 30
PER_TICKER_KPI_PATH = Path("data/backtest/per_ticker_kpi.csv")

def load_per_ticker_kpi() -> pd.DataFrame:
    if not PER_TICKER_KPI_PATH.exists():
        logging.warning("Fichier KPI par ticker introuvable: %s", PER_TICKER_KPI_PATH)
        return pd.DataFrame(columns=["ticker", "sharpe", "vol_annualized", "max_drawdown"])
    return pd.read_csv(PER_TICKER_KPI_PATH)

def load_latest_portfolio_snapshot() -> dict | None:
    """Load the latest portfolio snapshot from monitoring history."""
    history_path = Path("data/monitoring/history.jsonl")
    if not history_path.exists():
        logging.warning("Portfolio: monitoring history file not found: %s", history_path)
        return None
    try:
        with open(history_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        if not lines:
            return None
        # Get the last non-empty line
        last_line = None
        for line in reversed(lines):
            if line.strip():
                last_line = line.strip()
                break
        if not last_line:
            return None
        data = json.loads(last_line)
        return data.get("portfolio")
    except Exception as e:
        logging.error(f"Error loading portfolio snapshot: {e}")
        return None

def get_latest_signal(ticker: str) -> dict | None:
    try:
        path = Path("data/signals/signals_history.csv")
        if not path.exists():
            return None
        df = pd.read_csv(path)
        df = df[df["ticker"] == ticker].copy()
        if df.empty:
            return None
        # Sort by date
        df = df.sort_values("date")
        last = df.iloc[-1]
        
        return {
            "prob_up": float(last.get("prob_up", 0.5)),
            "prob_up_raw": float(last.get("prob_up_raw", 0.5)) if "prob_up_raw" in last else None,
            "weight": float(last.get("weight", 0.0)) if "weight" in last else float(last.get("weight_raw", 0.0)),
            "date": str(last["date"])
        }
    except Exception:
        return None

def get_company_details(ticker):
    logging.info(f"MarketWatch: loading detail for {ticker}")
    # 1. Basic Inference
    inf = run_ticker_inference(ticker)
    if not inf:
        logging.warning(f"MarketWatch: no inference result for {ticker}, returning default.")
        inf = {"signal": "NEUTRAL", "weight": 0.0, "confidence": 0.0}
    else:
        logging.info(f"MarketWatch: Inference for {ticker}: {inf}")
    
    # 2. Model Metadata
    model_meta = {}
    try:
        meta_path = f"models/{ticker}/metadata.json"
        if os.path.exists(meta_path):
            with open(meta_path, 'r') as f:
                model_meta = json.load(f)
    except Exception as e:
        print(f"Error loading meta for {ticker}: {e}")

    calibration_method = model_meta.get("calibration_method", "none")

    # Metrics handling
    raw_brier = model_meta.get("brier")
    raw_auc = model_meta.get("auc")
    brier = _safe_metric(raw_brier)
    auc = _safe_metric(raw_auc)
    
    stage = model_meta.get("stage", "early")
    n_samples = model_meta.get("n_samples", 0)
    n_train = model_meta.get("n_train", 0)
    n_valid = model_meta.get("n_valid", 0)
    
    # Drift (mock for now as we don't have history)
    brier_change = None
    auc_change = None
    
    warnings = []
    if brier is None or auc is None:
        warnings.append("Métriques de validation indisponibles (dataset trop court ou aucune fenêtre de validation pour ce ticker).")
    
    if stage == "early":
        warnings.append(
            f"Historique encore court pour {ticker} (n_samples={n_samples}, n_valid={n_valid}). "
            f"Métriques de validation affichées uniquement à partir de n_valid >= {MIN_VALID_SAMPLES_FOR_METRICS}."
        )

    # 3. Prices
    price_data = {"last_price": 0.0, "history": []}
    try:
        price_path = f"data/prices/{ticker}.csv"
        if os.path.exists(price_path):
            df_p = pd.read_csv(price_path, parse_dates=True, index_col=0)
            if not df_p.empty:
                price_data["last_price"] = df_p['adj_close'].iloc[-1]
                # Full history for frontend filtering
                hist = df_p.reset_index()
                hist.columns = ['date', 'close']
                hist['date'] = hist['date'].dt.strftime('%Y-%m-%d')
                price_data["history"] = hist.to_dict('records')
    except Exception as e:
        print(f"Error loading prices for {ticker}: {e}")

    # 5. Performance KPI (Per Ticker)
    df_kpi = load_per_ticker_kpi()
    row_kpi = df_kpi.loc[df_kpi["ticker"] == ticker]
    
    sharpe = None
    vol_ann = None
    max_dd = None
    
    if not row_kpi.empty:
        sharpe = float(row_kpi["sharpe"].iloc[0]) if not pd.isna(row_kpi["sharpe"].iloc[0]) else None
        vol_ann = float(row_kpi["vol_annualized"].iloc[0]) if not pd.isna(row_kpi["vol_annualized"].iloc[0]) else None
        max_dd = float(row_kpi["max_drawdown"].iloc[0]) if not pd.isna(row_kpi["max_drawdown"].iloc[0]) else None
    else:
        logging.warning(f"MarketWatch: no KPI found for {ticker}")

    # 4. News & Drivers
    news_data = {"recent": [], "signal_explanation": "No news data."}
    drivers = {
        "date": datetime.utcnow().strftime("%Y-%m-%d"),
        "top_news": [],
        "features_summary": {
            "impact_score": 0.0,
            "n_news": 0,
            "recent_return_5d": 0.0,
            "vol_20d": 0.0
        }
    }

    # Populate drivers from price
    if price_data["history"]:
        closes = pd.Series([p['close'] for p in price_data["history"]])
        if len(closes) >= 20:
            vol_20d = closes.pct_change().rolling(20).std().iloc[-1] * math.sqrt(252)
            drivers["features_summary"]["vol_20d"] = float(vol_20d)
        if len(closes) >= 5:
            ret_5d = closes.iloc[-1] / closes.iloc[-5] - 1.0
            drivers["features_summary"]["recent_return_5d"] = float(ret_5d)

    try:
        # Load RAW news for headlines (impact_{ticker}.csv)
        raw_news_path = f"data/impact/impact_{ticker}.csv"
        raw_articles = []
        if os.path.exists(raw_news_path):
            try:
                df_raw = pd.read_csv(raw_news_path)
                # Ensure we have date
                if "published_at" in df_raw.columns:
                    df_raw["date"] = pd.to_datetime(df_raw["published_at"], utc=True)
                elif "date" in df_raw.columns:
                    df_raw["date"] = pd.to_datetime(df_raw["date"], utc=True)
                
                if not df_raw.empty:
                    df_raw = df_raw.sort_values("date")
                    raw_articles = df_raw.tail(10).to_dict('records')
            except Exception as e:
                logging.error(f"Error reading raw news for {ticker}: {e}")

        # Load AGGREGATED impact for signal explanation (impact_{ticker}_shifted_open.csv)
        impact_path = f"data/impact/impact_{ticker}_shifted_open.csv"
        if os.path.exists(impact_path):
            df_n = pd.read_csv(impact_path)
            if not df_n.empty:
                # Use the aggregated score for explanation
                last_score = df_n['impact_score'].iloc[-1]
                news_data["signal_explanation"] = f"Latest daily impact score is {last_score:.2f}."
                
                # Update drivers summary from aggregated data
                drivers["features_summary"]["impact_score"] = float(last_score)
                drivers["features_summary"]["n_news"] = int(df_n['article_count'].iloc[-1]) if 'article_count' in df_n.columns else 0

        # Populate "recent" news from raw articles
        if raw_articles:
            recent_news = []
            for r in raw_articles:
                score = r.get('impact_score', 0.0)
                sentiment = 'neutral'
                if score > 0.05: sentiment = 'positive'
                elif score < -0.05: sentiment = 'negative'
                
                recent_news.append({
                    "date": str(r.get("date", "")),
                    "title": r.get("title", "No Title"),
                    "impact_score": score,
                    "sentiment": sentiment,
                    "source": r.get("source", "Unknown"),
                    "url": r.get("url")  # Include URL for clickable links
                })
            # Sort by date desc
            recent_news.reverse()
            news_data["recent"] = recent_news[:5]
            
            # Populate Drivers Top News (highest impact)
            sorted_by_impact = sorted(recent_news, key=lambda x: abs(x["impact_score"]), reverse=True)
            drivers["top_news"] = [{
                "datetime": n["date"],
                "source": n["source"],
                "headline": n["title"],
                "impact_score": n["impact_score"]
            } for n in sorted_by_impact[:2]]

    except Exception as e:
        logging.error(f"Error processing news for {ticker}: {e}")

    # v2.3: Retrieve explicit news from SQLite DB (as per user request)
    try:
        from news_impact_builder import rule_based_score
        
        db_articles = fetch_articles(ticker, limit=5)
        # Convert to dashboard format
        formatted_db_news = []
        for a in db_articles:
            score = a.get("impact_score", 0.0) if a.get("impact_score") is not None else 0.0
            
            # Recalculate impact if 0 (on-the-fly fix)
            if score == 0.0:
                text = f"{a.get('title', '')}. {a.get('description', '')}"
                score = rule_based_score(text)
            
            sentiment = 'neutral'
            if score > 0.05: sentiment = 'positive'
            elif score < -0.05: sentiment = 'negative'
            
            formatted_db_news.append({
                "date": a.get("published_at", ""),
                "title": a.get("title", ""),
                "impact_score": score,
                "sentiment": sentiment,
                "source": a.get("source", "DB"),
                "url": a.get("url")  # Include URL for clickable links
            })
        
        # Override recent news if we have DB news (or merge? let's prioritize DB as it's the 'source of truth' now)
        if formatted_db_news:
            news_data["recent"] = formatted_db_news
    except Exception as e:
        logging.warning(f"Could not fetch DB news for {ticker}: {e}")

    # Merge Inference & Signals
    latest_sig = get_latest_signal(ticker)
    
    # Priority to Model Signal if available
    final_signal = inf["signal"]
    final_prob = 0.5 + (inf["weight"] * 0.4)
    final_prob_raw = None
    
    if latest_sig:
        # Override with model signal
        p = latest_sig["prob_up"]
        final_prob = p
        final_prob_raw = latest_sig["prob_up_raw"]
        
        if p > 0.55:
            final_signal = "LONG"
        elif p < 0.45:
            final_signal = "SHORT"
        else:
            final_signal = "NEUTRAL"

    # Drift status (placeholder)
    drift_status = "none"

    
    # 6. Data Status
    d_status = get_data_status(ticker)

    # Construct Response
    return {
        "ticker": ticker,
        "basic": {
            "signal": final_signal,
            "probability_up": final_prob,
            "probability_up_raw": final_prob_raw,
            "confidence_level": "high" if inf["confidence"] > 0.8 else "medium",
            "calibration_method": calibration_method,
            "last_update_model": datetime.now().strftime("%Y-%m-%d"),
            "last_update_data": datetime.now().strftime("%Y-%m-%d")
        },
        "probabilistic": {
            "date": latest_sig["date"] if latest_sig else None,
            "prob_up_raw": final_prob_raw,
            "prob_up": final_prob,
            "weight_raw": inf["weight"] # from basic inference or signals
        },
        "performance": {
            "kpi": {
                "sharpe": sharpe,
                "max_drawdown": max_dd,
                "vol_annualized": vol_ann
            }
        },
        "price": price_data,
        "model": {
            "training_period": {
                "start_date": model_meta.get("start_date"),
                "end_date": model_meta.get("end_date")
            },
            "metrics": {
                "brier": brier,
                "auc": auc
            }
        },
        "news": news_data,
        "health": {
            "data_ok": (d_status["status"] == "OK"),
            "data_status": d_status["status"],
            "last_price_date": d_status["last_price_date"],
            "last_news_date": d_status["last_news_date"],
            "model_ok": bool(model_meta),
            "metrics": {
                "brier": brier,
                "auc": auc,
                "brier_change": brier_change,
                "auc_change": auc_change
            },
            "samples": {
                "n_samples": n_samples,
                "n_train": n_train,
                "n_valid": n_valid
            },
            "stage": stage,
            "warnings": warnings
        },
        "drivers": drivers, # v2.2
        "drift": drift_status, # v2.2
        "data_quality": {
            "data_status": d_status["status"],
            "last_price_date": d_status["last_price_date"],
            "last_news_date": d_status["last_news_date"]
        }
    }

def _run_retrain_pipeline():
    """
    Lance le pipeline de mise à jour (prix + news + impact + datasets + modèles)
    en arrière-plan, via daily_update.py.
    """
    cmd = [sys.executable, "daily_update.py", "--price_source", "stooq"]
    try:
        logging.info("Lancement du retrain pipeline: %s", " ".join(cmd))
        subprocess.Popen(cmd)
    except Exception:
        logging.exception("Erreur lors du lancement du retrain pipeline.")

import yaml

def get_active_tickers() -> list[str]:
    """
    Single Source of Truth for Active Tickers.
    Delegates to tickers.py
    """
    return get_watchlist()

# --- SERVER LOGIC ---

class Handler(http.server.SimpleHTTPRequestHandler):
    def _send_json(self, data):
        try:
            payload = json.dumps(data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except Exception as e:
            logging.error(f"Error sending JSON: {e}")

    def _serve_static_file(self, filepath: str, content_type: str):
        """Serve a static file from the filesystem."""
        try:
            static_path = Path(filepath)
            if static_path.exists():
                content = static_path.read_text(encoding='utf-8')
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(content.encode('utf-8'))))
                self.end_headers()
                self.wfile.write(content.encode('utf-8'))
            else:
                logging.error(f"Static file not found: {filepath}")
                self.send_error(404, f"File not found: {filepath}")
        except Exception as e:
            logging.error(f"Error serving static file {filepath}: {e}")
            self.send_error(500, str(e))

    def do_GET(self):
        parsed_path = urlparse(self.path)
        
        if parsed_path.path == '/favicon.ico':
            self.send_response(204)
            self.end_headers()
            return

        # Serve Static Files
        if parsed_path.path == '/' or parsed_path.path == '/index.html':
            self._serve_static_file("static/index.html", "text/html")
            return
        
        if parsed_path.path == '/script.js':
            self._serve_static_file("static/script.js", "application/javascript")
            return
            
        if parsed_path.path == '/style.css':
            self._serve_static_file("static/style.css", "text/css")
            return

        if parsed_path.path == '/api/inference':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            # Use dynamic watchlist instead of hardcoded list
            # Use dynamic watchlist instead of hardcoded list
            tickers = get_active_tickers()
            
            data = run_system_inference(tickers)
            self.wfile.write(json.dumps(data).encode())
            
        elif parsed_path.path == '/api/news':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            news = self.get_recent_news()
            self.wfile.write(json.dumps(news).encode())

        elif parsed_path.path.startswith('/api/company/'):
            ticker = parsed_path.path.split('/')[-1]
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            details = get_company_details(ticker)
            self.wfile.write(json.dumps(details).encode())
            
        elif parsed_path.path == '/' or parsed_path.path == '/index.html':
            self._serve_static_file('static/index.html', 'text/html')
            
        elif parsed_path.path == '/style.css':
            self._serve_static_file('static/style.css', 'text/css')
            
        elif parsed_path.path == '/script.js':
            self._serve_static_file('static/script.js', 'application/javascript')
            
        elif parsed_path.path == '/api/leaderboard':
            # v2.2: Leaderboard Endpoint
            try:
                # UNIFICATION: Use Single Source of Truth
                tickers = get_active_tickers()
                leaderboard = []
                
                df_kpi = load_per_ticker_kpi()
                
                # Load monitoring for drift
                # Load monitoring for drift
                history = load_monitoring_history()
                    
                drift_flags = compute_drift_flags(history)
                
                for t in tickers:
                    # Meta
                    meta_path = Path("models") / t / "metadata.json"
                    meta = {}
                    if meta_path.exists():
                        with open(meta_path, "r") as f:
                            meta = json.load(f)
                            
                    # KPI
                    kpi_row = df_kpi[df_kpi["ticker"] == t]
                    sharpe = float(kpi_row["sharpe"].iloc[0]) if not kpi_row.empty and not pd.isna(kpi_row["sharpe"].iloc[0]) else None
                    mdd = float(kpi_row["max_drawdown"].iloc[0]) if not kpi_row.empty and not pd.isna(kpi_row["max_drawdown"].iloc[0]) else None
                    
                    # Signal (Prob) - already calibrated from signals_history.csv
                    prob = None
                    last_sig = get_latest_signal(t)
                    if last_sig:
                        prob = last_sig["prob_up"]  # This is calibrated
                    
                    # Drift
                    drift = drift_flags.get(t, {}).get("drift", "none")
                    
                    inf = run_ticker_inference(t)
                    signal = inf["signal"] if inf else "NEUTRAL"
                    weight = inf["weight"] if inf else 0.0
                    conf = inf["confidence"] if inf else 0.0
                    
                    # Data Status
                    ds = get_data_status(t)
                    
                    # Ensure we add the row even if data is missing
                    leaderboard.append({
                        "ticker": t,
                        "name": t, # Simplification
                        "signal": signal,
                        "weight": weight,
                        "confidence": conf,
                        "data_status": ds["status"],
                        "last_price_date": ds["last_price_date"],
                        "last_news_date": ds["last_news_date"],
                        "stage": meta.get("stage"),
                        "prob_up": prob,  # Calibrated probability
                        "calibration_method": meta.get("calibration_method", "none"),
                        "sharpe": sharpe,
                        "max_drawdown": mdd,
                        "vol_annual": float(kpi_row["vol_annualized"].iloc[0]) if not kpi_row.empty and not pd.isna(kpi_row["vol_annualized"].iloc[0]) else None,
                        "n_samples": meta.get("n_samples"),
                        "drift": drift
                    })
                    
                payload = json.dumps(leaderboard).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                
            except Exception as e:
                self.send_error(500, str(e))
        
        elif parsed_path.path == '/api/portfolio':
            # Portfolio Snapshot Endpoint
            try:
                snapshot = load_latest_portfolio_snapshot()
                if snapshot is None:
                    # Create empty structure
                    snapshot = {"tickers": {}}
                
                # UNIFICATION: Ensure all active tickers are present
                active_tickers = get_active_tickers()
                tickers_map = snapshot.get("tickers", {})
                
                # We need to make sure 'tickers' is a dict active_ticker -> info
                # If existing Snapshot logic returns list, we convert. 
                # Assuming standard dictionary structure from previous code.
                
                for t in active_tickers:
                    if t not in tickers_map:
                        tickers_map[t] = {
                            "signal": "NEUTRAL",
                            "weight": 0.0,
                            "confidence": 0.0,
                            "reason": "No Signal/Position"
                        }
                
                snapshot["tickers"] = tickers_map
                
                # Recalc Active Positions count just in case
                # (Optional, purely UI metric)
                
                resp = snapshot
                payload = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except Exception as e:
                logging.error(f"Error in /api/portfolio: {e}")
                self.send_error(500, str(e))


        
        elif parsed_path.path == '/api/tickers':
            # NEW: Single Source of Truth Endpoint
            tickers = get_active_tickers()
            resp = {
                "tickers": tickers,
                "count": len(tickers),
                "source": "config/watchlist.yaml"
            }
            self._send_json(resp)
            return
            

        elif parsed_path.path == '/api/performance/summary':
            # P1.0: Real Performance Summary
            nav_hist = load_nav_history()
            pos_cur = load_positions_current()
            
            # P1.1 Audit Check
            nav_row = {}
            warnings = []
            if not nav_hist.empty:
                last_row = nav_hist.iloc[-1].to_dict()
                # Run audit on-the-fly for the summary
                warnings = validate_portfolio_state(last_row, pd.read_csv(PORTFOLIO_DIR / "positions_mark.csv") if (PORTFOLIO_DIR / "positions_mark.csv").exists() else pd.DataFrame())
            
            summary = {
                "nav_current": 1000000.0,
                "cum_pnl": 0.0,
                "cum_pnl_pct": 0.0,
                "drawdown": 0.0,
                "gross_exposure": 0.0,
                "net_exposure": 0.0,
                "n_positions": 0,
                "costs_cum": 0.0,
                "sharpe": None,
                "vol": None,
                "last_update_date": None,
                "warnings": warnings,
                "audit_status": "OK" if not warnings else "WARNING"
            }
            
            if not nav_hist.empty:
                last = nav_hist.iloc[-1]
                summary.update({
                    "nav_current": float(last["nav"]),
                    "cum_pnl": float(last["cum_pnl"]),
                    "cum_pnl_pct": float(last["cum_pnl"]) / (float(last["nav"]) - float(last["cum_pnl"])), # approx
                    "drawdown": float(last["drawdown"]),
                    "gross_exposure": float(last["gross_exposure"]),
                    "net_exposure": float(last["net_exposure"]),
                    "n_positions": int(last["n_positions"]),
                    "last_update_date": str(last["date"])
                })
            
            self._send_json(summary)
            return

        elif parsed_path.path.startswith('/api/performance/nav'):
            # P1.0: NAV History Series
            nav_hist = load_nav_history()
            if nav_hist.empty:
                 self._send_json({"series": []})
                 return
            
            # Filter by range if needed (todo)
            # Normalize for chart
            # date, nav, drawdown
            series = nav_hist[["date", "nav", "drawdown"]].to_dict(orient="records")
            self._send_json({"series": series})
            return

        elif parsed_path.path == '/api/performance/positions':
             # P1.0: Detailed Mark-to-Market Positions
             # We should load 'positions_mark.csv' which contains computed PnL
             mark_path = PORTFOLIO_DIR / "positions_mark.csv"
             result = []
             if mark_path.exists():
                 try:
                     df = pd.read_csv(mark_path)
                     result = df.to_dict(orient="records")
                 except Exception:
                     pass
             self._send_json({"positions": result})
             return 

                    
        elif parsed_path.path == '/api/debug/ticker_coverage':
            # Diagnostic Endpoint
            active = get_active_tickers()
            
            # Check Leaderboard
            lb_path = Path("data/leaderboard.csv")
            lb_tickers = []
            if lb_path.exists():
                lb_tickers = pd.read_csv(lb_path)['ticker'].tolist()
            
            # Check Snapshot
            snap = load_latest_portfolio_snapshot()
            snap_tickers = list(snap.get("tickers", {}).keys()) if snap else []
            
            # Coverage Report
            report = []
            for t in active:
                report.append({
                    "ticker": t,
                    "in_leaderboard": t in lb_tickers,
                    "in_snapshot": t in snap_tickers, # Native snapshot, before our API patch
                    "status": "OK" if (t in lb_tickers) else "MISSING_DATA"
                })
                
            self._send_json({"coverage": report, "total_active": len(active)})
            return

        elif parsed_path.path == '/api/macro':
            # Serve Macro Data
            try:
                macro_path = Path("data/macro/macro_features.json")
                if macro_path.exists():
                    with open(macro_path, 'r') as f:
                        data = json.load(f)
                    self._send_json(data)
                else:
                    self._send_json({"error": "No macro data found"})
            except Exception as e:
                self._send_json({"error": str(e)})
            return

        elif parsed_path.path == '/api/earnings':
            # Serve Earnings Data
            try:
                earning_path = Path("data/earnings/earnings_features.csv")
                if earning_path.exists():
                    df = pd.read_csv(earning_path)
                    data = df.to_dict(orient="records")
                    self._send_json({"earnings": data})
                else:
                    self._send_json({"earnings": []})
            except Exception as e:
                self._send_json({"error": str(e)})
            return

        elif parsed_path.path == '/api/health':
            # Serve System Health
            try:
                from monitor_system import check_system_health
                health = check_system_health()
                self._send_json(health)
            except Exception as e:
                self._send_json({"status": "ERROR", "message": str(e)})
            return


            
        else:
            self.send_error(404, "File not found")

    def do_POST(self):
        parsed_path = urlparse(self.path)
        
        if parsed_path.path == '/api/performance/rebalance':
             # P1.1: Controlled Rebalance
             try:
                 content_len = int(self.headers.get('Content-Length', 0))
                 post_body = self.rfile.read(content_len)
                 data = json.loads(post_body) if content_len > 0 else {}
                 
                 capital = data.get("capital")
                 
                 # P1.1: Execute Rebalance
                 result = rebalance_portfolio(capital=capital)
                 
                 self._send_json(result)
                 
             except Exception as e:
                 logging.error(f"Rebalance failed: {e}")
                 self._send_json({"status": "ERROR", "message": str(e)})

        elif parsed_path.path == '/api/retrain':
            # Démarre le retrain en tâche de fond
            thread = Thread(target=_run_retrain_pipeline, daemon=True)
            thread.start()

            # Réponse JSON immédiate
            payload = {"status": "started"}
            body = json.dumps(payload).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404, "Not found")

    def get_recent_news(self):
        from news_impact_builder import rule_based_score
        
        news_items = []
        # Use dynamic watchlist
        tickers = get_active_tickers()
        
        # Fetch directly from DB
        for t in tickers:
            try:
                # Get last 3 articles
                articles = fetch_articles(t, limit=3)
                for art in articles:
                    # Get impact score from DB
                    score = art.get('impact_score', 0.0)
                    
                    # Recalculate if score is 0 or None (on-the-fly fix)
                    if score == 0.0 or score is None:
                        text = f"{art.get('title', '')}. {art.get('description', '')}"
                        score = rule_based_score(text)
                    
                    # Calculate impact label
                    if score > 0.05: label = 'positive'
                    elif score < -0.05: label = 'negative'
                    else: label = 'neutral'
                    
                    news_items.append({
                        'ticker': t,
                        'published': art.get('published_at'),
                        'title': art.get('title'),
                        'source': art.get('source'),
                        'url': art.get('url'),
                        'impact_score': score,
                        'impact_label': label
                    })
            except Exception as e:
                print(f"Error fetching news for {t}: {e}")
                continue
                
        # Sort by published date desc
        news_items.sort(key=lambda x: x.get('published', ''), reverse=True)
        return news_items[:50] # Return top 50 global

class ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True

def run_server(port=8000):
    print(f"Starting Unified System Server on port {port}...")
    # Use ThreadingTCPServer to avoid blocking the main thread with slow API calls
    with ThreadingTCPServer(("", port), Handler) as httpd:
        print(f"Serving at http://localhost:{port}")
        httpd.serve_forever()

# --- MAIN ENTRY POINT ---

def main():
    parser = argparse.ArgumentParser(description="Unified AI/DC Trading System")
    parser.add_argument("--mode", choices=["server", "inference", "expand"], default="server", help="Operation mode")
    parser.add_argument("--port", type=int, default=8000, help="Server port")
    args = parser.parse_args()

    if args.mode == "expand":
        print("⚠️  The 'expand' mode is deprecated.")
        print("   Dummy news generation has been removed.")
        print("   Please use: python populate_data.py")
        print("   This will fetch real news from NewsAPI.")
    elif args.mode == "inference":
        print("Running inference...")
        # Assume run_system_inference takes list of tickers or fetches internally
        # Actually run_system_inference takes tickers list
        watchlist = get_active_tickers()
        results = run_system_inference(watchlist)
        
        # Save results to signals_history.csv for Rebalance usage
        sig_path = Path("data/signals/signals_history.csv")
        new_rows = []
        # Use current date (simulated or real)
        # Using simple real date for now to break simulation stale state
        today_str = datetime.now().strftime("%Y-%m-%d")
        
        for res in results:
            w = res.get("weight", 0.0)
            sig = res.get("signal", "NEUTRAL")
            pos = 1 if sig == "LONG" else (-1 if sig == "SHORT" else 0)
            
            new_rows.append({
                "date": today_str,
                "ticker": res["ticker"],
                "prob_up_raw": 0.5 + w/2,
                "prob_up": 0.5 + w/2,
                "signal_raw": w,
                "position": pos,
                "weight_raw": abs(w)
            })
            
        if new_rows:
            new_df = pd.DataFrame(new_rows)
            if sig_path.exists():
                try:
                    old_df = pd.read_csv(sig_path)
                    # Deduplicate mainly on date+ticker
                    # Or just drop today's
                    # Just append for history context
                    final_df = pd.concat([old_df, new_df], ignore_index=True)
                except Exception:
                    final_df = new_df
            else:
                final_df = new_df
                
            final_df.to_csv(sig_path, index=False)
            print(f"Saved {len(new_rows)} signals to {sig_path}")

        print(json.dumps(results, indent=2))
    elif args.mode == "server":
        # Check if data exists, but don't generate dummy data
        if not os.path.exists("data/impact/impact_AMD.csv") and not os.path.exists("data/impact/impact_NVDA.csv"):
            print("\n⚠️  No impact data found.")
            print("   Please run setup first: python populate_data.py")
            print("   This will:")
            print("   1. Fetch real news from NewsAPI")
            print("   2. Generate impact CSVs")
            print("   3. Train models")
            print("   4. Generate signals\n")
            print("Starting server anyway (limited functionality)...\n")
        
        # P1.0: Update Portfolio at Startup
        try:
            portfolio_update_on_server_start()
        except Exception as e:
            print(f"⚠️  Portfolio update at startup failed: {e}")

        run_server(args.port)

if __name__ == "__main__":
    main()
