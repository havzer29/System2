"""
Test runner using pytest.

Simple wrapper to run all tests in the tests/ directory.
"""

import pytest
import sys

if __name__ == "__main__":
    # Run pytest with verbose output on the tests directory
    sys.exit(pytest.main(["-q", "tests"]))
