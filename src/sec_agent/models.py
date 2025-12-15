"""Data models for SEC Filing Research Agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, date
from enum import Enum
from typing import Any, Optional, List, Dict


class FilingCategory(Enum):
    """Categories of SEC filings."""
    INSIDER_TRADING = "insider_trading"
    INSTITUTIONAL = "institutional"
    ACTIVIST = "activist"
    IPO = "ipo"
    MATERIAL_EVENT = "material_event"
    OFFERING = "offering"
    OTHER = "other"


class Priority(Enum):
    """Priority levels for alerts."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    MONITOR = "monitor"


class TransactionType(Enum):
    """Insider transaction types."""
    PURCHASE = "P"
    SALE = "S"
    AWARD = "A"
    EXERCISE = "M"
    GIFT = "G"
    OTHER = "O"


@dataclass
class Company:
    """Company information."""
    cik: str
    name: str
    ticker: str | None = None
    sic_code: str | None = None
    sector: str | None = None
    market_cap_category: str | None = None  # small/mid/large
    exchange: str | None = None


@dataclass
class Filing:
    """Base SEC filing information."""
    accession_number: str
    cik: str
    company_name: str
    form_type: str
    filing_date: date
    accepted_datetime: datetime | None = None
    file_url: str | None = None

    # Parsed data
    category: FilingCategory = FilingCategory.OTHER
    priority: Priority = Priority.LOW
    priority_score: int = 0
    summary: str = ""

    # Raw data
    raw_data: dict = field(default_factory=dict)


@dataclass
class InsiderTransaction:
    """Insider trading transaction from Form 4."""
    filing: Filing
    insider_cik: str
    insider_name: str
    insider_title: str
    is_officer: bool = False
    is_director: bool = False
    is_ten_percent_owner: bool = False

    transaction_date: date | None = None
    transaction_type: TransactionType = TransactionType.OTHER
    shares: int = 0
    price_per_share: float = 0.0
    total_value: float = 0.0
    shares_owned_after: int = 0

    # For derivative transactions
    is_derivative: bool = False
    underlying_security: str | None = None
    conversion_price: float | None = None


@dataclass
class InstitutionalHolding:
    """Institutional holding from 13F."""
    filing: Filing
    institution_cik: str
    institution_name: str

    # Holding details
    company_cik: str | None = None
    company_name: str = ""
    cusip: str = ""
    shares: int = 0
    value: int = 0  # in thousands

    # Change from previous quarter
    previous_shares: int | None = None
    change_shares: int | None = None
    change_percent: float | None = None
    is_new_position: bool = False
    is_exit: bool = False

    # Position type
    put_call: str | None = None  # PUT, CALL, or None for shares
    investment_discretion: str = "SOLE"
    voting_authority_sole: int = 0
    voting_authority_shared: int = 0
    voting_authority_none: int = 0


@dataclass
class MaterialEvent:
    """Material event from 8-K."""
    filing: Filing

    # Event items
    items: list[str] = field(default_factory=list)
    item_descriptions: dict[str, str] = field(default_factory=dict)

    # Extracted data
    event_summary: str = ""
    key_entities: list[str] = field(default_factory=list)  # Partners, acquirers, etc.
    financial_impact: str | None = None

    # 8-K item codes reference
    ITEM_CODES: dict = field(default_factory=lambda: {
        "1.01": "Entry into Material Agreement",
        "1.02": "Termination of Material Agreement",
        "1.03": "Bankruptcy or Receivership",
        "1.04": "Mine Safety",
        "1.05": "Material Cybersecurity Incidents",
        "2.01": "Completion of Acquisition or Disposition",
        "2.02": "Results of Operations and Financial Condition",
        "2.03": "Creation of Direct Financial Obligation",
        "2.04": "Triggering Events",
        "2.05": "Costs Associated with Exit Activities",
        "2.06": "Material Impairments",
        "3.01": "Notice of Delisting",
        "3.02": "Unregistered Sales of Equity",
        "3.03": "Material Modification to Rights",
        "4.01": "Changes in Registrant's Certifying Accountant",
        "4.02": "Non-Reliance on Previously Issued Financial Statements",
        "5.01": "Changes in Control",
        "5.02": "Departure/Election of Directors or Officers",
        "5.03": "Amendments to Articles/Bylaws",
        "5.04": "Temporary Suspension of Trading",
        "5.05": "Amendments to Code of Ethics",
        "5.06": "Change in Shell Company Status",
        "5.07": "Submission of Matters to Shareholders",
        "5.08": "Shareholder Nominations",
        "6.01": "ABS Informational and Computational Material",
        "6.02": "Change of Servicer or Trustee",
        "6.03": "Change in Credit Enhancement",
        "6.04": "Failure to Make Distribution",
        "6.05": "Securities Act Updating Disclosure",
        "7.01": "Regulation FD Disclosure",
        "8.01": "Other Events",
        "9.01": "Financial Statements and Exhibits",
    })


@dataclass
class IPORegistration:
    """IPO registration from S-1/F-1."""
    filing: Filing

    # Offering details
    proposed_max_offering: float | None = None
    share_price_low: float | None = None
    share_price_high: float | None = None
    shares_offered: int | None = None

    # Company details
    business_description: str = ""
    industry: str = ""
    revenue: float | None = None
    net_income: float | None = None

    # Status tracking
    is_amendment: bool = False
    amendment_number: int = 0
    initial_filing_date: date | None = None

    # Parties
    lead_underwriters: list[str] = field(default_factory=list)
    legal_counsel: list[str] = field(default_factory=list)
    auditor: str = ""


@dataclass
class LargeStakeholder:
    """Large stakeholder from 13D/13G."""
    filing: Filing

    # Filer info
    filer_cik: str = ""
    filer_name: str = ""

    # Target company
    subject_company_cik: str = ""
    subject_company_name: str = ""
    subject_company_cusip: str = ""

    # Stake details
    percent_owned: float = 0.0
    shares_owned: int = 0

    # Intent (13D specific)
    form_type: str = ""  # SC 13D or SC 13G
    is_activist: bool = False  # True if 13D
    purpose: str = ""  # Intent statement from 13D Item 4

    # Change tracking
    previous_percent: float | None = None
    percent_change: float | None = None


@dataclass
class SecondaryOffering:
    """Secondary offering from S-3/424B."""
    filing: Filing

    # Offering details
    offering_type: str = ""  # shelf, at-the-market, follow-on
    amount: float | None = None
    shares_registered: int | None = None

    # Selling shareholders
    selling_shareholders: list[str] = field(default_factory=list)
    insider_selling: bool = False

    # Terms
    is_dilutive: bool = True


@dataclass
class DailyReport:
    """Daily intelligence report."""
    report_date: date
    generated_at: datetime

    # Summary stats
    total_filings: int = 0
    critical_count: int = 0
    high_count: int = 0

    # Categorized findings
    ipo_registrations: list[IPORegistration] = field(default_factory=list)
    insider_transactions: list[InsiderTransaction] = field(default_factory=list)
    institutional_changes: list[InstitutionalHolding] = field(default_factory=list)
    material_events: list[MaterialEvent] = field(default_factory=list)
    activist_activity: list[LargeStakeholder] = field(default_factory=list)
    offerings: list[SecondaryOffering] = field(default_factory=list)

    # Aggregated signals
    insider_cluster_buys: list[dict] = field(default_factory=list)
    institutional_consensus: list[dict] = field(default_factory=list)


@dataclass
class Alert:
    """Real-time alert."""
    timestamp: datetime
    priority: Priority
    priority_score: int
    category: FilingCategory

    headline: str
    company_name: str
    ticker: str | None

    summary: str
    details: dict = field(default_factory=dict)
    historical_context: str = ""

    filing: Filing | None = None
    sec_url: str = ""
