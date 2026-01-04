import unittest
import pandas as pd
import numpy as np
from pathlib import Path
import shutil
import tempfile
import sys
import os

# Ensure root is in path
sys.path.append(os.getcwd())

from training_dataset import build_dataset_for_ticker

class TestTrainingDatasetDaily(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.prices_dir = Path(self.test_dir) / "prices"
        self.impact_dir = Path(self.test_dir) / "impact"
        self.out_dir = Path(self.test_dir) / "training"
        
        self.prices_dir.mkdir()
        self.impact_dir.mkdir()
        self.out_dir.mkdir()
        
    def tearDown(self):
        shutil.rmtree(self.test_dir)
        
    def test_daily_dataset_completeness(self):
        ticker = "TEST_TICKER"
        
        # 1. Create Prices (Daily, 2017-2023 ~ 1500 days)
        dates = pd.date_range("2017-01-01", "2023-01-01", freq="B", tz='UTC')
        n_days = len(dates)
        # Mock geometric brownian motion
        prices = 100 * np.exp(np.cumsum(np.random.normal(0, 0.01, n_days)))
        df_p = pd.DataFrame({"adj_close": prices, "open": prices, "close": prices}, index=dates)
        df_p.index.name = "date"
        df_p.to_csv(self.prices_dir / f"{ticker}.csv")
        
        # 2. Create Impact (Sparse)
        # 10% of days have news
        # Shifted open file format: date, impact_score, article_count
        impact_dates = np.random.choice(dates, size=int(n_days * 0.1), replace=False)
        # Format dates as YYYY-MM-DD
        impact_dates_str = [d.strftime("%Y-%m-%d") for d in impact_dates]
        
        impact_scores = np.random.normal(0, 0.5, len(impact_dates))
        df_i = pd.DataFrame({
            "date": impact_dates_str,
            "impact_score": impact_scores,
            "article_count": 1
        })
        df_i.to_csv(self.impact_dir / f"impact_{ticker}_shifted_open.csv", index=False)
        
        # 3. Build Dataset
        out_path = build_dataset_for_ticker(ticker, 
                                            impact_dir=self.impact_dir,
                                            prices_dir=self.prices_dir,
                                            outdir=self.out_dir,
                                            training_window_years=None) # No filter window to check full length
        
        # Verify
        self.assertIsNotNone(out_path)
        self.assertTrue(out_path.exists())
        
        df_ds = pd.read_csv(out_path)
        
        # Completeness Check
        # Dataset should be ~ n_days - Horizon - RollingStart
        # Horizon=20, Rolling=30
        expected_min_len = n_days - 20 - 30 - 10 # allowance
        print(f"DEBUG: n_days={n_days}, dataset_len={len(df_ds)}")
        self.assertGreaterEqual(len(df_ds), expected_min_len)
        self.assertGreaterEqual(len(df_ds), 0.7 * n_days) # User requirement: > 0.7 * prices logic implicitly (1500/2000 = 0.75)
        
        # Check Columns
        required_cols = ["ret_1d", "vol_20d", "news_count_7d", "impact_sum_30d", "y"]
        for c in required_cols:
            self.assertIn(c, df_ds.columns)
            
        # Check that we didn't drop days without news
        # Count days with news_count_3d == 0 (meaning no news recently)
        # Should be > 0 because impact is sparse
        if "news_count_3d" in df_ds.columns:
            no_news_days = df_ds[df_ds["news_count_3d"] == 0]
            self.assertGreater(len(no_news_days), 0)

if __name__ == "__main__":
    unittest.main()
