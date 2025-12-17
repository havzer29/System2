from __future__ import annotations

import json

import logging
import pickle
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Any, List

from utils_io import ensure_outdir_and_write
from market_data import load_watchlist
from training_dataset import _load_dataset
from calibration import apply_calibration, CalibrationMethod

log = logging.getLogger(__name__)

def load_model_and_calibrator(ticker: str, models_dir: str | Path = "models") -> tuple[Any | None, CalibrationMethod, Any | None]:
    models_dir = Path(models_dir)
    model_dir = models_dir / ticker
    model_path = model_dir / "model.pkl"
    meta_path = model_dir / "metadata.json"
    calib_path = model_dir / "calibration.pkl"

    if not model_path.exists():
        return None, "none", None

    model = None
    try:
        with open(model_path, "rb") as f:
            model = pickle.load(f)
    except Exception as e:
        log.warning(f"Erreur chargement modèle {ticker}: {e}")
        return None, "none", None

    calibration_method = "none"
    calibrator = None

    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            calibration_method = meta.get("calibration_method", "none")
        except Exception:
            pass

    if calibration_method != "none" and calib_path.exists():
        try:
            with calib_path.open("rb") as f:
                calibrator = pickle.load(f)
        except Exception:
            pass

    return model, calibration_method, calibrator

def generate_signals_for_ticker(
    ticker: str,
    model: Any,
    calibration_method: CalibrationMethod,
    calibrator: Any,
    dataset_dir: str | Path = "data/training",
) -> pd.DataFrame:
    """
    Génère les signaux historiques pour un ticker donné en utilisant le modèle entraîné.
    Attention: Biais de look-ahead si on prédit sur le train set.
    """
    try:
        df = _load_dataset(ticker, dataset_dir)
    except Exception:
        return pd.DataFrame()
        
    if df.empty:
        return pd.DataFrame()

    feature_cols = [c for c in df.columns if c.startswith("count_") or c.startswith("score_")]
    if not feature_cols:
        return pd.DataFrame()
        
    X = df[feature_cols].values.astype(float)
    
    try:
        # v2.0: Ici on pourrait appliquer la calibration si dispo
        prob_raw = model.predict_proba(X)[:, 1]
        prob_up = apply_calibration(prob_raw, calibration_method, calibrator)
        
        # Log calibration application
        if calibration_method != "none":
            log.info(
                f"{ticker}: Applied {calibration_method} calibration "
                f"(mean raw={prob_raw.mean():.3f}, calibrated={prob_up.mean():.3f}, "
                f"diff={prob_up.mean() - prob_raw.mean():+.3f})"
            )
    except Exception as e:
        log.warning(f"Erreur prédiction {ticker}: {e}")
        return pd.DataFrame()
        
    # v1.9: Règle simple (p - 0.5)
    signals = pd.DataFrame(index=df["session_date"])
    signals["ticker"] = ticker
    signals["prob_up_raw"] = prob_raw
    signals["prob_up"] = prob_up  # Calibrated probability

    
    # Position: +1 si p > 0.55, -1 si p < 0.45, 0 sinon (zone neutre)
    # Ou plus simple comme demandé: sign(p - 0.5)
    # On va mettre un petit seuil pour éviter le bruit
    threshold = 0.02
    signals["signal_raw"] = prob_up - 0.5
    
    signals["position"] = 0
    signals.loc[signals["signal_raw"] > threshold, "position"] = 1
    signals.loc[signals["signal_raw"] < -threshold, "position"] = -1
    
    # Weight: proportionnel à la force du signal (abs(p-0.5))
    # On normalisera plus tard au niveau portefeuille
    signals["weight_raw"] = signals["signal_raw"].abs()
    
    return signals

def generate_all_signals(
    watchlist_path: str | Path = "watchlist.yaml",
    models_dir: str | Path = "models",
    dataset_dir: str | Path = "data/training",
    out_path: str | Path = "data/signals/signals_history.csv",
) -> dict:
    
    stats = {'success': [], 'failed': []}
    try:
        wl = load_watchlist(watchlist_path)
        tickers = wl.get("tickers", []) if isinstance(wl, dict) else wl
    except Exception:
        return stats

    all_signals = []
    
    for t in tickers:
        try:
            model, calib_method, calibrator = load_model_and_calibrator(t, models_dir)
            if model is None:
                stats['failed'].append(t)
                continue
                
            df_sig = generate_signals_for_ticker(t, model, calib_method, calibrator, dataset_dir)
            if not df_sig.empty:
                all_signals.append(df_sig)
                stats['success'].append(t)
            else:
                stats['failed'].append(t)
        except Exception as e:
             log.error(f"Error generating signals for {t}: {e}")
             stats['failed'].append(t)
            
    if not all_signals:
        log.warning("Aucun signal généré.")
        return stats
        
    final_df = pd.concat(all_signals)
    final_df = final_df.sort_values(["session_date", "ticker"])
    
    # Normalisation des poids par jour (somme abs = 1 ou levier max)
    # Ici on fait simple: on garde weight_raw pour l'instant, le backtest gérera l'allocation
    
    ensure_outdir_and_write(out_path, final_df.to_csv, index_label="date")
    log.info(f"Signaux générés dans {out_path} ({len(final_df)} lignes)")
    return stats

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    generate_all_signals()
