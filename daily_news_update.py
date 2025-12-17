import logging
import sys
from newsapi_fetch import fetch_all_tickers
from news_impact_builder import build_impact_for_all_tickers

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

# List of tickers to track
TICKERS = ['NVDA', 'AMD', 'INTC', 'MSFT', 'GOOGL', 'TSM', 'AVGO', 'META']

def main():
    log.info("Starting daily news update...")
    
    # 1. Fetch new articles from NewsAPI -> SQLite
    try:
        fetch_all_tickers(TICKERS)
    except Exception as e:
        log.error(f"Error fetching news: {e}")
        # Continue to impact building even if fetch fails (to process existing data)
        
    # 2. Rebuild impact CSVs from SQLite -> CSV
    try:
        build_impact_for_all_tickers(TICKERS)
    except Exception as e:
        log.error(f"Error building impact files: {e}")
        sys.exit(1)
        
    log.info("Daily news update completed successfully.")

if __name__ == "__main__":
    main()
