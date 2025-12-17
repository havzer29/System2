import pandas as pd
import numpy as np

def cost_model(turnover: pd.Series, spread_proxy: pd.Series = None, 
               fees_bps: float = 5.0, slip_bps: float = 2.0) -> pd.Series:
    """
    Calculates transaction costs based on turnover.
    
    Args:
        turnover: Series of absolute weight changes (turnover).
        spread_proxy: Optional series representing spread (not used in simple model but good for API).
        fees_bps: Fixed fees in basis points.
        slip_bps: Slippage estimate in basis points.
        
    Returns:
        Series of costs (as a decimal, e.g., 0.0005 for 5bps).
    """
    total_bps = fees_bps + slip_bps
    costs = turnover * (total_bps / 10000.0)
    return costs
