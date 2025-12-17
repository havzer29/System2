from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Iterable, Dict, Any, Optional, List
import datetime as dt
import json
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

DB_PATH = Path("data/news/news.db")

def get_connection() -> sqlite3.Connection:
    """
    Establishes a connection to the SQLite database.
    Creates the directory if it doesn't exist.
    Enables foreign keys.
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row  # Access columns by name
    return conn

def init_schema() -> None:
    """
    Creates the tables if they don't exist.
    Table: articles
    """
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                source TEXT,
                published_at TEXT NOT NULL,
                retrieved_at TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                url TEXT,
                content TEXT,
                raw_json TEXT,
                sentiment REAL,
                impact_score REAL,
                UNIQUE(ticker, title, published_at)
            );
        """)
        conn.commit()
    finally:
        conn.close()

def upsert_articles(ticker: str, articles: Iterable[Dict[str, Any]]) -> int:
    """
    Inserts a list of articles for a ticker.
    Ignores duplicates based on UNIQUE(ticker, title, published_at).
    
    Args:
        ticker: The stock ticker symbol.
        articles: A list of dictionaries representing articles.
    
    Returns:
        The number of articles actually inserted.
    """
    conn = get_connection()
    inserted_count = 0
    retrieved_at = dt.datetime.utcnow().isoformat()
    
    try:
        for article in articles:
            try:
                # Prepare values, handling optional fields
                published_at = article.get("published_at")
                if not published_at:
                    log.warning(f"Skipping article without published_at: {article.get('title', 'Unknown')}")
                    continue
                    
                title = article.get("title")
                if not title:
                    log.warning("Skipping article without title")
                    continue

                conn.execute("""
                    INSERT OR IGNORE INTO articles (
                        ticker, source, published_at, retrieved_at, title, 
                        description, url, content, raw_json, sentiment, impact_score
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ticker,
                    article.get("source"),
                    published_at,
                    retrieved_at,
                    title,
                    article.get("description"),
                    article.get("url"),
                    article.get("content"),
                    article.get("raw_json"),
                    article.get("sentiment"),
                    article.get("impact_score")
                ))
                
                # Check if a row was actually inserted
                if conn.total_changes > 0:
                    inserted_count += 1
                    
            except sqlite3.Error as e:
                log.error(f"Error inserting article {article.get('title', 'Unknown')}: {e}")

        conn.commit()
    finally:
        conn.close()
        
    return inserted_count

def fetch_articles(
    ticker: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Retrieves articles for a ticker between start and end dates (inclusive).
    
    Args:
        ticker: The stock ticker symbol.
        start: Start date string (YYYY-MM-DD) or None.
        end: End date string (YYYY-MM-DD) or None.
        limit: Max number of articles to return.
        
    Returns:
        List of dictionaries representing the articles.
    """
    conn = get_connection()
    query = "SELECT * FROM articles WHERE ticker = ?"
    params = [ticker]
    
    if start:
        query += " AND published_at >= ?"
        params.append(start)
    
    if end:
        # Assuming end date is inclusive, we might want to append time if it's just a date,
        # but simple string comparison works for ISO format if we are careful.
        # If end is '2023-01-01', it covers everything up to '2023-01-01T...'
        # To be safe for 'YYYY-MM-DD', let's assume we want everything on that day too.
        # But for simplicity, let's stick to string comparison.
        query += " AND published_at <= ?"
        params.append(end + "T23:59:59" if len(end) == 10 else end)
        
    query += " ORDER BY published_at DESC"
    
    if limit:
        query += " LIMIT ?"
        params.append(limit)
        
    try:
        cursor = conn.execute(query, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

def get_latest_published_at(ticker: str) -> Optional[str]:
    """
    Returns the most recent published_at (ISO string) for this ticker in the DB,
    or None if there are no articles.
    """
    conn = get_connection()
    try:
        cursor = conn.execute(
            "SELECT MAX(published_at) as latest FROM articles WHERE ticker = ?", 
            (ticker,)
        )
        row = cursor.fetchone()
        return row['latest'] if row and row['latest'] else None
    finally:
        conn.close()
