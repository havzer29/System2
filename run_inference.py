import pandas as pd
import sys
import os
from pathlib import Path
import logging

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# Import existing modules
try:
    import cli
    import validate_portfolio
    import portfolio_backtest
except ImportError as e:
    log.error(f"Import Error: {e}")
    sys.exit(1)

def run_ticker_inference(ticker):
    log.info(f"--- Processing {ticker} ---")
    input_path = f"data/impact/impact_{ticker}_expanded.csv"
    aligned_path = f"data/impact/impact_{ticker}_shifted_open.csv"
    outdir = f"data/inference/{ticker}_real"
    
    # 1. Align Data
    log.info(f"Aligning data from {input_path}...")
    try:
        if not os.path.exists(input_path):
            log.error(f"Input file {input_path} not found.")
            return

        df = pd.read_csv(input_path)
        
        # Assuming 'published' is the column
        if 'published' in df.columns:
            df['published'] = pd.to_datetime(df['published'], errors='coerce')
            df = df.dropna(subset=['published'])
            
            # Target: J+1 13:30 ET
            # 1. Convert to ET
            if df['published'].dt.tz is None:
                 df['published'] = df['published'].dt.tz_localize('UTC')
            df['published'] = df['published'].dt.tz_convert('US/Eastern')
            
            # 2. Add 1 day
            df['date'] = (df['published'] + pd.Timedelta(days=1)).dt.normalize()
            # 3. Filter columns
            df = df[['date', 'impact_score', 'impact_label', 'title']]
            
            # Save aligned
            os.makedirs(os.path.dirname(aligned_path), exist_ok=True)
            df.to_csv(aligned_path, index=False)
            log.info(f"Aligned data saved to {aligned_path}")
        else:
            log.error("Column 'published' not found in input.")
            return

    except Exception as e:
        log.error(f"Alignment failed: {e}")
        return

    # 2. Micro-Grid Search
    param_grid = {
        'hedge': [0.0],
        'rebalance': ['daily'],
        'ema': [1, 3, 5],
        'eps': [0.0],
        'hold_days': [1, 2],
        'agg_window': [1],
        'training_span': ['5D'],
        'test_span': ['2D']
    }
    
    from itertools import product
    from portfolio_backtest import build_daily_signal
    
    keys = list(param_grid.keys())
    values = list(param_grid.values())
    combinations = list(product(*values))
    
    results = []
    
    for i, combo in enumerate(combinations):
        params = dict(zip(keys, combo))
        
        try:
            signal_series = build_daily_signal(
                aligned_path, 
                ema_n=params['ema'], 
                agg_window=params['agg_window'], 
                eps=params['eps'], 
                hold_days=params['hold_days'],
                since=None
            )
            
            print(f"DEBUG: {ticker} Params: {params} Signal Len: {len(signal_series)}")
            
            if not signal_series.empty:
                last_date = signal_series.index[-1]
                last_weight = signal_series.iloc[-1]
                print(f"DEBUG: Last Date: {last_date}, Weight: {last_weight}")
                
                results.append({
                    'params': params,
                    'last_date': last_date,
                    'last_weight': last_weight
                })
            else:
                 print(f"DEBUG: Signal series empty for {ticker} with params {params}")
                
        except Exception as e:
            log.error(f"Config failed: {e}")
            continue

    # 3. Analyze Results
    if not results:
        log.error(f"No results generated for {ticker}.")
        return

    df_res = pd.DataFrame(results)
    avg_weight = df_res['last_weight'].mean()
    
    call = "NEUTRAL"
    if avg_weight > 0.05:
        call = "LONG"
    elif avg_weight < -0.05:
        call = "SHORT"
        
    print(f"\n>>> {ticker} Final Call: {call} (Avg Weight: {avg_weight:.4f})")

def main():
    tickers = ['NVDA', 'AMD', 'INTC', 'MSFT', 'GOOGL', 'TSM', 'AVGO', 'META']
    for t in tickers:
        run_ticker_inference(t)

if __name__ == "__main__":
    main()
