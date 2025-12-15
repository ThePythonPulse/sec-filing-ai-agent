"""Real-time RSS feed monitor for SEC EDGAR filings."""

import asyncio
import logging
from datetime import datetime, date
from typing import AsyncIterator, Callable, Any

import feedparser
import httpx

from ..config import get_config, Config
from ..models import Filing, FilingCategory


logger = logging.getLogger(__name__)


class RSSMonitor:
    """Monitor SEC EDGAR RSS feeds for new filings."""

    # RSS feed URL templates
    LATEST_FILINGS_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form_type}&company=&dateb=&owner=include&count={count}&output=atom"
    COMPANY_FILINGS_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={form_type}&dateb=&owner=include&count={count}&output=atom"

    def __init__(self, config: Config | None = None):
        """Initialize the RSS monitor."""
        self.config = config or get_config()
        self._seen_filings: set[str] = set()
        self._running = False
        self._callbacks: list[Callable[[Filing], Any]] = []

    def add_callback(self, callback: Callable[[Filing], Any]):
        """Add a callback to be called for each new filing."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[Filing], Any]):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    async def _fetch_feed(self, url: str) -> list[dict]:
        """Fetch and parse an RSS feed."""
        async with httpx.AsyncClient(
            headers={"User-Agent": self.config.sec_edgar.user_agent},
            timeout=30.0,
        ) as client:
            try:
                response = await client.get(url)
                response.raise_for_status()

                # Parse feed
                feed = feedparser.parse(response.text)
                return feed.entries
            except Exception as e:
                logger.error(f"Error fetching RSS feed {url}: {e}")
                return []

    def _parse_entry(self, entry: dict) -> Filing | None:
        """Parse an RSS feed entry into a Filing."""
        try:
            # Extract accession number from link
            link = entry.get("link", "")
            accession_number = ""
            cik = ""

            # Parse URL like: https://www.sec.gov/Archives/edgar/data/1234567/000123456789012345/...
            if "/Archives/edgar/data/" in link:
                parts = link.split("/Archives/edgar/data/")[1].split("/")
                if len(parts) >= 2:
                    cik = parts[0]
                    accession_number = parts[1]
                    # Convert to standard format: 0001234567-89-012345
                    if len(accession_number) == 18 and "-" not in accession_number:
                        accession_number = f"{accession_number[:10]}-{accession_number[10:12]}-{accession_number[12:]}"

            if not accession_number:
                return None

            # Extract form type from title
            title = entry.get("title", "")
            form_type = ""
            company_name = ""

            # Title format: "4 - SMITH JOHN (0001234567) (Reporting)"
            if " - " in title:
                parts = title.split(" - ", 1)
                form_type = parts[0].strip()
                if len(parts) > 1:
                    company_name = parts[1].split("(")[0].strip()

            # Parse date
            updated = entry.get("updated", "")
            try:
                # Format: 2024-01-15T16:30:00-05:00
                filing_datetime = datetime.fromisoformat(updated.replace("Z", "+00:00"))
                filing_date = filing_datetime.date()
            except ValueError:
                filing_date = date.today()
                filing_datetime = None

            # Determine category
            category = self._categorize_form(form_type)

            return Filing(
                accession_number=accession_number,
                cik=cik,
                company_name=company_name,
                form_type=form_type,
                filing_date=filing_date,
                accepted_datetime=filing_datetime,
                file_url=link,
                category=category,
            )

        except Exception as e:
            logger.error(f"Error parsing RSS entry: {e}")
            return None

    def _categorize_form(self, form_type: str) -> FilingCategory:
        """Categorize a form type."""
        form_upper = form_type.upper()

        if form_upper in ("3", "4", "5") or form_upper.startswith("4/"):
            return FilingCategory.INSIDER_TRADING
        if "13F" in form_upper:
            return FilingCategory.INSTITUTIONAL
        if "13D" in form_upper or "13G" in form_upper:
            return FilingCategory.ACTIVIST
        if form_upper.startswith("S-1") or form_upper.startswith("F-1"):
            return FilingCategory.IPO
        if form_upper.startswith("8-K"):
            return FilingCategory.MATERIAL_EVENT
        if form_upper.startswith("S-3") or form_upper.startswith("424"):
            return FilingCategory.OFFERING

        return FilingCategory.OTHER

    async def fetch_latest_filings(
        self,
        form_type: str = "",
        count: int = 100
    ) -> list[Filing]:
        """
        Fetch the latest filings from SEC RSS feed.

        Args:
            form_type: Filter by form type (e.g., "4", "8-K", "13F-HR")
            count: Number of filings to fetch
        """
        url = self.LATEST_FILINGS_URL.format(
            form_type=form_type,
            count=count
        )

        entries = await self._fetch_feed(url)
        filings = []

        for entry in entries:
            filing = self._parse_entry(entry)
            if filing:
                filings.append(filing)

        return filings

    async def fetch_company_filings(
        self,
        cik: str,
        form_type: str = "",
        count: int = 40
    ) -> list[Filing]:
        """
        Fetch recent filings for a specific company.

        Args:
            cik: Company CIK
            form_type: Filter by form type
            count: Number of filings to fetch
        """
        url = self.COMPANY_FILINGS_URL.format(
            cik=cik,
            form_type=form_type,
            count=count
        )

        entries = await self._fetch_feed(url)
        filings = []

        for entry in entries:
            filing = self._parse_entry(entry)
            if filing:
                filings.append(filing)

        return filings

    async def poll_new_filings(
        self,
        form_types: list[str] | None = None
    ) -> list[Filing]:
        """
        Poll for new filings since last check.

        Returns only filings not seen before.
        """
        if form_types is None:
            # Default to all tracked form types from config
            form_types = []
            for forms in self.config.forms_to_track.values():
                form_types.extend(forms)

        new_filings = []

        for form_type in form_types:
            filings = await self.fetch_latest_filings(form_type, count=40)

            for filing in filings:
                if filing.accession_number not in self._seen_filings:
                    self._seen_filings.add(filing.accession_number)
                    new_filings.append(filing)

                    # Call callbacks
                    for callback in self._callbacks:
                        try:
                            result = callback(filing)
                            if asyncio.iscoroutine(result):
                                await result
                        except Exception as e:
                            logger.error(f"Callback error: {e}")

        return new_filings

    async def monitor(
        self,
        form_types: list[str] | None = None,
        interval: int | None = None
    ) -> AsyncIterator[Filing]:
        """
        Continuously monitor for new filings.

        Yields new filings as they are discovered.

        Args:
            form_types: Form types to monitor
            interval: Polling interval in seconds (default from config)
        """
        if interval is None:
            interval = self.config.rss_poll_interval

        self._running = True
        logger.info(f"Starting RSS monitor with {interval}s interval")

        # Initial fetch to populate seen filings
        if form_types is None:
            form_types = []
            for forms in self.config.forms_to_track.values():
                form_types.extend(forms)

        for form_type in form_types:
            filings = await self.fetch_latest_filings(form_type, count=40)
            for filing in filings:
                self._seen_filings.add(filing.accession_number)

        logger.info(f"Initialized with {len(self._seen_filings)} existing filings")

        while self._running:
            try:
                new_filings = await self.poll_new_filings(form_types)

                for filing in new_filings:
                    logger.info(f"New filing: {filing.form_type} - {filing.company_name}")
                    yield filing

                await asyncio.sleep(interval)

            except Exception as e:
                logger.error(f"Error in monitor loop: {e}")
                await asyncio.sleep(interval)

    def stop(self):
        """Stop the monitor."""
        self._running = False
        logger.info("RSS monitor stopped")

    def clear_seen(self):
        """Clear the set of seen filings."""
        self._seen_filings.clear()


async def get_latest_form4_filings(count: int = 100) -> list[Filing]:
    """Convenience function to get latest Form 4 filings."""
    monitor = RSSMonitor()
    return await monitor.fetch_latest_filings("4", count)


async def get_latest_8k_filings(count: int = 100) -> list[Filing]:
    """Convenience function to get latest 8-K filings."""
    monitor = RSSMonitor()
    return await monitor.fetch_latest_filings("8-K", count)


async def get_latest_13f_filings(count: int = 100) -> list[Filing]:
    """Convenience function to get latest 13F filings."""
    monitor = RSSMonitor()
    return await monitor.fetch_latest_filings("13F-HR", count)
