import http.server
import socketserver
import json
import subprocess
import os
from urllib.parse import urlparse, parse_qs

PORT = 8000
WEB_DIR = "web"

class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed_path = urlparse(self.path)
        
        if parsed_path.path == '/api/inference':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            # Run inference script and capture output
            # We will use the existing run_inference.py but modify it to output JSON or parse its output
            # For now, let's parse the text output we already have or run it fresh
            # Running fresh is better for "live" feel
            
            try:
                # We need run_inference.py to output JSON or we parse the logs
                # Let's create a wrapper or modify run_inference to return JSON
                # For this MVP, let's parse the 'results_8_tickers.txt' we just made if it exists, 
                # or run it if not.
                
                # Actually, let's mock the "live" run by reading the last results file 
                # to avoid waiting 10s every refresh.
                
                data = self.parse_inference_results("results_8_tickers.txt")
                self.wfile.write(json.dumps(data).encode())
            except Exception as e:
                self.wfile.write(json.dumps({"error": str(e)}).encode())
                
        elif parsed_path.path == '/api/news':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            # Return some news items (mocked or read from CSVs)
            news = self.get_recent_news()
            self.wfile.write(json.dumps(news).encode())
            
        else:
            # Serve static files from 'web' directory
            if parsed_path.path == '/':
                self.path = '/index.html'
            
            # Adjust path to point to WEB_DIR
            if not self.path.startswith(f"/{WEB_DIR}/"):
                 self.path = f"/{WEB_DIR}" + self.path
            
            return http.server.SimpleHTTPRequestHandler.do_GET(self)

    def parse_inference_results(self, filepath):
        results = []
        if not os.path.exists(filepath):
            return []
            
        with open(filepath, 'r') as f:
            lines = f.readlines()
            
        current_ticker = None
        for line in lines:
            if ">>>" in line and "Final Call" in line:
                # >>> NVDA Final Call: LONG (Avg Weight: 1.0000)
                parts = line.split()
                ticker = parts[1]
                call = parts[4]
                weight = parts[7].replace(')', '')
                results.append({
                    "ticker": ticker,
                    "signal": call,
                    "weight": float(weight),
                    "confidence": abs(float(weight)) # Simple proxy
                })
        return results

    def get_recent_news(self):
        # Read from one of the expanded CSVs
        import pandas as pd
        news_items = []
        tickers = ['NVDA', 'AMD', 'INTC', 'MSFT', 'GOOGL', 'TSM', 'AVGO', 'META']
        
        for t in tickers:
            try:
                df = pd.read_csv(f"data/impact/impact_{t}_expanded.csv")
                # Get last 2 items
                latest = df.tail(2).to_dict('records')
                for item in latest:
                    item['ticker'] = t
                    news_items.append(item)
            except:
                continue
        return news_items

os.chdir('.') # Ensure we are in root
# Create web dir if not exists
if not os.path.exists(WEB_DIR):
    os.makedirs(WEB_DIR)

with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"Serving at port {PORT}")
    httpd.serve_forever()
