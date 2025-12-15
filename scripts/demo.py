#!/usr/bin/env python3
"""
Demo script for SEC Filing Research Agent.

This script demonstrates the basic functionality of the agent.
"""

import asyncio
import logging
import sys
from datetime import date

# Fix Windows console encoding for emojis
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


async def demo_fetch_filings():
    """Demo: Fetch recent filings."""
    from sec_agent.ingestion.rss_monitor import RSSMonitor

    print("\n" + "=" * 60)
    print("DEMO: Fetching Recent Form 4 (Insider Trading) Filings")
    print("=" * 60 + "\n")

    monitor = RSSMonitor()
    filings = await monitor.fetch_latest_filings("4", count=10)

    print(f"Found {len(filings)} recent Form 4 filings:\n")

    for i, filing in enumerate(filings[:10], 1):
        print(f"{i}. {filing.company_name}")
        print(f"   Date: {filing.filing_date}")
        print(f"   CIK: {filing.cik}")
        print(f"   Accession: {filing.accession_number}")
        print()


async def demo_company_lookup():
    """Demo: Look up company information."""
    from sec_agent.ingestion.edgar_client import SECEdgarClient

    print("\n" + "=" * 60)
    print("DEMO: Company Lookup")
    print("=" * 60 + "\n")

    client = SECEdgarClient()

    try:
        # Look up Apple
        print("Looking up AAPL...")
        company = await client.get_company_info("320193")

        if company:
            print(f"  Name: {company.name}")
            print(f"  Ticker: {company.ticker}")
            print(f"  Sector: {company.sector}")
            print(f"  Exchange: {company.exchange}")
        else:
            print("  Company not found")

        print()

        # Look up recent filings
        print("Fetching recent filings for Apple...")
        filings = await client.get_recent_filings("320193", limit=5)

        for filing in filings[:5]:
            print(f"  {filing.filing_date} - {filing.form_type}")

    finally:
        await client.close()


async def demo_fetch_8k():
    """Demo: Fetch and categorize 8-K filings."""
    from sec_agent.ingestion.rss_monitor import RSSMonitor
    from sec_agent.processing.categorizer import FilingCategorizer

    print("\n" + "=" * 60)
    print("DEMO: Recent 8-K (Material Events) Filings")
    print("=" * 60 + "\n")

    monitor = RSSMonitor()
    categorizer = FilingCategorizer()

    filings = await monitor.fetch_latest_filings("8-K", count=10)

    print(f"Found {len(filings)} recent 8-K filings:\n")

    for filing in filings[:10]:
        emoji = categorizer.get_category_emoji(filing.category)
        print(f"{emoji} {filing.company_name}")
        print(f"   Filed: {filing.filing_date}")
        print()


async def demo_scoring():
    """Demo: Score some sample insider transactions."""
    from sec_agent.processing.scorer import PriorityScorer
    from sec_agent.models import InsiderTransaction, Filing, TransactionType, FilingCategory

    print("\n" + "=" * 60)
    print("DEMO: Priority Scoring")
    print("=" * 60 + "\n")

    scorer = PriorityScorer()

    # Create a mock filing
    mock_filing = Filing(
        accession_number="0001234567-24-000001",
        cik="0000123456",
        company_name="Example Corp",
        form_type="4",
        filing_date=date.today(),
        category=FilingCategory.INSIDER_TRADING,
    )

    # Scenario 1: CEO makes large purchase
    print("Scenario 1: CEO makes $1M purchase")
    trans1 = InsiderTransaction(
        filing=mock_filing,
        insider_cik="0000111111",
        insider_name="John Smith",
        insider_title="Chief Executive Officer",
        is_officer=True,
        is_director=True,
        transaction_type=TransactionType.PURCHASE,
        shares=10000,
        price_per_share=100.0,
        total_value=1000000.0,
        shares_owned_after=50000,
    )

    result1 = scorer.score_insider_transaction(trans1, {"cluster_buy_count": 1})
    print(f"  Score: {result1.score}")
    print(f"  Priority: {result1.priority.value}")
    print(f"  Signals: {', '.join(result1.signals)}")
    print()

    # Scenario 2: Multiple insiders buying (cluster)
    print("Scenario 2: Director purchase with cluster buying detected")
    trans2 = InsiderTransaction(
        filing=mock_filing,
        insider_cik="0000222222",
        insider_name="Jane Doe",
        insider_title="Director",
        is_officer=False,
        is_director=True,
        transaction_type=TransactionType.PURCHASE,
        shares=5000,
        price_per_share=100.0,
        total_value=500000.0,
        shares_owned_after=20000,
    )

    result2 = scorer.score_insider_transaction(trans2, {
        "cluster_buy_count": 3,
        "cluster_buy_value": 2000000.0,
        "last_purchase_days_ago": 400,
    })
    print(f"  Score: {result2.score}")
    print(f"  Priority: {result2.priority.value}")
    print(f"  Signals: {', '.join(result2.signals)}")
    print()


async def demo_full_agent():
    """Demo: Full agent initialization and report generation."""
    from sec_agent.agent import create_agent

    print("\n" + "=" * 60)
    print("DEMO: Full Agent - Fetch and Process Recent Filings")
    print("=" * 60 + "\n")

    agent = await create_agent()

    try:
        print("Fetching and processing recent Form 4 filings...\n")

        # Fetch recent Form 4s
        results = await agent.fetch_and_process_recent(
            form_types=["4"],
            hours=24,
            send_alerts=False
        )

        print(f"Processed {len(results)} filings\n")

        # Show top scoring filings
        if results:
            sorted_results = sorted(results, key=lambda x: x[2].score, reverse=True)

            print("Top 5 by score:")
            for filing, parsed_data, score_result in sorted_results[:5]:
                print(f"  {score_result.score:3d} | {score_result.priority.value:8s} | {filing.company_name[:30]}")
                if score_result.signals:
                    print(f"       └─ {score_result.signals[0]}")

    finally:
        await agent.close()


async def main():
    """Run all demos."""
    print("\n" + "=" * 60)
    print("   SEC FILING RESEARCH AGENT - DEMO")
    print("=" * 60)

    try:
        await demo_fetch_filings()
        await demo_company_lookup()
        await demo_fetch_8k()
        await demo_scoring()
        await demo_full_agent()

    except Exception as e:
        logger.error(f"Demo error: {e}")
        raise

    print("\n" + "=" * 60)
    print("   DEMO COMPLETE")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
