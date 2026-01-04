"""
Configuration management with Pydantic validation.
Centralizes all configuration loading and validation.
"""
from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import Optional, List
from functools import lru_cache

import yaml
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv

# Load .env file if it exists
load_dotenv()

log = logging.getLogger(__name__)


class PathsConfig(BaseModel):
    """Configuration for data paths."""
    impact_dir: Path = Field(default=Path("data/impact"))
    prices_dir: Path = Field(default=Path("data/prices"))
    signals_dir: Path = Field(default=Path("data/signals"))
    training_dir: Path = Field(default=Path("data/training"))
    models_dir: Path = Field(default=Path("models"))
    backtest_dir: Path = Field(default=Path("data/backtest"))
    news_db: Path = Field(default=Path("data/news/news.db"))
    portfolio_dir: Path = Field(default=Path("data/portfolio"))


class TradingParams(BaseModel):
    """Trading and backtesting parameters."""
    fees_bps: float = Field(default=5.0, ge=0)
    slip_bps: float = Field(default=2.0, ge=0)
    capital: float = Field(default=10000.0, gt=0)
    price_source: str = Field(default="stooq")


class APIConfig(BaseModel):
    """API keys and external service configuration."""
    newsapi_key: Optional[str] = Field(default=None)
    
    @field_validator('newsapi_key', mode='before')
    @classmethod
    def load_from_env(cls, v):
        """Load API key from environment if not provided."""
        if v is None:
            v = os.environ.get("NEWSAPI_KEY", "")
        return v if v else None
    
    @property
    def has_newsapi(self) -> bool:
        """Check if NewsAPI key is available."""
        return bool(self.newsapi_key)


class ServerConfig(BaseModel):
    """Server configuration."""
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000, ge=1, le=65535)
    debug: bool = Field(default=False)


class ModelConfig(BaseModel):
    """ML model training configuration."""
    min_samples_for_training: int = Field(default=200, ge=10)
    early_stage_threshold: int = Field(default=300, ge=50)
    min_valid_samples_for_metrics: int = Field(default=50, ge=10)


class Settings(BaseModel):
    """Main settings container."""
    paths: PathsConfig = Field(default_factory=PathsConfig)
    trading: TradingParams = Field(default_factory=TradingParams)
    api: APIConfig = Field(default_factory=APIConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)
    watchlist: List[str] = Field(default_factory=list)
    
    @classmethod
    def from_yaml(cls, config_path: Path = Path("config.yaml")) -> "Settings":
        """Load settings from YAML file with environment overrides."""
        data = {}
        
        if config_path.exists():
            with open(config_path, 'r') as f:
                data = yaml.safe_load(f) or {}
        
        # Load watchlist from separate file if exists
        watchlist_path = Path("config/watchlist.yaml")
        if watchlist_path.exists():
            with open(watchlist_path, 'r') as f:
                watchlist_data = yaml.safe_load(f) or {}
                if 'tickers' in watchlist_data:
                    data['watchlist'] = watchlist_data['tickers']
        
        return cls(**data)


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.
    Call this function to access configuration throughout the app.
    """
    settings = Settings.from_yaml()
    
    # Log warnings for missing configurations
    if not settings.api.has_newsapi:
        log.warning(
            "NewsAPI key not configured. News fetching will be disabled. "
            "Set NEWSAPI_KEY in your .env file."
        )
    
    if not settings.watchlist:
        log.warning(
            "No tickers in watchlist. Check config/watchlist.yaml"
        )
    
    return settings


def reload_settings() -> Settings:
    """Force reload of settings (clears cache)."""
    get_settings.cache_clear()
    return get_settings()


# Convenience function to ensure directories exist
def ensure_data_dirs(settings: Optional[Settings] = None) -> None:
    """Create all required data directories."""
    if settings is None:
        settings = get_settings()
    
    dirs = [
        settings.paths.impact_dir,
        settings.paths.prices_dir,
        settings.paths.signals_dir,
        settings.paths.training_dir,
        settings.paths.models_dir,
        settings.paths.backtest_dir,
        settings.paths.news_db.parent,
        settings.paths.portfolio_dir,
    ]
    
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
