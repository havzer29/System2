import unittest
import pandas as pd
import shutil
import tempfile
import sys
import os
from pathlib import Path

# Mock constants before import
sys.path.append(os.getcwd())
import portfolio_performance

class TestPortfolioPerformance(unittest.TestCase):
    def setUp(self):
        # Create tmp dir
        self.test_dir = tempfile.mkdtemp()
        self.prices_dir = Path(self.test_dir) / "prices"
        self.portfolio_dir = Path(self.test_dir) / "portfolio"
        self.signals_dir = Path(self.test_dir) / "signals"
        
        self.prices_dir.mkdir(parents=True)
        self.portfolio_dir.mkdir(parents=True)
        self.signals_dir.mkdir(parents=True)
        
        # Monkey patch paths
        portfolio_performance.PORTFOLIO_DIR = self.portfolio_dir
        portfolio_performance.PRICES_DIR = self.prices_dir
        portfolio_performance.SIGNALS_FILE = self.signals_dir / "signals_history.csv"
        
        # Create Dummy Data
        # 1. Prices
        # Ticker A: 100 -> 110
        df_a = pd.DataFrame({"adj_close": [100.0, 110.0]}, index=pd.to_datetime(["2025-01-01", "2025-01-02"]))
        df_a.to_csv(self.prices_dir / "A.csv")
        
        # Ticker B: 50 -> 40
        df_b = pd.DataFrame({"adj_close": [50.0, 40.0]}, index=pd.to_datetime(["2025-01-01", "2025-01-02"]))
        df_b.to_csv(self.prices_dir / "B.csv")
        
        # 2. Signals
        # 50% A, 50% B
        df_sig = pd.DataFrame({
            "date": [pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-01")],
            "ticker": ["A", "B"],
            "weight_raw": [0.5, 0.5],
            "position": [1, 1]
        })
        df_sig.to_csv(self.signals_dir / "signals_history.csv", index=False)

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_full_flow(self):
        # 1. Update (Day 0 / Init)
        # Should build positions from signals
        nav = portfolio_performance.portfolio_update_on_server_start()
        
        self.assertIsNotNone(nav)
        # Initial: Price at 2025-01-01 used for entry?
        # get_latest_price reads LAST row. Last row in CSV is 2025-01-02.
        # So entry price will be 110 and 40.
        # Because we supplied 2-day CSV and get_latest_price takes the last one.
        # This simulates "Today is 2025-01-02".
        
        # Wait, build_positions reads signals at "2025-01-01".
        # If today is 2025-01-02, get_latest_price returns 2025-01-02 price.
        # So we enter at 110 and 40.
        
        pos = portfolio_performance.load_positions_current()
        self.assertFalse(pos.empty)
        self.assertEqual(len(pos), 2)
        
        # Check NAV
        # Initial NAV should be capital (1M) because PnL is 0 at entry.
        # PnL = (Curr - Entry) * Qty = 0.
        self.assertAlmostEqual(nav["nav"], 1_000_000.0)
        self.assertEqual(nav["n_positions"], 2)
        
        # 2. Simulate Day + 1
        # Price moves: A -> 121 (+10%), B -> 36 (-10%)
        # Update CSVs
        df_a = pd.DataFrame({"adj_close": [100.0, 110.0, 121.0]}, index=pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03"]))
        df_a.to_csv(self.prices_dir / "A.csv")
        
        df_b = pd.DataFrame({"adj_close": [50.0, 40.0, 36.0]}, index=pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03"]))
        df_b.to_csv(self.prices_dir / "B.csv")
        
        # Force a new row add (manually, since portfolio_update checks date)
        # We need to simulate 'today' changing.
        # mark_to_market allows passing date.
        
        pos = portfolio_performance.load_positions_current()
        nav_row, mark_df = portfolio_performance.mark_to_market(pos, "2025-01-03")
        portfolio_performance.append_nav_row(nav_row)
        
        # Check Stats
        # A: Entry 110, Now 121 (+10%). Weight 0.5 * 1M = 500k. Qty = 500k/110 = 4545.45.
        # PnL A = (121 - 110) * 4545.45 = 11 * 4545.45 = 50,000.
        
        # B: Entry 40, Now 36 (-10%). Weight 0.5 * 1M = 500k. Qty = 500k/40 = 12500.
        # PnL B = (36 - 40) * 12500 = -4 * 12500 = -50,000.
        
        # Total PnL = 0.
        # NAV should still be 1M.
        
        self.assertAlmostEqual(nav_row["nav"], 1_000_000.0, delta=100.0)
        
        # 3. Persistence
        hist = portfolio_performance.load_nav_history()
        self.assertEqual(len(hist), 2) # Init + Day 1


if __name__ == "__main__":
    unittest.main()
