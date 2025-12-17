"""
Tests for news_impact_builder.py module.

Tests the impact scoring and CSV generation for news articles.
"""

import pytest
import tempfile
import sys
from pathlib import Path
import pandas as pd

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import news_storage
import news_impact_builder


@pytest.fixture
def temp_dirs():
    """Create temporary directories for testing."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "news" / "test_news.db"
        impact_dir = Path(tmp_dir) / "impact"
        
        # Override DB path
        original_db_path = news_storage.DB_PATH
        news_storage.DB_PATH = db_path
        
        yield {
            "db_path": db_path,
            "impact_dir": str(impact_dir),
            "tmp_dir": tmp_dir
        }
        
        # Restore
        news_storage.DB_PATH = original_db_path


def test_rule_based_score_positive():
    """Test that positive keywords generate positive scores."""
    # Test various positive patterns that match the regex:
    # record\s+order, partnership, wins\s+deal, beats\s+estimate, guidance\s+raise,
    # expands, launch(es)?, surge, growth, award, wins, adds\s+capacity,
    # datacenter\s+deal, GPU\s+order, accelerat(e|ion)
    positive_texts = [
        "Company announces record order for AI chips",  # record order
        "New partnership with major cloud provider",      # partnership
        "Company beats estimate with strong revenue",    # beats estimate
        "Company wins big datacenter deal",              # datacenter deal
        "Strong growth in AI segment",                   # growth
        "Company launches new product line",             # launches
        "Stock surge following announcement",            # surge
    ]
    
    for text in positive_texts:
        score = news_impact_builder.rule_based_score(text)
        assert score > 0, f"Expected positive score for: {text}"


def test_rule_based_score_negative():
    """Test that negative keywords generate negative scores."""
    negative_texts = [
        "Export control regulations impact sales",
        "Product recall announced due to defects",
        "Company misses estimate on weak demand",
        "Analyst downgrade on valuation concerns",
        "Shortage delays product shipments",
    ]
    
    for text in negative_texts:
        score = news_impact_builder.rule_based_score(text)
        assert score < 0, f"Expected negative score for: {text}"


def test_rule_based_score_neutral():
    """Test that neutral text generates zero score."""
    neutral_texts = [
        "Company hosts annual meeting",
        "CEO speaks at conference",
        "Stock market closes for holiday",
    ]
    
    for text in neutral_texts:
        score = news_impact_builder.rule_based_score(text)
        assert score == 0, f"Expected neutral (0) score for: {text}"


def test_rule_based_score_empty():
    """Test handling of empty/None input."""
    assert news_impact_builder.rule_based_score("") == 0
    assert news_impact_builder.rule_based_score("   ") == 0
    assert news_impact_builder.rule_based_score(None) == 0


def test_build_impact_for_ticker(temp_dirs):
    """Test that build_impact_for_ticker creates the expected CSV files."""
    # Setup: Initialize schema and insert test articles
    news_storage.init_schema()
    
    # Create articles spanning multiple days
    articles = [
        {
            "published_at": "2024-01-10T14:00:00Z",
            "title": "NVDA beats earnings with record GPU sales",
            "description": "Strong datacenter growth drives revenue",
        },
        {
            "published_at": "2024-01-11T10:00:00Z",
            "title": "NVDA announces new AI partnership",
            "description": "Major cloud provider deal announced",
        },
        {
            "published_at": "2024-01-12T16:00:00Z",
            "title": "NVDA product launch event scheduled",
            "description": "New GPU architecture expected",
        },
    ]
    
    news_storage.upsert_articles("NVDA", articles)
    
    # Build impact files
    result = news_impact_builder.build_impact_for_ticker(
        "NVDA", 
        outdir=temp_dirs["impact_dir"]
    )
    
    # Verify the shifted file was created
    assert result is not None
    assert result.exists()
    
    # Check the raw impact file exists
    raw_file = Path(temp_dirs["impact_dir"]) / "impact_NVDA.csv"
    assert raw_file.exists()
    
    # Check the shifted file exists
    shifted_file = Path(temp_dirs["impact_dir"]) / "impact_NVDA_shifted_open.csv"
    assert shifted_file.exists()
    
    # Verify content of shifted file
    df = pd.read_csv(shifted_file)
    assert len(df) >= 1  # Should have at least one day
    assert "date" in df.columns
    assert "impact_score" in df.columns


def test_build_impact_for_ticker_no_articles(temp_dirs):
    """Test that build_impact_for_ticker handles missing articles gracefully."""
    news_storage.init_schema()
    
    # Try to build impact for a ticker with no articles
    result = news_impact_builder.build_impact_for_ticker(
        "NONEXISTENT",
        outdir=temp_dirs["impact_dir"]
    )
    
    # Should return None, not crash
    assert result is None


def test_build_impact_for_all_tickers(temp_dirs):
    """Test batch processing of multiple tickers."""
    news_storage.init_schema()
    
    # Add articles for some tickers
    news_storage.upsert_articles("NVDA", [
        {"published_at": "2024-01-10T14:00:00Z", "title": "NVDA news"}
    ])
    news_storage.upsert_articles("AMD", [
        {"published_at": "2024-01-10T14:00:00Z", "title": "AMD news"}
    ])
    
    # Build for list including one without articles
    stats = news_impact_builder.build_impact_for_all_tickers(["NVDA", "AMD", "MISSING"])
    
    # Check stats structure
    assert "success" in stats
    assert "failed" in stats
    
    # NVDA and AMD should succeed, MISSING should fail
    assert "NVDA" in stats["success"]
    assert "AMD" in stats["success"]
    assert "MISSING" in stats["failed"]
