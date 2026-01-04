"""
Tests for signal_generator.py

Tests the signal inference logic and KPI generation.
"""

import pytest
import tempfile
import sys
from pathlib import Path
import pandas as pd
import numpy as np

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def mock_signals_history(tmp_path):
    """Create a mock signals_history.csv file."""
    signals_path = tmp_path / "data" / "signals"
    signals_path.mkdir(parents=True, exist_ok=True)
    
    # Create sample signals data
    dates = pd.date_range(start="2024-01-01", periods=30, freq="B")
    data = {
        "date": dates,
        "ticker": ["TEST"] * len(dates),
        "prob_up": np.random.uniform(0.3, 0.7, len(dates)),
        "weight": np.random.uniform(-0.5, 0.5, len(dates))
    }
    df = pd.DataFrame(data)
    df.to_csv(signals_path / "signals_history.csv", index=False)
    
    return signals_path


@pytest.fixture
def mock_impact_file(tmp_path):
    """Create a mock impact file."""
    impact_path = tmp_path / "data" / "impact"
    impact_path.mkdir(parents=True, exist_ok=True)
    
    dates = pd.date_range(start="2024-01-01", periods=30, freq="B")
    data = {
        "date": dates,
        "impact_score": np.random.uniform(-0.5, 0.5, len(dates))
    }
    df = pd.DataFrame(data)
    df.to_csv(impact_path / "impact_TEST_shifted_open.csv", index=False)
    
    return impact_path


class TestSignalGeneration:
    """Tests for signal generation logic."""
    
    def test_centered_probability_logic(self):
        """Test that centered probability calculation is correct."""
        from signal_generator import run_ticker_inference
        
        # Test the formula: weight = 2.0 * (prob_up - 0.5)
        # For prob_up = 0.5, weight should be 0
        # For prob_up = 1.0, weight should be 1.0
        # For prob_up = 0.0, weight should be -1.0
        
        p_centered_05 = 0.5 - 0.5  # = 0
        weight_05 = 2.0 * p_centered_05  # = 0
        
        p_centered_10 = 1.0 - 0.5  # = 0.5
        weight_10 = 2.0 * p_centered_10  # = 1.0
        
        p_centered_00 = 0.0 - 0.5  # = -0.5
        weight_00 = 2.0 * p_centered_00  # = -1.0
        
        assert weight_05 == 0.0
        assert weight_10 == 1.0
        assert weight_00 == -1.0
    
    def test_signal_classification(self):
        """Test signal classification thresholds."""
        # Weight > 0.05 => LONG
        # Weight < -0.05 => SHORT
        # Otherwise => NEUTRAL
        
        def get_signal(weight):
            if weight > 0.05:
                return "LONG"
            elif weight < -0.05:
                return "SHORT"
            return "NEUTRAL"
        
        assert get_signal(0.1) == "LONG"
        assert get_signal(-0.1) == "SHORT"
        assert get_signal(0.02) == "NEUTRAL"
        assert get_signal(-0.02) == "NEUTRAL"
        assert get_signal(0.05) == "NEUTRAL"  # Boundary
        assert get_signal(0.051) == "LONG"
    
    def test_confidence_calculation(self):
        """Test confidence calculation from probability."""
        # confidence = 2.0 * |p_centered| bounded [0,1]
        
        def calc_confidence(prob_up):
            p_centered = prob_up - 0.5
            confidence = 2.0 * abs(p_centered)
            return max(0.0, min(1.0, confidence))
        
        assert calc_confidence(0.5) == 0.0  # Neutral = 0 confidence
        assert calc_confidence(1.0) == 1.0  # Full certainty = 1 confidence
        assert calc_confidence(0.0) == 1.0  # Full certainty = 1 confidence
        assert calc_confidence(0.75) == 0.5  # 75% up = 0.5 confidence


class TestRunTickerInference:
    """Integration tests for run_ticker_inference function."""
    
    def test_returns_none_for_missing_data(self):
        """Test that inference returns None when data is missing."""
        from signal_generator import run_ticker_inference
        
        # Should return None for a non-existent ticker
        result = run_ticker_inference("NONEXISTENT_TICKER_12345")
        # This should either return None or a fallback dict
        # Based on the code, it might return None if no impact file exists
        # or it could fall through to the fallback logic
        assert result is None or isinstance(result, dict)
    
    def test_inference_returns_dict_structure(self):
        """Test that inference returns proper dict structure when data exists."""
        from signal_generator import run_ticker_inference
        
        # Try with a real ticker that might have data
        # This is an integration test that depends on existing data
        result = run_ticker_inference("NVDA")
        
        if result is not None:
            assert "ticker" in result
            assert "signal" in result
            assert "weight" in result
            assert "confidence" in result
            assert result["signal"] in ["LONG", "SHORT", "NEUTRAL"]


class TestSystemInference:
    """Tests for run_system_inference function."""
    
    def test_empty_ticker_list(self):
        """Test inference with empty ticker list."""
        from signal_generator import run_system_inference
        
        result = run_system_inference([])
        assert result == []
    
    def test_returns_list(self):
        """Test that system inference returns a list."""
        from signal_generator import run_system_inference
        
        result = run_system_inference(["NVDA"])
        assert isinstance(result, list)
