import pytest
import sqlite3
import pandas as pd
from pathlib import Path
from portfolio_tracker import PortfolioTracker
import os

DB_PATH = Path("data/test_portfolio_pytest.db")

@pytest.fixture
def clean_db():
    if DB_PATH.exists():
        os.remove(DB_PATH)
    yield DB_PATH
    if DB_PATH.exists():
        os.remove(DB_PATH)

def test_schema_creation(clean_db):
    pt = PortfolioTracker(clean_db)
    
    with sqlite3.connect(clean_db) as conn:
        tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", conn)
        names = tables['name'].tolist()
        assert "portfolio_orders" in names
        assert "portfolio_positions" in names
        assert "portfolio_nav" in names
        assert "portfolio_meta" in names
        
        # Check defaults
        res = conn.execute("SELECT value FROM portfolio_meta WHERE key='initial_nav'").fetchone()
        assert res[0] == "10000.0"

def test_plan_rebalance(clean_db):
    pt = PortfolioTracker(clean_db)
    alloc = {"NVDA": 5000.0, "TSLA": -2000.0}
    pt.plan_rebalance("2024-01-01", alloc)
    
    with sqlite3.connect(clean_db) as conn:
        df = pd.read_sql("SELECT * FROM portfolio_orders", conn)
        assert len(df) == 2
        assert df[df["ticker"]=="NVDA"]["side"].iloc[0] == "LONG"
        assert df[df["ticker"]=="TSLA"]["side"].iloc[0] == "SHORT"
        assert df["status"].iloc[0] == "PLANNED"

# logic tests (fill/nav) logic would require mocking get_prices or yfinance
# leaving that for integration tests or skipping for now.
