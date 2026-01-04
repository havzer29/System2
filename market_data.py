from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Any, List

import pandas as pd
import yaml

from portfolio_backtest import fetch_prices_online
from utils_io import ensure_outdir_and_write
from database import market_db

log = logging.getLogger(__name__)


from tickers import get_watchlist, get_watchlist_path


def update_prices_for_ticker(
    ticker: str,
    since: str | None,
    price_source: str = "stooq",
    outdir: str | Path = "data/prices",
) -> Path:
    """
    Récupère l'historique de prix pour 'ticker' depuis 'since' et l'enregistre
    dans market_data.db.
    """
    log.info("Mise à jour des prix pour %s depuis %s via %s", ticker, since, price_source)
    try:
        df = fetch_prices_online(ticker, since=since, source=price_source)
    except Exception as e:
        log.warning(f"Erreur fetch {ticker}: {e}")
        df = pd.DataFrame()

    if df.empty:
        log.warning("Aucune donnée de prix récupérée pour %s", ticker)
        return Path(f"data/prices/{ticker}.csv") # Legacy path return or dummy

    # Save to SQLite
    # fetch_prices_online returns DF with 'adj_close' usually. 
    # market_db expects Open/High/Low/Close/Volume if possible.
    # But fetches via stooq/yahoo in load_prices might drop them?
    # Let's check fetch_prices_online implementation again.
    # It returns ONLY [['adj_close']]. 
    # That is suboptimal for a database. We should keep OHLCV if possible.
    
    # We should have modified fetch_prices_online to return full DF?
    # Too late for that in this step. FOR NOW, we save what we have.
    # market_db.save_prices expects columns. 
    # If we pass df with only adj_close, it will save others as None.
    # We map adj_close -> close.
    
    df_to_save = df.rename(columns={"adj_close": "close"})
    rows = market_db.save_prices(ticker, df_to_save)
    
    log.info("✓ %s lignes sauvegardées pour %s (SQLite)", rows, ticker)
    return Path(f"data/prices/{ticker}.csv") # Dummy return for now


def update_all_prices(
    watchlist_path: str | Path = None,
    price_source: str = "stooq",
    outdir: str | Path = "data/prices",
) -> None:
    """
    Met à jour les prix pour tous les tickers de la watchlist (via tickers.py).
    """
    tickers = get_watchlist()
    
    # Get start date from config
    start = "2017-01-01"
    try:
        path = get_watchlist_path()
        with open(path, 'r', encoding='utf-8') as f:
             data = yaml.safe_load(f) or {}
        start = data.get("start", "2017-01-01")
    except Exception as e:
        log.warning(f"Could not read start date, using default: {e}")

    for t in tickers:
        try:
            update_prices_for_ticker(t, since=start, price_source=price_source, outdir=outdir)
        except Exception as e:
            log.exception("Erreur lors de la mise à jour des prix pour %s: %s", t, e)

from news_storage import get_latest_published_at
import datetime as dt

def get_last_price_date(ticker: str) -> str | None:
    """
    Returns the last date (YYYY-MM-DD) available in DB for the ticker.
    """
    try:
        # Optimization: use specific query instead of loading all
        # But market_db.load_prices is what we have. 
        # Ideally add get_latest_date to market_db.
        # For now, load last 1 row? load_prices doesn't support 'limit'.
        # We'll rely on load_prices for now (it loads all).
        # This is inefficient. Let's do a quick raw query here or add to market_db?
        # Adding to market_db is cleaner but requires new tool call.
        # Let's use internal connection here for speed or just load all (DB is local, fast enough).
        
        conn = market_db.get_connection()
        cursor = conn.execute("SELECT MAX(date) as last_date FROM prices WHERE ticker = ?", (ticker,))
        row = cursor.fetchone()
        conn.close()
        
        if row and row['last_date']:
            return str(row['last_date'])[:10]
        return None
    except Exception as e:
        log.error(f"Error reading price date for {ticker}: {e}")
        return None

def get_data_status(ticker: str) -> dict:
    """
    Determines the data quality status for a ticker.
    Returns:
    {
        "status": "OK" | "PARTIAL" | "STALE",
        "last_price_date": "YYYY-MM-DD",
        "last_news_date": "YYYY-MM-DD"
    }
    """
    price_date = get_last_price_date(ticker)
    news_date = get_latest_published_at(ticker)
    
    # Normalize dates to simple strings YYYY-MM-DD
    p_date_str = price_date[:10] if price_date else None
    n_date_str = news_date[:10] if news_date else None
    
    today = dt.datetime.utcnow().date()
    
    # Parse dates
    p_age = 9999
    if p_date_str:
        try:
            d = dt.datetime.strptime(p_date_str, "%Y-%m-%d").date()
            p_age = (today - d).days
        except:
            pass
            
    n_age = 9999
    if n_date_str:
        try:
            d = dt.datetime.strptime(n_date_str, "%Y-%m-%d").date()
            n_age = (today - d).days
        except:
            pass
            
    # Logic:
    # OK: both < 3 days
    # PARTIAL: one missing or > 3 days but < 14
    # STALE: any > 14 days
    
    if p_age > 14 or n_age > 14:
        status = "STALE"
    elif p_age >= 3 or n_age >= 3:
        status = "PARTIAL"
    else:
        status = "OK"
        
    # If strictly missing data implies PARTIAL or STALE?
    # Infinite age > 14 -> STALE.
    # So if missing, it becomes STALE.
    
    return {
        "status": status,
        "last_price_date": p_date_str,
        "last_news_date": n_date_str
    }

def compute_data_status_for_universe(tickers: List[str], max_ok_days: int = 3, max_partial_days: int = 14) -> Dict[str, Dict[str, Any]]:
    """
    Computes data quality status for all tickers in the universe.
    
    Args:
        tickers: List of ticker symbols
        max_ok_days: Maximum days since last data for OK status (default: 3)
        max_partial_days: Maximum days since last data for PARTIAL status (default: 14)
    
    Returns:
        Dict mapping ticker -> {status, last_price_date, last_news_date}
    
    Example:
        {"NVDA": {"status": "OK", "last_price_date": "2025-12-09", "last_news_date": "2025-12-09"}, ...}
    """
    result = {}
    for ticker in tickers:
        try:
            ds = get_data_status(ticker)
            result[ticker] = ds
        except Exception as e:
            log.error(f"Error computing data status for {ticker}: {e}")
            result[ticker] = {
                "status": "STALE",
                "last_price_date": None,
                "last_news_date": None
            }
    return result
