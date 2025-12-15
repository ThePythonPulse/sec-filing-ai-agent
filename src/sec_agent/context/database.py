"""Database models and management for SEC Filing Research Agent."""

import logging
from datetime import datetime, date
from typing import Any

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Date, DateTime, Text, JSON,
    ForeignKey, Index, create_engine, event
)
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, relationship

from ..config import get_config


logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


# =============================================================================
# Database Models
# =============================================================================

class CompanyModel(Base):
    """Company master data."""
    __tablename__ = "companies"

    cik = Column(String(10), primary_key=True)
    ticker = Column(String(20), index=True)
    name = Column(String(500))
    sic_code = Column(String(10))
    sector = Column(String(200))
    market_cap_category = Column(String(20))  # small/mid/large
    exchange = Column(String(50))
    first_filing_date = Column(Date)
    last_updated = Column(DateTime, default=datetime.utcnow)

    # Relationships
    filings = relationship("FilingModel", back_populates="company")
    insider_transactions = relationship("InsiderTransactionModel", back_populates="company")


class InsiderModel(Base):
    """Insider information."""
    __tablename__ = "insiders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cik = Column(String(10), index=True)
    name = Column(String(200))
    title = Column(String(200))
    is_officer = Column(Boolean, default=False)
    is_director = Column(Boolean, default=False)
    is_ten_percent_owner = Column(Boolean, default=False)

    # Relationships
    transactions = relationship("InsiderTransactionModel", back_populates="insider")

    __table_args__ = (
        Index("ix_insider_cik_name", "cik", "name"),
    )


class FilingModel(Base):
    """Filing log and metadata."""
    __tablename__ = "filings"

    accession_number = Column(String(25), primary_key=True)
    cik = Column(String(10), ForeignKey("companies.cik"), index=True)
    form_type = Column(String(20), index=True)
    filing_date = Column(Date, index=True)
    accepted_datetime = Column(DateTime)
    file_url = Column(String(500))

    # Processing metadata
    category = Column(String(50))
    priority_score = Column(Integer, default=0)
    processed_at = Column(DateTime)
    alert_sent = Column(Boolean, default=False)
    summary = Column(Text)

    # Relationships
    company = relationship("CompanyModel", back_populates="filings")

    __table_args__ = (
        Index("ix_filing_date_form", "filing_date", "form_type"),
    )


class InsiderTransactionModel(Base):
    """Insider trading transactions from Form 4."""
    __tablename__ = "insider_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    accession_number = Column(String(25), index=True)
    company_cik = Column(String(10), ForeignKey("companies.cik"), index=True)
    insider_id = Column(Integer, ForeignKey("insiders.id"), index=True)

    filing_date = Column(Date, index=True)
    transaction_date = Column(Date)
    transaction_type = Column(String(5))  # P, S, A, M, G
    shares = Column(Integer)
    price_per_share = Column(Float)
    total_value = Column(Float)
    shares_owned_after = Column(Integer)

    is_derivative = Column(Boolean, default=False)
    underlying_security = Column(String(200))

    # Relationships
    company = relationship("CompanyModel", back_populates="insider_transactions")
    insider = relationship("InsiderModel", back_populates="transactions")

    __table_args__ = (
        Index("ix_trans_company_date", "company_cik", "transaction_date"),
    )


class InstitutionalHoldingModel(Base):
    """Institutional holdings from 13F."""
    __tablename__ = "institutional_holdings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    institution_cik = Column(String(10), index=True)
    institution_name = Column(String(500))

    company_cik = Column(String(10), index=True)
    company_name = Column(String(500))
    cusip = Column(String(9), index=True)

    report_date = Column(Date, index=True)  # Quarter end date
    filing_date = Column(Date)

    shares = Column(Integer)
    value = Column(Integer)  # In thousands

    # Change tracking
    previous_shares = Column(Integer)
    change_shares = Column(Integer)
    change_percent = Column(Float)
    is_new_position = Column(Boolean, default=False)
    is_exit = Column(Boolean, default=False)

    # Position details
    put_call = Column(String(10))
    investment_discretion = Column(String(20))

    __table_args__ = (
        Index("ix_holding_inst_date", "institution_cik", "report_date"),
        Index("ix_holding_company_date", "company_cik", "report_date"),
    )


class IPOTrackerModel(Base):
    """IPO registration tracking."""
    __tablename__ = "ipo_tracker"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company_cik = Column(String(10), index=True)
    company_name = Column(String(500))

    initial_s1_date = Column(Date)
    latest_amendment_date = Column(Date)
    amendment_count = Column(Integer, default=0)

    proposed_amount = Column(Float)
    share_price_low = Column(Float)
    share_price_high = Column(Float)
    shares_offered = Column(Integer)

    status = Column(String(20))  # filed, amended, effective, withdrawn
    sector = Column(String(200))
    lead_underwriters = Column(JSON)

    business_summary = Column(Text)


class MaterialEventModel(Base):
    """Material events from 8-K."""
    __tablename__ = "material_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    accession_number = Column(String(25), index=True)
    company_cik = Column(String(10), index=True)
    company_name = Column(String(500))

    filing_date = Column(Date, index=True)
    event_items = Column(JSON)  # List of item codes
    summary = Column(Text)
    sentiment_score = Column(Float)
    priority_score = Column(Integer)

    key_entities = Column(JSON)  # Extracted entities

    __table_args__ = (
        Index("ix_event_company_date", "company_cik", "filing_date"),
    )


class LargeStakeholderModel(Base):
    """Large stakeholders from 13D/13G."""
    __tablename__ = "large_stakeholders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    accession_number = Column(String(25), index=True)

    filer_cik = Column(String(10), index=True)
    filer_name = Column(String(500))

    company_cik = Column(String(10), index=True)
    company_name = Column(String(500))
    cusip = Column(String(9))

    filing_date = Column(Date, index=True)
    form_type = Column(String(20))  # SC 13D, SC 13G

    percent_owned = Column(Float)
    shares_owned = Column(Integer)

    is_activist = Column(Boolean, default=False)
    purpose = Column(Text)

    previous_percent = Column(Float)
    percent_change = Column(Float)

    __table_args__ = (
        Index("ix_stake_filer_company", "filer_cik", "company_cik"),
    )


class TrackedInstitutionModel(Base):
    """Tracked notable institutions."""
    __tablename__ = "tracked_institutions"

    cik = Column(String(10), primary_key=True)
    name = Column(String(500))
    institution_type = Column(String(50))  # quant, value, growth, activist, etc.
    is_activist = Column(Boolean, default=False)
    notes = Column(Text)


class AlertLogModel(Base):
    """Log of sent alerts."""
    __tablename__ = "alert_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    priority = Column(String(20))
    priority_score = Column(Integer)
    category = Column(String(50))

    headline = Column(String(500))
    company_name = Column(String(500))
    ticker = Column(String(20))

    accession_number = Column(String(25))
    summary = Column(Text)
    details = Column(JSON)


# =============================================================================
# Database Management
# =============================================================================

class Database:
    """Async database manager."""

    def __init__(self, database_url: str | None = None):
        """Initialize the database."""
        config = get_config()
        self.database_url = database_url or config.database_url

        # Create async engine
        self.engine = create_async_engine(
            self.database_url,
            echo=False,
            future=True,
        )

        # Session factory
        self.async_session = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def init_db(self):
        """Initialize database tables."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database initialized")

    async def drop_db(self):
        """Drop all database tables."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        logger.info("Database dropped")

    async def get_session(self) -> AsyncSession:
        """Get a new database session."""
        return self.async_session()

    async def close(self):
        """Close the database connection."""
        await self.engine.dispose()

    # -------------------------------------------------------------------------
    # Company Operations
    # -------------------------------------------------------------------------

    async def upsert_company(self, session: AsyncSession, **kwargs) -> CompanyModel:
        """Insert or update a company."""
        from sqlalchemy import select

        cik = kwargs.get("cik")
        stmt = select(CompanyModel).where(CompanyModel.cik == cik)
        result = await session.execute(stmt)
        company = result.scalar_one_or_none()

        if company:
            for key, value in kwargs.items():
                if value is not None:
                    setattr(company, key, value)
            company.last_updated = datetime.utcnow()
        else:
            company = CompanyModel(**kwargs)
            session.add(company)

        return company

    async def get_company(self, session: AsyncSession, cik: str) -> CompanyModel | None:
        """Get a company by CIK."""
        from sqlalchemy import select

        stmt = select(CompanyModel).where(CompanyModel.cik == cik)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    # -------------------------------------------------------------------------
    # Filing Operations
    # -------------------------------------------------------------------------

    async def save_filing(self, session: AsyncSession, **kwargs) -> FilingModel:
        """Save a filing record."""
        filing = FilingModel(**kwargs)
        session.add(filing)
        return filing

    async def get_filing(self, session: AsyncSession, accession_number: str) -> FilingModel | None:
        """Get a filing by accession number."""
        from sqlalchemy import select

        stmt = select(FilingModel).where(FilingModel.accession_number == accession_number)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    async def filing_exists(self, session: AsyncSession, accession_number: str) -> bool:
        """Check if a filing has been processed."""
        from sqlalchemy import select, func

        stmt = select(func.count()).where(FilingModel.accession_number == accession_number)
        result = await session.execute(stmt)
        return result.scalar() > 0

    # -------------------------------------------------------------------------
    # Insider Transaction Operations
    # -------------------------------------------------------------------------

    async def save_insider_transaction(
        self,
        session: AsyncSession,
        **kwargs
    ) -> InsiderTransactionModel:
        """Save an insider transaction."""
        transaction = InsiderTransactionModel(**kwargs)
        session.add(transaction)
        return transaction

    async def get_insider_history(
        self,
        session: AsyncSession,
        company_cik: str,
        days: int = 365
    ) -> list[InsiderTransactionModel]:
        """Get insider transaction history for a company."""
        from sqlalchemy import select
        from datetime import timedelta

        cutoff = date.today() - timedelta(days=days)
        stmt = (
            select(InsiderTransactionModel)
            .where(InsiderTransactionModel.company_cik == company_cik)
            .where(InsiderTransactionModel.transaction_date >= cutoff)
            .order_by(InsiderTransactionModel.transaction_date.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def get_recent_insider_buys(
        self,
        session: AsyncSession,
        company_cik: str,
        days: int = 7
    ) -> list[InsiderTransactionModel]:
        """Get recent insider purchases for cluster detection."""
        from sqlalchemy import select
        from datetime import timedelta

        cutoff = date.today() - timedelta(days=days)
        stmt = (
            select(InsiderTransactionModel)
            .where(InsiderTransactionModel.company_cik == company_cik)
            .where(InsiderTransactionModel.transaction_date >= cutoff)
            .where(InsiderTransactionModel.transaction_type == "P")
            .order_by(InsiderTransactionModel.transaction_date.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    # -------------------------------------------------------------------------
    # Institutional Holdings Operations
    # -------------------------------------------------------------------------

    async def save_institutional_holding(
        self,
        session: AsyncSession,
        **kwargs
    ) -> InstitutionalHoldingModel:
        """Save an institutional holding."""
        holding = InstitutionalHoldingModel(**kwargs)
        session.add(holding)
        return holding

    async def get_previous_holding(
        self,
        session: AsyncSession,
        institution_cik: str,
        company_cik: str,
        current_report_date: date
    ) -> InstitutionalHoldingModel | None:
        """Get the previous quarter's holding for comparison."""
        from sqlalchemy import select

        stmt = (
            select(InstitutionalHoldingModel)
            .where(InstitutionalHoldingModel.institution_cik == institution_cik)
            .where(InstitutionalHoldingModel.company_cik == company_cik)
            .where(InstitutionalHoldingModel.report_date < current_report_date)
            .order_by(InstitutionalHoldingModel.report_date.desc())
            .limit(1)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    # -------------------------------------------------------------------------
    # Large Stakeholder Operations
    # -------------------------------------------------------------------------

    async def save_large_stakeholder(
        self,
        session: AsyncSession,
        **kwargs
    ) -> LargeStakeholderModel:
        """Save a large stakeholder filing."""
        stakeholder = LargeStakeholderModel(**kwargs)
        session.add(stakeholder)
        return stakeholder

    async def get_previous_stake(
        self,
        session: AsyncSession,
        filer_cik: str,
        company_cik: str
    ) -> LargeStakeholderModel | None:
        """Get the previous stake for comparison."""
        from sqlalchemy import select

        stmt = (
            select(LargeStakeholderModel)
            .where(LargeStakeholderModel.filer_cik == filer_cik)
            .where(LargeStakeholderModel.company_cik == company_cik)
            .order_by(LargeStakeholderModel.filing_date.desc())
            .limit(1)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    # -------------------------------------------------------------------------
    # IPO Tracker Operations
    # -------------------------------------------------------------------------

    async def save_ipo_tracker(
        self,
        session: AsyncSession,
        **kwargs
    ) -> IPOTrackerModel:
        """Save or update IPO tracker."""
        from sqlalchemy import select

        company_cik = kwargs.get("company_cik")
        stmt = select(IPOTrackerModel).where(IPOTrackerModel.company_cik == company_cik)
        result = await session.execute(stmt)
        ipo = result.scalar_one_or_none()

        if ipo:
            for key, value in kwargs.items():
                if value is not None:
                    setattr(ipo, key, value)
        else:
            ipo = IPOTrackerModel(**kwargs)
            session.add(ipo)

        return ipo

    # -------------------------------------------------------------------------
    # Material Events Operations
    # -------------------------------------------------------------------------

    async def save_material_event(
        self,
        session: AsyncSession,
        **kwargs
    ) -> MaterialEventModel:
        """Save a material event."""
        event = MaterialEventModel(**kwargs)
        session.add(event)
        return event

    # -------------------------------------------------------------------------
    # Alert Log Operations
    # -------------------------------------------------------------------------

    async def save_alert(self, session: AsyncSession, **kwargs) -> AlertLogModel:
        """Save an alert to the log."""
        alert = AlertLogModel(**kwargs)
        session.add(alert)
        return alert

    # -------------------------------------------------------------------------
    # Tracked Institutions Operations
    # -------------------------------------------------------------------------

    async def load_tracked_institutions(self, session: AsyncSession):
        """Load tracked institutions from config into database."""
        config = get_config()

        for inst in config.tracked_institutions:
            existing = await session.get(TrackedInstitutionModel, inst.cik)
            if not existing:
                model = TrackedInstitutionModel(
                    cik=inst.cik,
                    name=inst.name,
                    institution_type=inst.type,
                    is_activist=False,
                )
                session.add(model)

        for act in config.tracked_activists:
            existing = await session.get(TrackedInstitutionModel, act.cik)
            if not existing:
                model = TrackedInstitutionModel(
                    cik=act.cik,
                    name=act.name,
                    institution_type="activist",
                    is_activist=True,
                )
                session.add(model)

        await session.commit()

    async def is_tracked_institution(
        self,
        session: AsyncSession,
        cik: str
    ) -> tuple[bool, bool]:
        """Check if an institution is tracked and if it's an activist."""
        inst = await session.get(TrackedInstitutionModel, cik)
        if inst:
            return True, inst.is_activist
        return False, False


# Global database instance
_db: Database | None = None


def get_database() -> Database:
    """Get the global database instance."""
    global _db
    if _db is None:
        _db = Database()
    return _db


async def init_database():
    """Initialize the database."""
    db = get_database()
    await db.init_db()

    # Load tracked institutions
    async with db.async_session() as session:
        await db.load_tracked_institutions(session)

    return db
