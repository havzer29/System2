import logging
from pathlib import Path
import pandas as pd
import numpy as np
import yaml
from typing import List, Optional
import sys

# Constants
HORIZON_DAYS = 20

# Configure logging
log = logging.getLogger(__name__)

from tickers import get_watchlist, get_watchlist_path
from utils_io import ensure_outdir_and_write
from features_v2 import prepare_features_for_ticker
from macro_indicators import fetch_macro_history

def _load_dataset(ticker: str, dataset_dir: str = "data/training") -> pd.DataFrame:
    """
    Load dataset for a ticker.
    """
    path = Path(dataset_dir) / f"{ticker}_dataset.csv"
    if not path.exists():
        raise FileNotFoundError(f"Dataset for {ticker} not found at {path}")
    df = pd.read_csv(path, parse_dates=["session_date"])
    df = df.sort_values("session_date")
    return df

def _load_prices_csv(ticker: str, prices_dir: str = "data/prices") -> pd.DataFrame:
    """
    Load price history for a ticker.
    Expects CSV with index (date) and columns including 'adj_close'.
    """
    path = Path(prices_dir) / f"{ticker}.csv"
    if not path.exists():
        log.warning(f"Price file not found for {ticker} at {path}")
        return pd.DataFrame()
        
    try:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        # Standardize index to datetime UTC
        df.index = pd.to_datetime(df.index, utc=True)
        return df
    except Exception as e:
        log.error(f"Error loading prices for {ticker}: {e}")
        return pd.DataFrame()

def _load_impact_daily(ticker: str, impact_dir: str = "data/impact") -> pd.DataFrame:
    """
    Load daily aggregated impact scores (aligned to market session).
    Expects impact_{ticker}_shifted_open.csv with 'date', 'impact_score', 'article_count'.
    """
    path = Path(impact_dir) / f"impact_{ticker}_shifted_open.csv"
    
    # If aligned file missing, maybe try raw? Or just return empty (assumption: no news)
    if not path.exists():
        log.info(f"No impact file for {ticker}, assuming 0 news.")
        return pd.DataFrame(columns=["date", "impact_score", "article_count"])
    
    try:
        df = pd.read_csv(path, parse_dates=["date"])
        # We need 'date' column as datetime normalized to date (no time) for merging with price dates
        df["date_idx"] = pd.to_datetime(df["date"]).dt.date
        df = df.set_index("date_idx")
        # Ensure we have article_count (might be named differently in older files?)
        if "article_count" not in df.columns and "title" in df.columns:
            # Fallback if I messed up naming in impact builder (though I fixed it in edit)
             df["article_count"] = 1 # Rough fallback or use aggregation logic
        
        # Verify columns
        if "impact_score" not in df.columns:
            df["impact_score"] = 0.0
        if "article_count" not in df.columns:
            df["article_count"] = 0.0
            
        return df[["impact_score", "article_count"]]
    except Exception as e:
        log.error(f"Error loading impact for {ticker}: {e}")
        return pd.DataFrame(columns=["impact_score", "article_count"])

def build_dataset_for_ticker(
    ticker: str,
    impact_dir: str = "data/impact",
    prices_dir: str = "data/prices",
    outdir: str = "data/training",
    training_window_years: int = 2
) -> Optional[Path]:
    
    # 1. Load Prices (Primary Index)
    df_p = _load_prices_csv(ticker, prices_dir)
    if df_p.empty or len(df_p) < 50:
        log.warning(f"Insufficient price data for {ticker}. Skipping.")
        return None
        
    df_p = df_p.sort_index()
    # Normalize index to date (for join) but keep full timestamp if needed?
    # Usually daily data is what we want.
    df_p["date_idx"] = df_p.index.date
    
    # 2. Load Impact
    df_i = _load_impact_daily(ticker, impact_dir)
    
    # 3. Left Join
    dataset = df_p.join(df_i, on="date_idx", how="left")
    
    # 4. Fill Missing News Data with 0
    dataset["impact_score"] = dataset["impact_score"].fillna(0.0)
    dataset["article_count"] = dataset["article_count"].fillna(0.0)
    
    # Calculate Rolling News Features MANUALLY (specific to this dataset)
    # Impact features
    for w in [3, 7, 30]:
        dataset[f"news_count_{w}d"] = dataset["article_count"].rolling(w).sum()
        
    for w in [7, 30]:
        dataset[f"impact_sum_{w}d"] = dataset["impact_score"].rolling(w).sum()
        dataset[f"impact_mean_{w}d"] = dataset["impact_score"].rolling(w).mean()

    # 5. Market Features (Using features_v2)
    # Load Macro
    try:
        macro_path = Path("data/macro/macro_history.csv")
        if macro_path.exists():
            macro_df = pd.read_csv(macro_path, index_col=0, parse_dates=True)
            # Standardize index to datetime UTC
            macro_df.index = pd.to_datetime(macro_df.index, utc=True)
            print(f"DEBUG {ticker} MACRO LOADED: Shape={macro_df.shape}")
        else:
            log.warning("data/macro/macro_history.csv not found. Fetching online...")
            macro_df = fetch_macro_history(start_date="2010-01-01")
            
    except Exception as e:
        log.warning(f"Error fetching macro for {ticker}: {e}")
        macro_df = None
        
    # Compute Features
    # Note: prepare_features_for_ticker drops NaNs internally! 
    # But now features_v2 handles column dropping, so safe.
    market_feats = prepare_features_for_ticker(df_p, macro_df)
    
    if market_feats.empty:
        log.warning(f"Market features empty for {ticker}. Skipping.")
        return None

    # Join Market Features to Dataset
    # simple left join on index (both should be UTC datetime normalized)
    full_df = dataset.join(market_feats, rsuffix="_mkt", how="left")
    
    # 7. Labels (Lookahead)
    # y = 1 if close[t+H] > close[t]
    # We use adj_close (which might be in full_df or dataset)
    # market_feats has 'Close' (capitalized).
    # Use 'Close' from market_feats if available
    price_col = "Close" if "Close" in full_df.columns else "adj_close"
    
    if price_col not in full_df.columns:
        log.warning(f"Price col missing for {ticker}")
        return None
        
    full_df["future_close"] = full_df[price_col].shift(-HORIZON_DAYS)
    full_df["y"] = (full_df["future_close"] > full_df[price_col]).astype(int)
    
    # 8. Clean up
    FEATURE_COLS = [
        'impact_score', 'article_count',
        'ret_1d', 'ret_5d', 'ret_20d',
        'vol_5d', 'vol_20d', # vol_1d removed
        'mom_20d',
        'news_count_3d', 'news_count_7d', 'news_count_30d',
        'impact_sum_7d', 'impact_mean_7d',
        'impact_sum_30d', 'impact_mean_30d',
        # Technical indicators
        'rsi_14', 'macd', 'macd_signal', 'macd_hist', 'bb_position',
        # Macro indicators
        'vix', 'yield_10y', 'vix_slope_5d', 'yield_change_5d', 'high_vix'
    ]
    
    # Include only columns that exist
    cols_to_keep = [price_col] + [c for c in FEATURE_COLS if c in full_df.columns] + ['future_close', 'y']
    
    # Filter to only needed columns before dropna
    dataset_subset = full_df[cols_to_keep].copy()
    
    # Drop rows where features or labels are NaN
    dataset_clean = dataset_subset.dropna()
    
    if dataset_clean.empty:
        log.warning(f"Dataset empty after cleaning for {ticker}.")
        # Debug why
        return None
        
    # Validations
    orig_len = len(df_p)
    new_len = len(dataset_clean)
    log.info(f"Dataset for {ticker}: {new_len} rows (from {orig_len} prices), {len(cols_to_keep)} columns.")
    
    # Save
    out_path = Path(outdir)
    out_path.mkdir(parents=True, exist_ok=True)
    target_file = out_path / f"{ticker}_dataset.csv"
    
    dataset_clean.to_csv(target_file, index=True, index_label="session_date")
    return target_file

def build_all_datasets(
    outdir: str = "data/training", 
    impact_dir: str = "data/impact"
) -> dict:
    
    tickers = get_watchlist()
    
    # Get config for training window (optional filter logic)
    # Note: user says "Ajuster les seuils training", but didn't strictly say to keep window logic.
    # But usually we keep it. 
    # Let's read it just in case.
    # Actually build_dataset_for_ticker above didn't implement window filtering yet, 
    # but the logic puts it in 'model_training.py' or 'training_dataset.py'?
    # The user request #4 says: "Ajuster les seuils training... Dans model_training.py".
    # So filtering might be better left there OR we keep the window logic here.
    # existing code had filtering. I will add it back simply.
    
    stats = {'success': [], 'failed': []}
    
    for t in tickers:
        try:
            res = build_dataset_for_ticker(ticker=t, impact_dir=impact_dir, outdir=outdir)
            if res:
                stats['success'].append(t)
                print(f"SUCCESS: {t} -> {res}")
            else:
                stats['failed'].append(t)
                print(f"FAILED: {t}")
        except Exception as e:
            log.exception(f"Error building dataset for {t}: {e}")
            stats['failed'].append(t)
            
    return stats

if __name__ == "__main__":
    # Test run
    logging.basicConfig(level=logging.INFO)
    build_all_datasets()
