/**
 * AI/DC Trading Terminal - Frontend Script
 * Extracted from unified_system.py for better maintainability
 */

let currentCompanyData = null;
let currentRange = '1y';
const MIN_VALID_SAMPLES_FOR_METRICS = 30;

// Clock Update
function updateClock() {
    const now = new Date();
    document.getElementById('clock').innerText = now.toISOString().replace('T', ' ').substring(0, 19);
}
setInterval(updateClock, 1000);
updateClock();

// API Fetchers
async function fetchInference() {
    try {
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

async function fetchLeaderboard() {
    try {
        const response = await fetch('/api/leaderboard');
        const data = await response.json();
        renderLeaderboard(data);
    } catch (error) {
        console.error('Error fetching leaderboard:', error);
    }
}

// Renderers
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

        const impScore = item.impact_score != null ? item.impact_score.toFixed(2) : '0.00';
        const impLabel = (item.impact_label || 'neutral').toUpperCase();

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

function renderLeaderboard(data) {
    const tbody = document.getElementById('leaderboard-body');
    tbody.innerHTML = '';

    data.forEach(item => {
        const tr = document.createElement('tr');
        tr.onclick = () => showCompanyDetail(item.ticker);

        let dataHtml = item.data_status || 'N/A';
        if (item.data_status === 'OK') dataHtml = '<span class="badge badge-status-OK">OK</span>';
        else if (item.data_status === 'PARTIAL') dataHtml = '<span class="badge badge-status-PARTIAL">PARTIAL</span>';
        else if (item.data_status === 'STALE') dataHtml = '<span class="badge badge-status-STALE">STALE</span>';

        let stageHtml = item.stage || 'N/A';
        if (item.stage === 'mature') stageHtml = '<span class="badge badge-mature">MATURE</span>';
        if (item.stage === 'early') stageHtml = '<span class="badge badge-early">EARLY</span>';

        let probText = 'N/A';
        if (item.prob_up !== null && item.prob_up !== undefined) {
            probText = (item.prob_up * 100).toFixed(1) + '%';
        }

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

// Utility Functions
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

// Chart Functions
function updateCharts(company, rangeKey) {
    currentRange = rangeKey;

    document.querySelectorAll('.time-range-controls button').forEach(btn => {
        if (btn.getAttribute('data-range') === rangeKey) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    const filteredPrice = filterByRange(company.price.history, rangeKey);

    const priceDiv = document.getElementById('price-history-text');
    if (filteredPrice && filteredPrice.length > 0) {
        priceDiv.innerText = filteredPrice.map(p => `${p.date}: ${p.close.toFixed(2)}`).join('\n');
    } else {
        priceDiv.innerText = 'No price data for this period.';
    }
}

// Company Detail View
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

        // Clear previous calibration info
        const parent = document.getElementById('detail-prob').parentElement;
        const oldInfo = parent.querySelector('.calibration-info');
        if (oldInfo) oldInfo.remove();

        // Show calibration info if available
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

        // Warnings
        const warningDiv = document.getElementById('model-warnings');
        warningDiv.innerHTML = '';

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

        // Model Warnings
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
            dataQualityBadge.textContent = health.data_status;
            if (health.data_status === 'OK') {
                dataQualityBadge.className = 'badge badge-status-OK';
            } else if (health.data_status === 'PARTIAL') {
                dataQualityBadge.className = 'badge badge-status-PARTIAL';
            } else {
                dataQualityBadge.className = 'badge badge-status-STALE';
            }

            dataQualityStatus.innerText = `Status: ${health.data_status}`;
            dataQualityPrice.innerText = `Last Price: ${health.last_price_date || 'N/A'}`;
            dataQualityNews.innerText = `Last News: ${health.last_news_date || 'N/A'}`;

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
        }

        // Drivers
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
    document.getElementById('portfolio-perf-view').classList.add('hidden');
    document.getElementById('main-dashboard').classList.remove('hidden');
    currentCompanyData = null;
}

// Table Sorting
let sortDirection = 1;
let lastSortCol = null;

function sortTable(col) {
    const tbody = document.getElementById('leaderboard-body');
    const rows = Array.from(tbody.querySelectorAll('tr'));

    if (lastSortCol === col) {
        sortDirection *= -1;
    } else {
        sortDirection = 1;
        lastSortCol = col;
    }

    rows.sort((a, b) => {
        let valA, valB;
        const getText = (row, index) => row.children[index].innerText.trim();

        switch (col) {
            case 'ticker':
                valA = getText(a, 0);
                valB = getText(b, 0);
                return valA.localeCompare(valB) * sortDirection;
            case 'data':
                valA = getText(a, 1);
                valB = getText(b, 1);
                const dataOrder = { 'OK': 0, 'PARTIAL': 1, 'STALE': 2, 'N/A': 3 };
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

// Portfolio Functions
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

        const sorted = Object.keys(tmap).sort((a, b) => {
            const wa = Math.abs(tmap[a]?.weight || 0);
            const wb = Math.abs(tmap[b]?.weight || 0);
            return wb - wa;
        });

        sorted.forEach(t => {
            const info = tmap[t] || {};
            if (info.error) return;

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

// Portfolio Performance View
function showRealPortfolioPerf() {
    document.getElementById('main-dashboard').classList.add('hidden');
    document.getElementById('company-detail').classList.add('hidden');
    document.getElementById('portfolio-perf-view').classList.remove('hidden');
    loadRealPortfolioPerf();
}

let navChartInstance = null;
let ddChartInstance = null;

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

        document.getElementById('pp-status-bar').innerText = `Last Update: ${summary.last_update_date || 'N/A'} | Positions: ${summary.n_positions}`;

        // Fix: Render Sharpe/Vol/Costs
        document.getElementById('pp-sharpe').innerText = safeMetric(summary.sharpe);
        document.getElementById('pp-vol').innerText = safeMetric(summary.vol);
        document.getElementById('pp-costs').innerText = '$' + safeMetric(summary.costs_cum, 0);

        // Hide Orders Table (Not Implemented)
        const ordTable = document.getElementById('pp-orders-table');
        if (ordTable) {
            const container = ordTable.closest('.pp-table-container');
            if (container) container.style.display = 'none';
        }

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

    } catch (e) {
        console.error("Error loading real perf:", e);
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
                    beginAtZero: false,
                    ticks: {
                        callback: function (value) {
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
        if (btn) btn.disabled = true;

        const resp = await fetch('/api/performance/rebalance', {
            method: 'POST',
            body: JSON.stringify({ "capital": null })
        });

        const res = await resp.json();

        if (res.status === 'OK' || res.status === 'WARNING') {
            alert("Rebalance Complete!\n" + (res.warnings.length ? "Warnings: " + res.warnings.join('\n') : "No warnings."));
            loadRealPortfolioPerf();
        } else {
            alert("Rebalance Failed: " + res.message);
        }
    } catch (e) {
        alert("Error during rebalance: " + e);
    } finally {
        const btn = document.querySelector('button[onclick="rebalancePortfolio()"]');
        if (btn) btn.disabled = false;
    }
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
        const range = btn.getAttribute('data-range');
        if (currentCompanyData) {
            updateCharts(currentCompanyData, range);
        }
    });
});

// Initialize
fetchInference();
fetchNews();
fetchLeaderboard();
loadPortfolio();

// Auto-refresh
setInterval(fetchInference, 30000);
setInterval(fetchNews, 60000);
setInterval(fetchLeaderboard, 60000);
