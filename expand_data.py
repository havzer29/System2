# DEPRECATED: This script generates dummy data and is no longer used.
# Use daily_news_update.py to fetch real news from NewsAPI.
import pandas as pd
import os
import hashlib

def generate_hash(title):
    return hashlib.md5(title.encode('utf-8')).hexdigest()

def main():
    original_path = "data/impact/impact_NVIDIA.csv"
    expanded_path = "data/impact/impact_NVIDIA_expanded.csv"
    
    # Load original data
    try:
        df_orig = pd.read_csv(original_path)
        print(f"Loaded {len(df_orig)} rows from {original_path}")
    except FileNotFoundError:
        print(f"Error: {original_path} not found.")
        return

    # New Data (Simulated from Search Results)
    # Date range: Nov 11 - Nov 22, 2025
    # Sentiment derived from search summary
    
    new_data = [
        # Nov 11-13: Neutral/Positive (Anticipation)
        {"published": "2025-11-11 10:00:00+00:00", "title": "Analysts Expect Strong Q3 for NVIDIA", "url": "http://example.com/1", "impact_label": "positive", "impact_score": 0.6},
        {"published": "2025-11-12 14:00:00+00:00", "title": "NVIDIA AI Chip Demand Remains High", "url": "http://example.com/2", "impact_label": "positive", "impact_score": 0.7},
        {"published": "2025-11-13 09:00:00+00:00", "title": "Market Awaits NVIDIA Earnings", "url": "http://example.com/3", "impact_label": "neutral", "impact_score": 0.1},
        
        # Nov 14-15: Mixed (Volatility)
        {"published": "2025-11-14 11:00:00+00:00", "title": "Tech Stocks Volatile Ahead of Earnings", "url": "http://example.com/4", "impact_label": "neutral", "impact_score": -0.2},
        {"published": "2025-11-15 15:00:00+00:00", "title": "Is the AI Bubble Bursting?", "url": "http://example.com/5", "impact_label": "negative", "impact_score": -0.4},
        
        # Nov 17: Negative (Pre-earnings jitters)
        {"published": "2025-11-17 10:00:00+00:00", "title": "NVIDIA Slides as Market Dips", "url": "http://example.com/6", "impact_label": "negative", "impact_score": -0.5},
        
        # Nov 18: Mixed (Partnerships vs Pressure)
        {"published": "2025-11-18 08:00:00+00:00", "title": "NVIDIA Partners with Microsoft and Anthropic", "url": "http://example.com/7", "impact_label": "positive", "impact_score": 0.8},
        {"published": "2025-11-18 16:00:00+00:00", "title": "AI Bubble Fears Persist", "url": "http://example.com/8", "impact_label": "negative", "impact_score": -0.3},
        
        # Nov 19: Strongly Positive (Earnings)
        {"published": "2025-11-19 16:30:00+00:00", "title": "NVIDIA Smashes Earnings Expectations", "url": "http://example.com/9", "impact_label": "positive", "impact_score": 0.95},
        {"published": "2025-11-19 17:00:00+00:00", "title": "Record Data Center Revenue for NVIDIA", "url": "http://example.com/10", "impact_label": "positive", "impact_score": 0.9},
        
        # Nov 20: Mixed (Post-earnings dip)
        {"published": "2025-11-20 10:00:00+00:00", "title": "NVIDIA Stock Dips Despite Strong Earnings", "url": "http://example.com/11", "impact_label": "negative", "impact_score": -0.3},
        {"published": "2025-11-20 12:00:00+00:00", "title": "Jensen Huang Dismisses Bubble Fears", "url": "http://example.com/12", "impact_label": "positive", "impact_score": 0.5},
        
        # Nov 21: Negative (Bubble fears)
        {"published": "2025-11-21 11:00:00+00:00", "title": "Tech Sector Under Pressure", "url": "http://example.com/13", "impact_label": "negative", "impact_score": -0.6},
        
        # Nov 22: Positive (China restrictions easing?)
        {"published": "2025-11-22 09:00:00+00:00", "title": "US May Ease Chip Restrictions for NVIDIA", "url": "http://example.com/14", "impact_label": "positive", "impact_score": 0.85},
        {"published": "2025-11-22 13:00:00+00:00", "title": "Analysts Predict 95% Rally for NVIDIA", "url": "http://example.com/15", "impact_label": "positive", "impact_score": 0.9}
    ]
    
    df_new = pd.DataFrame(new_data)
    df_new['company'] = 'NVIDIA'
    df_new['id'] = df_new['title'].apply(generate_hash)
    
    # Combine
    df_combined = pd.concat([df_orig, df_new], ignore_index=True)
    
    # Dedupe just in case
    df_combined = df_combined.drop_duplicates(subset=['id'])
    
    # Save
    df_combined.to_csv(expanded_path, index=False)
    print(f"Saved expanded dataset to {expanded_path} with {len(df_combined)} rows (+{len(df_new)} new).")

if __name__ == "__main__":
    main()
