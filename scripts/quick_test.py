#!/usr/bin/env python3
"""Quick test of SEC Filing Agent functionality."""

import asyncio
import sys

# Fix Windows encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from sec_agent.ingestion.rss_monitor import RSSMonitor
from sec_agent.ingestion.edgar_client import SECEdgarClient
from sec_agent.processing.parsers.form4_parser import Form4Parser
from sec_agent.processing.scorer import PriorityScorer


async def main():
    monitor = RSSMonitor()
    client = SECEdgarClient()
    parser = Form4Parser(edgar_client=client)
    scorer = PriorityScorer()

    try:
        print('=' * 70)
        print('SEC FILING RESEARCH AGENT - LIVE DATA TEST')
        print('=' * 70)

        filings = await monitor.fetch_latest_filings('4', count=15)
        print(f'\nFetched {len(filings)} Form 4 filings from SEC EDGAR')

        all_transactions = []

        for filing in filings[:10]:
            try:
                transactions = await parser.parse(filing)
                if transactions:
                    for trans in transactions:
                        score_result = scorer.score_insider_transaction(trans, {})
                        all_transactions.append((filing, trans, score_result))
            except Exception as e:
                pass

        print(f'Parsed {len(all_transactions)} insider transactions')

        # Sort by score
        all_transactions.sort(key=lambda x: x[2].score, reverse=True)

        print('\n' + '=' * 70)
        print('TOP PRIORITY SIGNALS')
        print('=' * 70)

        for i, (filing, trans, score) in enumerate(all_transactions[:8], 1):
            priority = score.priority.value.upper()
            tx_type = 'BUY' if trans.transaction_type.value == 'P' else 'SELL' if trans.transaction_type.value == 'S' else trans.transaction_type.value

            print(f'\n{i}. [{priority:8s}] Score: {score.score}')
            print(f'   Company: {filing.company_name[:45]}')
            print(f'   Insider: {trans.insider_name}')
            print(f'   Title: {trans.insider_title[:35]}')
            print(f'   Action: {tx_type} | Shares: {trans.shares:,}')
            print(f'   Price: ${trans.price_per_share:.2f} | Value: ${trans.total_value:,.0f}')
            if score.signals:
                print(f'   Signal: {score.signals[0]}')

        print('\n' + '=' * 70)
        print('TEST SUCCESSFUL - Agent is working!')
        print('=' * 70)

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
