from __future__ import annotations

import logging
import pickle
import numpy as np
from pathlib import Path
from typing import Any, Literal
from sklearn.linear_model import LogisticRegression
from sklearn.isotonic import IsotonicRegression

log = logging.getLogger(__name__)

CalibrationMethod = Literal["none", "platt", "isotonic"]

def fit_calibrator(
    y_valid: np.ndarray,
    prob_valid: np.ndarray,
    method: CalibrationMethod = "platt"
) -> tuple[CalibrationMethod, Any]:
    """
    Ajuste un calibrateur de probabilités.
    Retourne (method_effective, calibrator_obj).
    """
    if len(y_valid) < 10:
        return "none", None
        
    try:
        if method == "platt":
            # Platt scaling = Logistic Regression on log-odds
            # Mais ici on peut faire simple : LR sur prob_valid reshape
            # Attention: prob_valid est 1D array
            X = prob_valid.reshape(-1, 1)
            calibrator = LogisticRegression(C=1.0, solver='lbfgs')
            calibrator.fit(X, y_valid)
            return "platt", calibrator
            
        elif method == "isotonic":
            calibrator = IsotonicRegression(out_of_bounds="clip")
            calibrator.fit(prob_valid, y_valid)
            return "isotonic", calibrator
            
    except Exception as e:
        log.warning(f"Erreur calibration ({method}): {e}")
        return "none", None
        
    return "none", None

def apply_calibration(
    prob_raw: np.ndarray,
    method: CalibrationMethod,
    calibrator: Any
) -> np.ndarray:
    """
    Applique la calibration aux probabilités brutes.
    """
    if method == "none" or calibrator is None:
        return prob_raw
        
    try:
        if method == "platt" and isinstance(calibrator, LogisticRegression):
            # Reshape nécessaire pour predict_proba
            if prob_raw.ndim == 1:
                X = prob_raw.reshape(-1, 1)
            else:
                X = prob_raw
            return calibrator.predict_proba(X)[:, 1]
            
        elif method == "isotonic" and isinstance(calibrator, IsotonicRegression):
            return calibrator.predict(prob_raw)
            
    except Exception:
        return prob_raw
        
    return prob_raw
