#!/usr/bin/env python3
"""Generate a comprehensive SEC filing report with real data."""

import asyncio
import sys
from datetime import date, datetime
from pathlib import Path

# Fix Windows encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from sec_agent.ingestion.rss_monitor import RSSMonitor
from sec_agent.ingestion.edgar_client import SECEdgarClient
from sec_agent.processing.parsers.form4_parser import Form4Parser
from sec_agent.processing.parsers.form8k_parser import Form8KParser
from sec_agent.processing.scorer import PriorityScorer


class ReportWriter:
    """Writes report to both console and markdown file."""

    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.lines = []

    def print(self, text: str = ""):
        """Print to console and store for file."""
        print(text)
        self.lines.append(text)

    def save(self):
        """Save accumulated lines to markdown file."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.lines))
        return self.file_path


async def main():
    # Setup report file path
    report_dir = Path(__file__).parent.parent / "reports"
    report_file = report_dir / f"daily_report_{date.today().strftime('%Y-%m-%d')}.md"
    report = ReportWriter(report_file)

    monitor = RSSMonitor()
    client = SECEdgarClient()
    form4_parser = Form4Parser(edgar_client=client)
    form8k_parser = Form8KParser(edgar_client=client)
    scorer = PriorityScorer()

    try:
        report.print('=' * 75)
        report.print('       SEC FILING DAILY INTELLIGENCE REPORT')
        report.print(f'       Report Date: {date.today().strftime("%B %d, %Y")}')
        report.print(f'       Generated: {datetime.now().strftime("%Y-%m-%d %H:%M")} UTC')
        report.print('=' * 75)

        # Fetch Form 4s
        report.print('\nFetching Form 4 (Insider Trading) filings...')
        form4_filings = await monitor.fetch_latest_filings('4', count=50)
        report.print(f'  Retrieved {len(form4_filings)} filings')

        # Fetch 8-Ks
        report.print('Fetching 8-K (Material Events) filings...')
        form8k_filings = await monitor.fetch_latest_filings('8-K', count=30)
        report.print(f'  Retrieved {len(form8k_filings)} filings')

        # Parse Form 4s (deduplicate by accession number)
        form4_results = []
        seen_accessions = set()
        for filing in form4_filings[:25]:
            if filing.accession_number in seen_accessions:
                continue
            seen_accessions.add(filing.accession_number)
            try:
                transactions = await form4_parser.parse(filing)
                if transactions:
                    for trans in transactions:
                        score_result = scorer.score_insider_transaction(trans, {})
                        form4_results.append((filing, trans, score_result))
            except Exception:
                pass

        # Parse 8-Ks (deduplicate by accession number)
        form8k_results = []
        seen_8k_accessions = set()
        for filing in form8k_filings[:15]:
            if filing.accession_number in seen_8k_accessions:
                continue
            seen_8k_accessions.add(filing.accession_number)
            try:
                events = await form8k_parser.parse(filing)
                if events:
                    for event in events:
                        score_result = scorer.score_material_event(event, {})
                        form8k_results.append((filing, event, score_result))
            except Exception:
                pass

        # Sort by score
        form4_results.sort(key=lambda x: x[2].score, reverse=True)
        form8k_results.sort(key=lambda x: x[2].score, reverse=True)

        # Count priorities
        all_results = form4_results + form8k_results
        critical = len([r for r in all_results if r[2].priority.value == 'critical'])
        high = len([r for r in all_results if r[2].priority.value == 'high'])
        medium = len([r for r in all_results if r[2].priority.value == 'medium'])
        low = len([r for r in all_results if r[2].priority.value == 'low'])

        report.print('\n' + '-' * 75)
        report.print('EXECUTIVE SUMMARY')
        report.print('-' * 75)
        report.print(f'  Total Filings Analyzed:     {len(form4_filings) + len(form8k_filings)}')
        report.print(f'  Form 4 Transactions:        {len(form4_results)}')
        report.print(f'  8-K Material Events:        {len(form8k_results)}')
        report.print(f'\n  Priority Breakdown:')
        report.print(f'    CRITICAL:  {critical}')
        report.print(f'    HIGH:      {high}')
        report.print(f'    MEDIUM:    {medium}')
        report.print(f'    LOW:       {low}')

        # Insider Trading Section
        report.print('\n' + '=' * 75)
        report.print('INSIDER TRADING ACTIVITY (Form 4)')
        report.print('=' * 75)

        buys = [r for r in form4_results if r[1].transaction_type.value == 'P']
        sells = [r for r in form4_results if r[1].transaction_type.value == 'S']
        awards = [r for r in form4_results if r[1].transaction_type.value == 'A']

        report.print(f'\n  Summary: {len(buys)} purchases, {len(sells)} sales, {len(awards)} awards')

        # Helper to get best company name (avoid showing insider name as company)
        def get_company_name(filing, trans):
            name = filing.company_name
            # If name matches insider name, it's the wrong entity from RSS feed
            if name == trans.insider_name:
                return f"(CIK {filing.cik})"
            return name[:40]

        # Deduplicate by unique (insider, shares, transaction_type)
        def dedupe_transactions(trans_list):
            seen = set()
            result = []
            for filing, trans, score in trans_list:
                key = (trans.insider_name, trans.shares, trans.transaction_type.value)
                if key not in seen:
                    seen.add(key)
                    result.append((filing, trans, score))
            return result

        if buys:
            report.print('\n  TOP INSIDER PURCHASES:')
            unique_buys = dedupe_transactions(buys)
            for i, (filing, trans, score) in enumerate(unique_buys[:5], 1):
                company = get_company_name(filing, trans)
                report.print(f'    {i}. {trans.insider_name} ({trans.insider_title[:25]})')
                report.print(f'       Company: {company}')
                report.print(f'       Bought {trans.shares:,} shares @ ${trans.price_per_share:.2f}')
                report.print(f'       Value: ${trans.total_value:,.0f} | Score: {score.score}')
                if score.signals:
                    report.print(f'       Signal: {score.signals[0]}')
                report.print()
        else:
            report.print('\n  No open-market purchases detected in this batch.')
            report.print('  (Most filings are stock awards or option exercises)')

        if sells:
            report.print('\n  NOTABLE SALES:')
            unique_sells = dedupe_transactions(sells)
            for i, (filing, trans, score) in enumerate(unique_sells[:5], 1):
                company = get_company_name(filing, trans)
                report.print(f'    {i}. {trans.insider_name} - {company}')
                report.print(f'       Sold {trans.shares:,} shares @ ${trans.price_per_share:.2f}')
                report.print(f'       Value: ${trans.total_value:,.0f}')

        if awards:
            report.print('\n  STOCK AWARDS/GRANTS:')
            unique_awards = dedupe_transactions(awards)
            for i, (filing, trans, score) in enumerate(unique_awards[:5], 1):
                company = get_company_name(filing, trans)
                report.print(f'    {i}. {trans.insider_name} ({trans.insider_title[:20]})')
                report.print(f'       {company} - {trans.shares:,} shares')

        # 8-K Section
        report.print('\n' + '=' * 75)
        report.print('MATERIAL EVENTS (8-K)')
        report.print('=' * 75)

        if form8k_results:
            for i, (filing, event, score) in enumerate(form8k_results[:8], 1):
                report.print(f'\n  {i}. {filing.company_name[:50]}')
                report.print(f'     Filed: {filing.filing_date}')
                if hasattr(event, 'items') and event.items:
                    items_str = ", ".join(event.items[:3])
                    report.print(f'     Items: {items_str}')
                report.print(f'     Priority: {score.priority.value.upper()} | Score: {score.score}')
                if score.signals:
                    report.print(f'     Signal: {score.signals[0]}')
        else:
            report.print('\n  No material events parsed in this batch.')

        # Footer
        report.print('\n' + '=' * 75)
        report.print('END OF REPORT')
        report.print('=' * 75)
        report.print('\nData source: SEC EDGAR (https://www.sec.gov/edgar)')
        report.print('Report generated by SEC Filing Research Agent')

        # Save report to file
        saved_path = report.save()
        print(f'\n>>> Report saved to: {saved_path}')

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
