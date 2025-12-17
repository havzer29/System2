from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Any, List

import pandas as pd
import yaml

from portfolio_backtest import load_prices
from utils_io import ensure_outdir_and_write

log = logging.getLogger(__name__)


def load_watchlist(path: str | Path = "watchlist.yaml") -> Dict[str, Any]:
    """
    Charge la watchlist YAML.

    Structure attendue :
    tickers: [NVDA, AMD, ...]
    start: "2017-01-01"
    benchmark: "QQQ"   # optionnel
    training:
      window_years: 2
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"watchlist.yaml introuvable à {p.resolve()}")
    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    tickers = data.get("tickers", [])
    if not tickers:
        raise ValueError("watchlist.yaml doit contenir une clé 'tickers' non vide.")
    return data


def update_prices_for_ticker(
    ticker: str,
    since: str | None,
    price_source: str = "stooq",
    outdir: str | Path = "data/prices",
) -> Path:
    """
    Récupère l'historique de prix pour 'ticker' depuis 'since' et l'enregistre
    dans data/prices/{ticker}.csv (index = date UTC, colonne 'adj_close').
    """
    log.info("Mise à jour des prix pour %s depuis %s via %s", ticker, since, price_source)
    df = load_prices(ticker, since=since, source=price_source)
    if df.empty:
        log.warning("Aucune donnée de prix récupérée pour %s", ticker)

    outdir = Path(outdir)
    outpath = outdir / f"{ticker}.csv"

    def _write_csv(path: Path, frame: pd.DataFrame) -> None:
        frame.to_csv(path, index=True)

    ensure_outdir_and_write(outpath, _write_csv, df)
    log.info("✓ %s lignes sauvegardées pour %s dans %s", len(df), ticker, outpath)
    return outpath


def update_all_prices(
    watchlist_path: str | Path = "watchlist.yaml",
    price_source: str = "stooq",
    outdir: str | Path = "data/prices",
) -> None:
    """
    Met à jour les prix pour tous les tickers de la watchlist.
    Pour l’instant, on re-télécharge l’historique complet à partir de 'start'
    à chaque run (simple et robuste).
    """
    wl = load_watchlist(watchlist_path)
    tickers: List[str] = wl.get("tickers", [])
    start: str = wl.get("start", "2017-01-01")

    for t in tickers:
        try:
            update_prices_for_ticker(t, since=start, price_source=price_source, outdir=outdir)
        except Exception as e:
            log.exception("Erreur lors de la mise à jour des prix pour %s: %s", t, e)

from news_storage import get_latest_published_at
import datetime as dt

def get_last_price_date(ticker: str) -> str | None:
    """
    Returns the last date (YYYY-MM-DD) available in the price CSV for the ticker.
    Returns None if file not found or empty.
    """
    path = Path("data/prices") / f"{ticker}.csv"
    if not path.exists():
        return None
    try:
        # Read only the last few lines to be fast, or just read index
        # Using pandas with iterator to just get tail might be overkill, 
        # but reading full file for large history is slow? 
        # History is not THAT huge (couple MBs max).
        df = pd.read_csv(path, index_col=0)
        if df.empty:
            return None
        return str(df.index[-1])[:10]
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
