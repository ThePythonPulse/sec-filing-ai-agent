"""Parser for SEC Form 13F (Institutional Holdings) filings."""

import logging
import re
from datetime import datetime, date
from typing import Any
from xml.etree import ElementTree as ET

from ...models import Filing, InstitutionalHolding
from ...ingestion.edgar_client import SECEdgarClient


logger = logging.getLogger(__name__)


class Form13FParser:
    """Parse Form 13F-HR (Institutional Investment Manager Holdings) filings."""

    def __init__(self, edgar_client: SECEdgarClient | None = None):
        """Initialize the parser."""
        self.edgar_client = edgar_client or SECEdgarClient()

    async def parse(self, filing: Filing) -> list[InstitutionalHolding]:
        """
        Parse a Form 13F filing and extract institutional holdings.

        Args:
            filing: The Filing object with metadata

        Returns:
            List of InstitutionalHolding objects
        """
        holdings = []

        try:
            # Get the filing index to find the XML file
            index_data = await self.edgar_client.get_filing_index(
                filing.cik,
                filing.accession_number
            )

            # Find the information table XML
            info_table_doc = None
            primary_doc = None
            directory = index_data.get("directory", {})
            items = directory.get("item", [])

            for item in items:
                name = item.get("name", "").lower()
                if "infotable" in name and name.endswith(".xml"):
                    info_table_doc = item.get("name")
                elif "primary_doc" in name or name.endswith("primary_doc.xml"):
                    primary_doc = item.get("name")

            # Try different patterns for the info table
            if not info_table_doc:
                for item in items:
                    name = item.get("name", "").lower()
                    if name.endswith(".xml") and ("table" in name or "info" in name):
                        info_table_doc = item.get("name")
                        break

            if not info_table_doc:
                logger.warning(f"No info table found for 13F {filing.accession_number}")
                return holdings

            # Fetch the XML content
            xml_content = await self.edgar_client.get_filing_document(
                filing.cik,
                filing.accession_number,
                info_table_doc
            )

            if not xml_content:
                logger.warning(f"Could not fetch 13F info table for {filing.accession_number}")
                return holdings

            # Parse the XML
            holdings = self._parse_info_table(xml_content, filing)

        except Exception as e:
            logger.error(f"Error parsing Form 13F {filing.accession_number}: {e}")

        return holdings

    def _parse_info_table(self, xml_content: str, filing: Filing) -> list[InstitutionalHolding]:
        """Parse the 13F information table XML."""
        holdings = []

        try:
            # Clean up XML
            xml_content = re.sub(r'<\?xml[^?]*\?>', '', xml_content)

            # Try to handle namespaces
            # Common namespace: http://www.sec.gov/edgar/document/thirteenf/informationtable
            xml_content = re.sub(r'xmlns="[^"]*"', '', xml_content)
            xml_content = re.sub(r'xmlns:ns1="[^"]*"', '', xml_content)
            xml_content = re.sub(r'ns1:', '', xml_content)

            root = ET.fromstring(xml_content)

            # Find all info table entries
            # The structure is usually: infoTable/infoTable or informationTable/infoTable
            entries = root.findall(".//infoTable")
            if not entries:
                entries = root.findall(".//InfoTable")

            for entry in entries:
                holding = self._parse_holding_entry(entry, filing)
                if holding:
                    holdings.append(holding)

            logger.info(f"Parsed {len(holdings)} holdings from 13F {filing.accession_number}")

        except ET.ParseError as e:
            logger.error(f"XML parse error for 13F {filing.accession_number}: {e}")
        except Exception as e:
            logger.error(f"Error parsing 13F info table: {e}")

        return holdings

    def _parse_holding_entry(
        self,
        entry: ET.Element,
        filing: Filing
    ) -> InstitutionalHolding | None:
        """Parse a single holding entry from the info table."""
        try:
            # Company name
            company_name = ""
            name_elem = entry.find(".//nameOfIssuer")
            if name_elem is not None and name_elem.text:
                company_name = name_elem.text.strip()

            # CUSIP
            cusip = ""
            cusip_elem = entry.find(".//cusip")
            if cusip_elem is not None and cusip_elem.text:
                cusip = cusip_elem.text.strip()

            # Value (in thousands)
            value = 0
            value_elem = entry.find(".//value")
            if value_elem is not None and value_elem.text:
                value = int(value_elem.text.strip())

            # Shares or principal amount
            shares = 0
            shares_elem = entry.find(".//shrsOrPrnAmt/sshPrnamt")
            if shares_elem is not None and shares_elem.text:
                shares = int(shares_elem.text.strip())

            # Share type (SH = shares, PRN = principal)
            share_type = ""
            type_elem = entry.find(".//shrsOrPrnAmt/sshPrnamtType")
            if type_elem is not None and type_elem.text:
                share_type = type_elem.text.strip()

            # Put/Call indicator
            put_call = None
            pc_elem = entry.find(".//putCall")
            if pc_elem is not None and pc_elem.text:
                put_call = pc_elem.text.strip()

            # Investment discretion
            discretion = "SOLE"
            disc_elem = entry.find(".//investmentDiscretion")
            if disc_elem is not None and disc_elem.text:
                discretion = disc_elem.text.strip()

            # Voting authority
            voting_sole = 0
            voting_shared = 0
            voting_none = 0

            vote_sole_elem = entry.find(".//votingAuthority/Sole")
            if vote_sole_elem is not None and vote_sole_elem.text:
                voting_sole = int(vote_sole_elem.text.strip())

            vote_shared_elem = entry.find(".//votingAuthority/Shared")
            if vote_shared_elem is not None and vote_shared_elem.text:
                voting_shared = int(vote_shared_elem.text.strip())

            vote_none_elem = entry.find(".//votingAuthority/None")
            if vote_none_elem is not None and vote_none_elem.text:
                voting_none = int(vote_none_elem.text.strip())

            # Determine report date from filing (usually quarter end)
            # 13F filings are due 45 days after quarter end
            report_date = self._estimate_report_date(filing.filing_date)

            return InstitutionalHolding(
                filing=filing,
                institution_cik=filing.cik,
                institution_name=filing.company_name,
                company_name=company_name,
                cusip=cusip,
                shares=shares,
                value=value,
                put_call=put_call,
                investment_discretion=discretion,
                voting_authority_sole=voting_sole,
                voting_authority_shared=voting_shared,
                voting_authority_none=voting_none,
            )

        except Exception as e:
            logger.error(f"Error parsing 13F holding entry: {e}")
            return None

    def _estimate_report_date(self, filing_date: date) -> date:
        """
        Estimate the report period end date from the filing date.

        13F filings are due within 45 days of quarter end.
        """
        # Work backwards from filing date to find likely quarter end
        month = filing_date.month
        year = filing_date.year

        # Q1 ends March 31, filed by May 15
        # Q2 ends June 30, filed by Aug 14
        # Q3 ends Sept 30, filed by Nov 14
        # Q4 ends Dec 31, filed by Feb 14

        if month <= 2 or (month == 3 and filing_date.day <= 15):
            # Likely Q4 of previous year
            return date(year - 1, 12, 31)
        elif month <= 5 or (month == 6 and filing_date.day <= 15):
            # Likely Q1
            return date(year, 3, 31)
        elif month <= 8 or (month == 9 and filing_date.day <= 15):
            # Likely Q2
            return date(year, 6, 30)
        elif month <= 11 or (month == 12 and filing_date.day <= 15):
            # Likely Q3
            return date(year, 9, 30)
        else:
            # Likely Q4
            return date(year, 12, 31)

    async def get_holdings_summary(
        self,
        filing: Filing
    ) -> dict[str, Any]:
        """Get a summary of the 13F filing."""
        holdings = await self.parse(filing)

        if not holdings:
            return {
                "total_positions": 0,
                "total_value": 0,
                "top_holdings": [],
            }

        total_value = sum(h.value for h in holdings)

        # Sort by value and get top 10
        sorted_holdings = sorted(holdings, key=lambda h: h.value, reverse=True)
        top_holdings = [
            {
                "company": h.company_name,
                "cusip": h.cusip,
                "value": h.value * 1000,  # Convert from thousands
                "shares": h.shares,
                "pct_of_portfolio": (h.value / total_value * 100) if total_value > 0 else 0,
            }
            for h in sorted_holdings[:10]
        ]

        return {
            "total_positions": len(holdings),
            "total_value": total_value * 1000,  # Convert from thousands
            "top_holdings": top_holdings,
        }

    def calculate_position_changes(
        self,
        current_holdings: list[InstitutionalHolding],
        previous_holdings: list[InstitutionalHolding]
    ) -> dict[str, Any]:
        """
        Calculate changes between two quarters of holdings.

        Returns new positions, exits, increases, and decreases.
        """
        # Build lookup by CUSIP
        prev_by_cusip = {h.cusip: h for h in previous_holdings}
        curr_by_cusip = {h.cusip: h for h in current_holdings}

        new_positions = []
        exits = []
        increases = []
        decreases = []

        # Check current holdings
        for cusip, curr in curr_by_cusip.items():
            if cusip not in prev_by_cusip:
                # New position
                new_positions.append({
                    "company": curr.company_name,
                    "cusip": cusip,
                    "shares": curr.shares,
                    "value": curr.value * 1000,
                })
            else:
                # Existing position - check for changes
                prev = prev_by_cusip[cusip]
                change_shares = curr.shares - prev.shares
                change_pct = (change_shares / prev.shares * 100) if prev.shares > 0 else 0

                if change_shares > 0:
                    increases.append({
                        "company": curr.company_name,
                        "cusip": cusip,
                        "shares": curr.shares,
                        "change_shares": change_shares,
                        "change_pct": change_pct,
                        "value": curr.value * 1000,
                    })
                elif change_shares < 0:
                    decreases.append({
                        "company": curr.company_name,
                        "cusip": cusip,
                        "shares": curr.shares,
                        "change_shares": change_shares,
                        "change_pct": change_pct,
                        "value": curr.value * 1000,
                    })

        # Check for exits (in previous but not current)
        for cusip, prev in prev_by_cusip.items():
            if cusip not in curr_by_cusip:
                exits.append({
                    "company": prev.company_name,
                    "cusip": cusip,
                    "previous_shares": prev.shares,
                    "previous_value": prev.value * 1000,
                })

        return {
            "new_positions": sorted(new_positions, key=lambda x: x["value"], reverse=True),
            "exits": sorted(exits, key=lambda x: x["previous_value"], reverse=True),
            "increases": sorted(increases, key=lambda x: x["change_pct"], reverse=True),
            "decreases": sorted(decreases, key=lambda x: x["change_pct"]),
        }
