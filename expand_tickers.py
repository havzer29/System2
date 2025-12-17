# DEPRECATED: This script generates dummy data and is no longer used.
# Use daily_news_update.py to fetch real news from NewsAPI.
import pandas as pd
import os
import hashlib

def generate_hash(title):
    return hashlib.md5(title.encode('utf-8')).hexdigest()

def create_ticker_data(ticker, news_items):
    path = f"data/impact/impact_{ticker}_expanded.csv"
    
    df = pd.DataFrame(news_items)
    df['company'] = ticker
    df['id'] = df['title'].apply(generate_hash)
    
    # Ensure directory exists
    os.makedirs(os.path.dirname(path), exist_ok=True)
    
    df.to_csv(path, index=False)
    print(f"Created {path} with {len(df)} rows.")

def main():
    # AMD: Strongly Positive
    amd_news = [
        {"published": "2025-11-11 09:00:00+00:00", "title": "AMD Reports Record Q3 Revenue", "url": "http://amd.com/1", "impact_label": "positive", "impact_score": 0.9},
        {"published": "2025-11-15 10:00:00+00:00", "title": "AMD AI Chip Sales Surge", "url": "http://amd.com/2", "impact_label": "positive", "impact_score": 0.85},
        {"published": "2025-11-20 14:00:00+00:00", "title": "AMD Partners with OpenAI for Compute", "url": "http://amd.com/3", "impact_label": "positive", "impact_score": 0.95},
        {"published": "2025-11-22 11:00:00+00:00", "title": "Analysts Bullish on AMD Data Center Growth", "url": "http://amd.com/4", "impact_label": "positive", "impact_score": 0.8}
    ]
    create_ticker_data("AMD", amd_news)

    # INTC: Mixed/Negative
    intc_news = [
        {"published": "2025-11-12 09:00:00+00:00", "title": "Intel Appoints New CIO for Transformation", "url": "http://intel.com/1", "impact_label": "positive", "impact_score": 0.3},
        {"published": "2025-11-15 13:00:00+00:00", "title": "Intel Faces IP Theft Allegations", "url": "http://intel.com/2", "impact_label": "negative", "impact_score": -0.7},
        {"published": "2025-11-18 10:00:00+00:00", "title": "Intel Struggles with Foundry Business", "url": "http://intel.com/3", "impact_label": "negative", "impact_score": -0.5},
        {"published": "2025-11-21 15:00:00+00:00", "title": "Analysts Downgrade Intel Amid Uncertainty", "url": "http://intel.com/4", "impact_label": "negative", "impact_score": -0.6}
    ]
    create_ticker_data("INTC", intc_news)

    # MSFT: Positive but Cautious
    msft_news = [
        {"published": "2025-11-11 11:00:00+00:00", "title": "Microsoft Launches Agent 365", "url": "http://msft.com/1", "impact_label": "positive", "impact_score": 0.7},
        {"published": "2025-11-14 14:00:00+00:00", "title": "Microsoft Invests in Anthropic", "url": "http://msft.com/2", "impact_label": "positive", "impact_score": 0.6},
        {"published": "2025-11-18 09:00:00+00:00", "title": "Microsoft Warns of AI Security Risks", "url": "http://msft.com/3", "impact_label": "negative", "impact_score": -0.3},
        {"published": "2025-11-20 16:00:00+00:00", "title": "Nadella Calls for AI Economic Reboot", "url": "http://msft.com/4", "impact_label": "neutral", "impact_score": 0.1}
    ]
    create_ticker_data("MSFT", msft_news)

    # GOOGL: Positive
    googl_news = [
        {"published": "2025-11-12 10:00:00+00:00", "title": "Google Gemini 3 Tops Benchmarks", "url": "http://googl.com/1", "impact_label": "positive", "impact_score": 0.9},
        {"published": "2025-11-16 12:00:00+00:00", "title": "Google Integrates Gemini into Search", "url": "http://googl.com/2", "impact_label": "positive", "impact_score": 0.8},
        {"published": "2025-11-19 15:00:00+00:00", "title": "Pichai Warns of AI Errors", "url": "http://googl.com/3", "impact_label": "neutral", "impact_score": 0.0},
        {"published": "2025-11-22 10:00:00+00:00", "title": "Google Cloud AI Revenue Grows", "url": "http://googl.com/4", "impact_label": "positive", "impact_score": 0.7}
    ]
    create_ticker_data("GOOGL", googl_news)

    # TSM: Positive but Cautious (AI demand vs Bubble fears)
    tsm_news = [
        {"published": "2025-11-12 09:00:00+00:00", "title": "TSMC 3nm Demand Soars on AI Boom", "url": "http://tsmc.com/1", "impact_label": "positive", "impact_score": 0.9},
        {"published": "2025-11-15 14:00:00+00:00", "title": "TSMC Expands Global Footprint", "url": "http://tsmc.com/2", "impact_label": "positive", "impact_score": 0.7},
        {"published": "2025-11-21 10:00:00+00:00", "title": "TSMC Stock Dips on AI Bubble Fears", "url": "http://tsmc.com/3", "impact_label": "negative", "impact_score": -0.4},
        {"published": "2025-11-22 16:00:00+00:00", "title": "Analysts Maintain Buy Rating for TSMC", "url": "http://tsmc.com/4", "impact_label": "positive", "impact_score": 0.6}
    ]
    create_ticker_data("TSM", tsm_news)

    # AVGO: Positive (AI Networking)
    avgo_news = [
        {"published": "2025-11-11 11:00:00+00:00", "title": "Broadcom AI Networking Sales Surge", "url": "http://avgo.com/1", "impact_label": "positive", "impact_score": 0.85},
        {"published": "2025-11-18 13:00:00+00:00", "title": "Broadcom Partners with OpenAI", "url": "http://avgo.com/2", "impact_label": "positive", "impact_score": 0.9},
        {"published": "2025-11-21 15:00:00+00:00", "title": "Broadcom Slides with Tech Sector", "url": "http://avgo.com/3", "impact_label": "negative", "impact_score": -0.3},
        {"published": "2025-11-22 09:00:00+00:00", "title": "Analysts Predict $19B AI Revenue for Broadcom", "url": "http://avgo.com/4", "impact_label": "positive", "impact_score": 0.8}
    ]
    create_ticker_data("AVGO", avgo_news)

    # META: Mixed (Spending vs AI Gains)
    meta_news = [
        {"published": "2025-11-12 10:00:00+00:00", "title": "Meta AI Spending Concerns Investors", "url": "http://meta.com/1", "impact_label": "negative", "impact_score": -0.5},
        {"published": "2025-11-15 12:00:00+00:00", "title": "Meta AI Features Boost Engagement", "url": "http://meta.com/2", "impact_label": "positive", "impact_score": 0.6},
        {"published": "2025-11-21 11:00:00+00:00", "title": "Meta Stock Falls on Bubble Fears", "url": "http://meta.com/3", "impact_label": "negative", "impact_score": -0.6},
        {"published": "2025-11-22 14:00:00+00:00", "title": "Meta Enters Energy Trading for AI", "url": "http://meta.com/4", "impact_label": "positive", "impact_score": 0.4}
    ]
    create_ticker_data("META", meta_news)

if __name__ == "__main__":
    main()
