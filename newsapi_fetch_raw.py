"""
NewsAPI fetcher - Fetches real news from NewsAPI and stores in SQLite database.

Handles API rate limits and errors gracefully without falling back to dummy data.
"""

from __future__ import annotations

import os
import logging
import requests
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any
from dotenv import load_dotenv

from news_storage import upsert_articles, init_schema
from market_data import load_watchlist

log = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

NEWSAPI_KEY = "abd458afae504e6abb78fed38286c305"
NEWSAPI_URL = "https://newsapi.org/v2/everything"


def fetch_news_for_ticker(
    ticker: str,
    days_back: int = 7,
    api_key: Optional[str] = None
) -> int:
    """
    Fetch news for a specific ticker from NewsAPI and store in database.
    
    Args:
        ticker: Stock ticker symbol
        days_back: Number of days to look back
        api_key: NewsAPI key (uses env var if not provided)
    
    Returns:
        Number of new articles inserted
    """
    if api_key is None:
        api_key = NEWSAPI_KEY
    
    if not api_key:
        log.error("NEWSAPI_KEY not found. Please set it in .env file or environment.")
        return 0
    
    # Calculate date range
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days_back)
    
    # Prepare query
    params = {
        "apiKey": api_key,
        "q": ticker,  # Search for ticker symbol
        "language": "en",
        "sortBy": "publishedAt",
        "from": start_date.strftime("%Y-%m-%d"),
        "to": end_date.strftime("%Y-%m-%d"),
        "pageSize": 100  # Max per request
    }
    
    try:
        log.info(f"Fetching news for {ticker} (last {days_back} days)...")
        response = requests.get(NEWSAPI_URL, params=params, timeout=10)
        
        # Handle rate limiting
        if response.status_code == 429:
            log.warning(f"NewsAPI rate limit exceeded for {ticker}. Skipping.")
            return 0
        
        # Handle authentication errors
        if response.status_code == 401:
            log.error(f"NewsAPI authentication failed. Check your API key.")
            return 0
        
        # Handle other errors
        if response.status_code != 200:
            log.warning(f"NewsAPI request failed for {ticker}: {response.status_code}")
            return 0
        
        data = response.json()
        
        if data.get("status") != "ok":
            log.warning(f"NewsAPI returned error for {ticker}: {data.get('message')}")
            return 0
        
        articles_data = data.get("articles", [])
        
        if not articles_data:
            log.info(f"No news found for {ticker} in last {days_back} days")
            return 0
        
        # Transform to our schema
        articles_to_insert = []
        for art in articles_data:
            # Skip articles without essential data
            if not art.get("title") or not art.get("publishedAt"):
                continue
            
            articles_to_insert.append({
                "published_at": art.get("publishedAt"),
                "title": art.get("title"),
                "description": art.get("description"),
                "url": art.get("url"),
                "source": art.get("source", {}).get("name") if isinstance(art.get("source"), dict) else art.get("source"),
                "content": art.get("content"),
                "raw_json": art,  # Store full response
                "impact_score": None,  # Will be computed later
                "impact_label": None
            })
        
        # Insert into database
        inserted_count = upsert_articles(ticker, articles_to_insert)
        
        log.info(f"Fetched {len(articles_data)} articles for {ticker}, inserted {inserted_count} new ones")
        return inserted_count
        
    except requests.Timeout:
        log.warning(f"NewsAPI request timeout for {ticker}")
        return 0
    except requests.RequestException as e:
        log.warning(f"NewsAPI request error for {ticker}: {e}")
        return 0
    except Exception as e:
        log.error(f"Unexpected error fetching news for {ticker}: {e}")
        return 0


def fetch_all_news(
    watchlist_path: str | Path = "watchlist.yaml",
    days_back: int = 7,
    api_key: Optional[str] = None
) -> Dict[str, int]:
    """
    Fetch news for all tickers in the watchlist.
    
    Args:
        watchlist_path: Path to watchlist YAML file
        days_back: Number of days to look back
        api_key: NewsAPI key (uses env var if not provided)
    
    Returns:
        Dictionary mapping ticker to number of new articles inserted
    """
    # Initialize database schema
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
    
    results = {}
    
    for ticker in tickers:
        count = fetch_news_for_ticker(ticker, days_back=days_back, api_key=api_key)
        results[ticker] = count
    
    total_inserted = sum(results.values())
    log.info(f"Fetched news for {len(tickers)} tickers, {total_inserted} new articles total")
    
    return results


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    log.info("Starting NewsAPI fetch...")
    
    # Check for API key
    if not NEWSAPI_KEY:
        log.error("NEWSAPI_KEY not set. Please create a .env file with your API key.")
        log.error("Example: NEWSAPI_KEY=your_api_key_here")
        exit(1)
    
    results = fetch_all_news(days_back=30)  # Fetch last 30 days
    
    log.info("Fetch complete. Results:")
    for ticker, count in results.items():
        log.info(f"  {ticker}: {count} new articles")
