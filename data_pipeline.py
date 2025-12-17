import pandas as pd
import numpy as np
import hashlib
from pathlib import Path
from typing import List, Optional

# Hardcoded holidays or closed days could be added here if needed, 
# but for now we follow the simple logic requested.

def align_to_session(ts: pd.Timestamp, cutoff_utc: int = 21, open_et_hhmm: str = '13:30') -> pd.Timestamp:
    """
    Aligns a UTC timestamp to the trading session.
    - If ts.hour >= cutoff_utc (UTC) => shift to next day at open_et_hhmm ET.
    - Else => same day at open_et_hhmm ET.
    
    Note: The output is naive timestamp representing ET time, or tz-aware if preferred.
    The user request implies a shift logic:
    "Si ts.hour >= 21 (UTC) => décale au jour suivant 13:30 ET."
    "Sinon => même jour 13:30 ET."
    
    We will return a timezone-naive timestamp in ET (implied) or keep it simple as requested.
    The one-liner example uses: 
    df.loc[m,'published'].dt.normalize()+pd.Timedelta(days=1,hours=13,minutes=30)
    which results in a naive timestamp (since normalize() drops time).
    We will follow that logic.
    """
    if pd.isna(ts):
        return pd.NaT
    
    # Ensure ts is tz-aware UTC for the comparison, or handle naive as UTC
    if ts.tzinfo is None:
        ts = ts.tz_localize('UTC')
    else:
        ts = ts.tz_convert('UTC')
        
    h, m = map(int, open_et_hhmm.split(':'))
    
    if ts.hour >= cutoff_utc:
        # Next day
        target_date = ts.normalize() + pd.Timedelta(days=1)
    else:
        # Same day
        target_date = ts.normalize()
        
    # Add the ET open time offset
    # Note: This creates a naive timestamp which effectively represents the ET time 
    # but without timezone info, matching the one-liner behavior.
    aligned = target_date.replace(tzinfo=None) + pd.Timedelta(hours=h, minutes=m)
    
    return aligned

def dedupe_news(df: pd.DataFrame) -> pd.DataFrame:
    """
    Deduplicates news based on title, url, and a hash of (title+url).
    """
    if df.empty:
        return df
        
    # Create a hash column for robust deduplication
    def _hash_row(row):
        t = str(row.get('title', '')).strip()
        u = str(row.get('url', '')).strip()
        return hashlib.md5(f"{t}{u}".encode('utf-8')).hexdigest()
        
    df['dedup_hash'] = df.apply(_hash_row, axis=1)
    
    # Drop duplicates based on the hash
    df_dedup = df.drop_duplicates(subset=['dedup_hash'], keep='first')
    
    # Also drop if title and url are identical (redundant but safe)
    if 'title' in df_dedup.columns and 'url' in df_dedup.columns:
        df_dedup = df_dedup.drop_duplicates(subset=['title', 'url'], keep='first')
        
    return df_dedup.drop(columns=['dedup_hash'])

def normalize_sources(df: pd.DataFrame) -> pd.DataFrame:
    """
    Standardizes source_name, normalizes impact_label, and maps entities.
    """
    if df.empty:
        return df
        
    df = df.copy()
    
    # Normalize source_name (example logic, can be expanded)
    if 'source_name' in df.columns:
        df['source_name'] = df['source_name'].astype(str).str.lower().str.strip()
        
    # Normalize impact_label
    # Assuming impact_label map: Positive -> positive, Negative -> negative, etc.
    if 'impact_label' in df.columns:
        df['impact_label'] = df['impact_label'].astype(str).str.lower().str.strip()
        
    # Map entities (e.g. ensure NVDA is consistent)
    # This is a placeholder for more complex entity mapping if required
    if 'company' in df.columns:
        df['company'] = df['company'].replace({'Nvidia': 'NVDA', 'NVIDIA Corporation': 'NVDA'})
        
    return df

def process_impact_data(input_path: str, output_path: str, cutoff_utc: int = 21):
    """
    Full processing pipeline for impact data.
    """
    from utils_io import ensure_outdir_and_write
    
    df = pd.read_csv(input_path)
    
    # 1. Dedupe
    df = dedupe_news(df)
    
    # 2. Normalize
    df = normalize_sources(df)
    
    # 3. Align timestamps
    if 'published' in df.columns:
        df['published'] = pd.to_datetime(df['published'], utc=True, errors='coerce')
        # Apply alignment
        # Vectorized approach for performance, similar to the one-liner but using our logic
        # We'll use apply for clarity as the function is complex, or vectorize if needed.
        # For strict adherence to the one-liner logic:
        
        m = df['published'].dt.hour >= cutoff_utc
        
        # Create two masks and assign
        # Note: We need to handle the timezone stripping carefully to match the one-liner
        
        # Shifted (Late)
        df.loc[m, 'published'] = df.loc[m, 'published'].dt.normalize() + pd.Timedelta(days=1, hours=13, minutes=30)
        
        # Not Shifted (Early)
        df.loc[~m, 'published'] = df.loc[~m, 'published'].dt.normalize() + pd.Timedelta(hours=13, minutes=30)
        
        # Ensure naive
        df['published'] = df['published'].dt.tz_localize(None)
        
    ensure_outdir_and_write(output_path, df.to_csv, index=False)
    print(f"Processed data saved to {output_path}")

if __name__ == "__main__":
    # Example usage or CLI entry point if needed
    pass
