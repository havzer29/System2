"""
Data population script for AI/DC trading system.

This script orchestrates the full data pipeline:
1. Fetch real news from NewsAPI → store in SQLite database
2. Generate impact CSVs from database
3. Run inference to align dates
4. Build training datasets
5. Train models
6. Generate trading signals
"""

import sys
import logging
from pathlib import Path

# Add current directory to path
sys.path.append(".")

from newsapi_fetch import fetch_all_tickers
from news_impact_builder import build_impact_for_all_tickers
from market_data import load_watchlist
from training_dataset import build_all_datasets
from model_training import train_all_models
from signals import generate_all_signals
from signal_generator import run_ticker_inference

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


def main():
    log.info("="*70)
    log.info("Starting data population pipeline (REAL NEWS - NO DUMMY DATA)")
    log.info("="*70)
    
    try:
        wl = load_watchlist()
        tickers = wl.get("tickers", []) if isinstance(wl, dict) else wl
        log.info(f"Processing {len(tickers)} tickers: {', '.join(tickers)}")
    except Exception as e:
        log.error(f"Error loading watchlist: {e}")
        return

    summary = {}

    # 0. Fetch Real News from NewsAPI
    log.info("\n" + "="*70)
    log.info("STEP 0: Fetching real news from NewsAPI")
    log.info("="*70)
    try:
        # fetch_all_tickers now returns stats
        news_stats = fetch_all_tickers(tickers)
        summary['news'] = news_stats
    except Exception as e:
        log.exception(f"Error fetching news: {e}")
        summary['news'] = {'success': [], 'failed': tickers}

    # 1. Generate Impact CSVs from Database
    log.info("\n" + "="*70)
    log.info("STEP 1: Generating Impact Data from Database")
    log.info("="*70)
    try:
        impact_stats = build_impact_for_all_tickers(tickers)
        summary['impact'] = impact_stats
        
        if not impact_stats['success']:
            log.warning("⚠️ No impact CSVs generated. Subsequent steps may fail.")
            
    except Exception as e:
        log.exception(f"Error generating impact CSVs: {e}")
        summary['impact'] = {'success': [], 'failed': tickers}
        
    # 2. Run Inference (Align Dates)
    log.info("\n" + "="*70)
    log.info("STEP 2: Aligning Dates (Inference)")
    log.info("="*70)
    inference_stats = {'success': [], 'failed': []}
    for t in tickers:
        try:
            res = run_ticker_inference(t)
            if res:
                log.info(f"✓ Aligned data for {t}")
                inference_stats['success'].append(t)
            else:
                log.warning(f"✗ Failed to align data for {t}")
                inference_stats['failed'].append(t)
        except Exception as e:
            log.exception(f"✗ Error aligning {t}: {e}")
            inference_stats['failed'].append(t)
    summary['inference'] = inference_stats

    # 3. Build Datasets
    log.info("\n" + "="*70)
    log.info("STEP 3: Building Training Datasets")
    log.info("="*70)
    try:
        dataset_stats = build_all_datasets()
        summary['datasets'] = dataset_stats
    except Exception as e:
        log.exception(f"Error building datasets: {e}")
        summary['datasets'] = {'success': [], 'failed': tickers}
    
    # 4. Train Models
    log.info("\n" + "="*70)
    log.info("STEP 4: Training Models")
    log.info("="*70)
    try:
        model_stats = train_all_models()
        summary['models'] = model_stats
    except Exception as e:
        log.exception(f"Error training models: {e}")
        summary['models'] = {'success': [], 'failed': tickers}
    
    # 5. Generate Signals
    log.info("\n" + "="*70)
    log.info("STEP 5: Generating Trading Signals")
    log.info("="*70)
    try:
        signal_stats = generate_all_signals()
        summary['signals'] = signal_stats
    except Exception as e:
        log.exception(f"Error generating signals: {e}")
        summary['signals'] = {'success': [], 'failed': tickers}
    
    log.info("\n" + "="*70)
    log.info("✅ Data population complete!")
    log.info("="*70)
    
    # Calculate global success/failed across all steps
    all_success = set()
    all_failed = set()
    for step, stats in summary.items():
        all_success.update(stats.get('success', []))
        all_failed.update(stats.get('failed', []))
    
    # Tickers that failed in at least one step
    failed_tickers = all_failed - all_success
    success_tickers = all_success
    
    log.info("\n" + "="*70)
    log.info("SUMMARY OF EXECUTION:")
    log.info("="*70)
    for step, stats in summary.items():
        n_ok = len(stats.get('success', []))
        n_fail = len(stats.get('failed', []))
        log.info(f"  - {step.upper()}: {n_ok} OK / {n_fail} FAILED")
        if n_fail > 0:
            log.info(f"    Failed: {', '.join(stats['failed'])}")

    log.info("-"*70)
    log.info(f"Résumé populate_data.py : "
             f"{len(success_tickers)} tickers OK, "
             f"{len(failed_tickers)} tickers en erreur: {list(failed_tickers) if failed_tickers else 'aucun'}")
    log.info("-"*70)

    log.info("\nNext steps:")
    log.info("  - Run backtests: python portfolio_backtest.py")
    log.info("  - Start server: python unified_system.py --mode server --port 3000")


if __name__ == "__main__":
    main()
