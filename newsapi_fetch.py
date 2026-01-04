import os
import json
import requests
import logging
import datetime as dt
from typing import List, Dict, Any
from news_storage import upsert_articles, get_latest_published_at, init_schema

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# API Key from environment variable ONLY - no default for security
NEWSAPI_KEY = os.environ.get("NEWSAPI_KEY", "")
NEWSAPI_ENDPOINT = "https://newsapi.org/v2/everything"

# Validate API key at module load
if not NEWSAPI_KEY:
    log.warning(
        "⚠️  NEWSAPI_KEY environment variable not set. "
        "News fetching will be disabled. "
        "Set it in your .env file or environment."
    )

def fetch_news_for_ticker(ticker: str) -> tuple[int, str]:
    """
    Fetches news for a single ticker from NewsAPI and stores it in the DB.
    Determines the start date based on the latest article in the DB.
    Returns: (inserted_count, status_code)
         status_code keys: "success", "no_key", "rate_limited", "auth_error", "api_error", "request_error", "general_error"
    """
    if not NEWSAPI_KEY:
        log.warning("No NewsAPI key found. Set NEWSAPI_KEY env var.")
        return 0, "no_key"

    # Determine start date
    latest_published = get_latest_published_at(ticker)
    
    if latest_published:
        # Start from the day of the last article to catch any missed ones
        # (deduplication will handle overlaps)
        from_date = latest_published[:10]
    else:
        # Default lookback if no data exists (e.g., 28 days ago)
        # NewsAPI free tier often limits to 1 month back
        from_date = (dt.datetime.utcnow() - dt.timedelta(days=28)).strftime("%Y-%m-%d")

    log.info(f"Fetching news for {ticker} from {from_date}...")

    # Construct query
    # Simple query strategy: Ticker symbol AND relevant keywords
    query = f"{ticker} AND (AI OR 'artificial intelligence' OR chip OR semiconductor OR processor OR GPU OR 'data center')"
    
    params = {
        "q": query,
        "from": from_date,
        "sortBy": "publishedAt",
        "language": "en",
        "apiKey": NEWSAPI_KEY,
        "pageSize": 100  # Max for free tier
    }

    try:
        response = requests.get(NEWSAPI_ENDPOINT, params=params)
        
        # Specific status code handling before raise_for_status
        if response.status_code == 401:
            log.error(f"NewsAPI Auth Error (401) for {ticker}: Check API Key.")
            return 0, "auth_error"
        if response.status_code == 429:
            log.warning(f"NewsAPI Rate Limit (429) for {ticker}.")
            return 0, "rate_limited"
            
        response.raise_for_status()
        data = response.json()
        
        if data.get("status") != "ok":
            msg = data.get('message', 'Unknown error')
            log.error(f"NewsAPI error for {ticker}: {msg}")
            # Map known business errors if needed, else general api_error
            return 0, "api_error"

        articles = data.get("articles", [])
        if not articles:
            log.info(f"No new articles found for {ticker}.")
            return 0, "success"

        # Transform to DB format
        db_articles = []
        for art in articles:
            # Skip removed articles
            if art.get("title") == "[Removed]":
                continue
                
            db_article = {
                "published_at": art.get("publishedAt"),
                "title": art.get("title"),
                "description": art.get("description"),
                "url": art.get("url"),
                "source": art.get("source", {}).get("name"),
                "content": art.get("content"),
                "raw_json": json.dumps(art),
                "sentiment": None, # To be calculated later
                "impact_score": 0.0 # Default neutral impact until analyzed
            }
            db_articles.append(db_article)

        # Upsert
        inserted = upsert_articles(ticker, db_articles)
        log.info(f"Inserted {inserted} new articles for {ticker} (fetched {len(articles)}).")
        return inserted, "success"

    except requests.exceptions.RequestException as e:
        log.error(f"HTTP Request failed for {ticker}: {e}")
        return 0, "request_error"
    except Exception as e:
        log.exception(f"Unexpected error fetching news for {ticker}: {e}")
        return 0, "general_error"

def fetch_all_tickers(tickers: List[str]) -> dict:
    """
    Fetches news for a list of tickers.
    Returns specific stats: {'success': [], 'failed': [], 'retrieval_status': {ticker: status}}
    """
    init_schema() # Ensure DB exists
    
    total_inserted = 0
    stats = {"success": [], "failed": [], "retrieval_status": {}}
    
    for ticker in tickers:
        try:
            inserted, status = fetch_news_for_ticker(ticker)
            total_inserted += inserted
            
            stats["retrieval_status"][ticker] = status
            
            if status == "success":
                stats["success"].append(ticker)
            else:
                # strictly distinct lists? or maybe just failed if severe?
                # The user asked for robust logging not planting pipeline.
                # So we consider non-critical/retriable as 'failed' in terms of "didn't get news"
                # but the pipeline continues.
                stats["failed"].append(ticker)
                
        except Exception as e:
            log.error(f"Critical error wrapper for {ticker}: {e}")
            stats["failed"].append(ticker)
            stats["retrieval_status"][ticker] = "wrapper_error"
        
    log.info(f"Finished fetching news. Total new articles inserted: {total_inserted}")
    log.info(f"Retrieval Statuses: {stats['retrieval_status']}")
    return stats

if __name__ == "__main__":
    # Test run
    from tickers import get_watchlist
    test_tickers = get_watchlist()
    fetch_all_tickers(test_tickers)
