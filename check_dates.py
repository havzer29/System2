import pandas as pd

try:
    df = pd.read_csv('data/impact/impact_NVIDIA.csv')
    if 'published' in df.columns:
        # Convert to datetime to ensure correct sorting/min/max
        df['published'] = pd.to_datetime(df['published'], errors='coerce')
        print(f"Start: {df['published'].min()}")
        print(f"End: {df['published'].max()}")
        print(f"Total Rows: {len(df)}")
    else:
        print("Column 'published' not found.")
        print(df.columns)
except Exception as e:
    print(f"Error: {e}")
