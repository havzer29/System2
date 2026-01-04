"""
Portfolio Performance Engine (P1.1 Audit & P1.0 Core)
Handles persistent portfolio tracking, NAV calculation, and position management.
Includes P1.1 Robustness: Canonical Dates, Audit Invariants, Controlled Rebalance.
"""

import os
import logging
import pandas as pd
import numpy as np
import datetime as dt
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import yfinance as yf

# Constants
PORTFOLIO_DIR = Path("data/portfolio")
PRICES_DIR = Path("data/prices")
SIGNALS_FILE = Path("data/signals/signals_history.csv")
CAPITAL_INITIAL = 1_000_000.0
BENCHMARK_TICKER = "QQQ" # Used for canonical market date

# Configure logging
log = logging.getLogger(__name__)

def _ensure_portfolio_dir():
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)

# --- P1.1 Robustness: Dates ---

def get_market_asof_date() -> str:
    """
    Returns the canonical market date (last trading day).
    Prioritizes BENCHMARK_TICKER pricing file.
    Fallback: System date (UTC).
    """
    path = PRICES_DIR / f"{BENCHMARK_TICKER}.csv"
    if path.exists():
        try:
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            if not df.empty:
                last_dt = df.index[-1]
                # If index is legit datetime
                if isinstance(last_dt, (pd.Timestamp, dt.datetime)):
                    return str(last_dt.date())
                # If string
                return str(last_dt)[:10]
        except Exception:
            pass
            
    # Fallback to system date
    return dt.datetime.utcnow().strftime("%Y-%m-%d")

# --- IO Persistence ---

def load_positions_current() -> pd.DataFrame:
    path = PORTFOLIO_DIR / "positions_current.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
        return df
    except Exception as e:
        log.error(f"Error loading positions_current: {e}")
        return pd.DataFrame()

def save_positions_current(df: pd.DataFrame):
    _ensure_portfolio_dir()
    path = PORTFOLIO_DIR / "positions_current.csv"
    df.to_csv(path, index=False)

def load_nav_history() -> pd.DataFrame:
    path = PORTFOLIO_DIR / "nav_history.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
        return df
    except Exception as e:
        log.error(f"Error loading nav_history: {e}")
        return pd.DataFrame()

def append_nav_row(row: dict):
    """
    P1.1: Strict Anti-Duplication and Conflict Logging.
    """
    _ensure_portfolio_dir()
    df = load_nav_history()
    
    date_str = str(row.get("date"))
    
    if not df.empty and "date" in df.columns:
        # Check if date exists
        existing_row = df[df["date"].astype(str) == date_str]
        
        if not existing_row.empty:
            # Check for divergence
            old_nav = float(existing_row.iloc[0]["nav"])
            new_nav = float(row["nav"])
            
            diff_pct = abs(new_nav - old_nav) / old_nav if old_nav > 0 else 0.0
            
            if diff_pct > 0.0005: # > 0.05% difference
                msg = f"NAV Conflict for {date_str}: Old={old_nav}, New={new_nav}, Diff={diff_pct:.4%}"
                log.warning(msg)
                
                # Log to conflict file
                conflict_file = PORTFOLIO_DIR / "nav_conflicts.log"
                with open(conflict_file, "a") as f:
                    f.write(f"{dt.datetime.utcnow().isoformat()} - {msg}\n")
            else:
                log.info(f"NAV row for {date_str} exists and is consistent. Skipping.")
                
            return # Do not append duplicate date

    new_row = pd.DataFrame([row])
    if df.empty:
        df = new_row
    else:
        df = pd.concat([df, new_row], ignore_index=True)
        
    path = PORTFOLIO_DIR / "nav_history.csv"
    df.to_csv(path, index=False)


# --- Pricing ---

def get_latest_price(ticker: str) -> Tuple[float, str]:
    """
    Get latest price for ticker.
    1. Read local CSV.
    2. If stale (older than today/yesterday) or missing, fetch yfinance and update CSV.
    Returns (price, date_str).
    """
    path = PRICES_DIR / f"{ticker}.csv"
    
    today = dt.datetime.utcnow().date()
    
    price = 0.0
    date_str = "1900-01-01"
    df = pd.DataFrame()
    
    # 1. Try Local
    if path.exists():
        try:
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            if not df.empty:
                last_dt = df.index[-1]
                if isinstance(last_dt, (pd.Timestamp, dt.datetime)):
                   last_date = last_dt.date()
                else:
                   last_date = dt.datetime.strptime(str(last_dt)[:10], "%Y-%m-%d").date()
                
                date_str = str(last_date)
                
                # Get close
                cols = [c.lower() for c in df.columns]
                if "adj_close" in cols:
                     price = float(df.iloc[-1, cols.index("adj_close")])
                elif "close" in cols:
                     price = float(df.iloc[-1, cols.index("close")])
                     
                if last_date >= today:
                    return price, date_str
                    
        except Exception as e:
            log.warning(f"Error reading price CSV for {ticker}: {e}")
            
    # 2. Fetch yfinance if needed
    try:
        log.info(f"Fetching latest price for {ticker} via yfinance...")
        t = yf.Ticker(ticker)
        hist = t.history(period="5d")
        
        if not hist.empty:
            hist = hist.rename(columns={"Close": "close", "Adj Close": "adj_close", "Open": "open", "High": "high", "Low": "low", "Volume": "volume"})
            hist.columns = [c.lower() for c in hist.columns]
            
            if "adj_close" not in hist.columns and "close" in hist.columns:
                hist["adj_close"] = hist["close"]
                
            last_dt = hist.index[-1].date()
            if "adj_close" in hist.columns:
                n_price = float(hist["adj_close"].iloc[-1])
            else:
                 n_price = float(hist["close"].iloc[-1])
            
            n_date_str = str(last_dt)
            
            if not df.empty:
                if df.index.tz is not None and hist.index.tz is None:
                    hist.index = hist.index.tz_localize(df.index.tz)
                elif df.index.tz is None and hist.index.tz is not None:
                    hist.index = hist.index.tz_convert(None)
                
                combined = pd.concat([df, hist])
                combined = combined[~combined.index.duplicated(keep='last')]
                combined = combined.sort_index()
                combined.to_csv(path)
                return n_price, n_date_str
            else:
                hist.to_csv(path)
                return n_price, n_date_str

    except Exception as e:
        log.warning(f"Failed to fetch yfinance for {ticker}: {e}")
        return price, date_str

    return price, date_str

# --- Logic ---

def build_positions_from_signals(capital: float, asof_date: str) -> pd.DataFrame:
    """
    Rebalance logic: Read latest signals -> Create target portfolio.
    P1.1 Upgrade: 
    - Use `asof_date` for entry price locking.
    """
    if not SIGNALS_FILE.exists():
        log.warning("Signals file not found. Initialize empty.")
        return pd.DataFrame(columns=["ticker", "asof_date", "target_weight", "target_usd", "entry_price", "qty", "side"])
        
    try:
        df_sig = pd.read_csv(SIGNALS_FILE, parse_dates=["date"])
        if df_sig.empty:
            return pd.DataFrame()
            
        # P1.0 Fix: Get latest signal for each ticker
        latest_sigs = df_sig.sort_values("date").groupby("ticker").tail(1).copy()
        
        positions = []
        
        for _, row in latest_sigs.iterrows():
            ticker = row["ticker"]
            w_raw = row.get("weight_raw", 0.0)
            pos = row.get("position", 0)
            w = w_raw * pos
            log.info(f"DEBUG REBAL: {ticker} raw={w_raw} pos={pos} w={w}")
            
            if abs(w) < 0.01:
                continue
                
            price, _ = get_latest_price(ticker)
            if price <= 0:
                log.warning(f"Price 0/NaN for {ticker}, cannot allocate.")
                continue
                
            target_usd = w * capital
            qty = target_usd / price
            side = "LONG" if w > 0 else "SHORT"
            
            positions.append({
                "asof_date": asof_date,
                "ticker": ticker,
                "target_weight": w,
                "target_usd": target_usd,
                "entry_price": price, # Locked at rebalance
                "qty": qty,
                "side": side
            })
            
        return pd.DataFrame(positions)
        
    except Exception as e:
        log.error(f"Error building positions: {e}")
        return pd.DataFrame()

def mark_to_market(positions_df: pd.DataFrame, current_date: Optional[str] = None):
    """
    Calculate current NAV.
    """
    if current_date is None:
        current_date = dt.datetime.utcnow().strftime("%Y-%m-%d")
        
    if positions_df.empty:
         hist = load_nav_history()
         if not hist.empty:
             last_nav = float(hist.iloc[-1]["nav"])
         else:
             last_nav = CAPITAL_INITIAL
             
         nav_row = {
            "date": current_date,
            "nav": last_nav,
            "cash": last_nav,
            "gross_exposure": 0.0,
            "net_exposure": 0.0,
            "daily_pnl": 0.0,
            "cum_pnl": last_nav - CAPITAL_INITIAL,
            "drawdown": 0.0,
            "n_positions": 0
         }
         return nav_row, pd.DataFrame()

    total_mkt_value = 0.0
    total_cost_basis = 0.0
    
    mark_rows = []
    
    for _, row in positions_df.iterrows():
        ticker = row["ticker"]
        qty = row["qty"]
        side = row["side"]
        entry = row["entry_price"]
        
        # Current Price
        curr_price, _ = get_latest_price(ticker)
        if curr_price <= 0: curr_price = entry
        
        cost = row["target_usd"]
        pnl = (curr_price - entry) * qty
        mkt_val = cost + pnl
        
        total_cost_basis += cost
        total_mkt_value += mkt_val
        
        pnl_pct = (pnl / abs(cost)) if abs(cost) > 0 else 0.0
        
        mark_rows.append({
            "date": current_date,
            "ticker": ticker,
            "qty": qty,
            "entry_price": entry,
            "last_price": curr_price,
            "market_value": mkt_val,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "side": side
        })
        
    mark_df = pd.DataFrame(mark_rows)
    
    # Cash Logic (Heuristic from P1.0)
    hist = load_nav_history()
    # Find NAV base
    nav_base = CAPITAL_INITIAL
    asof_date = current_date
    
    if not positions_df.empty:
        asof_date = positions_df["asof_date"].iloc[0]
        
    if not hist.empty:
        # Try to find exactly asof_date nav
        base_rows = hist[hist["date"] == str(asof_date)]
        if not base_rows.empty:
            nav_base = float(base_rows.iloc[0]["nav"])
        else:
             # Fallback to last known
             nav_base = float(hist.iloc[-1]["nav"])
             
    current_pnl_sum = mark_df["pnl"].sum() if not mark_df.empty else 0.0
    curr_nav = nav_base + current_pnl_sum
    cash = nav_base - total_cost_basis
    
    # Stats
    gross = mark_df["market_value"].abs().sum() if not mark_df.empty else 0.0
    net = mark_df["market_value"].sum() if not mark_df.empty else 0.0
    
    prev_nav = nav_base
    daily_pnl = curr_nav - float(hist.iloc[-1]["nav"]) if not hist.empty else 0.0
    cum_pnl = curr_nav - CAPITAL_INITIAL
    
    max_nav = hist["nav"].max() if not hist.empty else CAPITAL_INITIAL
    max_nav = max(max_nav, curr_nav)
    dd = (curr_nav / max_nav) - 1.0
    
    if not mark_df.empty and curr_nav > 0:
        mark_df["weight"] = mark_df["market_value"] / curr_nav
        
    nav_row = {
        "date": current_date,
        "nav": round(curr_nav, 2),
        "cash": round(cash, 2),
        "gross_exposure": round(gross, 2),
        "net_exposure": round(net, 2),
        "daily_pnl": round(daily_pnl, 2),
        "cum_pnl": round(cum_pnl, 2),
        "drawdown": round(dd, 4),
        "n_positions": len(mark_df)
    }
    
    return nav_row, mark_df

# --- P1.1 Robustness: Audit ---

def validate_portfolio_state(nav_row: dict, mark_df: pd.DataFrame) -> List[str]:
    """
    P1.1: Audit invariants.
    Returns list of warning messages.
    """
    warnings = []
    
    # 1. Gross vs Net Safety
    gross = nav_row.get("gross_exposure", 0.0)
    nav = nav_row.get("nav", 1.0)
    
    if nav > 0:
        leverage = gross / nav
        if leverage > 2.0: # Hard limit 2x
            warnings.append(f"High Leverage: {leverage:.2f}x")
            
    # 2. NAV Integrity
    model_sum = nav_row.get("cash", 0.0) + nav_row.get("net_exposure", 0.0)
    # Note: net_exposure = sum(mkt_val).
    # NAV = Cash + Sum(MktVal).
    # Check consistency
    if abs(model_sum - nav) > (nav * 0.001): # 0.1% tolerance
        warnings.append(f"NAV Accounting Mismatch: NAV={nav}, Calc={model_sum}")
        
    # 3. Position Integrity
    if not mark_df.empty:
        for _, row in mark_df.iterrows():
            if row["side"] == "LONG" and row["qty"] < 0:
                warnings.append(f"Invariant Fail: LONG position {row['ticker']} has negative Qty")
            if row["side"] == "SHORT" and row["qty"] > 0:
                 warnings.append(f"Invariant Fail: SHORT position {row['ticker']} has positive Qty")
            if row["last_price"] <= 0:
                warnings.append(f"Stale/Zero Price for {row['ticker']}")

    return warnings

# --- P1.1: Rebalance ---

def rebalance_portfolio(capital: Optional[float] = None) -> Dict:
    """
    Triggers a manual rebalance.
    1. Determine Canonical Date.
    2. Build new positions (re-read signals).
    3. Save new positions_current.csv.
    4. Mark to market.
    5. Append NAV.
    """
    canon_date = get_market_asof_date()
    log.info(f"Rebalancing Portfolio to Canonical Date: {canon_date}")
    
    hist = load_nav_history()
    last_nav = float(hist.iloc[-1]["nav"]) if not hist.empty else CAPITAL_INITIAL
    
    use_cap = capital if capital else last_nav
    
    # Create new positions state
    pos = build_positions_from_signals(use_cap, canon_date)
    save_positions_current(pos)
    
    # Update NAV immediately
    nav_row, mark_df = mark_to_market(pos, canon_date)
    
    # Audit
    audit_warns = validate_portfolio_state(nav_row, mark_df)
    
    append_nav_row(nav_row)
    
    # Save mark
    mark_df.to_csv(PORTFOLIO_DIR / "positions_mark.csv", index=False)
    
    return {
        "status": "OK" if not audit_warns else "WARNING",
        "warnings": audit_warns,
        "nav_row": nav_row
    }

def portfolio_update_on_server_start():
    """
    Main sequence (Updated P1.1):
    Uses Canonical Market Date.
    """
    log.info("Starting Portfolio Update (P1.1)...")
    
    pos = load_positions_current()
    
    # P1.1: Use canonical market date
    today_canon = get_market_asof_date()
    
    if pos.empty:
        log.info("No current positions found. Building from latest signals...")
        hist = load_nav_history()
        cap = float(hist.iloc[-1]["nav"]) if not hist.empty else CAPITAL_INITIAL
        
        pos = build_positions_from_signals(cap, today_canon)
        save_positions_current(pos)
        
    nav_row, mark_df = mark_to_market(pos, today_canon)
    
    # P1.1: Audit
    warns = validate_portfolio_state(nav_row, mark_df)
    if warns:
        log.warning(f"Portfolio Audit Warnings: {warns}")
    
    append_nav_row(nav_row)
    
    _ensure_portfolio_dir()
    mark_df.to_csv(PORTFOLIO_DIR / "positions_mark.csv", index=False)
    
    log.info(f"PORTFOLIO NAV UPDATED: date={nav_row['date']} nav={nav_row['nav']} n_positions={nav_row['n_positions']}")
    return nav_row
