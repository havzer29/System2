import logging
import sys
import pandas as pd
import datetime as dt
from pathlib import Path

from newsapi_fetch import fetch_all_tickers
from news_impact_builder import build_impact_for_all_tickers
from market_data import update_all_prices
from signal_generator import generate_kpi_for_ticker, run_ticker_inference
from monitoring import append_monitoring_snapshot
from notifications import send_daily_report, send_critical_alert
import time

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

from tickers import get_watchlist

TICKERS = get_watchlist()

def main():
    log.info("="*70)
    log.info("Starting daily update pipeline...")
    log.info("="*70)
    
    start_time = time.time()
    
    # Track stats per step
    summary = {}
    pipeline_status = "success"
    
    # --- Portfolio Ops (Start of Run) ---
    from portfolio_tracker import PortfolioTracker
    pt = PortfolioTracker()
    today_str = dt.datetime.utcnow().strftime('%Y-%m-%d')
    
    log.info("\n=== Step 0: Portfolio Execution (Real) ===")
    try:
        # 1. Fill Pending Orders (executed at today's Open)
        pt.fill_planned_orders(today_str)
        # 2. Compute NAV (mark-to-market at today's Close)
        pt.compute_daily_nav(today_str)
        summary['portfolio_exec'] = {'status': 'success'}
    except Exception as e:
        log.exception(f"Error in portfolio execution: {e}")
        summary['portfolio_exec'] = {'status': 'failed', 'error': str(e)}

    # 1. Fetch new articles from NewsAPI -> SQLite
    log.info("\n=== Step 1: Fetching News ===")
    try:
        news_stats = fetch_all_tickers(TICKERS)
        summary['news'] = news_stats
    except Exception as e:
        log.exception(f"Error fetching news: {e}")
        summary['news'] = {'success': [], 'failed': TICKERS}
        pipeline_status = "partial_failure"
        
    # 2. Rebuild impact CSVs from SQLite -> CSV
    log.info("\n=== Step 2: Building Impact ===")
    try:
        impact_stats = build_impact_for_all_tickers(TICKERS)
        summary['impact'] = impact_stats
    except Exception as e:
        log.exception(f"Error building impact files: {e}")
        summary['impact'] = {'success': [], 'failed': TICKERS}
        pipeline_status = "partial_failure"
        
    # 3. Update Prices
    log.info("\n=== Step 3: Updating Prices ===")
    price_stats = {'success': [], 'failed': []}
    try:
        update_all_prices(watchlist_path="watchlist.yaml", price_source="stooq")
        price_stats['success'] = TICKERS  # Assume all succeed if no exception
    except Exception as e:
        log.exception(f"Error updating prices: {e}")
        price_stats['failed'] = TICKERS
        pipeline_status = "partial_failure"
    summary['prices'] = price_stats

    # 3b. Rebuild Training Datasets (with updated news + prices)
    log.info("\n=== Step 3b: Rebuilding Training Datasets ===")
    try:
        from training_dataset import build_all_datasets
        dataset_stats = build_all_datasets()
        summary['datasets'] = dataset_stats
        log.info(f"Datasets rebuilt: {len(dataset_stats.get('success', []))} OK, "
                 f"{len(dataset_stats.get('failed', []))} failed")
    except Exception as e:
        log.exception(f"Error rebuilding datasets: {e}")
        summary['datasets'] = {'success': [], 'failed': TICKERS}
        pipeline_status = "partial_failure"

    # 3c. Retrain Models (updates Brier/AUC metrics)
    log.info("\n=== Step 3c: Retraining Models ===")
    try:
        from model_training import train_all_models
        train_stats = train_all_models()
        summary['models'] = train_stats
        log.info(f"Models trained: {len(train_stats.get('success', []))} OK, "
                 f"{len(train_stats.get('failed', []))} failed")
    except Exception as e:
        log.exception(f"Error training models: {e}")
        summary['models'] = {'success': [], 'failed': TICKERS}
        pipeline_status = "partial_failure"


    # 4. Generate Signals & KPI
    log.info("\n=== Step 4: Generating Signals & KPI ===")
    leaderboard = []
    kpi_stats = {'success': [], 'failed': []}
    
    # For snapshot
    snapshot_tickers = {}
    
    for t in TICKERS:
        try:
            # Update KPI (runs backtest)
            generate_kpi_for_ticker(t)
            
            # Get current signal for leaderboard
            inf = run_ticker_inference(t)
            if inf:
                leaderboard.append(inf)
                snapshot_tickers[t] = {
                    "signal": inf.get("signal"),
                    "weight": inf.get("weight"),  # Added weight for portfolio calculation
                    "prob_up": inf.get("weight"),  # Legacy field
                    "confidence": inf.get("confidence")
                }
                kpi_stats['success'].append(t)
            else:
                log.warning(f"No inference result for {t}")
                snapshot_tickers[t] = {"error": "no_inference"}
                kpi_stats['failed'].append(t)
                
        except Exception as e:
            log.exception(f"Error processing {t} at step Signals/KPI: {e}")
            snapshot_tickers[t] = {"error": str(e)}
            kpi_stats['failed'].append(t)
            
    summary['signals_kpi'] = kpi_stats
    
    if kpi_stats['failed']:
        pipeline_status = "partial_failure"
    
    # 4b. Calculate Portfolio Metrics & Plan Rebalance
    log.info("\n=== Step 4b: Portfolio Planning ===")
    gross_exposure = 0.0
    net_exposure = 0.0
    active_positions = 0
    max_abs_weight = 0.0
    
    allocations = {}
    try:
        target_gross_usd = float(pt.get_meta("target_gross_usd", 10000.0))
        # Default weight is usually normalized to 1.0 sum? 
        # Or individual weights -1 to 1?
        # In this system, "weight" seems to be per-ticker -1 to 1 (from signals).
        # We need to decide how to allocate capital.
        # Strategy: Equal weight or Signal weight?
        # Existing logic just sums weights.
        # Let's assume weight is fraction of Capital allocated to this ticker?
        # A simple approach: Notional = Weight * (TargetGross / NumTickers)? 
        # Or Notional = Weight * SingleTradeSize?
        # SPEC: "notional_usd = weight * target_gross_usd"
        # Since weight is -1..1, this implies we might lever up if we have many tickers.
        # Let's follow spec strictly: notional = weight * target_gross.
        # If weight=1.0 and target=10k, we buy 10k of THIS ticker.
        # If we have 10 tickers, we might have 100k exposure.
        # This seems to be "Target Position Size per Ticker" rather than "Total Portfolio Value".
        # Let's proceed with this interpretation.
        
        for t, info in snapshot_tickers.items():
            w = info.get("weight")
            if w is None:
                continue
            
            # Record metrics
            gross_exposure += abs(w)
            net_exposure += w
            if abs(w) > 0.01:
                active_positions += 1
            max_abs_weight = max(max_abs_weight, abs(w))
            
            # Plan Allocation
            notional = w * target_gross_usd
            allocations[t] = notional
            
        # Call Plan Rebalance
        pt.plan_rebalance(today_str, allocations)
        log.info(f"Planned rebalance for {len(allocations)} tickers.")
        
    except Exception as e:
        log.exception(f"Error in portfolio planning: {e}")
        summary['portfolio_plan'] = {'status': 'failed', 'error': str(e)}

    portfolio_snapshot = {
        "timestamp": dt.datetime.utcnow().isoformat(),
        "gross_exposure": gross_exposure,
        "net_exposure": net_exposure,
        "active_positions": active_positions,
        "max_abs_weight": max_abs_weight,
        "tickers": snapshot_tickers
    }
    log.info(f"Portfolio metrics: gross={gross_exposure:.2f}, net={net_exposure:.2f}, "
             f"active={active_positions}, max_weight={max_abs_weight:.2f}")
            
    # 5. Save Leaderboard
    log.info("\n=== Step 5: Saving Leaderboard ===")
    leaderboard_stats = {'success': [], 'failed': []}
    if leaderboard:
        df_lb = pd.DataFrame(leaderboard)
        # Add KPI columns if available
        kpi_path = Path("data/backtest/per_ticker_kpi.csv")
        if kpi_path.exists():
            try:
                df_kpi = pd.read_csv(kpi_path)
                if not df_kpi.empty:
                    df_lb = df_lb.merge(df_kpi, on="ticker", how="left")
            except Exception as e:
                log.warning(f"Could not merge KPI data: {e}")
            
        lb_path = Path("data/dashboard/leaderboard.csv")
        lb_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            df_lb.to_csv(lb_path, index=False)
            log.info(f"Leaderboard saved to {lb_path}")
            leaderboard_stats['success'] = [t.get('ticker', 'unknown') for t in leaderboard]
        except Exception as e:
            log.exception(f"Error saving leaderboard: {e}")
            leaderboard_stats['failed'] = [t.get('ticker', 'unknown') for t in leaderboard]
    else:
        log.warning("No leaderboard data to save (no successful inferences)")
    summary['leaderboard'] = leaderboard_stats
    
    # 6. Monitoring Snapshot
    log.info("\n=== Step 6: Monitoring Snapshot ===")
    try:
        snapshot = {
            "timestamp": dt.datetime.utcnow().isoformat(),
            "status": pipeline_status,
            "tickers": snapshot_tickers,
            "portfolio": portfolio_snapshot  # Include calculated portfolio metrics
        }
        append_monitoring_snapshot(snapshot)
        log.info("Monitoring snapshot saved.")
    except Exception as e:
        log.exception(f"Error saving monitoring snapshot: {e}")
    
    # Add snapshot to summary for reporting
    summary['portfolio_snapshot'] = portfolio_snapshot
    
    # --- Final Summary ---
    log.info("\n" + "="*70)
    log.info("SUMMARY OF EXECUTION:")
    log.info("="*70)
    
    all_success = set()
    all_failed = set()
    
    for step, stats in summary.items():
        n_ok = len(stats.get('success', []))
        n_fail = len(stats.get('failed', []))
        log.info(f"  - {step.upper()}: {n_ok} OK / {n_fail} FAILED")
        if n_fail > 0 and stats.get('failed'):
            failed_list = stats['failed']
            if isinstance(failed_list[0], dict):
                failed_list = [x.get('ticker', str(x)) for x in failed_list]
            log.info(f"    Failed: {', '.join(str(x) for x in failed_list)}")
        all_success.update(stats.get('success', []))
        all_failed.update(stats.get('failed', []))
    
    # Tickers that failed in at least one step
    failed_tickers = [t for t in all_failed if t not in all_success]
    success_tickers = list(all_success)
    
    log.info("-"*70)
    log.info(f"Résumé daily_update.py : "
             f"{len(success_tickers)} tickers OK, "
             f"{len(failed_tickers)} tickers en erreur: {failed_tickers if failed_tickers else 'aucun'}")
    log.info("-"*70)
    log.info(f"Pipeline final status: {pipeline_status}")
    log.info("="*70)

    # Dictionary cleaning for report
    clean_summary = {}
    for k, v in summary.items():
        if isinstance(v, dict):
            clean_summary[k] = v
        else:
            clean_summary[k] = {'info': str(v)}

    duration = time.time() - start_time
    send_daily_report(pipeline_status, clean_summary, total_duration_sec=duration)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log.exception("CRITICAL FAIL at top level")
        send_critical_alert(str(e))
        sys.exit(1)
