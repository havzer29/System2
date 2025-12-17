"""
News to Impact - Generate impact CSVs from news database.

Reads articles from SQLite database, computes sentiment/impact scores,
and generates the impact CSV files needed for training.
"""

from __future__ import annotations

import logging
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict

from news_storage import fetch_articles, init_schema
from market_data import load_watchlist

log = logging.getLogger(__name__)


def compute_sentiment_simple(text: str) -> tuple[float, str]:
    """
    Simple keyword-based sentiment analysis.
    Returns (score, label) where score is in [-1, 1]
    
    This is a placeholder - can be replaced with proper sentiment analysis.
    """
    if not text:
        return 0.0, "neutral"
    
    text_lower = text.lower()
    
    # Positive keywords
    positive_words = [
    # Mouvement de prix haussier
        "gain", "surge", "rally", "soar", "jump", "climb", "rise", "advance",
        "spike", "bounce", "rebound", "recover", "recovery", "upswing",
        "reversal higher", "turnaround",

    # Profitabilité / résultats
        "profit", "profitable", "earnings beat", "beat estimates", "beat expectations",
        "tops estimates", "above expectations", "better than expected",
        "strong results", "solid results", "robust results",
        "margin expansion", "margin improvement",

    # Reco des analystes / sentiment marché
        "upgrade", "upgraded", "raised target", "price target raised",
        "buy rating", "overweight", "bullish", "optimistic", "positive outlook",
        "favorable outlook", "strong guidance", "raised guidance",

    # Croissance / business
        "growth", "strong growth", "accelerating growth", "double-digit growth",
        "expansion", "expanding", "record", "record high", "all-time high",
        "milestone", "breakthrough", "outperform", "outperformance",
        "market share gains", "gaining share", "leadership", "leading position",

    # Demande / pipeline
        "strong demand", "surging demand", "robust demand", "solid pipeline",
        "backlog growth", "book-to-bill above 1", "order growth",

    # Cash / bilan
        "cash rich", "cash hoard", "net cash", "deleveraging",
        "debt reduction", "balance sheet strength",

    # News qualitatives positives
        
        "partnership", "strategic partnership", "win", "contract win",
        "landmark deal", "major deal", "long-term contract",
        "dominates", "leading", "outpaces", "exceeds",

    # IA / data centers (ton univers)
        "ai boom", "ai demand", "data center growth", "gpu demand",
        "cloud growth", "hyperscaler spending", "capacity expansion",
        "record capex", "infrastructure buildout",

    # Tonalité générale
        "strong", "robust", "solid", "resilient", "encouraging",
        "constructive", "positive", "improving", "strengthening",
        "boost", "buoyant", "tailwind"
    ]

# Negative keywords (baisse, risque, problèmes)
    negative_words = [
    # Mouvement de prix baissier
        "fall", "drop", "plunge", "tumble", "slump", "sink", "slide",
        "selloff", "sell-off", "decline", "downturn", "down", "weakness",
        "pressure", "downside", "hit hard", "sell pressure",

    # Résultats / profitabilité
        "loss", "losses", "net loss", "operate at a loss",
        "missed", "miss", "earnings miss", "missed estimates",
        "below expectations", "below estimates", "shortfall",
        "disappointing results", "disappointing", "underperformance",
        "underperform", "weak results", "soft results",
        "margin pressure", "margin compression", "margin decline",

    # Reco des analystes / sentiment marché
        "downgrade", "downgraded", "cut rating", "cut target",
        "sell rating", "underweight", "bearish", "pessimistic",
        "negative outlook", "cautious outlook", "profit warning",
        "guidance cut", "lowered guidance",

    # Risques / problèmes
        "concern", "concerns", "worry", "worries",
        "warning", "red flag", "alarm", "risk", "risks",
        "threat", "headwinds", "challenging", "pressure",
        "slowdown", "cooling", "weak demand", "soft demand",
        "customer losses", "order cancellations", "order decline",

    # Légal / réputation
        "lawsuit", "investigation", "probe", "antitrust", "regulatory action",
        "fine", "penalty", "settlement", "fraud", "restatement",
        "accounting issue", "governance issue",

    # Bilan / financement
        "high leverage", "debt burden", "liquidity crunch",
        "cash burn", "cash-strapped", "refinancing risk",
        "default risk", "bankruptcy", "insolvency",

    # Opérationnel / business
        "layoffs", "job cuts", "plant closure", "shutdown",
        "supply issues", "shortage", "bottleneck",
        "outage", "downtime", "capacity constraints",

    # IA / data centers – côté négatif
        "cooling demand", "slowing ai demand", "slower hyperscaler spending",
        "capex cuts", "budget cuts", "delays", "project delays",

    # Tonalité générale
        "weak", "fragile", "deteriorating", "worsening",
        "negative", "challenging environment", "struggle", "struggling",
        "pressure on margins", "uncertain outlook", "uncertainty"
    ]

    
    positive_count = sum(1 for word in positive_words if word in text_lower)
    negative_count = sum(1 for word in negative_words if word in text_lower)
    
    total_count = positive_count + negative_count
    
    if total_count == 0:
        return 0.0, "neutral"
    
    # Calculate score
    score = (positive_count - negative_count) / max(total_count, 1)
    score = max(-1.0, min(1.0, score))  # Clamp to [-1, 1]
    
    # Determine label
    if score > 0.2:
        label = "positive"
    elif score < -0.2:
        label = "negative"
    else:
        label = "neutral"
    
    return score, label


def generate_impact_csv(
    ticker: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    output_dir: str | Path = "data/impact"
) -> bool:
    """
    Generate impact CSV for a ticker from database articles.
    
    Args:
        ticker: Stock ticker symbol
        start_date: Start date (YYYY-MM-DD), defaults to 30 days ago
        end_date: End date (YYYY-MM-DD), defaults to now
        output_dir: Directory to save CSV files
    
    Returns:
        True if successful, False otherwise
    """
    # Default date range
    if not end_date:
        end_date = datetime.utcnow().isoformat()
    if not start_date:
        start_date = (datetime.utcnow() - timedelta(days=30)).isoformat()
    
    # Fetch articles from database
    articles = fetch_articles(ticker, start=start_date, end=end_date)
    
    if not articles:
        log.warning(f"No articles found for {ticker} in date range {start_date} to {end_date}")
        return False
    
    log.info(f"Processing {len(articles)} articles for {ticker}")
    
    # Transform to impact format
    impact_data = []
    
    for art in articles:
        # Compute sentiment if not already stored
        if art.get("impact_score") is None or art.get("impact_label") is None:
            # Use title + description for sentiment
            text = (art.get("title", "") + " " + (art.get("description") or "")).strip()
            score, label = compute_sentiment_simple(text)
        else:
            score = art["impact_score"]
            label = art["impact_label"]
        
        impact_data.append({
            "published": art["published_at"],
            "title": art["title"],
            "url": art.get("url", ""),
            "impact_label": label,
            "impact_score": round(score, 2),
            "company": ticker,
            "id": str(art["id"])  # Use database ID
        })
    
    # Create DataFrame
    df = pd.DataFrame(impact_data)
    
    # Sort by published date
    df = df.sort_values("published")
    
    # Save to CSV
    output_path = Path(output_dir) / f"impact_{ticker}_expanded.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    df.to_csv(output_path, index=False)
    log.info(f"Generated impact CSV for {ticker}: {output_path} ({len(df)} rows)")
    
    return True


def generate_all_impact_csvs(
    watchlist_path: str | Path = "watchlist.yaml",
    days_back: int = 30,
    output_dir: str | Path = "data/impact"
) -> Dict[str, bool]:
    """
    Generate impact CSVs for all tickers in watchlist.
    
    Args:
        watchlist_path: Path to watchlist YAML file
        days_back: Number of days to include
        output_dir: Directory to save CSV files
    
    Returns:
        Dictionary mapping ticker to success status
    """
    # Initialize database
    init_schema()
    
    # Load watchlist
    try:
        wl = load_watchlist(watchlist_path)
        tickers = wl.get("tickers", []) if isinstance(wl, dict) else wl
    except Exception as e:
        log.error(f"Error loading watchlist: {e}")
        return {}
    
    if not tickers:
        log.warning("No tickers found in watchlist")
        return {}
    
    # Calculate date range
    end_date = datetime.utcnow().isoformat()
    start_date = (datetime.utcnow() - timedelta(days=days_back)).isoformat()
    
    results = {}
    
    for ticker in tickers:
        try:
            success = generate_impact_csv(
                ticker,
                start_date=start_date,
                end_date=end_date,
                output_dir=output_dir
            )
            results[ticker] = success
        except Exception as e:
            log.error(f"Error generating impact CSV for {ticker}: {e}")
            results[ticker] = False
    
    successful = sum(1 for v in results.values() if v)
    log.info(f"Generated impact CSVs for {successful}/{len(tickers)} tickers")
    
    return results


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    log.info("Generating impact CSVs from news database...")
    
    results = generate_all_impact_csvs(days_back=30)
    
    log.info("Impact CSV generation complete. Results:")
    for ticker, success in results.items():
        status = "✓" if success else "✗"
        log.info(f"  {status} {ticker}")
