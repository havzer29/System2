# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.4.0] - 2026-01-03

### 🔒 Security
- **BREAKING**: Removed hardcoded NewsAPI key from `newsapi_fetch.py`
- API keys must now be set via environment variables (`.env` file)
- Enhanced `.gitignore` to protect sensitive files

### 🏗️ Architecture
- Extracted HTML/CSS/JS from `unified_system.py` to separate files in `static/`
- Reduced monolith file from 2700+ lines to more maintainable size
- Added `config/settings.py` with Pydantic validation for centralized configuration

### 📦 Dependencies
- Pinned all dependency versions for reproducibility
- Added `pydantic` for configuration validation
- Added `pytest-cov` for test coverage
- Added `ruff` for linting

### 🧪 Testing
- Added `tests/test_signal_generator.py` for signal logic testing
- Added GitHub Actions CI workflow (`.github/workflows/ci.yml`)

### 📝 Documentation
- Completely rewrote README.md with architecture diagram
- Added API documentation
- Added CONTRIBUTING.md
- Added CHANGELOG.md

### 🐛 Fixed
- Various code quality improvements

---

## [2.3.0] - 2025-12-24

### Added
- Probability calibration (Platt/Isotonic) for ML models
- Calibrated probabilities displayed in UI
- Model metadata includes calibration method

### Changed
- Signal weight now based on centered probability (p - 0.5)
- Improved model training with cross-validation

---

## [2.2.0] - 2025-12-15

### Added
- Leaderboard panel in dashboard
- Drivers section showing recent news impact
- Data quality status badges (OK/PARTIAL/STALE)
- Clickable news titles linking to original articles

### Changed
- Improved news impact scoring with rule-based approach

---

## [2.1.0] - 2025-11-26

### Added
- SQLite storage for news articles (`news_storage.py`)
- NewsAPI integration for real news fetching
- Impact builder with sentiment analysis

### Removed
- Dummy news generation (all news now from real sources)

---

## [2.0.0] - 2025-11-24

### Added
- Multi-ticker support
- Portfolio tracking and backtesting
- Per-ticker KPI computation
- Daily update pipeline

### Changed
- Complete rewrite of signal generation
- New dashboard UI with terminal aesthetic

---

## [1.0.0] - 2025-10-01

### Added
- Initial prototype
- Basic signal generation
- Simple web dashboard
