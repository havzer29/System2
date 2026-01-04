from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Tuple, Optional
import pickle

import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from utils_io import ensure_outdir_and_write
from tickers import get_watchlist
from calibration import fit_calibrator
from ensemble_model import EnsemblePredictor

log = logging.getLogger(__name__)

# Seuil minimal pour TRAINER un modèle (en dessous, on skippe vraiment)
# Seuil minimal pour TRAINER un modèle (en dessous, on skippe vraiment)
MIN_SAMPLES_FOR_TRAINING = 200

# Seuil indicatif pour considérer qu'un ticker reste en "phase early"
EARLY_STAGE_THRESHOLD = 300

# Seuil minimal pour calculer des métriques de validation (Brier/AUC)
MIN_VALID_SAMPLES_FOR_METRICS = 50

@dataclass
class ModelMetadata:
    ticker: str
    n_samples: int
    n_train: int
    n_valid: int
    start_date: str
    end_date: str
    feature_names: List[str]
    brier: float | None
    auc: float | None
    stage: str
    # v2.0: Validation avancée
    brier_mean: Optional[float] = None
    brier_std: Optional[float] = None
    auc_mean: Optional[float] = None
    auc_std: Optional[float] = None
    calibration_method: Optional[str] = None
    calibration_status: Optional[str] = None
    model_status: str = "ACTIVE" # ACTIVE or NO_MODEL

def _load_dataset(ticker: str, dataset_dir: str | Path = "data/training") -> pd.DataFrame:
    dataset_dir = Path(dataset_dir)
    path = dataset_dir / f"{ticker}_dataset.csv"
    
    if not path.exists():
        raise FileNotFoundError(f"Dataset introuvable pour {ticker}: {path}")
        
    df = pd.read_csv(path, parse_dates=["session_date"])
    df = df.sort_values("session_date")
    return df

# v2.0: Multi-splits temporels
def time_series_splits(
    dates: pd.Series,
    n_splits: int = 3,
    min_train_size: int = 50,
    min_valid_size: int = 10,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """
    Génère des couples (train_idx, valid_idx) pour une validation temporelle.
    """
    n = len(dates)
    splits = []
    
    # Simple rolling window approach or expanding window
    # Expanding window:
    # Split 1: Train [0..k], Valid [k+1..k+m]
    # Split 2: Train [0..k+m], Valid [k+m+1..k+2m]
    # ...
    
    # Si pas assez de données pour n_splits, on fallback sur 1 split
    if n < min_train_size + min_valid_size:
        return []
        
    # Taille totale dispo pour validation
    valid_total = n - min_train_size
    if valid_total < min_valid_size:
        return []
        
    # Taille d'un fold validation
    fold_size = valid_total // n_splits
    if fold_size < min_valid_size:
        # Réduire n_splits
        n_splits = valid_total // min_valid_size
        fold_size = min_valid_size
        
    if n_splits < 1:
        return []
        
    indices = np.arange(n)
    
    for i in range(n_splits):
        train_end = min_train_size + i * fold_size
        valid_end = train_end + fold_size
        
        if valid_end > n:
            break
            
        train_idx = indices[:train_end]
        valid_idx = indices[train_end:valid_end]
        splits.append((train_idx, valid_idx))
        
    return splits

def train_model_for_ticker(
    ticker: str,
    dataset_dir: str | Path = "data/training",
    outdir: str | Path = "models",
) -> Path | None:
    
    try:
        df = _load_dataset(ticker, dataset_dir)
    except FileNotFoundError:
        log.warning(f"Pas de dataset pour {ticker} (fichier manquant). Ticker sauté.")
        return None
    except Exception as e:
        log.warning(f"Erreur lecture dataset {ticker}: {e}")
        return None
        
    n = len(df)
    if n < MIN_SAMPLES_FOR_TRAINING:
        log.warning(
            "Dataset trop petit pour %s (%s lignes < %s). Pas de training.",
            ticker, n, MIN_SAMPLES_FOR_TRAINING,
        )
        # Write metadata NO_MODEL
        meta = ModelMetadata(
            ticker=ticker, n_samples=n, n_train=0, n_valid=0,
            start_date=df["session_date"].min().strftime("%Y-%m-%d"),
            end_date=df["session_date"].max().strftime("%Y-%m-%d"),
            feature_names=[], brier=None, auc=None,
            stage="insufficient_data", model_status="NO_MODEL"
        )
        outdir = Path(outdir)
        model_dir = outdir / ticker
        def save_json(p, obj):
            with open(p, "w") as f:
                json.dump(asdict(obj), f, indent=2)
        ensure_outdir_and_write(model_dir / "metadata.json", save_json, meta)
        return None
        
    # Define expected feature columns based on training_dataset.py output
    # Features include: impact, news counts, price returns, volatility, momentum, technicals
    FEATURE_PREFIXES = (
        'impact_',      # impact_score, impact_sum_7d, impact_mean_7d, etc.
        'news_count_',  # news_count_3d, news_count_7d, news_count_30d
        'ret_',         # ret_1d, ret_5d, ret_20d
        'vol_',         # vol_20d
        'mom_',         # mom_20d
        'rsi_',         # rsi_14
        'macd',         # macd, macd_signal, macd_hist
        'bb_',          # bb_position
        'vix',          # vix, vix_slope_5d, high_vix
        'yield_',       # yield_10y, yield_change_5d
        'article_count' # article_count (exact match)
    )
    
    # Exclude target and metadata columns
    EXCLUDE_COLS = {'session_date', 'date_idx', 'adj_close', 'future_close', 'y', 'ma_20'}
    
    feature_cols = [
        c for c in df.columns 
        if (c.startswith(FEATURE_PREFIXES) or c == 'article_count')
        and c not in EXCLUDE_COLS
    ]
    
    if not feature_cols:
        log.warning(f"Aucune feature valide pour {ticker}. Colonnes disponibles: {df.columns.tolist()}")
        return None
    
    log.info(f"Features pour {ticker}: {feature_cols}")
        
    X = df[feature_cols].values.astype(float)
    y = df["y"].values.astype(int)
    
    # Split principal (Dernier bloc pour validation finale / calibration)
    split_idx = int(n * 0.8)
    
    if split_idx <= 0 or split_idx >= n:
        log.warning(f"Split temporel impossible pour {ticker} (n={n}). Ticker sauté.")
        return None
    
    n_train = split_idx
    n_valid = n - split_idx
        
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_valid, y_valid = X[split_idx:], y[split_idx:]
    
    dates = df["session_date"].dt.strftime("%Y-%m-%d").tolist()
    start_date = dates[0]
    end_date = dates[-1]
    
    # Determine stage
    if n < EARLY_STAGE_THRESHOLD or n_valid < MIN_VALID_SAMPLES_FOR_METRICS:
        stage = "early"
    else:
        stage = "mature"
    
    log.info(f"Training modèle Ensemble pour {ticker} ({n} échantillons, stage={stage}).")
    
    # Use Ensemble (Optuna enabled if mature)
    use_optuna = (stage == "mature")
    model = EnsemblePredictor(use_optuna=use_optuna, n_trials=15)
    brier = None
    auc = None
    
    # v2.0: Multi-splits metrics
    brier_scores = []
    auc_scores = []
    
    try:
        # 1. Cross-Validation Temporelle (sur X_train pour estimer perf, ou sur tout l'historique ?)
        # Généralement on fait CV sur le Train set pour choisir hyperparams, et Test set pour perf finale.
        # Ici on veut juste des métriques robustes.
        # On va utiliser time_series_splits sur df complet ou juste train ?
        # Pour être cohérent avec "validation sérieuse", faisons CV sur l'ensemble disponible (sauf peut-être le tout dernier bloc si on veut simuler le futur)
        # Simplification: CV sur (X_train + X_valid) pour avoir stats, et training final sur X_train pour calibration sur X_valid.
        
        splits = time_series_splits(df["session_date"], n_splits=3, min_train_size=20, min_valid_size=5)
        
        # v2.0: Calibration
        calibrator = None
        calib_method = "none"
        calib_status = "none"
        
        # Collect validation predictions for calibration from CV
        y_valid_all = []
        prob_valid_all = []
        
        # Reuse the splits loop if possible, or re-run it if we didn't collect them
        # The previous loop (lines 189-199) calculated metrics but didn't store all probs
        # Let's rewrite the CV loop to collect everything
        
        brier_scores = []
        auc_scores = []
        
        if splits and stage == "mature":
            for t_idx, v_idx in splits:
                # Skip fold if training set has only one class
                if len(np.unique(y[t_idx])) < 2:
                    log.debug(f"Skipping CV fold for {ticker}: single class in training set")
                    continue
                    
                if len(np.unique(y[t_idx])) < 2:
                    log.debug(f"Skipping CV fold for {ticker}: single class in training set")
                    continue
                    
                m_cv = EnsemblePredictor(use_optuna=False) # Faster CV without nested Optuna
                m_cv.fit(X[t_idx], y[t_idx])
                if len(v_idx) > 0:
                    p_cv = m_cv.predict_proba(X[v_idx])[:, 1]
                    
                    # Collect for calibration
                    y_valid_all.append(y[v_idx])
                    prob_valid_all.append(p_cv)
                    
                    try:
                        brier_scores.append(brier_score_loss(y[v_idx], p_cv))
                        if len(np.unique(y[v_idx])) > 1:
                            auc_scores.append(roc_auc_score(y[v_idx], p_cv))
                    except:
                        pass

        # Concatenate all CV predictions
        if y_valid_all:
            y_valid_cv = np.concatenate(y_valid_all)
            prob_valid_cv = np.concatenate(prob_valid_all)
        else:
            y_valid_cv = np.array([])
            prob_valid_cv = np.array([])

        # 2. Training Final
        # Check if training set has both classes
        if len(np.unique(y_train)) < 2:
            log.warning(f"Training data for {ticker} has only one class. Using fallback model.")
            # Create a dummy model that predicts class probability based on class distribution
            class_prob = np.mean(y_train)  # Probability of class 1
            
            # We can't train a real model, so we'll save metadata and skip
            meta = ModelMetadata(
                ticker=ticker, n_samples=n, n_train=n_train, n_valid=n_valid,
                start_date=start_date, end_date=end_date,
                feature_names=feature_cols, brier=None, auc=None,
                stage="single_class", model_status="NO_MODEL",
                calibration_method="none", calibration_status="single_class_data"
            )
            outdir = Path(outdir)
            model_dir = outdir / ticker
            def save_json(p, obj):
                with open(p, "w") as f:
                    json.dump(asdict(obj), f, indent=2)
            ensure_outdir_and_write(model_dir / "metadata.json", save_json, meta)
            return None
        
        model.fit(X_train, y_train)
        
        if n_valid < MIN_VALID_SAMPLES_FOR_METRICS:
            log.warning(
                "Validation trop courte pour %s (n_valid=%s < MIN_VALID_SAMPLES_FOR_METRICS=%s). "
                "Brier/AUC seront marqués comme indisponibles.",
                ticker, n_valid, MIN_VALID_SAMPLES_FOR_METRICS,
            )
        else:
            prob_valid = model.predict_proba(X_valid)[:, 1]
            try:
                brier = float(brier_score_loss(y_valid, prob_valid))
            except:
                brier = None
                
            try:
                auc = float(roc_auc_score(y_valid, prob_valid))
            except:
                auc = None
                
        # Calibration Logic
        MIN_SAMPLES_FOR_CALIBRATION = 30
        
        # Prefer CV predictions for calibration if enough data
        if len(y_valid_cv) >= MIN_SAMPLES_FOR_CALIBRATION:
            log.info(f"Calibration sur CV pour {ticker} (n_samples={len(y_valid_cv)})")
            method_to_try = "isotonic" if len(y_valid_cv) >= 100 else "platt"
            calib_method, calibrator = fit_calibrator(y_valid_cv, prob_valid_cv, method=method_to_try)
            
        # Fallback to X_valid if CV didn't yield enough data but X_valid does (unlikely but possible)
        elif n_valid >= MIN_SAMPLES_FOR_CALIBRATION:
             log.info(f"Calibration sur X_valid pour {ticker} (n_samples={n_valid})")
             prob_valid_raw = model.predict_proba(X_valid)[:, 1]
             method_to_try = "isotonic" if n_valid >= 100 else "platt"
             calib_method, calibrator = fit_calibrator(y_valid, prob_valid_raw, method=method_to_try)
             
        if calibrator:
            calib_status = "ok"
            log.info(f"Calibration {calib_method} OK pour {ticker}")
        else:
            if stage == "mature":
                log.info(f"Pas assez de données pour calibrer {ticker} (CV={len(y_valid_cv)}, Valid={n_valid})")
            
    except Exception as e:
        log.warning(f"Erreur training/eval pour {ticker}: {e}")
        return None
        
    # Stats CV
    brier_mean = float(np.mean(brier_scores)) if brier_scores else None
    brier_std = float(np.std(brier_scores)) if brier_scores else None
    auc_mean = float(np.mean(auc_scores)) if auc_scores else None
    auc_std = float(np.std(auc_scores)) if auc_scores else None
    
    meta = ModelMetadata(
        ticker=ticker,
        n_samples=n,
        n_train=n_train,
        n_valid=n_valid,
        start_date=start_date,
        end_date=end_date,
        feature_names=feature_cols,
        brier=brier,
        auc=auc,
        stage=stage,
        brier_mean=brier_mean,
        brier_std=brier_std,
        auc_mean=auc_mean,
        auc_std=auc_std,
        calibration_method=calib_method,
        calibration_status=calib_status
    )
    
    outdir = Path(outdir)
    model_dir = outdir / ticker
    
    def save_pickle(p, obj):
        with open(p, "wb") as f:
            pickle.dump(obj, f)
            
            
    # For EnsemblePredictor, we use its save method which stores the object (with imputer/scaler)
    model.save(str(model_dir / "model.pkl"))
    
    if calibrator:
        ensure_outdir_and_write(model_dir / "calibration.pkl", save_pickle, calibrator)
    
    def save_json(p, obj):
        with open(p, "w") as f:
            json.dump(asdict(obj), f, indent=2)
            
    ensure_outdir_and_write(model_dir / "metadata.json", save_json, meta)
    
    log.info(f"✓ Modèle {ticker} sauvegardé ({n} échantillons, stage={stage}, Brier={brier}, AUC={auc})")
    return model_dir / "model.pkl"

def train_all_models(
    watchlist_path: str | Path = "watchlist.yaml",
    dataset_dir: str | Path = "data/training",
    outdir: str | Path = "models",
) -> dict:
    
    try:
        tickers = get_watchlist()
    except Exception as e:
        log.error(f"Erreur chargement watchlist: {e}")
        return {'success': [], 'failed': []}

    stats = {'success': [], 'failed': []}
    for t in tickers:
        try:
            path = train_model_for_ticker(t, dataset_dir, outdir)
            if path:
                stats['success'].append(t)
            else:
                stats['failed'].append(t)
        except Exception as e:
            log.exception(f"Erreur inattendue lors du training pour {t}: {e}")
            stats['failed'].append(t)
            continue
    return stats
