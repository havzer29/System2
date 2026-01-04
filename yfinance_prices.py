import logging
import pandas as pd
import yfinance as yf
from pathlib import Path
from datetime import datetime
import time

# Configure logging
log = logging.getLogger(__name__)

CACHE_DIR = Path("data/yf_cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

def _get_cache_path(ticker: str) -> Path:
    return CACHE_DIR / f"{ticker}.csv"

def get_prices(tickers: list[str], start_date: str = None, end_date: str = None) -> dict[str, pd.DataFrame]:
    """
    Fetch prices for a list of tickers, using local cache first.
    Returns a dict {ticker: DataFrame}.
    DataFrame columns: date, open, adj_close (at least).
    """
    results = {}
    
    if start_date is None:
        start_date = "2020-01-01"
    
    for ticker in tickers:
        try:
            df = _fetch_single_ticker(ticker, start_date)
            results[ticker] = df
        except Exception as e:
            log.error(f"Failed to fetch prices for {ticker}: {e}")
            results[ticker] = pd.DataFrame()
            
    return results

def _fetch_single_ticker(ticker: str, start_date: str) -> pd.DataFrame:
    cache_path = _get_cache_path(ticker)
    now = datetime.utcnow()
    
    df_cache = pd.DataFrame()
    last_date = None
    
    # 1. Load Cache
    if cache_path.exists():
        try:
            df_cache = pd.read_csv(cache_path)
            if not df_cache.empty and "date" in df_cache.columns:
                # Use mixed format inference to handle ISO8601 or other formats robustly
                df_cache["date"] = pd.to_datetime(df_cache["date"], utc=True, format="mixed")
                df_cache = df_cache.sort_values("date")
                last_date = df_cache["date"].iloc[-1]
        except Exception as e:
            log.warning(f"Error reading cache for {ticker}, discarding cache: {e}")
            df_cache = pd.DataFrame()  # Critical: Discard bad cache to avoid type mismatch later
    # 2. Determine fetch range
    fetch_start = start_date
    if last_date is not None:
        if last_date.year < 2000:
            log.warning(f"Cache for {ticker} seems invalid (year {last_date.year}), discarding cache.")
            last_date = None
            df_cache = pd.DataFrame()
        else:
            fetch_start = (last_date + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
        
    # If fetch_start is in the future, skip
    if pd.to_datetime(fetch_start).date() > now.date():
        return df_cache
        
    # 3. Fetch from yfinance
    try:
        # Retry logic
        for attempt in range(2):
            try:
                # auto_adjust=True gives us Adj Close as 'Close' usually, but let's be explicit
                # We want Open (actual exec price) and Adj Close (valuation)
                # yfinance download with auto_adjust=True: returns Open, High, Low, Close (which is Adj Close), Volume
                # auto_adjust=False: returns Open, High, Low, Close, Adj Close, Volume
                
                # Use auto_adjust=False to get both authentic Open and Adjust Close
                # Force end date to be tomorrow to ensure we capture "today" even if intraday
                # Force end date to be tomorrow to ensure we capture "today" even if intraday
                fetch_end = (now + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
                
                # Check if fetch_end is in the past vs now? No, we just want [start, end)
                # If start=today, end=tomorrow, we get today.
                
                new_data = yf.download(ticker, start=fetch_start, end=fetch_end, progress=False, auto_adjust=False)
                
                if new_data.empty:
                    log.warning(f"yfinance returned empty data for {ticker} (start={fetch_start}, end={fetch_end})")
                    break
                    
                # Standardize columns
                # yfinance multi-level columns fix (if single ticker, it might be simple, if multi logic differs)
                if isinstance(new_data.columns, pd.MultiIndex):
                    new_data.columns = new_data.columns.droplevel(1) # Drop ticker level if present
                    
                # Rename to lowercase
                # Reset index FIRST to ensure Date becomes a column
                new_data = new_data.reset_index()

                # Rename to lowercase (this handles "Date" -> "date")
                new_data.columns = [c.lower().replace(" ", "_") for c in new_data.columns]
                
                # Ensure we have date as column
                if "date" in new_data.columns:
                    new_data["date"] = pd.to_datetime(new_data["date"], utc=True)
                elif "index" in new_data.columns:
                    # Fallback if index had no name
                    new_data = new_data.rename(columns={"index": "date"})
                    new_data["date"] = pd.to_datetime(new_data["date"], utc=True)
                
                # Keep only needed columns
                target_cols = ["date", "open", "adj_close", "volume"]
                # Fallback if adj_close missing (e.g. if auto_adjust=True was default in env)
                if "adj_close" not in new_data.columns and "close" in new_data.columns:
                     new_data["adj_close"] = new_data["close"]
                
                # Check for volume
                if "volume" not in new_data.columns:
                    new_data["volume"] = 0.0 # Default if missing
                
                # Filter what we need
                final_new = new_data[target_cols].copy()
                
                # Merge with cache
                if not df_cache.empty:
                    combined = pd.concat([df_cache, final_new])
                    combined = combined.drop_duplicates(subset=["date"], keep="last")
                    combined = combined.sort_values("date")
                else:
                    combined = final_new
                    
                # Save back to cache
                combined.to_csv(cache_path, index=False)
                return combined
                
            except Exception as e:
                if attempt == 1: raise e
                time.sleep(1)
                
    except Exception as e:
        log.warning(f"Failed to update yfinance data for {ticker}: {e}")
        return df_cache
        
    return df_cache

def get_latest_price(ticker: str) -> float:
    """Helper to get latest available Adj Close."""
    prices = get_prices([ticker])
    df = prices.get(ticker)
    if df is None or df.empty:
        return None
    return float(df["adj_close"].iloc[-1])
