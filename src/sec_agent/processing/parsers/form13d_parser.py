"""Parser for SEC Form 13D/13G (Large Stakeholder) filings."""

import logging
import re
from datetime import datetime, date
from typing import Any

from bs4 import BeautifulSoup

from ...models import Filing, LargeStakeholder
from ...ingestion.edgar_client import SECEdgarClient


logger = logging.getLogger(__name__)


class Form13DParser:
    """Parse Form 13D and 13G (Beneficial Ownership) filings."""

    def __init__(self, edgar_client: SECEdgarClient | None = None):
        """Initialize the parser."""
        self.edgar_client = edgar_client or SECEdgarClient()

    async def parse(self, filing: Filing) -> LargeStakeholder | None:
        """
        Parse a Form 13D or 13G filing and extract stakeholder information.

        Args:
            filing: The Filing object with metadata

        Returns:
            LargeStakeholder object or None
        """
        try:
            # Get the filing index
            index_data = await self.edgar_client.get_filing_index(
                filing.cik,
                filing.accession_number
            )

            # Find the primary document
            primary_doc = None
            directory = index_data.get("directory", {})
            items = directory.get("item", [])

            for item in items:
                name = item.get("name", "").lower()
                doc_type = item.get("type", "").upper()

                # Look for 13D or 13G document
                if "13D" in doc_type or "13G" in doc_type:
                    primary_doc = item.get("name")
                    break
                if "13d" in name or "13g" in name or "sc13" in name:
                    if name.endswith(".htm") or name.endswith(".html"):
                        primary_doc = item.get("name")
                        break

            # Fallback
            if not primary_doc:
                for item in items:
                    name = item.get("name", "").lower()
                    if name.endswith(".htm") and "ex" not in name:
                        primary_doc = item.get("name")
                        break

            if not primary_doc:
                logger.warning(f"No primary document found for 13D/G {filing.accession_number}")
                return None

            # Fetch the document
            html_content = await self.edgar_client.get_filing_document(
                filing.cik,
                filing.accession_number,
                primary_doc
            )

            if not html_content:
                logger.warning(f"Could not fetch 13D/G document for {filing.accession_number}")
                return None

            # Parse the HTML
            return self._parse_13d_html(html_content, filing)

        except Exception as e:
            logger.error(f"Error parsing Form 13D/G {filing.accession_number}: {e}")
            return None

    def _parse_13d_html(self, html_content: str, filing: Filing) -> LargeStakeholder | None:
        """Parse the 13D/13G HTML content."""
        try:
            soup = BeautifulSoup(html_content, "lxml")
            text = soup.get_text(separator="\n", strip=True)

            # Determine form type
            form_type = filing.form_type.upper()
            is_13d = "13D" in form_type
            is_activist = is_13d  # 13D implies activist intent

            # Extract filer information
            filer_info = self._extract_filer_info(text)

            # Extract subject company info
            subject_info = self._extract_subject_company(text)

            # Extract ownership percentage and shares
            ownership_info = self._extract_ownership(text)

            # Extract purpose/intent (Item 4 for 13D)
            purpose = ""
            if is_13d:
                purpose = self._extract_purpose(text)

            return LargeStakeholder(
                filing=filing,
                filer_cik=filer_info.get("cik", ""),
                filer_name=filer_info.get("name", ""),
                subject_company_cik=subject_info.get("cik", ""),
                subject_company_name=subject_info.get("name", ""),
                subject_company_cusip=subject_info.get("cusip", ""),
                percent_owned=ownership_info.get("percent", 0.0),
                shares_owned=ownership_info.get("shares", 0),
                form_type=form_type,
                is_activist=is_activist,
                purpose=purpose,
            )

        except Exception as e:
            logger.error(f"Error parsing 13D/G HTML: {e}")
            return None

    def _extract_filer_info(self, text: str) -> dict[str, Any]:
        """Extract reporting person (filer) information."""
        info = {
            "name": "",
            "cik": "",
        }

        # Look for "Name of Reporting Person" or similar
        patterns = [
            r"Name\s+of\s+Reporting\s+Person[s]?[:\s]*([A-Za-z\s\.,&]+?)(?:\n|$)",
            r"REPORTING\s+PERSON[:\s]*([A-Za-z\s\.,&]+?)(?:\n|$)",
            r"Filed\s+by[:\s]*([A-Za-z\s\.,&]+?)(?:\n|$)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                # Clean up common suffixes
                name = re.sub(r'\s+(?:Check|See|Item).*$', '', name, flags=re.IGNORECASE)
                if len(name) > 2:
                    info["name"] = name
                    break

        return info

    def _extract_subject_company(self, text: str) -> dict[str, Any]:
        """Extract subject company (issuer) information."""
        info = {
            "name": "",
            "cik": "",
            "cusip": "",
        }

        # Look for "Name of Issuer" or "Subject Company"
        name_patterns = [
            r"Name\s+of\s+Issuer[:\s]*([A-Za-z\s\.,&0-9]+?)(?:\n|$)",
            r"ISSUER[:\s]*([A-Za-z\s\.,&0-9]+?)(?:\n|$)",
            r"Subject\s+Company[:\s]*([A-Za-z\s\.,&0-9]+?)(?:\n|$)",
        ]

        for pattern in name_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                name = re.sub(r'\s+(?:CUSIP|Check|See).*$', '', name, flags=re.IGNORECASE)
                if len(name) > 2:
                    info["name"] = name
                    break

        # Look for CUSIP
        cusip_pattern = r"CUSIP\s*(?:Number|No\.?)?[:\s]*([A-Z0-9]{9}|[A-Z0-9]{6})"
        match = re.search(cusip_pattern, text, re.IGNORECASE)
        if match:
            info["cusip"] = match.group(1).strip()

        return info

    def _extract_ownership(self, text: str) -> dict[str, Any]:
        """Extract ownership percentage and share count."""
        info = {
            "percent": 0.0,
            "shares": 0,
        }

        # Look for percentage
        percent_patterns = [
            r"Percent\s+of\s+Class[:\s]*([\d.]+)\s*%",
            r"([\d.]+)\s*%\s+(?:of\s+)?(?:the\s+)?(?:class|outstanding)",
            r"beneficial\s+owner\s+of\s+([\d.]+)\s*%",
            r"aggregate\s+(?:percentage|amount)[:\s]*([\d.]+)\s*%",
        ]

        for pattern in percent_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    info["percent"] = float(match.group(1))
                    break
                except ValueError:
                    pass

        # Look for shares
        shares_patterns = [
            r"([\d,]+)\s+shares?\s+(?:of\s+)?(?:common\s+)?stock",
            r"Aggregate\s+Amount[:\s]*([\d,]+)",
            r"beneficially\s+own[s]?\s+([\d,]+)\s+shares?",
        ]

        for pattern in shares_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    info["shares"] = int(match.group(1).replace(",", ""))
                    break
                except ValueError:
                    pass

        return info

    def _extract_purpose(self, text: str) -> str:
        """Extract the purpose/intent statement (Item 4 for 13D)."""
        # Look for Item 4 content
        patterns = [
            r"Item\s*4[.:]?\s*Purpose\s+of\s+Transaction[:\s]*(.+?)(?:Item\s*5|$)",
            r"PURPOSE\s+OF\s+TRANSACTION[:\s]*(.+?)(?:Item|ITEM|$)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                purpose = match.group(1).strip()
                # Clean up and truncate
                purpose = re.sub(r'\s+', ' ', purpose)
                return purpose[:1000]  # Cap at 1000 chars

        return ""

    def is_activist_filing(self, stakeholder: LargeStakeholder) -> bool:
        """Determine if this is an activist filing with intent to influence."""
        if not stakeholder.is_activist:
            return False

        # Keywords that suggest activist intent
        activist_keywords = [
            "board representation", "board seats", "strategic alternatives",
            "management changes", "unlock value", "operational improvements",
            "corporate governance", "maximize shareholder value",
            "explore alternatives", "sale of the company", "merger",
            "proxy contest", "special meeting", "nominate directors",
        ]

        purpose_lower = stakeholder.purpose.lower()

        for keyword in activist_keywords:
            if keyword in purpose_lower:
                return True

        return False

    def get_intent_summary(self, stakeholder: LargeStakeholder) -> str:
        """Get a summary of the filer's stated intent."""
        if not stakeholder.purpose:
            if stakeholder.is_activist:
                return "13D filed - specific intentions not yet extracted"
            return "Passive investment (13G)"

        # Check for common intent types
        purpose_lower = stakeholder.purpose.lower()

        if any(kw in purpose_lower for kw in ["sale", "merger", "acquisition"]):
            return "Seeking strategic transaction (sale/merger)"
        if any(kw in purpose_lower for kw in ["board", "director", "governance"]):
            return "Seeking board representation or governance changes"
        if any(kw in purpose_lower for kw in ["operational", "management", "strategy"]):
            return "Seeking operational or management changes"
        if any(kw in purpose_lower for kw in ["investment", "passive", "ordinary course"]):
            return "Investment purpose"

        return "Active investor with stated intentions"

    def calculate_significance_score(self, stakeholder: LargeStakeholder) -> int:
        """Calculate a significance score for the filing."""
        score = 0

        # Base score for stake size
        if stakeholder.percent_owned >= 10:
            score += 50
        elif stakeholder.percent_owned >= 5:
            score += 30

        # 13D vs 13G
        if stakeholder.is_activist:
            score += 40

        # Check for activist language
        if self.is_activist_filing(stakeholder):
            score += 50

        # Large stake
        if stakeholder.percent_owned >= 15:
            score += 30
        elif stakeholder.percent_owned >= 20:
            score += 50

        return score

    def is_new_position(
        self,
        stakeholder: LargeStakeholder,
        previous: LargeStakeholder | None
    ) -> bool:
        """Check if this is a new position (no previous filing)."""
        return previous is None

    def calculate_stake_change(
        self,
        current: LargeStakeholder,
        previous: LargeStakeholder | None
    ) -> dict[str, Any]:
        """Calculate the change in stake from previous filing."""
        if previous is None:
            return {
                "is_new": True,
                "percent_change": current.percent_owned,
                "shares_change": current.shares_owned,
            }

        return {
            "is_new": False,
            "percent_change": current.percent_owned - previous.percent_owned,
            "shares_change": current.shares_owned - previous.shares_owned,
            "previous_percent": previous.percent_owned,
            "current_percent": current.percent_owned,
        }
