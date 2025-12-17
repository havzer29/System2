import logging
import requests
import warnings
from signal_generator import run_ticker_inference
from unified_system import Handler
import http.server
import threading
import time

# Capture warnings
logging.basicConfig(level=logging.INFO)

def test_warnings():
    print("=== Testing for Pandas Warnings ===")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        # Run inference for a ticker
        run_ticker_inference("NVDA")
        
        found = False
        for warning in w:
            if "SettingWithCopyWarning" in str(warning.message):
                print(f"FAIL: Warning found: {warning.message}")
                found = True
        
        if not found:
            print("PASS: No SettingWithCopyWarning detected.")

def test_favicon_handler():
    print("\n=== Testing Favicon Handler ===")
    # We can just simulate the handler logic or spin up a quick server
    # Let's mock the request path to test the class logic if possible, 
    # but starting a real server is robust.
    
    server = http.server.HTTPServer(('localhost', 8081), Handler)
    t = threading.Thread(target=server.serve_forever)
    t.daemon = True
    t.start()
    time.sleep(1)
    
    try:
        resp = requests.get("http://localhost:8081/favicon.ico")
        print(f"Favicon Status: {resp.status_code}")
        if resp.status_code == 204:
            print("PASS: Favicon returned 204.")
        else:
            print(f"FAIL: Expected 204, got {resp.status_code}")
    except Exception as e:
        print(f"FAIL: Request failed {e}")
    finally:
        server.shutdown()
        server.server_close()

if __name__ == "__main__":
    test_warnings()
    test_favicon_handler()
