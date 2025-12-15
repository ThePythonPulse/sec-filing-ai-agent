"""Main SEC Filing Research Agent orchestration."""

import asyncio
import logging
from datetime import datetime, date, timedelta
from typing import Any

from .config import get_config, Config
from .models import (
    Filing, FilingCategory, Priority,
    InsiderTransaction, InstitutionalHolding, MaterialEvent,
    IPORegistration, LargeStakeholder,
)

# Ingestion
from .ingestion.edgar_client import SECEdgarClient
from .ingestion.rss_monitor import RSSMonitor

# Processing
from .processing.categorizer import FilingCategorizer
from .processing.scorer import PriorityScorer, ScoringResult
from .processing.parsers.form4_parser import Form4Parser
from .processing.parsers.form13f_parser import Form13FParser
from .processing.parsers.form8k_parser import Form8KParser
from .processing.parsers.forms1_parser import FormS1Parser
from .processing.parsers.form13d_parser import Form13DParser

# Context
from .context.database import Database, get_database, init_database
from .context.tracker import HistoricalTracker

# Output
from .output.report_generator import ReportGenerator
from .output.alert_dispatcher import AlertDispatcher


logger = logging.getLogger(__name__)


class SECFilingAgent:
    """
    Main SEC Filing Research Agent.

    Orchestrates the ingestion, processing, and reporting of SEC filings.
    """

    def __init__(self, config: Config | None = None):
        """Initialize the agent."""
        self.config = config or get_config()

        # Initialize components
        self.edgar_client = SECEdgarClient(self.config)
        self.rss_monitor = RSSMonitor(self.config)
        self.categorizer = FilingCategorizer()
        self.scorer = PriorityScorer(self.config)
        self.report_generator = ReportGenerator(self.config)
        self.alert_dispatcher = AlertDispatcher(self.config)

        # Parsers
        self.parsers = {
            FilingCategory.INSIDER_TRADING: Form4Parser(self.edgar_client),
            FilingCategory.INSTITUTIONAL: Form13FParser(self.edgar_client),
            FilingCategory.MATERIAL_EVENT: Form8KParser(self.edgar_client),
            FilingCategory.IPO: FormS1Parser(self.edgar_client),
            FilingCategory.ACTIVIST: Form13DParser(self.edgar_client),
        }

        # Database and tracker (initialized async)
        self.db: Database | None = None
        self.tracker: HistoricalTracker | None = None

        # State
        self._running = False
        self._processed_count = 0

    async def initialize(self):
        """Initialize async components."""
        logger.info("Initializing SEC Filing Agent...")

        # Initialize database
        self.db = await init_database()
        self.tracker = HistoricalTracker(self.db, self.config)

        logger.info("Agent initialized successfully")

    async def close(self):
        """Clean up resources."""
        if self.edgar_client:
            await self.edgar_client.close()
        if self.db:
            await self.db.close()

    # =========================================================================
    # Filing Processing
    # =========================================================================

    async def process_filing(
        self,
        filing: Filing,
        send_alerts: bool = True
    ) -> tuple[Any, ScoringResult] | None:
        """
        Process a single filing: parse, score, and optionally alert.

        Returns tuple of (parsed_data, score_result) or None if processing fails.
        """
        try:
            # Categorize
            category = self.categorizer.categorize(filing)
            filing.category = category

            # Skip if not a tracked category
            if category == FilingCategory.OTHER:
                return None

            # Parse
            parser = self.parsers.get(category)
            if not parser:
                logger.warning(f"No parser for category {category}")
                return None

            parsed_data = await parser.parse(filing)
            if not parsed_data:
                logger.debug(f"Parser returned no data for {filing.accession_number}")
                return None

            # Get historical context
            historical_context = {}
            if self.tracker and self.db:
                async with self.db.async_session() as session:
                    historical_context = await self._get_context_for_filing(
                        session, filing, parsed_data
                    )

            # Score
            score_result = self.scorer.score_filing(filing, parsed_data, historical_context)
            filing.priority_score = score_result.score
            filing.priority = score_result.priority

            # Alert if high priority
            if send_alerts and self.alert_dispatcher.should_alert(score_result):
                context_str = self._format_context(historical_context)
                alert = self.alert_dispatcher.create_alert(
                    filing, score_result, parsed_data, context_str
                )
                await self.alert_dispatcher.dispatch(alert)

            # Save to database
            if self.db and self.tracker:
                async with self.db.async_session() as session:
                    await self._save_filing_data(session, filing, parsed_data)
                    await session.commit()

            self._processed_count += 1
            return parsed_data, score_result

        except Exception as e:
            logger.error(f"Error processing filing {filing.accession_number}: {e}")
            return None

    async def _get_context_for_filing(
        self,
        session,
        filing: Filing,
        parsed_data: Any
    ) -> dict:
        """Get historical context based on filing type."""
        if isinstance(parsed_data, InsiderTransaction):
            return await self.tracker.get_insider_context(
                session,
                filing.cik,
                parsed_data.insider_cik
            )
        elif isinstance(parsed_data, InstitutionalHolding):
            return await self.tracker.get_institutional_context(
                session,
                parsed_data.institution_cik,
                parsed_data.company_cik
            )
        elif isinstance(parsed_data, LargeStakeholder):
            return await self.tracker.get_activist_context(
                session,
                parsed_data.filer_cik,
                parsed_data.subject_company_cik
            )
        return {}

    async def _save_filing_data(self, session, filing: Filing, parsed_data: Any):
        """Save filing and parsed data to database."""
        # Save the filing record
        await self.db.save_filing(
            session,
            accession_number=filing.accession_number,
            cik=filing.cik,
            form_type=filing.form_type,
            filing_date=filing.filing_date,
            category=filing.category.value,
            priority_score=filing.priority_score,
            processed_at=datetime.now(),
        )

        # Save type-specific data
        if isinstance(parsed_data, InsiderTransaction):
            await self.tracker.save_insider_transaction(session, parsed_data)
        elif isinstance(parsed_data, list) and parsed_data and isinstance(parsed_data[0], InsiderTransaction):
            for trans in parsed_data:
                await self.tracker.save_insider_transaction(session, trans)
        elif isinstance(parsed_data, LargeStakeholder):
            await self.tracker.save_large_stakeholder(session, parsed_data)

    def _format_context(self, context: dict) -> str:
        """Format historical context as a string."""
        lines = []

        if context.get("last_purchase_days_ago"):
            lines.append(f"Last insider purchase: {context['last_purchase_days_ago']} days ago")

        if context.get("cluster_buy_count", 0) > 1:
            lines.append(
                f"Cluster buying: {context['cluster_buy_count']} insiders, "
                f"${context.get('cluster_buy_value', 0):,.0f} total"
            )

        if context.get("is_tracked_institution"):
            lines.append(f"Notable institution ({context.get('institution_type', 'tracked')})")

        if context.get("is_known_activist"):
            lines.append(f"Known activist: {context.get('activist_name', '')}")

        if context.get("previous_percent") is not None:
            lines.append(f"Previous stake: {context['previous_percent']:.1f}%")

        return "\n".join(lines) if lines else ""

    # =========================================================================
    # Batch Processing
    # =========================================================================

    async def process_filings_batch(
        self,
        filings: list[Filing],
        send_alerts: bool = True
    ) -> list[tuple[Filing, Any, ScoringResult]]:
        """
        Process a batch of filings.

        Returns list of (filing, parsed_data, score_result) tuples.
        """
        results = []

        for filing in filings:
            result = await self.process_filing(filing, send_alerts)
            if result:
                parsed_data, score_result = result
                results.append((filing, parsed_data, score_result))

        return results

    async def fetch_and_process_recent(
        self,
        form_types: list[str] | None = None,
        hours: int = 24,
        send_alerts: bool = True
    ) -> list[tuple[Filing, Any, ScoringResult]]:
        """
        Fetch and process recent filings.

        Args:
            form_types: List of form types to fetch (None = all tracked)
            hours: How many hours back to look
            send_alerts: Whether to send alerts for high-priority filings
        """
        if form_types is None:
            form_types = []
            for forms in self.config.forms_to_track.values():
                form_types.extend(forms)

        all_results = []

        for form_type in form_types:
            logger.info(f"Fetching recent {form_type} filings...")

            filings = await self.rss_monitor.fetch_latest_filings(
                form_type=form_type,
                count=100
            )

            # Filter by time (handle both naive and aware datetimes)
            cutoff = datetime.now()
            # Make cutoff timezone-naive for comparison
            if cutoff.tzinfo is not None:
                cutoff = cutoff.replace(tzinfo=None)
            cutoff = cutoff - timedelta(hours=hours)

            recent_filings = []
            for f in filings:
                if f.accepted_datetime is None:
                    recent_filings.append(f)
                else:
                    # Make filing datetime timezone-naive for comparison
                    filing_dt = f.accepted_datetime
                    if filing_dt.tzinfo is not None:
                        filing_dt = filing_dt.replace(tzinfo=None)
                    if filing_dt >= cutoff:
                        recent_filings.append(f)

            logger.info(f"Processing {len(recent_filings)} {form_type} filings...")

            results = await self.process_filings_batch(recent_filings, send_alerts)
            all_results.extend(results)

        return all_results

    # =========================================================================
    # Report Generation
    # =========================================================================

    async def generate_daily_report(
        self,
        report_date: date | None = None
    ) -> str:
        """
        Generate a daily intelligence report.

        Args:
            report_date: Date for the report (default: today)
        """
        if report_date is None:
            report_date = date.today()

        logger.info(f"Generating daily report for {report_date}...")

        # Fetch and process all filings from the past 24 hours
        results = await self.fetch_and_process_recent(
            hours=24,
            send_alerts=False  # Don't send individual alerts during report generation
        )

        # Organize results by category
        filings_data = self._organize_results_for_report(results)

        # Get cluster buys and institutional consensus
        if self.tracker and self.db:
            async with self.db.async_session() as session:
                filings_data["cluster_buys"] = await self.tracker.get_cluster_buys(session)
                filings_data["institutional_consensus"] = await self.tracker.get_institutional_consensus(session)

        # Generate report
        report_content = self.report_generator.generate_daily_report(
            report_date,
            filings_data
        )

        # Save report
        report_path = self.report_generator.save_report(report_content, report_date)
        logger.info(f"Report saved to {report_path}")

        return report_content

    def _organize_results_for_report(
        self,
        results: list[tuple[Filing, Any, ScoringResult]]
    ) -> dict[str, Any]:
        """Organize processed results for report generation."""
        data = {
            "ipo_registrations": [],
            "insider_transactions": [],
            "institutional_holdings": [],
            "material_events": [],
            "activist_filings": [],
            "summary_stats": {
                "total": len(results),
                "critical": 0,
                "high": 0,
                "ipo": 0,
                "insider": 0,
                "institutional": 0,
                "events": 0,
                "activist": 0,
            },
        }

        for filing, parsed_data, score_result in results:
            # Update stats
            if score_result.priority == Priority.CRITICAL:
                data["summary_stats"]["critical"] += 1
            elif score_result.priority == Priority.HIGH:
                data["summary_stats"]["high"] += 1

            # Categorize
            if isinstance(parsed_data, IPORegistration):
                data["ipo_registrations"].append((parsed_data, score_result))
                data["summary_stats"]["ipo"] += 1

            elif isinstance(parsed_data, InsiderTransaction):
                data["insider_transactions"].append((parsed_data, score_result))
                data["summary_stats"]["insider"] += 1

            elif isinstance(parsed_data, list) and parsed_data and isinstance(parsed_data[0], InsiderTransaction):
                for trans in parsed_data:
                    trans_score = self.scorer.score_insider_transaction(trans)
                    data["insider_transactions"].append((trans, trans_score))
                    data["summary_stats"]["insider"] += 1

            elif isinstance(parsed_data, InstitutionalHolding):
                data["institutional_holdings"].append((parsed_data, score_result))
                data["summary_stats"]["institutional"] += 1

            elif isinstance(parsed_data, MaterialEvent):
                data["material_events"].append((parsed_data, score_result))
                data["summary_stats"]["events"] += 1

            elif isinstance(parsed_data, LargeStakeholder):
                data["activist_filings"].append((parsed_data, score_result))
                data["summary_stats"]["activist"] += 1

        return data

    # =========================================================================
    # Real-Time Monitoring
    # =========================================================================

    async def start_monitoring(self, form_types: list[str] | None = None):
        """
        Start real-time monitoring of SEC filings.

        This runs continuously until stopped.
        """
        self._running = True
        logger.info("Starting real-time SEC filing monitor...")

        async for filing in self.rss_monitor.monitor(form_types):
            if not self._running:
                break

            logger.info(f"New filing detected: {filing.form_type} - {filing.company_name}")

            # Process the filing
            result = await self.process_filing(filing, send_alerts=True)

            if result:
                parsed_data, score_result = result
                if score_result.priority in (Priority.CRITICAL, Priority.HIGH):
                    # Print to console for immediate visibility
                    alert = self.alert_dispatcher.create_alert(
                        filing, score_result, parsed_data
                    )
                    print(self.alert_dispatcher.format_console_alert(alert))

    def stop_monitoring(self):
        """Stop the real-time monitor."""
        self._running = False
        self.rss_monitor.stop()
        logger.info("Monitoring stopped")

    # =========================================================================
    # Utility Methods
    # =========================================================================

    async def lookup_company(self, ticker_or_cik: str) -> dict | None:
        """Look up company information."""
        if ticker_or_cik.isdigit():
            cik = ticker_or_cik.zfill(10)
        else:
            cik = await self.edgar_client.lookup_cik(ticker_or_cik)
            if not cik:
                return None

        company = await self.edgar_client.get_company_info(cik)
        if company:
            return {
                "cik": company.cik,
                "name": company.name,
                "ticker": company.ticker,
                "sector": company.sector,
                "exchange": company.exchange,
            }
        return None

    async def get_company_filings(
        self,
        ticker_or_cik: str,
        form_type: str | None = None,
        limit: int = 50
    ) -> list[Filing]:
        """Get recent filings for a company."""
        if ticker_or_cik.isdigit():
            cik = ticker_or_cik.zfill(10)
        else:
            cik = await self.edgar_client.lookup_cik(ticker_or_cik)
            if not cik:
                return []

        return await self.edgar_client.get_recent_filings(cik, form_type, limit)

    @property
    def processed_count(self) -> int:
        """Get the number of filings processed in this session."""
        return self._processed_count


# Convenience function for creating and initializing agent
async def create_agent(config: Config | None = None) -> SECFilingAgent:
    """Create and initialize an SEC Filing Agent."""
    agent = SECFilingAgent(config)
    await agent.initialize()
    return agent
