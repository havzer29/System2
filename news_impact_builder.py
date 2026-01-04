import pandas as pd
import numpy as np
import re
import logging
from pathlib import Path
from typing import List, Optional
from news_storage import fetch_articles

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# Check if FinBERT is available
_USE_FINBERT = False
_finbert_module = None

try:
    from finbert_sentiment import finbert_score, is_available, analyze_batch
    if is_available():
        _USE_FINBERT = True
        log.info("FinBERT is available - using advanced NLP sentiment analysis")
    else:
        log.info("FinBERT dependencies not installed - using rule-based scoring")
except ImportError:
    log.info("FinBERT module not found - using rule-based scoring")

# --- Impact Heuristics (Fallback when FinBERT not available) ---
POS_PATTERNS = re.compile(
    r"(record\s+order|partnership|wins\s+deal|beats\s+estimate|guidance\s+raise|"
    r"expands|launch(es)?|surge|growth|award|wins|adds\s+capacity|"
    r"datacenter\s+deal|GPU\s+order|accelerat(e|ion))",
    re.IGNORECASE
)
NEG_PATTERNS = re.compile(
    r"(delay|regulation|ban|sanction|export\s+control|probe|lawsuit|"
    r"recall|cut\s+guidance|miss(es)?\s+estimate|downgrade|capacity\s+issue|"
    r"shortage|security\s+breach|halt)",
    re.IGNORECASE
)

def rule_based_score(text: str) -> float:
    """
    Returns a score in [-1, 1] based on pattern occurrences.
    This is the fallback when FinBERT is not available.
    """
    if not isinstance(text, str):
        return 0.0
    t = text.strip()
    if not t:
        return 0.0
    pos = 1 if POS_PATTERNS.search(t) else 0
    neg = 1 if NEG_PATTERNS.search(t) else 0
    return float(pos - neg)

def calculate_impact_score(row) -> float:
    """
    Calculates impact score for a news article.
    Uses FinBERT if available, otherwise falls back to rule-based scoring.
    """
    # Check if score already exists
    if row.get('impact_score') and row['impact_score'] != 0.0:
        return float(row['impact_score'])
    
    # Combine title and description for scoring
    text = f"{row.get('title', '')}. {row.get('description', '')}"
    
    if _USE_FINBERT:
        try:
            return finbert_score(text)
        except Exception as e:
            log.warning(f"FinBERT error, falling back to rule-based: {e}")
            return rule_based_score(text)
    else:
        return rule_based_score(text)


def calculate_impact_scores_batch(df: pd.DataFrame) -> pd.Series:
    """
    Calculate impact scores for a DataFrame of articles efficiently.
    Uses batch processing for FinBERT.
    """
    # Combine title and description
    texts = (df['title'].fillna('') + '. ' + df['description'].fillna('')).tolist()
    
    if _USE_FINBERT:
        try:
            log.info(f"Processing {len(texts)} articles with FinBERT...")
            results = analyze_batch(texts, batch_size=16)
            scores = [r.score for r in results]
            return pd.Series(scores, index=df.index)
        except Exception as e:
            log.warning(f"FinBERT batch error, falling back to rule-based: {e}")
    
    # Fallback to rule-based
    return pd.Series([rule_based_score(t) for t in texts], index=df.index)

# --- Alignment Logic ---
def align_to_session(ts: pd.Timestamp, cutoff_utc: int = 21, open_et_hhmm: str = '13:30') -> pd.Timestamp:
    """
    Aligns a UTC timestamp to the trading session.
    - If ts.hour >= cutoff_utc (UTC) => shift to next day at open_et_hhmm ET.
    - Else => same day at open_et_hhmm ET.
    """
    if pd.isna(ts):
        return pd.NaT
    
    # Ensure ts is tz-aware UTC
    if ts.tzinfo is None:
        ts = ts.tz_localize('UTC')
    else:
        ts = ts.tz_convert('UTC')
        
    h, m = map(int, open_et_hhmm.split(':'))
    
    if ts.hour >= cutoff_utc:
        # Next day
        target_date = ts.normalize() + pd.Timedelta(days=1)
    else:
        # Same day
        target_date = ts.normalize()
        
    # Add the ET open time offset
    # Note: This creates a naive timestamp which effectively represents the ET time 
    # but without timezone info, matching the existing system logic.
    aligned = target_date.replace(tzinfo=None) + pd.Timedelta(hours=h, minutes=m)
    
    return aligned

def build_impact_for_ticker(ticker: str, outdir: str = "data/impact") -> Optional[Path]:
    """
    Builds impact CSVs for a ticker from the DB.
    Generates:
        - data/impact/impact_{ticker}.csv (Raw/Daily aggregated)
        - data/impact/impact_{ticker}_shifted_open.csv (Aligned)
    
    Returns the path to the shifted file.
    """
    articles = fetch_articles(ticker)
    
    if not articles:
        log.warning(f"No articles found for {ticker} in DB.")
        return None
        
    df = pd.DataFrame(articles)
    
    # Ensure published_at is datetime
    df['published'] = pd.to_datetime(df['published_at'], utc=True)
    
    # Calculate impact scores efficiently (uses batch processing if FinBERT available)
    if _USE_FINBERT and len(df) > 1:
        df['impact_score'] = calculate_impact_scores_batch(df)
    else:
        df['impact_score'] = df.apply(calculate_impact_score, axis=1)
    
    # Debug logging for impact stats
    log.info(f"Impact stats for {ticker}: count={len(df)}, "
             f"mean={df['impact_score'].mean():.3f}, "
             f"min={df['impact_score'].min():.3f}, "
             f"max={df['impact_score'].max():.3f}, "
             f"non_zero={len(df[df['impact_score'] != 0])}")
    
    # Assign impact label for compatibility
    def get_label(score):
        if score > 0.05: return 'positive'
        if score < -0.05: return 'negative'
        return 'neutral'
    df['impact_label'] = df['impact_score'].apply(get_label)
    
    # Ensure output directory exists
    out_path = Path(outdir)
    out_path.mkdir(parents=True, exist_ok=True)
    
    # Save raw/enriched data
    raw_file = out_path / f"impact_{ticker}.csv"
    df.to_csv(raw_file, index=False)
    
    # Create aligned version (shifted to open)
    # We want a time series of impact scores aligned to trading sessions
    
    # Apply alignment
    df['aligned_date'] = df['published'].apply(align_to_session)
    
    # Aggregate by aligned date (sum or mean of scores)
    # Using mean to keep score normalized [-1, 1], or sum to capture volume?
    # Existing system seems to use mean in build_daily_signal (groupby freq='D').mean()
    # But here we might have multiple articles per session.
    # Let's save the individual aligned events, and let the signal builder aggregate if needed,
    # OR aggregate here.
    # The request says: "Agrège par jour pour obtenir un 'daily impact' (ex: moyenne ou somme)."
    # Let's aggregate by aligned_date.
    
    daily_impact = df.groupby('aligned_date').agg({
        'impact_score': 'mean',
        'title': 'count' # Count of articles
    }).rename(columns={'title': 'article_count'})
    
    daily_impact = daily_impact.reset_index().rename(columns={'aligned_date': 'date'})
    
    # Save shifted/aligned file
    shifted_file = out_path / f"impact_{ticker}_shifted_open.csv"
    daily_impact.to_csv(shifted_file, index=False)
    
    log.info(f"Built impact files for {ticker}: {shifted_file}")
    return shifted_file

def build_impact_for_all_tickers(tickers: List[str]) -> dict:
    """
    Builds impact files for all provided tickers.
    Returns: {'success': [], 'failed': []}
    """
    stats = {'success': [], 'failed': []}
    for t in tickers:
        try:
            res = build_impact_for_ticker(t)
            if res:
                stats['success'].append(t)
            else:
                stats['failed'].append(t)
        except Exception as e:
            log.warning(f"Impossible de construire l'impact pour {t}: {e}")
            stats['failed'].append(t)
    return stats

if __name__ == "__main__":
    # Test run
    from tickers import get_watchlist
    test_tickers = get_watchlist()
    build_impact_for_all_tickers(test_tickers)
