import os
import logging
from newsapi_fetch import fetch_news_for_ticker
from market_data import get_data_status, get_last_price_date

# Configure logging to see output
logging.basicConfig(level=logging.INFO)

def test_robustness():
    print("=== Testing robustness with missing API Key ===")
    # Backup key
    import newsapi_fetch
    original_key = newsapi_fetch.NEWSAPI_KEY
    newsapi_fetch.NEWSAPI_KEY = None
    
    # Test fetch
    try:
        count, status = fetch_news_for_ticker("NVDA")
        print(f"Fetch Result: count={count}, status={status}")
        if status == "no_key":
            print("PASS: Correctly identified missing key.")
        else:
            print(f"FAIL: Expected 'no_key', got '{status}'")
    except Exception as e:
        print(f"FAIL: Crashed with {e}")
    finally:
        # Restore key
        newsapi_fetch.NEWSAPI_KEY = original_key

def test_data_status():
    print("\n=== Testing Data Status Logic ===")
    # Just check if it runs for a known ticker
    try:
        status = get_data_status("NVDA")
        print(f"Status for NVDA: {status}")
        if "status" in status and "last_price_date" in status:
            print("PASS: Returned valid status structure.")
        else:
            print("FAIL: Invalid structure.")
    except Exception as e:
        print(f"FAIL: Crashed with {e}")

if __name__ == "__main__":
    test_robustness()
    test_data_status()
