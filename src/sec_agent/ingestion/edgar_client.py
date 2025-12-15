"""SEC EDGAR API client with rate limiting."""

import asyncio
import logging
from datetime import datetime, date
from typing import Any
from urllib.parse import urljoin

import httpx
from aiolimiter import AsyncLimiter

from ..config import get_config, Config
from ..models import Filing, Company, FilingCategory


logger = logging.getLogger(__name__)


class SECEdgarClient:
    """Async client for SEC EDGAR API with rate limiting."""

    def __init__(self, config: Config | None = None):
        """Initialize the SEC EDGAR client."""
        self.config = config or get_config()
        self.sec_config = self.config.sec_edgar

        # Rate limiter: 10 requests per second by default
        self._limiter = AsyncLimiter(self.sec_config.rate_limit, 1.0)

        # HTTP client with required headers
        self._client: httpx.AsyncClient | None = None

    @property
    def headers(self) -> dict[str, str]:
        """Get required headers for SEC requests."""
        return {
            "User-Agent": self.sec_config.user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json",
        }

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self.headers,
                timeout=30.0,
                follow_redirects=True,
            )
        return self._client

    async def close(self):
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _request(self, url: str, params: dict | None = None) -> dict | str | None:
        """Make a rate-limited request to SEC EDGAR."""
        async with self._limiter:
            client = await self._get_client()
            try:
                response = await client.get(url, params=params)
                response.raise_for_status()

                # Try to parse as JSON, otherwise return text
                content_type = response.headers.get("content-type", "")
                if "application/json" in content_type:
                    return response.json()
                elif "text/xml" in content_type or "application/xml" in content_type:
                    return response.text
                else:
                    # Try JSON first, fall back to text
                    try:
                        return response.json()
                    except Exception:
                        return response.text

            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error {e.response.status_code} for {url}: {e}")
                raise
            except Exception as e:
                logger.error(f"Error fetching {url}: {e}")
                raise

    def _normalize_cik(self, cik: str) -> str:
        """Normalize CIK to 10-digit format with leading zeros."""
        return cik.lstrip("0").zfill(10)

    # -------------------------------------------------------------------------
    # Company Information
    # -------------------------------------------------------------------------

    async def get_company_submissions(self, cik: str) -> dict[str, Any]:
        """
        Get company submission history and metadata.

        Returns filing history, company names, tickers, exchanges, etc.
        """
        cik = self._normalize_cik(cik)
        url = f"{self.sec_config.submissions_url}/CIK{cik}.json"
        data = await self._request(url)
        return data if isinstance(data, dict) else {}

    async def get_company_info(self, cik: str) -> Company | None:
        """Get basic company information."""
        try:
            data = await self.get_company_submissions(cik)
            if not data:
                return None

            tickers = data.get("tickers", [])
            exchanges = data.get("exchanges", [])

            return Company(
                cik=cik,
                name=data.get("name", ""),
                ticker=tickers[0] if tickers else None,
                sic_code=data.get("sic", ""),
                sector=data.get("sicDescription", ""),
                exchange=exchanges[0] if exchanges else None,
            )
        except Exception as e:
            logger.error(f"Error getting company info for CIK {cik}: {e}")
            return None

    async def get_company_facts(self, cik: str) -> dict[str, Any]:
        """
        Get all XBRL company facts (financial data).

        Returns all reported financial metrics across all filings.
        """
        cik = self._normalize_cik(cik)
        url = f"{self.sec_config.base_url}/api/xbrl/companyfacts/CIK{cik}.json"
        data = await self._request(url)
        return data if isinstance(data, dict) else {}

    async def get_company_concept(
        self,
        cik: str,
        taxonomy: str = "us-gaap",
        tag: str = "Revenue"
    ) -> dict[str, Any]:
        """
        Get specific XBRL concept data for a company.

        Args:
            cik: Company CIK
            taxonomy: XBRL taxonomy (us-gaap, ifrs-full, dei, srt)
            tag: XBRL tag name (e.g., Revenue, NetIncomeLoss, Assets)
        """
        cik = self._normalize_cik(cik)
        url = f"{self.sec_config.base_url}/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json"
        data = await self._request(url)
        return data if isinstance(data, dict) else {}

    # -------------------------------------------------------------------------
    # Filing Retrieval
    # -------------------------------------------------------------------------

    async def get_recent_filings(
        self,
        cik: str | None = None,
        form_type: str | None = None,
        limit: int = 100
    ) -> list[Filing]:
        """
        Get recent filings, optionally filtered by CIK and form type.

        If no CIK provided, uses full-text search for recent filings.
        """
        filings = []

        if cik:
            # Get from company submissions
            data = await self.get_company_submissions(cik)
            recent = data.get("filings", {}).get("recent", {})

            accession_numbers = recent.get("accessionNumber", [])[:limit]
            form_types = recent.get("form", [])[:limit]
            filing_dates = recent.get("filingDate", [])[:limit]
            primary_docs = recent.get("primaryDocument", [])[:limit]

            for i, acc_num in enumerate(accession_numbers):
                form = form_types[i] if i < len(form_types) else ""

                # Filter by form type if specified
                if form_type and form != form_type:
                    continue

                filing_date_str = filing_dates[i] if i < len(filing_dates) else ""
                try:
                    filing_date = datetime.strptime(filing_date_str, "%Y-%m-%d").date()
                except ValueError:
                    filing_date = date.today()

                # Build file URL
                acc_num_clean = acc_num.replace("-", "")
                primary_doc = primary_docs[i] if i < len(primary_docs) else ""
                file_url = f"{self.sec_config.filings_url}/{cik}/{acc_num_clean}/{primary_doc}"

                filing = Filing(
                    accession_number=acc_num,
                    cik=cik,
                    company_name=data.get("name", ""),
                    form_type=form,
                    filing_date=filing_date,
                    file_url=file_url,
                    category=self._categorize_form(form),
                )
                filings.append(filing)

        return filings[:limit]

    async def get_filing_document(self, cik: str, accession_number: str, document: str) -> str | None:
        """
        Get the full text of a filing document.

        Args:
            cik: Company CIK
            accession_number: Filing accession number
            document: Document filename (e.g., "primary_doc.htm")
        """
        cik = self._normalize_cik(cik)
        acc_clean = accession_number.replace("-", "")
        url = f"{self.sec_config.filings_url}/{cik}/{acc_clean}/{document}"

        try:
            data = await self._request(url)
            return data if isinstance(data, str) else None
        except Exception as e:
            logger.error(f"Error fetching document {document}: {e}")
            return None

    async def get_filing_index(self, cik: str, accession_number: str) -> dict[str, Any]:
        """Get the index of documents in a filing."""
        cik = self._normalize_cik(cik)
        acc_clean = accession_number.replace("-", "")
        url = f"{self.sec_config.filings_url}/{cik}/{acc_clean}/index.json"

        try:
            data = await self._request(url)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    # -------------------------------------------------------------------------
    # Full-Text Search
    # -------------------------------------------------------------------------

    async def search_filings(
        self,
        query: str,
        form_types: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int = 100
    ) -> list[Filing]:
        """
        Full-text search across SEC filings.

        Args:
            query: Search query
            form_types: List of form types to filter (e.g., ["8-K", "10-K"])
            start_date: Start date for date range filter
            end_date: End date for date range filter
            limit: Maximum results to return
        """
        params = {
            "q": query,
            "dateRange": "custom",
            "startdt": start_date.isoformat() if start_date else "2020-01-01",
            "enddt": end_date.isoformat() if end_date else date.today().isoformat(),
        }

        if form_types:
            params["forms"] = ",".join(form_types)

        url = self.sec_config.search_url
        data = await self._request(url, params)

        filings = []
        if isinstance(data, dict):
            hits = data.get("hits", {}).get("hits", [])
            for hit in hits[:limit]:
                source = hit.get("_source", {})
                try:
                    filing_date = datetime.strptime(
                        source.get("file_date", ""), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    filing_date = date.today()

                filing = Filing(
                    accession_number=source.get("adsh", ""),
                    cik=source.get("ciks", [""])[0] if source.get("ciks") else "",
                    company_name=source.get("display_names", [""])[0] if source.get("display_names") else "",
                    form_type=source.get("form", ""),
                    filing_date=filing_date,
                    category=self._categorize_form(source.get("form", "")),
                )
                filings.append(filing)

        return filings

    # -------------------------------------------------------------------------
    # Bulk Data
    # -------------------------------------------------------------------------

    async def get_daily_index(self, date_str: str | None = None) -> list[dict]:
        """
        Get the daily filing index.

        Args:
            date_str: Date in YYYYMMDD format, defaults to today
        """
        if date_str is None:
            date_str = date.today().strftime("%Y%m%d")

        year = date_str[:4]
        qtr = f"QTR{((int(date_str[4:6]) - 1) // 3) + 1}"

        url = f"https://www.sec.gov/Archives/edgar/daily-index/{year}/{qtr}/master{date_str}.idx"

        try:
            content = await self._request(url)
            if not isinstance(content, str):
                return []

            # Parse index file
            filings = []
            lines = content.split("\n")
            for line in lines:
                if "|" in line:
                    parts = line.split("|")
                    if len(parts) >= 5:
                        filings.append({
                            "cik": parts[0].strip(),
                            "company_name": parts[1].strip(),
                            "form_type": parts[2].strip(),
                            "filing_date": parts[3].strip(),
                            "filename": parts[4].strip(),
                        })
            return filings
        except Exception as e:
            logger.warning(f"Could not fetch daily index for {date_str}: {e}")
            return []

    # -------------------------------------------------------------------------
    # CIK Lookup
    # -------------------------------------------------------------------------

    async def lookup_cik(self, ticker: str) -> str | None:
        """Look up CIK by ticker symbol."""
        url = "https://www.sec.gov/cgi-bin/browse-edgar"
        params = {
            "action": "getcompany",
            "CIK": ticker,
            "type": "",
            "dateb": "",
            "owner": "include",
            "count": "1",
            "output": "atom",
        }

        try:
            data = await self._request(url, params)
            if isinstance(data, str) and "CIK=" in data:
                # Extract CIK from response
                import re
                match = re.search(r"CIK=(\d+)", data)
                if match:
                    return match.group(1).zfill(10)
        except Exception as e:
            logger.error(f"Error looking up CIK for {ticker}: {e}")

        return None

    async def get_ticker_to_cik_map(self) -> dict[str, str]:
        """Get mapping of tickers to CIKs."""
        url = "https://www.sec.gov/files/company_tickers.json"

        try:
            data = await self._request(url)
            if isinstance(data, dict):
                return {
                    str(v.get("ticker", "")).upper(): str(v.get("cik_str", "")).zfill(10)
                    for v in data.values()
                }
        except Exception as e:
            logger.error(f"Error fetching ticker map: {e}")

        return {}

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _categorize_form(self, form_type: str) -> FilingCategory:
        """Categorize a form type."""
        form_upper = form_type.upper()

        # Insider trading
        if form_upper in ("3", "4", "5") or form_upper.startswith("4/"):
            return FilingCategory.INSIDER_TRADING

        # Institutional
        if "13F" in form_upper:
            return FilingCategory.INSTITUTIONAL

        # Activist
        if "13D" in form_upper or "13G" in form_upper:
            return FilingCategory.ACTIVIST

        # IPO
        if form_upper.startswith("S-1") or form_upper.startswith("F-1"):
            return FilingCategory.IPO

        # Material events
        if form_upper.startswith("8-K"):
            return FilingCategory.MATERIAL_EVENT

        # Offerings
        if form_upper.startswith("S-3") or form_upper.startswith("424"):
            return FilingCategory.OFFERING

        return FilingCategory.OTHER

    def get_filing_url(self, cik: str, accession_number: str) -> str:
        """Get the SEC EDGAR URL for a filing."""
        cik = self._normalize_cik(cik)
        acc_clean = accession_number.replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/"

    def get_sec_viewer_url(self, accession_number: str) -> str:
        """Get the SEC viewer URL for a filing."""
        acc_formatted = accession_number.replace("-", "")
        return f"https://www.sec.gov/cgi-bin/viewer?action=view&cik=&accession_number={acc_formatted}"


# Convenience function for one-off requests
async def fetch_company_filings(
    ticker_or_cik: str,
    form_type: str | None = None,
    limit: int = 100
) -> list[Filing]:
    """Convenience function to fetch company filings."""
    client = SECEdgarClient()
    try:
        # Check if it's a ticker or CIK
        if ticker_or_cik.isdigit():
            cik = ticker_or_cik
        else:
            cik = await client.lookup_cik(ticker_or_cik)
            if not cik:
                logger.error(f"Could not find CIK for {ticker_or_cik}")
                return []

        return await client.get_recent_filings(cik, form_type, limit)
    finally:
        await client.close()
