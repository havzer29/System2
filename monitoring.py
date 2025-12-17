from __future__ import annotations

import logging
import json
from pathlib import Path
from typing import Dict, Any, List
import pandas as pd
import numpy as np

log = logging.getLogger(__name__)

def append_monitoring_snapshot(
    snapshot: Dict[str, Any],
    history_path: str | Path = "data/monitoring/history.jsonl"
) -> None:
    """
    Ajoute un snapshot au fichier d'historique JSONL.
    """
    history_path = Path(history_path)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with open(history_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(snapshot) + "\n")
    except Exception as e:
        log.error(f"Erreur écriture monitoring history: {e}")

def load_monitoring_history(
    history_path: str | Path = "data/monitoring/history.jsonl"
) -> List[Dict[str, Any]]:
    """
    Charge l'historique complet.
    """
    history_path = Path(history_path)
    if not history_path.exists():
        return []
        
    data = []
    try:
        with open(history_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    data.append(json.loads(line))
    except Exception as e:
        log.error(f"Erreur lecture monitoring history: {e}")
        return []
    return data

def compute_drift_flags(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compare le dernier run aux précédents pour détecter le drift.
    """
    if not history:
        return {}
        
    current = history[-1]
    previous = history[:-1]
    
    flags = {}
    
    # Portfolio Drift
    # Compare Sharpe/MaxDD vs moyenne des 5 derniers
    curr_port = current.get("portfolio", {})
    if curr_port:
        curr_sharpe = curr_port.get("sharpe")
        
        past_sharpes = [
            r.get("portfolio", {}).get("sharpe") 
            for r in previous[-5:] 
            if r.get("portfolio", {}).get("sharpe") is not None
        ]
        
        drift_status = "none"
        if curr_sharpe is not None and past_sharpes:
            mean_sharpe = np.mean(past_sharpes)
            if curr_sharpe < mean_sharpe - 0.5: # Seuil arbitraire
                drift_status = "moderate"
            if curr_sharpe < mean_sharpe - 1.0:
                drift_status = "severe"
                
        flags["portfolio"] = {"drift": drift_status}
        
    # Ticker Drift
    curr_tickers = current.get("tickers", {})
    for t, data in curr_tickers.items():
        drift_status = "none"
        
        # Check Brier score degradation
        curr_brier = data.get("brier_mean")
        
        past_briers = [
            r.get("tickers", {}).get(t, {}).get("brier_mean")
            for r in previous[-5:]
            if r.get("tickers", {}).get(t, {}).get("brier_mean") is not None
        ]
        
        if curr_brier is not None and past_briers:
            mean_brier = np.mean(past_briers)
            # Brier: plus petit est mieux. Si augmente -> dégradation
            if curr_brier > mean_brier * 1.2:
                drift_status = "moderate"
            if curr_brier > mean_brier * 1.5:
                drift_status = "severe"
                
        flags[t] = {"drift": drift_status}
        
    return flags
