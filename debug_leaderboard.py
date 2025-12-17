import sys
import json
import pandas as pd
from pathlib import Path

# Add current directory to path
sys.path.append(".")

from market_data import load_watchlist
from unified_system import load_per_ticker_kpi, get_latest_signal

def debug_leaderboard():
    print("Loading watchlist...")
    try:
        wl = load_watchlist()
        print(f"Watchlist loaded: {wl}")
        tickers = wl.get("tickers", []) if isinstance(wl, dict) else wl
        print(f"Tickers: {tickers}")
    except Exception as e:
        print(f"Error loading watchlist: {e}")
        return

    print("Loading KPI...")
    try:
        df_kpi = load_per_ticker_kpi()
        print(f"KPI loaded, shape: {df_kpi.shape}")
    except Exception as e:
        print(f"Error loading KPI: {e}")

    leaderboard = []
    for t in tickers:
        print(f"Processing {t}...")
        try:
            meta_path = Path("models") / t / "metadata.json"
            meta = {}
            if meta_path.exists():
                with open(meta_path, "r") as f:
                    meta = json.load(f)
            
            kpi_row = df_kpi[df_kpi["ticker"] == t]
            sharpe = float(kpi_row["sharpe"].iloc[0]) if not kpi_row.empty and not pd.isna(kpi_row["sharpe"].iloc[0]) else None
            
            last_sig = get_latest_signal(t)
            prob = last_sig["prob_up"] if last_sig else None
            
            entry = {
                "ticker": t,
                "stage": meta.get("stage"),
                "prob_up": prob,
                "sharpe": sharpe
            }
            leaderboard.append(entry)
            print(f"Entry for {t}: {entry}")
        except Exception as e:
            print(f"Error processing {t}: {e}")

    print(f"Leaderboard size: {len(leaderboard)}")
    print(json.dumps(leaderboard, indent=2))

if __name__ == "__main__":
    debug_leaderboard()
