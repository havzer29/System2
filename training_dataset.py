from __future__ import annotations

import logging
from pathlib import Path
from typing import List

import pandas as pd

from utils_io import ensure_outdir_and_write
from market_data import load_watchlist
from portfolio_backtest import load_prices

log = logging.getLogger(__name__)

def _load_dataset(ticker: str, dataset_dir: str | Path = "data/training") -> pd.DataFrame:
    dataset_dir = Path(dataset_dir)
    path = dataset_dir / f"{ticker}_dataset.csv"
    
    if not path.exists():
        raise FileNotFoundError(f"Dataset introuvable pour {ticker}: {path}")
        
    df = pd.read_csv(path, parse_dates=["session_date"])
    df = df.sort_values("session_date")
    return df

def _load_impact_shifted_open(ticker: str, impact_dir: str | Path = "data/impact") -> pd.DataFrame:
    impact_dir = Path(impact_dir)
    path = impact_dir / f"impact_{ticker}_shifted_open.csv"
    
    if not path.exists():
        log.warning(f"Aucun fichier impact_shifted_open pour {ticker} ({path}). Ticker sauté.")
        return pd.DataFrame()
    
    try:
        df = pd.read_csv(path)
    except Exception as e:
        log.warning(f"Erreur lecture CSV {path}: {e}")
        return pd.DataFrame()
        
    required = {"date", "impact_score"}
    if not required.issubset(df.columns):
        log.warning(f"Colonnes manquantes dans {path} (attendu {required}, reçu {df.columns}). Ticker sauté.")
        return pd.DataFrame()
        
    try:
        df["date"] = pd.to_datetime(df["date"], utc=True, errors='coerce')
        if df["date"].isna().all():
             log.warning(f"Dates illisibles dans {path}. Ticker sauté.")
             return pd.DataFrame()
        df = df.dropna(subset=["date"])
        df["session_date"] = df["date"].dt.date
    except Exception as e:
        log.warning(f"Erreur parsing dates {path}: {e}")
        return pd.DataFrame()
        
    return df

def _build_news_features(df: pd.DataFrame, windows: List[int] | None = None) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    
    if windows is None:
        windows = [1, 3, 5]
        
    # Group by session_date
    daily = df.groupby("session_date").agg(
        count=("impact_score", "count"),
        mean_score=("impact_score", "mean")
    )
    daily.index = pd.to_datetime(daily.index)
    daily = daily.sort_index()
    
    features = pd.DataFrame(index=daily.index)
    
    for w in windows:
        features[f"count_{w}d"] = daily["count"].rolling(window=w, min_periods=1).sum()
        features[f"score_mean_{w}d"] = daily["mean_score"].rolling(window=w, min_periods=1).mean()
        features[f"score_ema_{w}d"] = daily["mean_score"].ewm(span=w, adjust=False, min_periods=1).mean()
        
    features = features.dropna()
    features.index.name = "session_date"
    return features

def _build_price_labels(ticker: str, since: str, price_source: str = "stooq") -> pd.DataFrame:
    try:
        prices = load_prices(ticker, since=since, source=price_source)
    except Exception as e:
        log.warning(f"Erreur load_prices pour {ticker}: {e}")
        return pd.DataFrame()
        
    if prices.empty:
        log.warning(f"Aucune donnée de prix pour {ticker}. Ticker sauté.")
        return pd.DataFrame()
        
    prices = prices.sort_index()
    prices["return_1d"] = prices["adj_close"].pct_change().shift(-1)
    prices["session_date"] = prices.index.date
    
    labels = prices[["session_date", "return_1d"]].copy()
    labels = labels.dropna(subset=["return_1d"])
    labels = labels.set_index("session_date")
    
    # Handle duplicates
    labels = labels[~labels.index.duplicated(keep='last')]
    
    return labels

def build_dataset_for_ticker(
    ticker: str,
    start: str = "2017-01-01",
    impact_dir: str | Path = "data/impact",
    price_source: str = "stooq",
    outdir: str | Path = "data/training",
    training_window_years: int | None = None,
) -> Path | None:
    
    log.info(f"Construction du dataset de training pour {ticker}")
    
    df_impact = _load_impact_shifted_open(ticker, impact_dir)
    if df_impact.empty:
        # Already logged warning in _load_impact_shifted_open
        return None
    
    df_features = _build_news_features(df_impact)
    if df_features.empty:
        log.warning(f"Pas de features news pour {ticker}. Ticker sauté.")
        return None
        
    df_labels = _build_price_labels(ticker, since=start, price_source=price_source)
    if df_labels.empty:
        log.warning(f"Pas de labels (prix) exploitables pour {ticker}. Ticker sauté.")
        return None
        
    df_labels.index = pd.to_datetime(df_labels.index)
    
    dataset = df_features.join(df_labels, how="inner")
    
    if dataset.empty:
        log.warning(f"Dataset vide pour {ticker} après fusion features/prix (pas de dates communes). Ticker sauté.")
        return None
        
    dataset["y"] = (dataset["return_1d"] > 0).astype(int)
    dataset = dataset.dropna()
    
    # v1.8: Filtre fenêtre glissante & QA
    n_before = len(dataset)
    if training_window_years is not None and not dataset.empty:
        max_date = dataset.index.max()
        cutoff_date = max_date - pd.DateOffset(years=training_window_years)
        dataset = dataset[dataset.index >= cutoff_date]
        
    n_after = len(dataset)
    log.info(
        "Dataset %s : %s lignes avant filtre, %s lignes après filtre %s.",
        ticker, n_before, n_after, f"{training_window_years} ans" if training_window_years else "(aucune fenêtre)",
    )
    
    if dataset.empty:
        log.warning(f"Dataset vide pour {ticker} après dropna. Ticker sauté.")
        return None

    outdir = Path(outdir)
    outfile = outdir / f"{ticker}_dataset.csv"
    
    ensure_outdir_and_write(outfile, dataset.to_csv, index_label="session_date")
    
    log.info(f"✓ Dataset {outfile} sauvegardé ({len(dataset)} lignes)")
    return outfile

def build_all_datasets(
    watchlist_path: str | Path = "watchlist.yaml",
    impact_dir: str | Path = "data/impact",
    price_source: str = "stooq",
    outdir: str | Path = "data/training",
) -> dict:
    
    try:
        wl = load_watchlist(watchlist_path)
        tickers = wl.get("tickers", []) if isinstance(wl, dict) else wl
        start = wl.get("start_date", "2017-01-01") if isinstance(wl, dict) else "2017-01-01"
        
        # v1.8: Récupérer la config training
        training_conf = wl.get("training", {}) if isinstance(wl, dict) else {}
        window_years = training_conf.get("window_years")

    except Exception as e:
        log.error(f"Erreur chargement watchlist: {e}")
        return {'success': [], 'failed': []}

    stats = {'success': [], 'failed': []}
    for t in tickers:
        try:
            path = build_dataset_for_ticker(t, start, impact_dir, price_source, outdir, training_window_years=window_years)
            if path:
                stats['success'].append(t)
            else:
                log.info(f"Ticker {t} ignoré (pas de dataset exploitable).")
                stats['failed'].append(t)
        except Exception as e:
            log.exception(f"Erreur inattendue lors de la construction du dataset pour {t}: {e}")
            stats['failed'].append(t)
            continue
            
    return stats
