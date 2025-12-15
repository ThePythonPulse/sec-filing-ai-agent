#!/usr/bin/env python3
"""Generate an AI-powered SEC filing intelligence report using Claude."""

import asyncio
import sys
from datetime import date, datetime
from pathlib import Path

# Fix Windows encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# Load .env file before importing modules that need API keys
from dotenv import load_dotenv
_project_root = Path(__file__).parent.parent
_env_path = _project_root / ".env"
if _env_path.exists():
    load_dotenv(_env_path, override=True)

from sec_agent.ingestion.rss_monitor import RSSMonitor
from sec_agent.ingestion.edgar_client import SECEdgarClient
from sec_agent.processing.parsers.form4_parser import Form4Parser
from sec_agent.processing.parsers.form8k_parser import Form8KParser
from sec_agent.processing.scorer import PriorityScorer
from sec_agent.ai.analyzer import AIAnalyzer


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
    report_file = report_dir / f"ai_report_{date.today().strftime('%Y-%m-%d')}.md"
    report = ReportWriter(report_file)

    # Initialize components
    monitor = RSSMonitor()
    client = SECEdgarClient()
    form4_parser = Form4Parser(edgar_client=client)
    form8k_parser = Form8KParser(edgar_client=client)
    scorer = PriorityScorer()

    # Initialize AI Analyzer
    try:
        ai_analyzer = AIAnalyzer()
        print("AI Analyzer initialized successfully")
    except ValueError as e:
        print(f"ERROR: {e}")
        print("Please set your ANTHROPIC_API_KEY environment variable")
        return

    try:
        report.print("=" * 75)
        report.print("       SEC FILING AI INTELLIGENCE REPORT")
        report.print(f"       Report Date: {date.today().strftime('%B %d, %Y')}")
        report.print(f"       Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} UTC")
        report.print("       Powered by Claude AI")
        report.print("=" * 75)

        # Fetch Form 4s
        report.print("\nFetching Form 4 (Insider Trading) filings...")
        form4_filings = await monitor.fetch_latest_filings('4', count=50)
        report.print(f"  Retrieved {len(form4_filings)} filings")

        # Fetch 8-Ks
        report.print("Fetching 8-K (Material Events) filings...")
        form8k_filings = await monitor.fetch_latest_filings('8-K', count=30)
        report.print(f"  Retrieved {len(form8k_filings)} filings")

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

        # Prepare data for AI analysis
        insider_data = []
        buys = [r for r in form4_results if r[1].transaction_type.value == 'P']

        # Helper to get company name
        def get_company_name(filing, trans):
            name = filing.company_name
            if name == trans.insider_name:
                return f"CIK {filing.cik}"
            return name[:40]

        # Deduplicate transactions
        def dedupe_transactions(trans_list):
            seen = set()
            result = []
            for filing, trans, score in trans_list:
                key = (trans.insider_name, trans.shares, trans.transaction_type.value)
                if key not in seen:
                    seen.add(key)
                    result.append((filing, trans, score))
            return result

        unique_buys = dedupe_transactions(buys)

        for filing, trans, score in unique_buys[:5]:
            insider_data.append({
                'insider_name': trans.insider_name,
                'insider_title': trans.insider_title,
                'company': get_company_name(filing, trans),
                'action': 'BUY',
                'shares': trans.shares,
                'price': trans.price_per_share,
                'value': trans.total_value,
                'score': score.score
            })

        events_data = []
        for filing, event, score in form8k_results[:5]:
            events_data.append({
                'company': filing.company_name[:40],
                'items': getattr(event, 'items', []),
                'score': score.score
            })

        summary_stats = {
            'total_filings': len(form4_filings) + len(form8k_filings),
            'insider_count': len(form4_results),
            'events_count': len(form8k_results),
            'critical': critical,
            'high': high
        }

        # Generate AI Intelligence Brief
        report.print("\n" + "=" * 75)
        report.print("AI-POWERED INTELLIGENCE BRIEF")
        report.print("=" * 75)
        report.print("\nAnalyzing filings with Claude AI...")

        try:
            ai_brief = ai_analyzer.generate_daily_intelligence_brief(
                insider_data,
                events_data,
                summary_stats
            )
            report.print("\n" + ai_brief)
        except Exception as e:
            report.print(f"\nAI analysis error: {e}")
            report.print("Falling back to standard analysis...")

        # Detailed AI Analysis of Top Transactions
        report.print("\n" + "=" * 75)
        report.print("AI ANALYSIS: TOP INSIDER TRANSACTIONS")
        report.print("=" * 75)

        if unique_buys:
            for i, (filing, trans, score) in enumerate(unique_buys[:3], 1):
                company = get_company_name(filing, trans)
                report.print(f"\n--- Transaction {i} ---")
                report.print(f"Insider: {trans.insider_name} ({trans.insider_title})")
                report.print(f"Company: {company}")
                report.print(f"Action: BUY {trans.shares:,} shares @ ${trans.price_per_share:.2f}")
                report.print(f"Value: ${trans.total_value:,.0f}")

                try:
                    insight = ai_analyzer.analyze_insider_transaction(
                        insider_name=trans.insider_name,
                        insider_title=trans.insider_title,
                        company_name=company,
                        action="BUY",
                        shares=trans.shares,
                        price=trans.price_per_share,
                        value=trans.total_value,
                        shares_after=trans.shares_owned_after or 0,
                        context={}
                    )

                    report.print(f"\nAI SIGNAL: {insight.signal_strength}")
                    report.print(f"ANALYSIS: {insight.summary}")
                    if insight.key_points:
                        report.print("KEY POINTS:")
                        for point in insight.key_points[:3]:
                            report.print(f"  - {point}")
                    report.print(f"RECOMMENDATION: {insight.recommendation}")
                except Exception as e:
                    report.print(f"\nAI analysis unavailable: {e}")
        else:
            report.print("\nNo insider purchases to analyze.")

        # Standard Statistics Section
        report.print("\n" + "-" * 75)
        report.print("FILING STATISTICS")
        report.print("-" * 75)
        report.print(f"  Total Filings Analyzed:     {len(form4_filings) + len(form8k_filings)}")
        report.print(f"  Form 4 Transactions:        {len(form4_results)}")
        report.print(f"  8-K Material Events:        {len(form8k_results)}")
        report.print(f"\n  Priority Breakdown:")
        report.print(f"    CRITICAL:  {critical}")
        report.print(f"    HIGH:      {high}")
        report.print(f"    MEDIUM:    {medium}")
        report.print(f"    LOW:       {low}")

        # Footer
        report.print("\n" + "=" * 75)
        report.print("END OF AI INTELLIGENCE REPORT")
        report.print("=" * 75)
        report.print("\nData source: SEC EDGAR (https://www.sec.gov/edgar)")
        report.print("AI Analysis: Claude by Anthropic")
        report.print("Report generated by SEC Filing AI Research Agent")

        # Save report to file
        saved_path = report.save()
        print(f"\n>>> Report saved to: {saved_path}")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
