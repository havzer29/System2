import pandas as pd
import numpy as np
from utils_io import ensure_outdir_and_write
from pathlib import Path

def simulate_execution(orders: pd.DataFrame, mode: str = 'MKT', 
                       latency_ms: int = 10, outdir: Path = None) -> pd.DataFrame:
    """
    Simulates execution of orders.
    
    Args:
        orders: DataFrame with 'date', 'ticker', 'quantity', 'side'.
        mode: 'MKT' (Market) or 'LMT' (Limit).
        latency_ms: Simulated latency in milliseconds.
        outdir: Directory to save execution logs.
        
    Returns:
        DataFrame of fills.
    """
    fills = orders.copy()
    
    # Simulate fill price (placeholder logic)
    # In a real sim, we'd look at quotes. Here we assume fill at decision price + slippage/latency noise.
    # We don't have price data passed in, so we just mark them as filled.
    fills['fill_qty'] = fills['quantity']
    fills['status'] = 'FILLED'
    fills['latency_ms'] = latency_ms
    
    if outdir:
        ensure_outdir_and_write(outdir / "orders.csv", orders.to_csv, index=False)
        ensure_outdir_and_write(outdir / "fills.csv", fills.to_csv, index=False)
        
    return fills
