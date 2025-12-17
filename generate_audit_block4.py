import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from utils_io import ensure_outdir_and_write

def generate_audit_block4(impact_csv: str, outdir: str):
    df = pd.read_csv(impact_csv)
    out = Path(outdir)
    
    # 1. Histogram of Impact
    if 'score' in df.columns:
        fig, ax = plt.subplots()
        df['score'].hist(bins=20, ax=ax)
        ax.set_title("Impact Score Distribution")
        ensure_outdir_and_write(out / "impact_hist.png", fig.savefig)
        plt.close(fig)
        
    # 2. Top 10 Sources
    if 'source_name' in df.columns:
        top_sources = df['source_name'].value_counts().head(10)
        fig, ax = plt.subplots()
        top_sources.plot(kind='bar', ax=ax)
        ax.set_title("Top 10 Sources")
        plt.tight_layout()
        ensure_outdir_and_write(out / "top_sources.png", fig.savefig)
        plt.close(fig)
        
    # 3. Items >= 21:00 UTC
    if 'published' in df.columns:
        df['published'] = pd.to_datetime(df['published'], utc=True)
        late_items = df[df['published'].dt.hour >= 21]
        late_count = len(late_items)
    else:
        late_count = 0
        
    # Markdown Report
    md = f"""# Audit Block 4 - Impact Analysis

## Impact Distribution
![Impact Distribution](impact_hist.png)

## Top Sources
![Top Sources](top_sources.png)

## Late Items (>= 21:00 UTC)
- Count: {late_count}
- Percentage: {late_count / len(df) * 100:.1f}%

"""
    ensure_outdir_and_write(out / "audit_impact.md", lambda p, t: p.write_text(t, encoding='utf-8'), md)
    print(f"Audit Block 4 generated at {out / 'audit_impact.md'}")

if __name__ == "__main__":
    generate_audit_block4("data/impact/impact_NVIDIA_shifted_open.csv", "data/audit_block4")
