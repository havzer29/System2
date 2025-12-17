import logging
import numpy as np
import pandas as pd
import pickle
from pathlib import Path
import shutil
import os

from calibration import fit_calibrator, apply_calibration
from model_training import train_logistic_for_ticker, ModelMetadata
from signals import generate_signals_for_ticker, load_model_and_calibrator

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

def test_calibration_logic():
    log.info("Testing calibration logic...")
    y_valid = np.array([0, 0, 0, 0, 1, 1, 1, 1, 1, 1] * 10) # 100 samples
    prob_valid = np.linspace(0.1, 0.9, 100)
    
    # Test Platt
    method, calib = fit_calibrator(y_valid, prob_valid, method="platt")
    assert method == "platt"
    assert calib is not None
    prob_calibrated = apply_calibration(prob_valid, method, calib)
    assert len(prob_calibrated) == 100
    log.info("Platt calibration test passed.")
    
    # Test Isotonic
    method, calib = fit_calibrator(y_valid, prob_valid, method="isotonic")
    assert method == "isotonic"
    assert calib is not None
    prob_calibrated = apply_calibration(prob_valid, method, calib)
    assert len(prob_calibrated) == 100
    log.info("Isotonic calibration test passed.")

def create_dummy_dataset(ticker, dataset_dir):
    Path(dataset_dir).mkdir(parents=True, exist_ok=True)
    dates = pd.date_range(start="2023-01-01", periods=200, freq="D")
    df = pd.DataFrame({
        "session_date": dates,
        "y": np.random.randint(0, 2, 200),
        "count_news": np.random.rand(200),
        "score_sentiment": np.random.rand(200)
    })
    df.to_csv(Path(dataset_dir) / f"{ticker}_dataset.csv", index=False)
    return df

def test_integration():
    log.info("Testing integration...")
    ticker = "TEST_TICKER"
    dataset_dir = "data/test_training"
    models_dir = "models_test"
    
    # Cleanup
    if os.path.exists(dataset_dir): shutil.rmtree(dataset_dir)
    if os.path.exists(models_dir): shutil.rmtree(models_dir)
    
    # 1. Create Dataset
    create_dummy_dataset(ticker, dataset_dir)
    
    # 2. Train Model
    log.info("Training model...")
    model_path = train_logistic_for_ticker(ticker, dataset_dir=dataset_dir, outdir=models_dir)
    assert model_path is not None
    assert (Path(models_dir) / ticker / "calibration.pkl").exists()
    
    # Check metadata
    import json
    with open(Path(models_dir) / ticker / "metadata.json", "r") as f:
        meta = json.load(f)
        assert "calibration_method" in meta
        log.info(f"Calibration method in metadata: {meta['calibration_method']}")

    # 3. Generate Signals
    log.info("Generating signals...")
    model, calib_method, calibrator = load_model_and_calibrator(ticker, models_dir=models_dir)
    assert model is not None
    # Calibration might be none if dataset is too small or random, but let's check if it runs
    
    df_sig = generate_signals_for_ticker(ticker, model, calib_method, calibrator, dataset_dir=dataset_dir)
    assert not df_sig.empty
    assert "prob_up_raw" in df_sig.columns
    assert "prob_up" in df_sig.columns
    
    log.info("Integration test passed.")
    
    # Cleanup
    if os.path.exists(dataset_dir): shutil.rmtree(dataset_dir)
    if os.path.exists(models_dir): shutil.rmtree(models_dir)

if __name__ == "__main__":
    test_calibration_logic()
    test_integration()
