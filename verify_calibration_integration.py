#!/usr/bin/env python3
"""
Comprehensive verification script for probability calibration integration.

This script validates the entire calibration pipeline:
1. Model training with calibration
2. Signal generation with calibrated probabilities
3. API endpoints returning correct calibration data
4. Data integrity across all components
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Dict, Any

import pandas as pd
import numpy as np

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
log = logging.getLogger(__name__)

# Test configuration
TEST_TICKER = "NVDA"
MIN_SAMPLES_FOR_CALIBRATION = 30


class CalibrationVerifier:
    """Verifies calibration integration across the trading system."""
    
    def __init__(self, ticker: str = TEST_TICKER):
        self.ticker = ticker
        self.results = {
            "ticker": ticker,
            "tests_passed": 0,
            "tests_failed": 0,
            "warnings": [],
            "errors": []
        }
    
    def verify_model_files(self) -> bool:
        """Verify model, calibrator, and metadata files exist."""
        log.info(f"=== Verifying Model Files for {self.ticker} ===")
        
        model_dir = Path("models") / self.ticker
        model_path = model_dir / "model.pkl"
        calib_path = model_dir / "calibration.pkl"
        meta_path = model_dir / "metadata.json"
        
        # Check model exists
        if not model_path.exists():
            self.results["errors"].append(f"Model file not found: {model_path}")
            log.error(f"❌ Model file not found: {model_path}")
            return False
        log.info(f"✓ Model file exists: {model_path}")
        
        # Check metadata
        if not meta_path.exists():
            self.results["errors"].append(f"Metadata file not found: {meta_path}")
            log.error(f"❌ Metadata file not found: {meta_path}")
            return False
        
        # Read metadata
        try:
            with open(meta_path, 'r') as f:
                meta = json.load(f)
            
            calib_method = meta.get("calibration_method", "none")
            calib_status = meta.get("calibration_status", "none")
            n_samples = meta.get("n_samples", 0)
            stage = meta.get("stage", "unknown")
            
            log.info(f"✓ Metadata loaded:")
            log.info(f"  - Stage: {stage}")
            log.info(f"  - Samples: {n_samples}")
            log.info(f"  - Calibration method: {calib_method}")
            log.info(f"  - Calibration status: {calib_status}")
            
            # Verify calibration file if method is not "none"
            if calib_method != "none":
                if not calib_path.exists():
                    self.results["errors"].append(
                        f"Calibration method is '{calib_method}' but calibration.pkl not found"
                    )
                    log.error(f"❌ Calibration file missing despite method={calib_method}")
                    return False
                log.info(f"✓ Calibration file exists: {calib_path}")
            else:
                if stage == "mature" and n_samples >= MIN_SAMPLES_FOR_CALIBRATION:
                    self.results["warnings"].append(
                        f"Mature model with {n_samples} samples but no calibration"
                    )
                    log.warning(f"⚠️  Mature model but calibration_method='none'")
                else:
                    log.info(f"  No calibration (expected for stage={stage}, n={n_samples})")
            
            self.results["model_metadata"] = meta
            self.results["tests_passed"] += 1
            return True
            
        except Exception as e:
            self.results["errors"].append(f"Error reading metadata: {e}")
            log.error(f"❌ Error reading metadata: {e}")
            return False
    
    def verify_signals_data(self) -> bool:
        """Verify signals_history.csv contains calibrated probabilities."""
        log.info(f"\n=== Verifying Signals Data for {self.ticker} ===")
        
        signals_path = Path("data/signals/signals_history.csv")
        
        if not signals_path.exists():
            self.results["errors"].append(f"Signals file not found: {signals_path}")
            log.error(f"❌ Signals file not found: {signals_path}")
            return False
        
        try:
            df = pd.read_csv(signals_path)
            df_ticker = df[df["ticker"] == self.ticker]
            
            if df_ticker.empty:
                self.results["errors"].append(f"No signals found for {self.ticker}")
                log.error(f"❌ No signals found for {self.ticker}")
                return False
            
            log.info(f"✓ Found {len(df_ticker)} signal records for {self.ticker}")
            
            # Check required columns
            required_cols = ["prob_up", "prob_up_raw"]
            missing_cols = [col for col in required_cols if col not in df_ticker.columns]
            
            if missing_cols:
                self.results["errors"].append(f"Missing columns in signals: {missing_cols}")
                log.error(f"❌ Missing columns: {missing_cols}")
                return False
            
            log.info(f"✓ All required columns present: {required_cols}")
            
            # Get latest signal
            df_ticker = df_ticker.sort_values("date")
            latest = df_ticker.iloc[-1]
            
            prob_raw = float(latest["prob_up_raw"])
            prob_calib = float(latest["prob_up"])
            
            log.info(f"\n  Latest Signal ({latest['date']}):")
            log.info(f"  - prob_up_raw:    {prob_raw:.4f} ({prob_raw*100:.2f}%)")
            log.info(f"  - prob_up (calib): {prob_calib:.4f} ({prob_calib*100:.2f}%)")
            log.info(f"  - Difference:      {prob_calib - prob_raw:+.4f} ({(prob_calib - prob_raw)*100:+.2f}%)")
            
            # Check if calibration was applied
            meta = self.results.get("model_metadata", {})
            calib_method = meta.get("calibration_method", "none")
            
            if calib_method != "none":
                if abs(prob_calib - prob_raw) < 1e-6:
                    self.results["warnings"].append(
                        f"Calibration method is '{calib_method}' but prob_up == prob_up_raw"
                    )
                    log.warning(f"⚠️  Calibration appears not to have changed probabilities")
                else:
                    log.info(f"✓ Calibration was applied (method={calib_method})")
            else:
                if abs(prob_calib - prob_raw) > 1e-6:
                    self.results["warnings"].append(
                        "prob_up != prob_up_raw but calibration_method='none'"
                    )
                    log.warning(f"⚠️  Probabilities differ despite calibration_method='none'")
            
            self.results["latest_signal"] = {
                "date": str(latest["date"]),
                "prob_up_raw": prob_raw,
                "prob_up": prob_calib,
                "position": int(latest.get("position", 0)),
                "weight_raw": float(latest.get("weight_raw", 0.0))
            }
            
            self.results["tests_passed"] += 1
            return True
            
        except Exception as e:
            self.results["errors"].append(f"Error reading signals: {e}")
            log.error(f"❌ Error reading signals: {e}")
            return False
    
    def verify_calibration_module(self) -> bool:
        """Test calibration module functions."""
        log.info(f"\n=== Verifying Calibration Module ===")
        
        try:
            from calibration import fit_calibrator, apply_calibration
            
            # Create synthetic test data
            np.random.seed(42)
            n = 100
            y_true = np.random.binomial(1, 0.6, n)
            prob_raw = np.random.uniform(0.3, 0.9, n)
            
            # Test Platt calibration
            method, calibrator = fit_calibrator(y_true, prob_raw, method="platt")
            if method != "platt" or calibrator is None:
                self.results["errors"].append("Platt calibration failed")
                log.error("❌ Platt calibration failed")
                return False
            log.info("✓ Platt calibration works")
            
            # Test applying calibration
            prob_calib = apply_calibration(prob_raw, method, calibrator)
            if prob_calib is None or len(prob_calib) != len(prob_raw):
                self.results["errors"].append("apply_calibration failed")
                log.error("❌ apply_calibration failed")
                return False
            log.info("✓ apply_calibration works")
            
            # Test isotonic calibration
            method, calibrator = fit_calibrator(y_true, prob_raw, method="isotonic")
            if method != "isotonic" or calibrator is None:
                self.results["errors"].append("Isotonic calibration failed")
                log.error("❌ Isotonic calibration failed")
                return False
            log.info("✓ Isotonic calibration works")
            
            # Test none method
            method, calibrator = fit_calibrator(y_true[:5], prob_raw[:5], method="platt")
            if method != "none":
                self.results["warnings"].append("Expected 'none' for small sample but got: " + method)
                log.warning(f"⚠️  Expected 'none' for n=5 but got: {method}")
            else:
                log.info("✓ Small sample handling works (returns 'none')")
            
            self.results["tests_passed"] += 1
            return True
            
        except Exception as e:
            self.results["errors"].append(f"Calibration module error: {e}")
            log.error(f"❌ Calibration module error: {e}")
            return False
    
    def verify_api_consistency(self) -> bool:
        """Verify API helper functions return consistent data."""
        log.info(f"\n=== Verifying API Data Consistency ===")
        
        try:
            # Import API functions
            sys.path.insert(0, str(Path.cwd()))
            from unified_system import get_latest_signal, get_company_details
            
            # Test get_latest_signal
            signal_data = get_latest_signal(self.ticker)
            if signal_data is None:
                self.results["warnings"].append(f"get_latest_signal returned None for {self.ticker}")
                log.warning(f"⚠️  get_latest_signal returned None")
            else:
                log.info(f"✓ get_latest_signal() returned data:")
                log.info(f"  - prob_up: {signal_data.get('prob_up')}")
                log.info(f"  - prob_up_raw: {signal_data.get('prob_up_raw')}")
                log.info(f"  - date: {signal_data.get('date')}")
                
                # Compare with signals file
                if "latest_signal" in self.results:
                    sig_file = self.results["latest_signal"]
                    if abs(signal_data["prob_up"] - sig_file["prob_up"]) > 1e-6:
                        self.results["errors"].append(
                            f"API prob_up ({signal_data['prob_up']}) != file prob_up ({sig_file['prob_up']})"
                        )
                        log.error("❌ API data doesn't match file data")
                        return False
                    log.info("✓ API data matches signals file")
            
            # Test get_company_details
            company_data = get_company_details(self.ticker)
            if company_data is None:
                self.results["errors"].append(f"get_company_details returned None for {self.ticker}")
                log.error(f"❌ get_company_details returned None")
                return False
            
            basic = company_data.get("basic", {})
            log.info(f"\n✓ get_company_details() returned data:")
            log.info(f"  - signal: {basic.get('signal')}")
            log.info(f"  - probability_up: {basic.get('probability_up')}")
            log.info(f"  - probability_up_raw: {basic.get('probability_up_raw')}")
            log.info(f"  - calibration_method: {basic.get('calibration_method')}")
            
            # Verify calibration_method matches metadata
            if "model_metadata" in self.results:
                meta_calib = self.results["model_metadata"].get("calibration_method", "none")
                api_calib = basic.get("calibration_method", "none")
                if meta_calib != api_calib:
                    self.results["errors"].append(
                        f"Metadata calibration_method ({meta_calib}) != API ({api_calib})"
                    )
                    log.error(f"❌ Calibration method mismatch")
                    return False
                log.info(f"✓ Calibration method consistent across API and metadata")
            
            self.results["tests_passed"] += 1
            return True
            
        except Exception as e:
            self.results["errors"].append(f"API verification error: {e}")
            log.error(f"❌ API verification error: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def print_summary(self):
        """Print verification summary."""
        log.info("\n" + "="*70)
        log.info("VERIFICATION SUMMARY")
        log.info("="*70)
        log.info(f"Ticker: {self.ticker}")
        log.info(f"Tests Passed: {self.results['tests_passed']}")
        log.info(f"Tests Failed: {self.results['tests_failed']}")
        
        if self.results["warnings"]:
            log.info(f"\nWarnings ({len(self.results['warnings'])}):")
            for w in self.results["warnings"]:
                log.warning(f"  ⚠️  {w}")
        
        if self.results["errors"]:
            log.info(f"\nErrors ({len(self.results['errors'])}):")
            for e in self.results["errors"]:
                log.error(f"  ❌ {e}")
        
        log.info("\n" + "="*70)
        
        if self.results["errors"]:
            log.error("❌ VERIFICATION FAILED")
            return False
        elif self.results["warnings"]:
            log.warning("✓ VERIFICATION PASSED WITH WARNINGS")
            return True
        else:
            log.info("✅ ALL VERIFICATIONS PASSED")
            return True
    
    def run_all_verifications(self) -> bool:
        """Run all verification tests."""
        log.info(f"Starting calibration verification for {self.ticker}...\n")
        
        tests = [
            ("Calibration Module", self.verify_calibration_module),
            ("Model Files", self.verify_model_files),
            ("Signals Data", self.verify_signals_data),
            ("API Consistency", self.verify_api_consistency),
        ]
        
        for test_name, test_func in tests:
            try:
                success = test_func()
                if not success:
                    self.results["tests_failed"] += 1
            except Exception as e:
                log.error(f"❌ Unexpected error in {test_name}: {e}")
                self.results["errors"].append(f"{test_name} crashed: {e}")
                self.results["tests_failed"] += 1
        
        return self.print_summary()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Verify calibration integration")
    parser.add_argument("--ticker", default=TEST_TICKER, help=f"Ticker to test (default: {TEST_TICKER})")
    args = parser.parse_args()
    
    verifier = CalibrationVerifier(ticker=args.ticker)
    success = verifier.run_all_verifications()
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
