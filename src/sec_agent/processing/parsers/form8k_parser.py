"""Parser for SEC Form 8-K (Material Events) filings."""

import logging
import re
from datetime import datetime, date
from typing import Any

from bs4 import BeautifulSoup

from ...models import Filing, MaterialEvent
from ...ingestion.edgar_client import SECEdgarClient


logger = logging.getLogger(__name__)


# 8-K Item codes and their descriptions
ITEM_CODES = {
    "1.01": "Entry into Material Definitive Agreement",
    "1.02": "Termination of Material Definitive Agreement",
    "1.03": "Bankruptcy or Receivership",
    "1.04": "Mine Safety - Reporting of Shutdowns and Patterns of Violations",
    "1.05": "Material Cybersecurity Incidents",
    "2.01": "Completion of Acquisition or Disposition of Assets",
    "2.02": "Results of Operations and Financial Condition",
    "2.03": "Creation of Direct Financial Obligation",
    "2.04": "Triggering Events That Accelerate or Increase Direct Financial Obligation",
    "2.05": "Costs Associated with Exit or Disposal Activities",
    "2.06": "Material Impairments",
    "3.01": "Notice of Delisting or Failure to Satisfy Listing Rule",
    "3.02": "Unregistered Sales of Equity Securities",
    "3.03": "Material Modification to Rights of Security Holders",
    "4.01": "Changes in Registrant's Certifying Accountant",
    "4.02": "Non-Reliance on Previously Issued Financial Statements",
    "5.01": "Changes in Control of Registrant",
    "5.02": "Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers",
    "5.03": "Amendments to Articles of Incorporation or Bylaws",
    "5.04": "Temporary Suspension of Trading Under Registrant's Employee Benefit Plans",
    "5.05": "Amendment to Registrant's Code of Ethics",
    "5.06": "Change in Shell Company Status",
    "5.07": "Submission of Matters to a Vote of Security Holders",
    "5.08": "Shareholder Nominations Pursuant to Exchange Act Rule 14a-11",
    "6.01": "ABS Informational and Computational Material",
    "6.02": "Change of Servicer or Trustee",
    "6.03": "Change in Credit Enhancement or Other External Support",
    "6.04": "Failure to Make a Required Distribution",
    "6.05": "Securities Act Updating Disclosure",
    "7.01": "Regulation FD Disclosure",
    "8.01": "Other Events",
    "9.01": "Financial Statements and Exhibits",
}

# High-impact items (positive or negative)
HIGH_IMPACT_POSITIVE = {"1.01", "2.01", "7.01"}
HIGH_IMPACT_NEGATIVE = {"1.02", "1.03", "2.05", "2.06", "4.01", "4.02"}
RED_FLAG_ITEMS = {"1.03", "4.02", "2.06", "3.01"}


class Form8KParser:
    """Parse Form 8-K (Current Report) filings."""

    def __init__(self, edgar_client: SECEdgarClient | None = None):
        """Initialize the parser."""
        self.edgar_client = edgar_client or SECEdgarClient()

    async def parse(self, filing: Filing) -> MaterialEvent | None:
        """
        Parse a Form 8-K filing and extract material event information.

        Args:
            filing: The Filing object with metadata

        Returns:
            MaterialEvent object or None
        """
        try:
            # Get the filing index
            index_data = await self.edgar_client.get_filing_index(
                filing.cik,
                filing.accession_number
            )

            # Find the primary HTML document
            primary_doc = None
            directory = index_data.get("directory", {})
            items = directory.get("item", [])

            for item in items:
                name = item.get("name", "").lower()
                # Look for the main 8-K document
                if name.endswith(".htm") or name.endswith(".html"):
                    if "8-k" in name or "8k" in name or item.get("type", "").upper() == "8-K":
                        primary_doc = item.get("name")
                        break

            # Fallback: get any HTML file
            if not primary_doc:
                for item in items:
                    name = item.get("name", "").lower()
                    if name.endswith(".htm") and "ex" not in name:
                        primary_doc = item.get("name")
                        break

            if not primary_doc:
                logger.warning(f"No primary document found for 8-K {filing.accession_number}")
                return None

            # Fetch the document
            html_content = await self.edgar_client.get_filing_document(
                filing.cik,
                filing.accession_number,
                primary_doc
            )

            if not html_content:
                logger.warning(f"Could not fetch 8-K document for {filing.accession_number}")
                return None

            # Parse the HTML
            return self._parse_8k_html(html_content, filing)

        except Exception as e:
            logger.error(f"Error parsing Form 8-K {filing.accession_number}: {e}")
            return None

    def _parse_8k_html(self, html_content: str, filing: Filing) -> MaterialEvent | None:
        """Parse the 8-K HTML content."""
        try:
            soup = BeautifulSoup(html_content, "lxml")

            # Extract text content
            text = soup.get_text(separator="\n", strip=True)

            # Find item codes mentioned in the filing
            items = self._extract_items(text)

            # Get item descriptions
            item_descriptions = {
                item: ITEM_CODES.get(item, "Unknown")
                for item in items
            }

            # Extract key entities (companies, people mentioned)
            key_entities = self._extract_entities(text)

            # Generate summary
            summary = self._generate_summary(items, text)

            return MaterialEvent(
                filing=filing,
                items=items,
                item_descriptions=item_descriptions,
                event_summary=summary,
                key_entities=key_entities,
            )

        except Exception as e:
            logger.error(f"Error parsing 8-K HTML: {e}")
            return None

    def _extract_items(self, text: str) -> list[str]:
        """Extract 8-K item codes from the text."""
        items = []

        # Pattern to match item numbers like "Item 1.01" or "ITEM 2.01"
        pattern = r"Item\s+(\d+\.\d+)"
        matches = re.findall(pattern, text, re.IGNORECASE)

        for match in matches:
            if match in ITEM_CODES and match not in items:
                items.append(match)

        return items

    def _extract_entities(self, text: str) -> list[str]:
        """Extract key entities (companies, names) from the text."""
        entities = []

        # Look for company names (simplified - in production use NER)
        # Pattern for "ABC Company", "XYZ Inc.", "123 Corp"
        company_patterns = [
            r"([A-Z][A-Za-z\s]+(?:Inc\.|Corp\.|LLC|LP|Company|Corporation|Holdings))",
            r"([A-Z][A-Za-z\s]+(?:Technologies|Therapeutics|Pharmaceuticals|Energy))",
        ]

        for pattern in company_patterns:
            matches = re.findall(pattern, text)
            for match in matches[:5]:  # Limit to first 5
                clean = match.strip()
                if len(clean) > 3 and clean not in entities:
                    entities.append(clean)

        return entities[:10]  # Limit total entities

    def _generate_summary(self, items: list[str], text: str) -> str:
        """Generate a brief summary of the 8-K."""
        if not items:
            return "8-K filing with unspecified items"

        # Get descriptions for the items
        descriptions = [ITEM_CODES.get(item, item) for item in items[:3]]

        summary = f"8-K reporting: {'; '.join(descriptions)}"

        # Add context if it's a significant event
        if any(item in RED_FLAG_ITEMS for item in items):
            summary += " [RED FLAG]"
        elif any(item in HIGH_IMPACT_POSITIVE for item in items):
            summary += " [POTENTIALLY POSITIVE]"
        elif any(item in HIGH_IMPACT_NEGATIVE for item in items):
            summary += " [POTENTIALLY NEGATIVE]"

        return summary

    def get_item_impact(self, item_code: str) -> dict[str, Any]:
        """Get the potential impact of an 8-K item."""
        return {
            "code": item_code,
            "description": ITEM_CODES.get(item_code, "Unknown"),
            "is_positive": item_code in HIGH_IMPACT_POSITIVE,
            "is_negative": item_code in HIGH_IMPACT_NEGATIVE,
            "is_red_flag": item_code in RED_FLAG_ITEMS,
        }

    def calculate_impact_score(self, event: MaterialEvent) -> int:
        """
        Calculate an impact score for the material event.

        Positive items add points, negative items subtract.
        """
        score = 0

        for item in event.items:
            if item in HIGH_IMPACT_POSITIVE:
                score += 30
            if item in HIGH_IMPACT_NEGATIVE:
                score -= 30
            if item in RED_FLAG_ITEMS:
                score -= 50

            # Specific high-value items
            if item == "2.01":  # Acquisition/disposition
                score += 40
            if item == "1.01":  # Material agreement
                score += 20
            if item == "5.02":  # Officer/director changes
                score += 10
            if item == "4.02":  # Non-reliance
                score -= 70
            if item == "1.03":  # Bankruptcy
                score -= 100

        return score

    def has_red_flags(self, event: MaterialEvent) -> bool:
        """Check if the event contains red flag items."""
        return any(item in RED_FLAG_ITEMS for item in event.items)

    def is_acquisition_related(self, event: MaterialEvent) -> bool:
        """Check if the event is acquisition/M&A related."""
        return "2.01" in event.items or "1.01" in event.items

    def is_leadership_change(self, event: MaterialEvent) -> bool:
        """Check if the event involves leadership changes."""
        return "5.02" in event.items or "5.01" in event.items
