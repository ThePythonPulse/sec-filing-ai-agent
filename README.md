# SEC Filing Research Agent

An autonomous agent that monitors SEC EDGAR filings in real-time, analyzes them for investment signals, maintains historical context, and generates daily intelligence reports with real-time alerts for high-priority signals.

## Features

- **Real-time Monitoring**: Poll SEC EDGAR RSS feeds for new filings
- **Multi-form Support**: Parse and analyze Form 4, 8-K, 13F, 13D/G, S-1, and S-3 filings
- **Priority Scoring**: Intelligent scoring based on filing type, insider role, transaction size, and historical patterns
- **Historical Context**: Track insider behavior, institutional positions, and detect patterns like cluster buying
- **Daily Reports**: Comprehensive markdown reports summarizing all activity
- **Real-time Alerts**: Immediate notifications for critical and high-priority signals

## Filing Categories

| Category | Forms | Signal Type |
|----------|-------|-------------|
| Insider Trading | Form 4 | Conviction signals from executives |
| Institutional Holdings | 13F | Smart money tracking |
| Activist Investors | 13D/13G | Large stakes with potential catalysts |
| IPO Registrations | S-1, F-1 | New investment opportunities |
| Material Events | 8-K | Corporate catalysts and news |
| Offerings | S-3, 424B | Dilution risk signals |

## Installation

```bash
# Clone the repository
cd project-5-v3-agentic-stock-researcher

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Or install as package
pip install -e .
```

## Configuration

1. Copy the example environment file:
```bash
cp .env.example .env
```

2. Edit `.env` with your settings:
```
ANTHROPIC_API_KEY=your_api_key_here
SEC_USER_AGENT="YourName your_email@example.com"
```

3. (Optional) Customize `config.yaml` for:
   - Tracked institutions and activists
   - Scoring thresholds
   - Monitored form types
   - Report settings

## Usage

### Initialize the Database

```bash
sec-agent init
```

### Generate Daily Report

```bash
# Generate report for today
sec-agent report

# Generate report for specific date
sec-agent report --date 2024-12-13

# Save to specific file
sec-agent report --output my_report.md
```

### Start Real-time Monitoring

```bash
# Monitor all tracked forms
sec-agent monitor

# Monitor specific forms
sec-agent monitor --forms "4,8-K,S-1"

# Custom polling interval (seconds)
sec-agent monitor --interval 60
```

### Fetch Recent Filings

```bash
# Fetch recent Form 4s
sec-agent fetch 4 --count 20

# Fetch and process with scoring
sec-agent fetch 8-K --count 10 --process
```

### Look Up Companies

```bash
# Look up by ticker
sec-agent lookup AAPL

# Look up by CIK with filings
sec-agent lookup 320193 --filings
```

### View Recent Alerts

```bash
# Show alerts from last day
sec-agent alerts

# Show alerts from last week
sec-agent alerts --days 7

# Filter by priority
sec-agent alerts --priority critical
```

## Project Structure

```
project-5-v3-agentic-stock-researcher/
├── src/
│   └── sec_agent/
│       ├── __init__.py
│       ├── agent.py              # Main agent orchestration
│       ├── cli.py                # Command-line interface
│       ├── config.py             # Configuration management
│       ├── models.py             # Data models
│       ├── ingestion/
│       │   ├── edgar_client.py   # SEC EDGAR API client
│       │   └── rss_monitor.py    # RSS feed monitor
│       ├── processing/
│       │   ├── categorizer.py    # Filing categorization
│       │   ├── scorer.py         # Priority scoring
│       │   └── parsers/
│       │       ├── form4_parser.py
│       │       ├── form8k_parser.py
│       │       ├── form13f_parser.py
│       │       ├── form13d_parser.py
│       │       └── forms1_parser.py
│       ├── context/
│       │   ├── database.py       # SQLite database
│       │   └── tracker.py        # Historical tracking
│       └── output/
│           ├── report_generator.py
│           └── alert_dispatcher.py
├── tests/
├── scripts/
│   └── demo.py                   # Demo script
├── reports/                      # Generated reports
├── config.yaml                   # Configuration
├── requirements.txt
└── pyproject.toml
```

## Priority Scoring

Filings are scored based on multiple factors:

### Insider Trading (Form 4)
- CEO/CFO purchases: +50-80 points
- Large value purchases (>$500K): +50-70 points
- Cluster buying (multiple insiders): +30-60 points
- First purchase in 1+ year: +40 points

### Institutional (13F)
- Notable fund new position: +70 points
- Position doubled: +40 points
- Known activist buying: +60 points

### Material Events (8-K)
- Acquisition/disposition: +40 points
- Material agreement: +30 points
- Bankruptcy/receivership: -80 points
- Non-reliance on financials: -70 points

### Priority Levels
- **CRITICAL** (≥150): Immediate alert
- **HIGH** (100-149): Real-time alert
- **MEDIUM** (50-99): Daily report highlight
- **LOW** (0-49): Included in daily report
- **MONITOR** (<0): Risk tracking

## API Reference

### Python API

```python
import asyncio
from sec_agent.agent import create_agent

async def main():
    # Create and initialize agent
    agent = await create_agent()

    try:
        # Generate daily report
        report = await agent.generate_daily_report()

        # Process specific filings
        results = await agent.fetch_and_process_recent(
            form_types=["4", "8-K"],
            hours=24,
            send_alerts=True
        )

        # Look up company
        company = await agent.lookup_company("AAPL")

    finally:
        await agent.close()

asyncio.run(main())
```

## Data Sources

All data comes from the official [SEC EDGAR](https://www.sec.gov/edgar) system:

- **API**: https://data.sec.gov (free, no auth required)
- **Rate Limit**: 10 requests/second
- **Update Frequency**: Real-time (< 1 second delay)

## License

MIT License

## Disclaimer

This tool is for research and educational purposes only. It is not financial advice. Always do your own due diligence before making investment decisions.
