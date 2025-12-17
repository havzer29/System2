"""
Tests for news_storage.py module.

Tests the SQLite database operations for storing and retrieving news articles.
"""

import pytest
import sqlite3
import tempfile
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import after adding to path
import news_storage


@pytest.fixture
def temp_db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "test_news.db"
        # Temporarily override the DB_PATH
        original_db_path = news_storage.DB_PATH
        news_storage.DB_PATH = db_path
        
        yield db_path
        
        # Restore original path
        news_storage.DB_PATH = original_db_path


def test_init_schema(temp_db):
    """Test that init_schema creates the articles table correctly."""
    news_storage.init_schema()
    
    # Verify table exists
    conn = sqlite3.connect(temp_db)
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='articles'"
    )
    tables = cursor.fetchall()
    conn.close()
    
    assert len(tables) == 1
    assert tables[0][0] == 'articles'


def test_upsert_articles_basic(temp_db):
    """Test inserting basic articles."""
    news_storage.init_schema()
    
    articles = [
        {
            "published_at": "2024-01-15T10:30:00Z",
            "title": "NVIDIA beats earnings expectations",
            "description": "Strong GPU sales drive record revenue",
            "url": "https://example.com/news1",
            "source": "TechNews",
        },
        {
            "published_at": "2024-01-15T11:00:00Z",
            "title": "AMD announces new AI chips",
            "description": "New datacenter GPUs target AI market",
            "url": "https://example.com/news2",
            "source": "TechNews",
        },
    ]
    
    inserted = news_storage.upsert_articles("NVDA", articles)
    
    assert inserted >= 1  # At least one should be inserted


def test_upsert_articles_no_duplicates(temp_db):
    """Test that duplicate articles are not inserted twice."""
    news_storage.init_schema()
    
    article = {
        "published_at": "2024-01-15T10:30:00Z",
        "title": "NVIDIA beats earnings",
        "description": "Strong sales",
        "url": "https://example.com/news1",
        "source": "TechNews",
    }
    
    # Insert first time
    first_insert = news_storage.upsert_articles("NVDA", [article])
    
    # Try to insert again (should be ignored - no duplicate)
    second_insert = news_storage.upsert_articles("NVDA", [article])
    
    # Fetch all articles
    all_articles = news_storage.fetch_articles("NVDA")
    
    # There should be only 1 article, not 2
    assert len(all_articles) == 1


def test_fetch_articles(temp_db):
    """Test fetching articles by ticker."""
    news_storage.init_schema()
    
    # Insert articles for different tickers
    nvda_articles = [
        {
            "published_at": "2024-01-15T10:30:00Z",
            "title": "NVDA news article",
            "description": "About NVIDIA",
        }
    ]
    amd_articles = [
        {
            "published_at": "2024-01-15T11:00:00Z",
            "title": "AMD news article",
            "description": "About AMD",
        }
    ]
    
    news_storage.upsert_articles("NVDA", nvda_articles)
    news_storage.upsert_articles("AMD", amd_articles)
    
    # Fetch only NVDA articles
    nvda_result = news_storage.fetch_articles("NVDA")
    amd_result = news_storage.fetch_articles("AMD")
    
    assert len(nvda_result) == 1
    assert nvda_result[0]['title'] == "NVDA news article"
    
    assert len(amd_result) == 1
    assert amd_result[0]['title'] == "AMD news article"


def test_get_latest_published_at(temp_db):
    """Test getting the latest published_at date for a ticker."""
    news_storage.init_schema()
    
    articles = [
        {
            "published_at": "2024-01-10T10:00:00Z",
            "title": "Old news",
        },
        {
            "published_at": "2024-01-15T15:00:00Z",
            "title": "Newest news",
        },
        {
            "published_at": "2024-01-12T12:00:00Z",
            "title": "Middle news",
        },
    ]
    
    news_storage.upsert_articles("NVDA", articles)
    
    latest = news_storage.get_latest_published_at("NVDA")
    
    # Should return the newest date
    assert latest == "2024-01-15T15:00:00Z"


def test_get_latest_published_at_no_articles(temp_db):
    """Test that get_latest_published_at returns None when no articles exist."""
    news_storage.init_schema()
    
    latest = news_storage.get_latest_published_at("NONEXISTENT")
    
    assert latest is None
