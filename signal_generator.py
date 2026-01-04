import pandas as pd
import numpy as np
import os
import logging
from pathlib import Path
from itertools import product
from portfolio_backtest import build_daily_signal, backtest, load_prices, compute_per_ticker_kpi
import joblib

# ML Imports
from ensemble_model import EnsemblePredictor
from features_v2 import prepare_features_for_ticker
from macro_indicators import fetch_macro_history

log = logging.getLogger(__name__)

def run_ticker_inference(ticker: str) -> dict | None:
    """
    Runs inference for a ticker:
    1. Reads impact data.
    2. Performs grid search for best parameters.
    3. Returns the current signal, weight, and confidence.
    """
    aligned_path = f"data/impact/impact_{ticker}_shifted_open.csv"
    
    if not os.path.exists(aligned_path):
        log.warning(f"Inference: Impact file not found for {ticker}: {aligned_path}")
        return None

    # v3.0: ML Model Inference using EnsemblePredictor
    model_path = Path(f"models/{ticker}/model.pkl")
    if model_path.exists():
        try:
            # 1. Load Model
            # use_optuna=False, n_trials=10 are dummy here as we load fitted model
            # But we can just use joblib.load if class is available
            model = EnsemblePredictor.load(str(model_path))
            
            # 2. Prepare Feature Data (Latest)
            # We need prices and macro
            prices = load_prices(ticker, since="2020-01-01", source="stooq")
            if prices.empty:
                log.warning(f"Inference {ticker}: No prices found")
            else:
                try:
                    macro_df = fetch_macro_history(start_date="2020-01-01")
                except:
                    macro_df = pd.DataFrame()
                    
                # Generate features
                # Note: prepare_features_for_ticker drops NaNs (rolling windows)
                df_feats = prepare_features_for_ticker(prices, macro_df)
                
                if not df_feats.empty:
                     # Join Impact Features (Last available)
                     # We need to construct impact features like in training_dataset.py
                     # This is code duplication. Ideally should be shared.
                     # For now, simplistic impact logic:
                     imp_df = pd.read_csv(aligned_path, parse_dates=["date"])
                     imp_df = imp_df.sort_values("date").set_index("date")
                     # ... impact feature logic ...
                     # Actually, to avoid duplication and errors, inference should use same pipeline.
                     # But implementing full pipeline here is complex.
                     # Let's simplify:
                     # If model uses 'impact_score', we must provide it.
                     # Let's assume for now we use 'features_v2' generic features ONLY?
                     # NO, training_dataset joins impact.
                     # If I don't provide impact cols, model (VotingClassifier) will crash or complain?
                     # Sklearn models expect exact same columns if Dataframe, or array shape.
                     # EnsemblePredictor wraps sklearn.
                     pass
                     
                     # Wait, proper way:
                     # Use 'training_dataset.build_dataset_for_ticker' to generate the CSV 
                     # but without filtering/lookahead?
                     # Or load the 'dataset.csv' created by daily_update just before?
                     # 'daily_update.py' calls 'build_all_datasets' at step 3b.
                     # So 'data/training/{ticker}_dataset.csv' IS FRESH!
                     # We can just load last row of that dataset!
                     
                dataset_path = Path(f"data/training/{ticker}_dataset.csv")
                if dataset_path.exists():
                     df_data = pd.read_csv(dataset_path, parse_dates=["session_date"])
                     df_data = df_data.sort_values("session_date")
                     
                     if not df_data.empty:
                        last_row_df = df_data.iloc[[-1]] # Keep as DF
                        date_str = last_row_df["session_date"].iloc[0].strftime("%Y-%m-%d")
                        
                        # Load metadata to get feature names used in training
                        meta_path = Path(f"models/{ticker}/metadata.json")
                        import json
                        feature_names = []
                        if meta_path.exists():
                             with open(meta_path, "r") as f:
                                 meta = json.load(f)
                                 feature_names = meta.get("feature_names", [])
                        
                        if feature_names:
                            # Select features
                            X_live = last_row_df[feature_names].values
                            
                            # Predict
                            prob = model.predict_proba(X_live)[:, 1][0]
                            
                            # Logic for Signal
                            # Centered Prob
                            p_centered = prob - 0.5
                            weight = 2.0 * p_centered # -1 to 1
                            # Clip
                            weight = max(-1.0, min(1.0, weight))
                            confidence = abs(weight) # Simple confidence
                            
                            call = "NEUTRAL"
                            if weight > 0.05: call = "LONG"
                            elif weight < -0.05: call = "SHORT"
                            
                            log.info(f"Inference ML {ticker}: Date={date_str}, Prob={prob:.4f} -> Weight={weight:.4f}")
                            
                            return {
                                "ticker": ticker,
                                "signal": call,
                                "weight": weight,
                                "confidence": confidence,
                                "source": "ml_ensemble"
                            }
                        else:
                             log.warning(f"Inference {ticker}: No feature names in metadata")
                else:
                     log.warning(f"Inference {ticker}: No training dataset found (inference requires it)")

        except Exception as e:
            log.error(f"Inference ML error for {ticker}: {e}")
            
    # v2.3 Priority: Check signals_history.csv (Legacy/Fallback if ML fails)
    try:
        signals_path = Path("data/signals/signals_history.csv")
        if signals_path.exists():
            df_sig = pd.read_csv(signals_path)
            # Optimize: Convert date once for the whole dataframe
            if "date" in df_sig.columns:
                df_sig["date"] = pd.to_datetime(df_sig["date"])

            # Filter for ticker and create a copy to avoid SettingWithCopyWarning
            df_t = df_sig[df_sig["ticker"] == ticker].copy()
            
            if not df_t.empty:
                # Get latest
                df_t = df_t.sort_values("date")
                last_row = df_t.iloc[-1]
                
                # Check if "fresh enough" (optional, but let's assume if it exists we use it)
                if "prob_up" in last_row:
                    prob_up = float(last_row["prob_up"])
                    
                    # Centered Probability Logic (User Requirement 5)
                    # p_centered = prob_up - 0.5
                    p_centered = prob_up - 0.5
                    
                    # Weight adjustment: k * p_centered
                    # If p=1.0 -> centered=0.5 -> weight=1.0 => k=2
                    weight = 2.0 * p_centered
                    
                    # Clip weight
                    weight = max(-1.0, min(1.0, weight))
                    
                    # Confidence
                    # confidence = 2 * |p_centered| bounded [0,1]
                    # If p=0.5 -> centered=0 -> conf=0
                    # If p=1.0 -> centered=0.5 -> conf=1.0
                    confidence = 2.0 * abs(p_centered)
                    confidence = max(0.0, min(1.0, confidence))
                    
                    # Signal Call
                    call = "NEUTRAL"
                    if weight > 0.05: call = "LONG"
                    elif weight < -0.05: call = "SHORT"
                    
                    log.info(f"Inference {ticker}: using calibrated prob {prob_up:.3f} -> weight {weight:.2f}")
                    
                    return {
                        "ticker": ticker,
                        "signal": call,
                        "weight": weight,
                        "confidence": confidence,
                        "source": "calibrated_model"
                    }
    except Exception as e:
        log.warning(f"Inference: error reading signals history for {ticker}: {e}")

    # Fallback: Micro-Grid (Old Ensemble Logic)
    param_grid = {
        'ema': [1, 3, 5],
        'hold_days': [1, 2],
        'agg_window': [1],
        'eps': [0.0]
    }
    
    keys = list(param_grid.keys())
    values = list(param_grid.values())
    combinations = list(product(*values))
    
    results = []
    
    for combo in combinations:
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
            if not signal_series.empty:
                last_weight = signal_series.iloc[-1]
                results.append(last_weight)
        except Exception:
            continue

    if not results:
        log.warning(f"Inference: No valid signal generated for {ticker} (Fallback)")
        return None

    avg_weight = sum(results) / len(results)
    
    # Determine signal label
    call = "NEUTRAL"
    if avg_weight > 0.05:
        call = "LONG"
    elif avg_weight < -0.05:
        call = "SHORT"
        
    # Confidence is roughly how strong the signal is
    confidence = abs(avg_weight)
    
    return {
        "ticker": ticker,
        "signal": call,
        "weight": avg_weight,
        "confidence": confidence,
        "source": "ensemble_fallback"
    }

def generate_kpi_for_ticker(ticker: str) -> None:
    """
    Generates KPI for a ticker by running a backtest on the 'best' or 'average' signal.
    Updates data/backtest/per_ticker_kpi.csv.
    """
    aligned_path = f"data/impact/impact_{ticker}_shifted_open.csv"
    if not os.path.exists(aligned_path):
        return

    # For KPI, we need a concrete signal series. 
    # Let's use a default robust set of params for the 'official' backtest
    # or average them. Averaging series is better.
    
    param_grid = {
        'ema': [3],
        'hold_days': [2],
        'agg_window': [1],
        'eps': [0.0]
    }
    # Using a single robust config for KPI to save time/complexity
    # (EMA=3, Hold=2 is usually decent for news)
    
    try:
        # Load Prices
        px = load_prices(ticker, since="2017-01-01", source="stooq")
        if px.empty:
            log.warning(f"KPI: No prices for {ticker}")
            return

        # Build Signal
        sig = build_daily_signal(
            aligned_path, 
            ema_n=3, 
            eps=0.0, 
            hold_days=2, 
            agg_window=1, 
            since="2017-01-01"
        )
        
        if sig.empty:
            return

        # Backtest
        bt, eq, kpi_text, dbg, exp = backtest(
            sig, px, None,
            fees_bps=5.0,
            capital=10000.0
        )
        
        # Save KPI
        out_dir = Path("data/backtest")
        out_dir.mkdir(parents=True, exist_ok=True)
        compute_per_ticker_kpi(ticker, eq, out_dir / "per_ticker_kpi.csv")
        log.info(f"KPI updated for {ticker}")
        
    except Exception as e:
        log.error(f"Error generating KPI for {ticker}: {e}")

def run_system_inference(tickers: list[str]) -> list[dict]:
    results = []
    for t in tickers:
        res = run_ticker_inference(t)
        if res:
            results.append(res)
    return results
