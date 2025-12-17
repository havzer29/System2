
import numpy as np
from calibration import fit_calibrator, apply_calibration

def test_calibration():
    # Generate dummy data
    np.random.seed(42)
    y_valid = np.random.randint(0, 2, 100)
    prob_valid = np.random.rand(100)
    
    # Test Platt
    method, calib = fit_calibrator(y_valid, prob_valid, method="platt")
    print(f"Platt fit: method={method}, calibrator={calib}")
    
    prob_new = np.array([0.1, 0.5, 0.9])
    calibrated = apply_calibration(prob_new, method, calib)
    print(f"Platt apply: {calibrated}")
    
    # Test Isotonic
    method, calib = fit_calibrator(y_valid, prob_valid, method="isotonic")
    print(f"Isotonic fit: method={method}, calibrator={calib}")
    
    calibrated = apply_calibration(prob_new, method, calib)
    print(f"Isotonic apply: {calibrated}")
    
    # Test None
    method, calib = fit_calibrator(y_valid[:5], prob_valid[:5], method="platt") # Too few samples
    print(f"Small sample fit: method={method}, calibrator={calib}")

if __name__ == "__main__":
    test_calibration()
