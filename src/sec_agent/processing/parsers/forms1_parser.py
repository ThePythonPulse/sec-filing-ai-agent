"""Parser for SEC Form S-1 (IPO Registration) filings."""

import logging
import re
from datetime import datetime, date
from typing import Any

from bs4 import BeautifulSoup

from ...models import Filing, IPORegistration
from ...ingestion.edgar_client import SECEdgarClient


logger = logging.getLogger(__name__)


class FormS1Parser:
    """Parse Form S-1 (Registration Statement) filings for IPOs."""

    def __init__(self, edgar_client: SECEdgarClient | None = None):
        """Initialize the parser."""
        self.edgar_client = edgar_client or SECEdgarClient()

    async def parse(self, filing: Filing) -> IPORegistration | None:
        """
        Parse a Form S-1 filing and extract IPO registration information.

        Args:
            filing: The Filing object with metadata

        Returns:
            IPORegistration object or None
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

                # Look for the main S-1 document
                if doc_type in ("S-1", "S-1/A", "F-1", "F-1/A"):
                    primary_doc = item.get("name")
                    break
                if "s-1" in name or "s1" in name:
                    if name.endswith(".htm") or name.endswith(".html"):
                        primary_doc = item.get("name")
                        break

            # Fallback to any HTML file
            if not primary_doc:
                for item in items:
                    name = item.get("name", "").lower()
                    if name.endswith(".htm") and "ex" not in name:
                        primary_doc = item.get("name")
                        break

            if not primary_doc:
                logger.warning(f"No primary document found for S-1 {filing.accession_number}")
                return None

            # Fetch the document
            html_content = await self.edgar_client.get_filing_document(
                filing.cik,
                filing.accession_number,
                primary_doc
            )

            if not html_content:
                logger.warning(f"Could not fetch S-1 document for {filing.accession_number}")
                return None

            # Parse the HTML
            return self._parse_s1_html(html_content, filing)

        except Exception as e:
            logger.error(f"Error parsing Form S-1 {filing.accession_number}: {e}")
            return None

    def _parse_s1_html(self, html_content: str, filing: Filing) -> IPORegistration | None:
        """Parse the S-1 HTML content."""
        try:
            soup = BeautifulSoup(html_content, "lxml")
            text = soup.get_text(separator="\n", strip=True)

            # Determine if this is an amendment
            form_type = filing.form_type.upper()
            is_amendment = "/A" in form_type

            # Extract amendment number
            amendment_number = 0
            if is_amendment:
                amendment_number = self._extract_amendment_number(text, filing)

            # Extract offering details
            offering_info = self._extract_offering_info(text)

            # Extract business description
            business_desc = self._extract_business_description(text)

            # Extract financial info
            financial_info = self._extract_financial_info(text)

            # Extract underwriters
            underwriters = self._extract_underwriters(text)

            # Extract legal counsel and auditor
            counsel = self._extract_legal_counsel(text)
            auditor = self._extract_auditor(text)

            # Determine industry/sector
            industry = self._extract_industry(text)

            return IPORegistration(
                filing=filing,
                proposed_max_offering=offering_info.get("max_offering"),
                share_price_low=offering_info.get("price_low"),
                share_price_high=offering_info.get("price_high"),
                shares_offered=offering_info.get("shares_offered"),
                business_description=business_desc,
                industry=industry,
                revenue=financial_info.get("revenue"),
                net_income=financial_info.get("net_income"),
                is_amendment=is_amendment,
                amendment_number=amendment_number,
                lead_underwriters=underwriters,
                legal_counsel=counsel,
                auditor=auditor,
            )

        except Exception as e:
            logger.error(f"Error parsing S-1 HTML: {e}")
            return None

    def _extract_amendment_number(self, text: str, filing: Filing) -> int:
        """Extract the amendment number."""
        # Look for "Amendment No. X" pattern
        pattern = r"Amendment\s+No\.?\s*(\d+)"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1))

        # Fallback: check form type
        if "/A" in filing.form_type:
            return 1

        return 0

    def _extract_offering_info(self, text: str) -> dict[str, Any]:
        """Extract offering amount and price information."""
        info = {
            "max_offering": None,
            "price_low": None,
            "price_high": None,
            "shares_offered": None,
        }

        # Look for "Maximum Aggregate Offering Price" or similar
        max_patterns = [
            r"Maximum\s+(?:Aggregate\s+)?Offering\s+Price[:\s]*\$?([\d,]+(?:\.\d+)?)",
            r"Proposed\s+Maximum\s+(?:Aggregate\s+)?Offering[:\s]*\$?([\d,]+(?:\.\d+)?)",
            r"Total[:\s]*\$?([\d,]+(?:\.\d+)?)\s*(?:million|M)",
        ]

        for pattern in max_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                value_str = match.group(1).replace(",", "")
                try:
                    value = float(value_str)
                    # Check if it's in millions
                    if "million" in text[match.start():match.end()+20].lower():
                        value *= 1_000_000
                    elif value < 10000:  # Likely in millions
                        value *= 1_000_000
                    info["max_offering"] = value
                    break
                except ValueError:
                    pass

        # Look for price range
        price_pattern = r"\$([\d.]+)\s*(?:to|and|-)\s*\$([\d.]+)\s*per\s+share"
        match = re.search(price_pattern, text, re.IGNORECASE)
        if match:
            try:
                info["price_low"] = float(match.group(1))
                info["price_high"] = float(match.group(2))
            except ValueError:
                pass

        # Look for shares offered
        shares_patterns = [
            r"([\d,]+)\s+shares\s+of\s+(?:common\s+)?stock",
            r"offering\s+([\d,]+)\s+shares",
        ]

        for pattern in shares_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    info["shares_offered"] = int(match.group(1).replace(",", ""))
                    break
                except ValueError:
                    pass

        return info

    def _extract_business_description(self, text: str) -> str:
        """Extract a brief business description."""
        # Look for common patterns
        patterns = [
            r"(?:We are|The Company is)\s+([^.]+(?:provider|developer|manufacturer|operator|platform)[^.]*\.)",
            r"(?:Our|The)\s+(?:company|business)\s+([^.]+\.)",
            r"BUSINESS[:\s]*([^.]+\.)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                desc = match.group(1).strip()
                if len(desc) > 50:  # Minimum meaningful length
                    return desc[:500]  # Cap length

        return ""

    def _extract_financial_info(self, text: str) -> dict[str, Any]:
        """Extract key financial metrics."""
        info = {
            "revenue": None,
            "net_income": None,
        }

        # Revenue patterns
        revenue_patterns = [
            r"(?:total\s+)?revenue[s]?\s+(?:of\s+|was\s+|were\s+)?\$?([\d,]+(?:\.\d+)?)\s*(?:million|M)?",
            r"\$([\d,]+(?:\.\d+)?)\s*(?:million|M)?\s+(?:in\s+)?(?:total\s+)?revenue",
        ]

        for pattern in revenue_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    value = float(match.group(1).replace(",", ""))
                    # Check if in millions
                    context = text[max(0, match.start()-20):match.end()+20].lower()
                    if "million" in context or "m" in context:
                        value *= 1_000_000
                    info["revenue"] = value
                    break
                except ValueError:
                    pass

        # Net income/loss patterns
        income_patterns = [
            r"net\s+(?:income|loss)\s+(?:of\s+|was\s+)?\$?([\d,]+(?:\.\d+)?)",
            r"\$([\d,]+(?:\.\d+)?)\s+net\s+(?:income|loss)",
        ]

        for pattern in income_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    value = float(match.group(1).replace(",", ""))
                    # Check context for millions and loss
                    context = text[max(0, match.start()-50):match.end()+50].lower()
                    if "million" in context:
                        value *= 1_000_000
                    if "loss" in context:
                        value = -value
                    info["net_income"] = value
                    break
                except ValueError:
                    pass

        return info

    def _extract_underwriters(self, text: str) -> list[str]:
        """Extract lead underwriters."""
        underwriters = []

        # Common underwriter names to look for
        known_underwriters = [
            "Goldman Sachs", "Morgan Stanley", "J.P. Morgan", "JPMorgan",
            "Bank of America", "Citigroup", "Credit Suisse", "Deutsche Bank",
            "Barclays", "UBS", "Wells Fargo", "Jefferies", "Cowen",
            "Piper Sandler", "William Blair", "Raymond James", "Stifel",
            "RBC Capital", "Canaccord", "Needham", "Oppenheimer",
        ]

        for uw in known_underwriters:
            if uw.lower() in text.lower():
                underwriters.append(uw)

        # Also try to find in "Underwriters" section
        pattern = r"(?:Lead\s+)?Underwriter[s]?[:\s]+([A-Z][A-Za-z\s&,]+(?:LLC|Inc\.|& Co\.))"
        matches = re.findall(pattern, text)
        for match in matches[:5]:
            clean = match.strip()
            if clean and clean not in underwriters:
                underwriters.append(clean)

        return underwriters[:5]  # Limit to top 5

    def _extract_legal_counsel(self, text: str) -> list[str]:
        """Extract legal counsel."""
        counsel = []

        # Known law firms
        known_firms = [
            "Latham & Watkins", "Skadden", "Sullivan & Cromwell",
            "Davis Polk", "Simpson Thacher", "Kirkland & Ellis",
            "Wachtell", "Cleary Gottlieb", "Cravath", "Wilson Sonsini",
            "Cooley", "Goodwin Procter", "Fenwick & West", "Gunderson Dettmer",
        ]

        for firm in known_firms:
            if firm.lower() in text.lower():
                counsel.append(firm)

        return counsel[:3]

    def _extract_auditor(self, text: str) -> str:
        """Extract the auditor."""
        # Big 4 and other major auditors
        auditors = [
            "Deloitte", "PricewaterhouseCoopers", "PwC", "Ernst & Young", "EY",
            "KPMG", "BDO", "Grant Thornton", "RSM", "Moss Adams",
        ]

        for auditor in auditors:
            if auditor.lower() in text.lower():
                return auditor

        return ""

    def _extract_industry(self, text: str) -> str:
        """Extract or infer the industry/sector."""
        # Industry keywords
        industry_keywords = {
            "technology": ["software", "saas", "cloud", "platform", "technology"],
            "biotechnology": ["biotech", "pharmaceutical", "drug", "therapeutic", "clinical trial"],
            "healthcare": ["healthcare", "medical", "health", "hospital"],
            "fintech": ["fintech", "payment", "financial technology", "lending"],
            "e-commerce": ["e-commerce", "ecommerce", "retail", "marketplace"],
            "artificial intelligence": ["artificial intelligence", "machine learning", "ai", "deep learning"],
            "cybersecurity": ["cybersecurity", "security", "cyber"],
            "clean energy": ["solar", "wind", "renewable", "clean energy", "ev", "electric vehicle"],
            "consumer": ["consumer", "brand", "retail"],
        }

        text_lower = text.lower()

        for industry, keywords in industry_keywords.items():
            for keyword in keywords:
                if keyword in text_lower:
                    return industry

        return "other"

    def is_tech_company(self, registration: IPORegistration) -> bool:
        """Check if the company is in tech sector."""
        tech_industries = ["technology", "artificial intelligence", "cybersecurity", "fintech"]
        return registration.industry.lower() in tech_industries

    def get_offering_summary(self, registration: IPORegistration) -> dict[str, Any]:
        """Get a summary of the IPO offering."""
        return {
            "company": registration.filing.company_name,
            "industry": registration.industry,
            "max_offering": registration.proposed_max_offering,
            "price_range": f"${registration.share_price_low or '?'} - ${registration.share_price_high or '?'}",
            "shares_offered": registration.shares_offered,
            "lead_underwriters": registration.lead_underwriters,
            "is_amendment": registration.is_amendment,
            "amendment_number": registration.amendment_number,
            "revenue": registration.revenue,
            "business": registration.business_description[:200] if registration.business_description else "",
        }
