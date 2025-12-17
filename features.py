import pandas as pd
import yaml
from pathlib import Path
from typing import Dict, Any

def load_feature_spec(path: str = "feature_spec.yaml") -> Dict[str, Any]:
    with open(path, "r") as f:
        return yaml.safe_load(f)

def make_features(data: pd.DataFrame, asof_date: pd.Timestamp, spec: Dict[str, Any]) -> pd.DataFrame:
    """
    Generates features from data up to asof_date (inclusive of the session start, 
    but effectively using prior data for decision making if we consider 'asof' as the decision point).
    
    CRITICAL: To guarantee no-leak, we must ensure that for a decision at 'asof_date',
    we only use data available *before* the decision time. 
    
    However, the prompt says: "Retourne un DataFrame coupé à J-1 pour garantir le no-leak."
    This implies if asof_date is T, we return features calculated using data up to T-1.
    
    Args:
        data: DataFrame containing 'published' (timestamp) and 'score'/'impact' columns.
        asof_date: The reference date.
        spec: Feature specification dictionary.
        
    Returns:
        DataFrame with features, filtered to strictly < asof_date (or <= asof_date - 1 day).
    """
    # Ensure data is sorted
    df = data.sort_values('published').copy()
    df = df.set_index('published')
    
    # Filter data strictly before asof_date (or as requested, cut at J-1)
    # If asof_date is the trading day T, we can only use info known before market open T.
    # Since our data is already shifted to 13:30 ET of the trading session,
    # the row at T 13:30 represents the news KNOWN at that time.
    # But for a "J-1" cut, we might want to exclude T itself.
    
    # Let's interpret "coupé à J-1" as: strictly less than asof_date (assuming asof_date is T).
    cutoff = pd.Timestamp(asof_date).normalize()
    df_hist = df[df.index < cutoff].copy()
    
    if df_hist.empty:
        return pd.DataFrame()
    
    # Resample to daily to create a daily feature set
    # We assume we want one row per day
    daily_stats = df_hist.resample('D').agg({
        'score': ['count', 'mean']
    })
    daily_stats.columns = ['count', 'mean_score']
    
    # Fill missing days with 0 count and neutral score (0.0)
    daily_stats['count'] = daily_stats['count'].fillna(0)
    daily_stats['mean_score'] = daily_stats['mean_score'].fillna(0.0)
    
    features = pd.DataFrame(index=daily_stats.index)
    
    # Generate features based on spec
    windows = spec.get('features', {}).get('article_counts', {}).get('windows', [1, 2, 3])
    for w in windows:
        features[f'count_{w}d'] = daily_stats['count'].rolling(window=w).sum()
        
    score_windows = spec.get('features', {}).get('impact_scores', {}).get('windows', [1, 2, 3])
    for w in score_windows:
        features[f'score_mean_{w}d'] = daily_stats['mean_score'].rolling(window=w).mean()
        features[f'score_ema_{w}d'] = daily_stats['mean_score'].ewm(span=w).mean()
        
    return features.dropna()

if __name__ == "__main__":
    pass
