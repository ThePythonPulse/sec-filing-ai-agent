"""Configuration management for SEC Filing Research Agent."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional, List, Dict
from dataclasses import dataclass, field

import yaml
from dotenv import load_dotenv


@dataclass
class SECEdgarConfig:
    """SEC EDGAR API configuration."""
    base_url: str = "https://data.sec.gov"
    submissions_url: str = "https://data.sec.gov/submissions"
    search_url: str = "https://efts.sec.gov/LATEST/search-index"
    filings_url: str = "https://www.sec.gov/Archives/edgar/data"
    rss_url: str = "https://www.sec.gov/cgi-bin/browse-edgar"
    rate_limit: int = 10
    user_agent: str = "SEC Research Agent contact@example.com"


@dataclass
class ScoringConfig:
    """Priority scoring thresholds."""
    critical_threshold: int = 150
    high_threshold: int = 100
    medium_threshold: int = 50
    low_threshold: int = 0


@dataclass
class TrackedEntity:
    """A tracked institution or activist."""
    name: str
    cik: str
    type: str = ""


@dataclass
class HistoryConfig:
    """Historical context settings."""
    insider_lookback_days: int = 365
    institution_quarters: int = 8
    event_lookback_days: int = 180


@dataclass
class AIConfig:
    """AI provider configuration."""
    provider: str = "anthropic"
    model: str = "claude-sonnet-4-20250514"
    max_tokens: int = 1024
    temperature: float = 0.3
    api_key: str = ""


@dataclass
class Config:
    """Main configuration container."""
    sec_edgar: SECEdgarConfig = field(default_factory=SECEdgarConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    history: HistoryConfig = field(default_factory=HistoryConfig)
    ai: AIConfig = field(default_factory=AIConfig)

    forms_to_track: dict = field(default_factory=dict)
    tracked_institutions: List[TrackedEntity] = field(default_factory=list)
    tracked_activists: List[TrackedEntity] = field(default_factory=list)

    database_url: str = "sqlite+aiosqlite:///./src/sec_agent/data/sec_filings.db"
    reports_directory: str = "./reports"
    alerts_directory: str = "./reports/alerts"
    rss_poll_interval: int = 300
    daily_report_time: str = "06:00"


def load_config(config_path: Optional[str] = None) -> Config:
    """Load configuration from YAML file and environment variables."""
    load_dotenv()

    # Determine config file path
    if config_path is None:
        config_path = os.environ.get("CONFIG_PATH", "config.yaml")

    config_file = Path(config_path)

    # Load YAML config
    yaml_config: dict[str, Any] = {}
    if config_file.exists():
        with open(config_file, "r") as f:
            yaml_config = yaml.safe_load(f) or {}

    # Build configuration
    config = Config()

    # SEC EDGAR settings
    if "sec_edgar" in yaml_config:
        sec_cfg = yaml_config["sec_edgar"]
        config.sec_edgar = SECEdgarConfig(
            base_url=sec_cfg.get("base_url", config.sec_edgar.base_url),
            submissions_url=sec_cfg.get("submissions_url", config.sec_edgar.submissions_url),
            search_url=sec_cfg.get("search_url", config.sec_edgar.search_url),
            filings_url=sec_cfg.get("filings_url", config.sec_edgar.filings_url),
            rss_url=sec_cfg.get("rss_url", config.sec_edgar.rss_url),
            rate_limit=sec_cfg.get("rate_limit", config.sec_edgar.rate_limit),
            user_agent=os.environ.get("SEC_USER_AGENT", sec_cfg.get("user_agent", config.sec_edgar.user_agent)),
        )

    # Scoring settings
    if "scoring" in yaml_config:
        score_cfg = yaml_config["scoring"]
        config.scoring = ScoringConfig(
            critical_threshold=score_cfg.get("critical_threshold", 150),
            high_threshold=score_cfg.get("high_threshold", 100),
            medium_threshold=score_cfg.get("medium_threshold", 50),
            low_threshold=score_cfg.get("low_threshold", 0),
        )

    # History settings
    if "history" in yaml_config:
        hist_cfg = yaml_config["history"]
        config.history = HistoryConfig(
            insider_lookback_days=hist_cfg.get("insider_lookback_days", 365),
            institution_quarters=hist_cfg.get("institution_quarters", 8),
            event_lookback_days=hist_cfg.get("event_lookback_days", 180),
        )

    # AI settings
    if "ai" in yaml_config:
        ai_cfg = yaml_config["ai"]
        config.ai = AIConfig(
            provider=ai_cfg.get("provider", "anthropic"),
            model=ai_cfg.get("model", "claude-sonnet-4-20250514"),
            max_tokens=ai_cfg.get("max_tokens", 1024),
            temperature=ai_cfg.get("temperature", 0.3),
            api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        )
    else:
        config.ai.api_key = os.environ.get("ANTHROPIC_API_KEY", "")

    # Forms to track
    config.forms_to_track = yaml_config.get("forms_to_track", {
        "insider_trading": ["4", "4/A"],
        "institutional": ["13F-HR", "13F-HR/A"],
        "activist": ["SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A"],
        "ipo": ["S-1", "S-1/A", "F-1", "F-1/A"],
        "material_events": ["8-K", "8-K/A"],
        "offerings": ["S-3", "S-3/A", "424B1", "424B2", "424B3", "424B4", "424B5"],
    })

    # Tracked institutions
    if "tracked_institutions" in yaml_config:
        config.tracked_institutions = [
            TrackedEntity(
                name=inst["name"],
                cik=inst["cik"],
                type=inst.get("type", ""),
            )
            for inst in yaml_config["tracked_institutions"]
        ]

    # Tracked activists
    if "tracked_activists" in yaml_config:
        config.tracked_activists = [
            TrackedEntity(
                name=act["name"],
                cik=act["cik"],
                type=act.get("type", "activist"),
            )
            for act in yaml_config["tracked_activists"]
        ]

    # Database URL
    config.database_url = os.environ.get(
        "DATABASE_URL",
        yaml_config.get("database", {}).get("url", config.database_url)
    )

    # Report settings
    if "reports" in yaml_config:
        config.reports_directory = yaml_config["reports"].get("output_directory", "./reports/daily")
        config.daily_report_time = yaml_config["reports"].get("daily_report_time", "06:00")

    if "alerts" in yaml_config:
        config.alerts_directory = yaml_config["alerts"].get("output_directory", "./reports/alerts")

    if "monitoring" in yaml_config:
        config.rss_poll_interval = yaml_config["monitoring"].get("rss_poll_interval", 300)

    return config


# Global config instance
_config: Optional[Config] = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reload_config(config_path: Optional[str] = None) -> Config:
    """Reload configuration from file."""
    global _config
    _config = load_config(config_path)
    return _config
