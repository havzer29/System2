import click
import yaml
import json
import pandas as pd
import numpy as np
from pathlib import Path
import sys
from unittest.mock import patch

from utils_io import ensure_outdir_and_write
from data_pipeline import process_impact_data
from validate_portfolio import main as validate_main
from validate_portfolio import load_prices, read_impact_csv, auto_calibrate_sign
from portfolio_backtest import build_daily_signal
from calibration import calibrate_probs
from execution import simulate_execution
from costs import cost_model
from risk import risk_overlay
from pnl import build_pnl_ledger

# Load config
def load_config(path="config.yaml"):
    with open(path, "r") as f:
        return yaml.safe_load(f)

CONFIG = load_config()

@click.group()
def cli():
    """AI/DC Trading System CLI"""
    pass

@cli.command()
@click.option('--input', default=CONFIG['paths']['impact_raw'], help='Input raw CSV')
@click.option('--output', default=CONFIG['paths']['impact_shifted_open'], help='Output processed CSV')
def align_time(input, output):
    """Align timestamps to trading session (J+1 13:30 ET if >= 21:00 UTC)."""
    click.echo(f"Aligning time from {input} to {output}...")
    process_impact_data(input, output)
    click.echo("Done.")

@cli.command()
@click.option('--impact', default=CONFIG['paths']['impact_shifted_open'])
@click.option('--ticker', default=CONFIG['params']['ticker'])
@click.option('--outdir', default=CONFIG['paths']['validation_dir'])
def train(impact, ticker, outdir):
    """Train model (Run Grid Search Optimization)."""
    click.echo(f"Running Grid Search Training for {ticker}...")
    
    # Use default grid from config if not specified (here we hardcode for simplicity/safety as per plan)
    ema_grid = ",".join(map(str, CONFIG['grid']['ema']))
    eps_grid = ",".join(map(str, CONFIG['grid']['eps']))
    hold_grid = ",".join(map(str, CONFIG['grid']['hold_days']))
    agg_grid = ",".join(map(str, CONFIG['grid']['agg_window']))
    reb_grid = ",".join(CONFIG['grid']['rebalance'])
    
    test_args = [
        "validate_portfolio.py",
        "--impact", impact,
        "--ticker", ticker,
        "--outdir", outdir,
        "--ema_grid", ema_grid,
        "--eps_grid", eps_grid,
        "--hold_days_grid", hold_grid,
        "--agg_window_grid", agg_grid,
        "--rebalance_grid", reb_grid,
        "--quick_report",
        "--do_placebos"
    ]
    
    with patch.object(sys, 'argv', test_args):
        validate_main()

@cli.command()
@click.option('--impact', default=CONFIG['paths']['impact_shifted_open'])
@click.option('--ticker', default=CONFIG['params']['ticker'])
@click.option('--outdir', default="data/calibration")
def calibrate(impact, ticker, outdir):
    """Calibrate probabilities."""
    click.echo(f"Calibrating probabilities for {ticker}...")
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    
    # 1. Load Data
    px = load_prices(ticker, since="2020-01-01")
    sig = build_daily_signal(impact, ema_n=3, eps=0.01, hold_days=3, agg_window=3, since="2020-01-01")
    
    # 2. Align Signal & Returns
    # Signal at T is for T+1 return.
    # We want to predict: Probability that Return(T+1) > 0 given Signal(T)
    
    # Returns
    ret = px['adj_close'].pct_change().shift(-1) # T+1 return aligned to T
    
    df = pd.concat([sig, ret], axis=1).dropna()
    df.columns = ['signal', 'ret_next']
    
    # Filter for non-neutral signals
    df = df[df['signal'] != 0]
    
    if df.empty:
        click.echo("No non-zero signals to calibrate.")
        return
        
    # Target: 1 if return > 0, else 0
    df['target'] = (df['ret_next'] > 0).astype(int)
    
    # Probabilities: Map signal to "raw probability"
    # Since signal is -1 or 1, this is trivial/degenerate for logistic regression unless we use the raw score.
    # But our pipeline outputs discrete signals. 
    # Let's assume we want to calibrate the discrete signal confidence.
    # Or better, let's re-calculate raw score for calibration if possible.
    # For now, we'll just use the discrete signal as a feature (0 or 1 mapped).
    # Map -1 -> 0.0, 1 -> 1.0 as input "prob" proxy? No, that's wrong.
    # We'll use the signal value itself.
    
    # Split Train/Test (first 70% train)
    n = len(df)
    split = int(n * 0.7)
    train_df = df.iloc[:split]
    test_df = df.iloc[split:]
    
    # We need "uncalibrated probabilities". 
    # Let's say our model is simple: Signal 1 => 0.6 prob, Signal -1 => 0.4 prob.
    # We want to learn the TRUE prob.
    # So we pass the signal as the "probability" (scaled to 0-1) to see how well it maps?
    # Actually, calibrate_probs expects probabilities.
    # Let's fit a LogisticRegression on the signal to get "uncalibrated probs" first?
    # No, the goal of calibration is usually to fix a model's output.
    # Here, let's just say we want to see the empirical probability of success for Long vs Short.
    
    # Simplified: Just calculate empirical win rate for Long and Short in Train, apply to Test.
    # But to use the `calibrate_probs` function which expects arrays:
    # We'll generate a dummy "model prob" of 0.5 + 0.1*signal.
    train_prob = 0.5 + 0.1 * train_df['signal'].values
    test_prob = 0.5 + 0.1 * test_df['signal'].values
    
    res = calibrate_probs(
        train_df['target'].values, train_prob,
        test_df['target'].values, test_prob,
        method='isotonic',
        outdir=out
    )
    
    click.echo(f"Calibration Complete. AUC: {res['auc']:.4f}, Brier: {res['brier']:.4f}")


@cli.command()
@click.option('--signal-file', required=True, help='Path to backtest signal CSV (explain_*.csv)')
@click.option('--outdir', default="data/simulation")
def simulate(signal_file, outdir):
    """Simulate execution with costs and risk overlay."""
    click.echo(f"Simulating execution for {signal_file}...")
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    
    # 1. Load Signal/Weights
    df = pd.read_csv(signal_file, parse_dates=['date'])
    if 'weight' not in df.columns:
        click.echo("Error: CSV must contain 'weight' column.")
        return
    
    # 2. Apply Risk Overlay
    # Assume we want to cap weights at 0.8 for this sim
    df['weight_adj'] = risk_overlay(df['weight'], wmax=0.8)
    
    # 3. Generate Orders
    # Delta in weight = order size (assuming constant capital for simplicity of qty calc)
    # Qty = Weight * Capital / Price. We don't have price here easily unless we load it.
    # Let's simulate "Notional Orders" instead of share quantity.
    capital = CONFIG['params']['capital']
    df['notional_order'] = df['weight_adj'].diff().fillna(df['weight_adj'].iloc[0]) * capital
    
    orders = df[['date', 'notional_order']].copy()
    orders.columns = ['date', 'quantity'] # re-use quantity col for notional
    orders['ticker'] = CONFIG['params']['ticker']
    orders['side'] = orders['quantity'].apply(lambda x: 'BUY' if x > 0 else 'SELL')
    orders['quantity'] = orders['quantity'].abs()
    orders = orders[orders['quantity'] > 0] # Only non-zero orders
    
    # 4. Simulate Execution
    fills = simulate_execution(orders, mode='MKT', latency_ms=20, outdir=out)
    
    # 5. Calculate Costs
    # Spread proxy? Just use fixed bps
    costs = cost_model(fills['quantity'], fees_bps=CONFIG['params']['fees_bps'], slip_bps=CONFIG['params']['slip_bps'])
    
    total_cost = costs.sum()
    click.echo(f"Simulation Complete. Total Transaction Costs: ${total_cost:.2f}")
    
    # 6. PnL Ledger (Placeholder call)
    # build_pnl_ledger(fills, ...) 
    
    click.echo(f"Results saved to {out}")

@cli.command()
@click.option('--impact', default=CONFIG['paths']['impact_shifted_open'])
@click.option('--ticker', default=CONFIG['params']['ticker'])
@click.option('--outdir', default=CONFIG['paths']['validation_dir'])
def wf_validate(impact, ticker, outdir):
    """Run Walk-Forward Validation (Legacy/Alias)."""
    # Just call train
    ctx = click.get_current_context()
    ctx.invoke(train, impact=impact, ticker=ticker, outdir=outdir)

@cli.command()
def report():
    """Generate reports."""
    click.echo("Generating reports...")
    # Logic to generate Block 4/5 reports
    # We can call the script we made
    from generate_audit_block4 import generate_audit_block4
    generate_audit_block4(CONFIG['paths']['impact_shifted_open'], "data/audit_block4")
    
    # For Block 5, we need to know the last run dir. 
    # For now, we'll just point to the one we know exists or let user specify.
    # This is a simplified CLI.
    click.echo("Audit Block 4 generated.")


if __name__ == '__main__':
    cli()
