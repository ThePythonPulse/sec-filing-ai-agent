"""Parser for SEC Form 4 (Insider Trading) filings."""

import logging
import re
from datetime import datetime, date
from typing import Any
from xml.etree import ElementTree as ET

from ...models import Filing, InsiderTransaction, TransactionType
from ...ingestion.edgar_client import SECEdgarClient


logger = logging.getLogger(__name__)


class Form4Parser:
    """Parse Form 4 (Statement of Changes in Beneficial Ownership) filings."""

    # XML namespaces used in Form 4
    NAMESPACES = {
        "": "http://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000000000&type=4&dateb=&owner=include&count=40",
    }

    def __init__(self, edgar_client: SECEdgarClient | None = None):
        """Initialize the parser."""
        self.edgar_client = edgar_client or SECEdgarClient()

    async def parse(self, filing: Filing) -> list[InsiderTransaction]:
        """
        Parse a Form 4 filing and extract insider transactions.

        Args:
            filing: The Filing object with metadata

        Returns:
            List of InsiderTransaction objects
        """
        transactions = []

        try:
            # Get the filing index to find the XML file
            index_data = await self.edgar_client.get_filing_index(
                filing.cik,
                filing.accession_number
            )

            # Find the primary XML document
            xml_doc = None
            directory = index_data.get("directory", {})
            items = directory.get("item", [])

            for item in items:
                name = item.get("name", "")
                if name.endswith(".xml") and "primary_doc" not in name.lower():
                    xml_doc = name
                    break

            if not xml_doc:
                # Try common naming patterns
                for item in items:
                    name = item.get("name", "")
                    if name.endswith(".xml"):
                        xml_doc = name
                        break

            if not xml_doc:
                logger.warning(f"No XML document found for Form 4 {filing.accession_number}")
                return transactions

            # Fetch the XML content
            xml_content = await self.edgar_client.get_filing_document(
                filing.cik,
                filing.accession_number,
                xml_doc
            )

            if not xml_content:
                logger.warning(f"Could not fetch XML for {filing.accession_number}")
                return transactions

            # Parse the XML
            transactions = self._parse_xml(xml_content, filing)

        except Exception as e:
            logger.error(f"Error parsing Form 4 {filing.accession_number}: {e}")

        return transactions

    def _parse_xml(self, xml_content: str, filing: Filing) -> list[InsiderTransaction]:
        """Parse the Form 4 XML content."""
        transactions = []

        try:
            # Remove XML declaration and namespace issues
            xml_content = re.sub(r'<\?xml[^?]*\?>', '', xml_content)
            xml_content = re.sub(r'xmlns="[^"]*"', '', xml_content)

            root = ET.fromstring(xml_content)

            # Extract reporting owner info
            owner_info = self._extract_owner_info(root)

            # Extract issuer (company) info
            issuer_info = self._extract_issuer_info(root)

            # Parse non-derivative transactions
            non_derivative_table = root.find(".//nonDerivativeTable")
            if non_derivative_table is not None:
                for trans in non_derivative_table.findall(".//nonDerivativeTransaction"):
                    transaction = self._parse_non_derivative_transaction(
                        trans, filing, owner_info, issuer_info
                    )
                    if transaction:
                        transactions.append(transaction)

            # Parse derivative transactions
            derivative_table = root.find(".//derivativeTable")
            if derivative_table is not None:
                for trans in derivative_table.findall(".//derivativeTransaction"):
                    transaction = self._parse_derivative_transaction(
                        trans, filing, owner_info, issuer_info
                    )
                    if transaction:
                        transactions.append(transaction)

        except ET.ParseError as e:
            logger.error(f"XML parse error for {filing.accession_number}: {e}")
        except Exception as e:
            logger.error(f"Error parsing Form 4 XML: {e}")

        return transactions

    def _extract_owner_info(self, root: ET.Element) -> dict[str, Any]:
        """Extract reporting owner information."""
        owner_info = {
            "cik": "",
            "name": "",
            "is_officer": False,
            "is_director": False,
            "is_ten_percent_owner": False,
            "title": "",
        }

        owner = root.find(".//reportingOwner")
        if owner is not None:
            # Owner ID
            owner_id = owner.find(".//reportingOwnerId")
            if owner_id is not None:
                cik_elem = owner_id.find("rptOwnerCik")
                if cik_elem is not None and cik_elem.text:
                    owner_info["cik"] = cik_elem.text.strip()

                name_elem = owner_id.find("rptOwnerName")
                if name_elem is not None and name_elem.text:
                    owner_info["name"] = name_elem.text.strip()

            # Owner relationship
            relationship = owner.find(".//reportingOwnerRelationship")
            if relationship is not None:
                is_officer = relationship.find("isOfficer")
                if is_officer is not None and is_officer.text:
                    owner_info["is_officer"] = is_officer.text.strip() == "1"

                is_director = relationship.find("isDirector")
                if is_director is not None and is_director.text:
                    owner_info["is_director"] = is_director.text.strip() == "1"

                is_ten = relationship.find("isTenPercentOwner")
                if is_ten is not None and is_ten.text:
                    owner_info["is_ten_percent_owner"] = is_ten.text.strip() == "1"

                title_elem = relationship.find("officerTitle")
                if title_elem is not None and title_elem.text:
                    owner_info["title"] = title_elem.text.strip()

        return owner_info

    def _extract_issuer_info(self, root: ET.Element) -> dict[str, Any]:
        """Extract issuer (company) information."""
        issuer_info = {
            "cik": "",
            "name": "",
            "ticker": "",
        }

        issuer = root.find(".//issuer")
        if issuer is not None:
            cik_elem = issuer.find("issuerCik")
            if cik_elem is not None and cik_elem.text:
                issuer_info["cik"] = cik_elem.text.strip()

            name_elem = issuer.find("issuerName")
            if name_elem is not None and name_elem.text:
                issuer_info["name"] = name_elem.text.strip()

            ticker_elem = issuer.find("issuerTradingSymbol")
            if ticker_elem is not None and ticker_elem.text:
                issuer_info["ticker"] = ticker_elem.text.strip()

        return issuer_info

    def _parse_non_derivative_transaction(
        self,
        trans: ET.Element,
        filing: Filing,
        owner_info: dict,
        issuer_info: dict
    ) -> InsiderTransaction | None:
        """Parse a non-derivative transaction."""
        try:
            # Transaction date
            trans_date = None
            date_elem = trans.find(".//transactionDate/value")
            if date_elem is not None and date_elem.text:
                trans_date = datetime.strptime(date_elem.text.strip(), "%Y-%m-%d").date()

            # Transaction coding (A=Award, P=Purchase, S=Sale, etc.)
            trans_code = ""
            code_elem = trans.find(".//transactionCoding/transactionCode")
            if code_elem is not None and code_elem.text:
                trans_code = code_elem.text.strip()

            # Transaction amounts
            shares = 0
            shares_elem = trans.find(".//transactionAmounts/transactionShares/value")
            if shares_elem is not None and shares_elem.text:
                shares = int(float(shares_elem.text.strip()))

            price = 0.0
            price_elem = trans.find(".//transactionAmounts/transactionPricePerShare/value")
            if price_elem is not None and price_elem.text:
                try:
                    price = float(price_elem.text.strip())
                except ValueError:
                    price = 0.0

            # Acquired or disposed
            acq_disp = ""
            acq_elem = trans.find(".//transactionAmounts/transactionAcquiredDisposedCode/value")
            if acq_elem is not None and acq_elem.text:
                acq_disp = acq_elem.text.strip()

            # Post-transaction holdings
            shares_after = 0
            holdings_elem = trans.find(".//postTransactionAmounts/sharesOwnedFollowingTransaction/value")
            if holdings_elem is not None and holdings_elem.text:
                shares_after = int(float(holdings_elem.text.strip()))

            # Determine transaction type
            trans_type = self._map_transaction_code(trans_code, acq_disp)

            # Calculate total value
            total_value = shares * price

            return InsiderTransaction(
                filing=filing,
                insider_cik=owner_info["cik"],
                insider_name=owner_info["name"],
                insider_title=owner_info["title"],
                is_officer=owner_info["is_officer"],
                is_director=owner_info["is_director"],
                is_ten_percent_owner=owner_info["is_ten_percent_owner"],
                transaction_date=trans_date,
                transaction_type=trans_type,
                shares=shares,
                price_per_share=price,
                total_value=total_value,
                shares_owned_after=shares_after,
                is_derivative=False,
            )

        except Exception as e:
            logger.error(f"Error parsing non-derivative transaction: {e}")
            return None

    def _parse_derivative_transaction(
        self,
        trans: ET.Element,
        filing: Filing,
        owner_info: dict,
        issuer_info: dict
    ) -> InsiderTransaction | None:
        """Parse a derivative transaction (options, warrants, etc.)."""
        try:
            # Transaction date
            trans_date = None
            date_elem = trans.find(".//transactionDate/value")
            if date_elem is not None and date_elem.text:
                trans_date = datetime.strptime(date_elem.text.strip(), "%Y-%m-%d").date()

            # Transaction code
            trans_code = ""
            code_elem = trans.find(".//transactionCoding/transactionCode")
            if code_elem is not None and code_elem.text:
                trans_code = code_elem.text.strip()

            # Derivative security title
            security_title = ""
            title_elem = trans.find(".//securityTitle/value")
            if title_elem is not None and title_elem.text:
                security_title = title_elem.text.strip()

            # Number of derivative securities
            shares = 0
            shares_elem = trans.find(".//transactionAmounts/transactionShares/value")
            if shares_elem is not None and shares_elem.text:
                shares = int(float(shares_elem.text.strip()))

            # Conversion/exercise price
            conv_price = None
            conv_elem = trans.find(".//conversionOrExercisePrice/value")
            if conv_elem is not None and conv_elem.text:
                try:
                    conv_price = float(conv_elem.text.strip())
                except ValueError:
                    conv_price = None

            # Acquired or disposed
            acq_disp = ""
            acq_elem = trans.find(".//transactionAmounts/transactionAcquiredDisposedCode/value")
            if acq_elem is not None and acq_elem.text:
                acq_disp = acq_elem.text.strip()

            # Underlying shares
            underlying_shares = 0
            under_elem = trans.find(".//underlyingSecurity/underlyingSecurityShares/value")
            if under_elem is not None and under_elem.text:
                underlying_shares = int(float(under_elem.text.strip()))

            trans_type = self._map_transaction_code(trans_code, acq_disp)

            return InsiderTransaction(
                filing=filing,
                insider_cik=owner_info["cik"],
                insider_name=owner_info["name"],
                insider_title=owner_info["title"],
                is_officer=owner_info["is_officer"],
                is_director=owner_info["is_director"],
                is_ten_percent_owner=owner_info["is_ten_percent_owner"],
                transaction_date=trans_date,
                transaction_type=trans_type,
                shares=underlying_shares if underlying_shares > 0 else shares,
                price_per_share=conv_price or 0.0,
                total_value=0.0,  # Derivative value is complex
                shares_owned_after=0,
                is_derivative=True,
                underlying_security=security_title,
                conversion_price=conv_price,
            )

        except Exception as e:
            logger.error(f"Error parsing derivative transaction: {e}")
            return None

    def _map_transaction_code(self, code: str, acq_disp: str) -> TransactionType:
        """Map SEC transaction codes to TransactionType enum."""
        code = code.upper()

        # Direct mappings
        if code == "P":
            return TransactionType.PURCHASE
        if code == "S":
            return TransactionType.SALE
        if code == "A":
            return TransactionType.AWARD
        if code == "M":
            return TransactionType.EXERCISE
        if code == "G" or code == "J":
            return TransactionType.GIFT

        # Use acquired/disposed as fallback
        if acq_disp == "A":
            return TransactionType.PURCHASE
        if acq_disp == "D":
            return TransactionType.SALE

        return TransactionType.OTHER

    def is_purchase(self, transaction: InsiderTransaction) -> bool:
        """Check if a transaction is a purchase."""
        return transaction.transaction_type == TransactionType.PURCHASE

    def is_sale(self, transaction: InsiderTransaction) -> bool:
        """Check if a transaction is a sale."""
        return transaction.transaction_type == TransactionType.SALE

    def is_significant_purchase(
        self,
        transaction: InsiderTransaction,
        min_value: float = 100000
    ) -> bool:
        """Check if a purchase is significant (above threshold)."""
        return (
            self.is_purchase(transaction) and
            transaction.total_value >= min_value
        )

    def is_officer_or_director(self, transaction: InsiderTransaction) -> bool:
        """Check if the insider is an officer or director."""
        return transaction.is_officer or transaction.is_director
