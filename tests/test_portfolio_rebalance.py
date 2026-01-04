import unittest
import pandas as pd
import shutil
from pathlib import Path
import datetime as dt
import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import portfolio_performance as pp

from unittest.mock import patch, MagicMock

# Constants
TEST_DIR = Path("data/test_portfolio_rebalance")

class TestPortfolioRebalance(unittest.TestCase):

    def setUp(self):
        # Create separate test dir
        self.original_dir = pp.PORTFOLIO_DIR
        self.original_signals = pp.SIGNALS_FILE
        self.original_prices = pp.PRICES_DIR
        
        pp.PORTFOLIO_DIR = TEST_DIR / "portfolio"
        pp.SIGNALS_FILE = TEST_DIR / "signals.csv"
        pp.PRICES_DIR = TEST_DIR / "prices"
        pp.BENCHMARK_TICKER = "TEST_BENCH"
        
        if TEST_DIR.exists():
            shutil.rmtree(TEST_DIR)
        TEST_DIR.mkdir(parents=True)
        pp._ensure_portfolio_dir()
        pp.PRICES_DIR.mkdir()

        # Create dummy signals
        signals = pd.DataFrame({
            "date": [dt.datetime.utcnow(), dt.datetime.utcnow()],
            "ticker": ["AAPL", "GOOGL"],
            "prob_up": [0.6, 0.4],
            "weight_raw": [0.5, -0.5],
            "position": [1, -1] # Long sim
        })
        signals.to_csv(pp.SIGNALS_FILE, index=False)
        
        # Create dummy prices
        # Canonical date source
        bench_df = pd.DataFrame({"close": [100]}, index=[pd.Timestamp("2025-01-01")])
        bench_df.to_csv(pp.PRICES_DIR / "TEST_BENCH.csv")
        
        # Ticker prices
        pd.DataFrame({"close": [150]}, index=[pd.Timestamp("2025-01-01")]).to_csv(pp.PRICES_DIR / "AAPL.csv")
        pd.DataFrame({"close": [2000]}, index=[pd.Timestamp("2025-01-01")]).to_csv(pp.PRICES_DIR / "GOOGL.csv")

    def tearDown(self):
        # Restore
        pp.PORTFOLIO_DIR = self.original_dir
        pp.SIGNALS_FILE = self.original_signals
        pp.PRICES_DIR = self.original_prices
        pass
        
    def test_get_market_asof_date(self):
        d = pp.get_market_asof_date()
        self.assertEqual(d, "2025-01-01")

    def test_rebalance_flow(self):
        # 1. Initial Rebalance
        res = pp.rebalance_portfolio(capital=10000.0)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["nav_row"]["n_positions"], 2)
        self.assertEqual(res["nav_row"]["date"], "2025-01-01")
        
        # Check files
        pos = pd.read_csv(pp.PORTFOLIO_DIR / "positions_current.csv")
        self.assertEqual(len(pos), 2)
        self.assertTrue("AAPL" in pos["ticker"].values)
        
        nav = pd.read_csv(pp.PORTFOLIO_DIR / "nav_history.csv")
        self.assertEqual(len(nav), 1)
        
        # 2. Duplicate Rebalance (Same Date)
        # Should NOT append new nav row, but might update positions_current
        res2 = pp.rebalance_portfolio(capital=10000.0)
        
        nav2 = pd.read_csv(pp.PORTFOLIO_DIR / "nav_history.csv")
        self.assertEqual(len(nav2), 1) # Strict anti-duplication
        
        # 3. Simulate Audit Warning
        # Force a bad state in positions (Negative Qty for LONG)
        # We can't easily force internal logic fail, but we can verify validate logic
        
        nav_row = res["nav_row"]
        mark_df = pd.DataFrame([
            {"ticker": "BAD", "side": "LONG", "qty": -10, "last_price": 100}
        ])
        warns = pp.validate_portfolio_state(nav_row, mark_df)
        self.assertTrue(len(warns) > 0)
        self.assertIn("Invariant Fail", warns[0])

if __name__ == "__main__":
    unittest.main()
