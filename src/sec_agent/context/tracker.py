"""Historical context tracking for SEC filings."""

import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_config, Config
from .database import (
    Database, get_database,
    InsiderTransactionModel, InstitutionalHoldingModel,
    LargeStakeholderModel, MaterialEventModel, CompanyModel,
    TrackedInstitutionModel,
)
from ..models import InsiderTransaction, InstitutionalHolding, LargeStakeholder


logger = logging.getLogger(__name__)


class HistoricalTracker:
    """Track historical context for SEC filings to enrich analysis."""

    def __init__(self, database: Database | None = None, config: Config | None = None):
        """Initialize the tracker."""
        self.db = database or get_database()
        self.config = config or get_config()

    async def get_insider_context(
        self,
        session: AsyncSession,
        company_cik: str,
        insider_cik: str
    ) -> dict[str, Any]:
        """
        Get historical context for an insider transaction.

        Returns context including:
        - last_purchase_date: When this insider last bought
        - last_purchase_days_ago: Days since last purchase
        - cluster_buy_count: Number of insiders buying recently
        - cluster_buy_value: Total value of recent insider buying
        - total_transactions: This insider's total transaction count
        """
        context = {
            "last_purchase_date": None,
            "last_purchase_days_ago": None,
            "cluster_buy_count": 0,
            "cluster_buy_value": 0.0,
            "total_transactions": 0,
            "is_10b5_1_plan": False,
        }

        try:
            # Get this insider's last purchase
            stmt = (
                select(InsiderTransactionModel)
                .where(InsiderTransactionModel.company_cik == company_cik)
                .where(InsiderTransactionModel.transaction_type == "P")
                .order_by(InsiderTransactionModel.transaction_date.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            last_purchase = result.scalar_one_or_none()

            if last_purchase and last_purchase.transaction_date:
                context["last_purchase_date"] = last_purchase.transaction_date
                days_ago = (date.today() - last_purchase.transaction_date).days
                context["last_purchase_days_ago"] = days_ago

            # Get cluster buying (all insiders in last 7 days)
            cutoff = date.today() - timedelta(days=7)
            stmt = (
                select(
                    func.count(func.distinct(InsiderTransactionModel.insider_id)).label("count"),
                    func.sum(InsiderTransactionModel.total_value).label("total_value"),
                )
                .where(InsiderTransactionModel.company_cik == company_cik)
                .where(InsiderTransactionModel.transaction_type == "P")
                .where(InsiderTransactionModel.transaction_date >= cutoff)
            )
            result = await session.execute(stmt)
            row = result.one_or_none()

            if row:
                context["cluster_buy_count"] = row.count or 0
                context["cluster_buy_value"] = float(row.total_value or 0)

            # Get total transaction count for this insider
            stmt = (
                select(func.count())
                .where(InsiderTransactionModel.company_cik == company_cik)
            )
            result = await session.execute(stmt)
            context["total_transactions"] = result.scalar() or 0

        except Exception as e:
            logger.error(f"Error getting insider context: {e}")

        return context

    async def get_institutional_context(
        self,
        session: AsyncSession,
        institution_cik: str,
        company_cik: str | None = None
    ) -> dict[str, Any]:
        """
        Get historical context for an institutional holding.

        Returns context including:
        - is_tracked_institution: Whether this is a notable fund
        - institution_type: Type of fund (quant, value, growth, etc.)
        - previous_position: Previous quarter's position
        - quarters_held: How many quarters they've held this position
        """
        context = {
            "is_tracked_institution": False,
            "institution_type": "",
            "is_activist": False,
            "previous_shares": None,
            "previous_value": None,
            "quarters_held": 0,
        }

        try:
            # Check if tracked institution
            tracked = await session.get(TrackedInstitutionModel, institution_cik)
            if tracked:
                context["is_tracked_institution"] = True
                context["institution_type"] = tracked.institution_type
                context["is_activist"] = tracked.is_activist

            # Get previous position if company_cik provided
            if company_cik:
                stmt = (
                    select(InstitutionalHoldingModel)
                    .where(InstitutionalHoldingModel.institution_cik == institution_cik)
                    .where(InstitutionalHoldingModel.company_cik == company_cik)
                    .order_by(InstitutionalHoldingModel.report_date.desc())
                    .limit(2)  # Current and previous
                )
                result = await session.execute(stmt)
                holdings = list(result.scalars().all())

                if len(holdings) >= 2:
                    previous = holdings[1]
                    context["previous_shares"] = previous.shares
                    context["previous_value"] = previous.value

                # Count quarters held
                stmt = (
                    select(func.count())
                    .where(InstitutionalHoldingModel.institution_cik == institution_cik)
                    .where(InstitutionalHoldingModel.company_cik == company_cik)
                )
                result = await session.execute(stmt)
                context["quarters_held"] = result.scalar() or 0

        except Exception as e:
            logger.error(f"Error getting institutional context: {e}")

        return context

    async def get_activist_context(
        self,
        session: AsyncSession,
        filer_cik: str,
        company_cik: str
    ) -> dict[str, Any]:
        """
        Get historical context for an activist/large stakeholder filing.

        Returns context including:
        - is_known_activist: Whether this is a tracked activist
        - previous_percent: Previous stake percentage
        - previous_filing_date: Date of previous 13D/G
        - history_with_company: Previous filings for this company
        """
        context = {
            "is_known_activist": False,
            "activist_name": "",
            "previous_percent": None,
            "previous_filing_date": None,
            "filings_count": 0,
        }

        try:
            # Check if known activist
            tracked = await session.get(TrackedInstitutionModel, filer_cik)
            if tracked and tracked.is_activist:
                context["is_known_activist"] = True
                context["activist_name"] = tracked.name

            # Get previous stake
            stmt = (
                select(LargeStakeholderModel)
                .where(LargeStakeholderModel.filer_cik == filer_cik)
                .where(LargeStakeholderModel.company_cik == company_cik)
                .order_by(LargeStakeholderModel.filing_date.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            previous = result.scalar_one_or_none()

            if previous:
                context["previous_percent"] = previous.percent_owned
                context["previous_filing_date"] = previous.filing_date

            # Count total filings for this company
            stmt = (
                select(func.count())
                .where(LargeStakeholderModel.filer_cik == filer_cik)
                .where(LargeStakeholderModel.company_cik == company_cik)
            )
            result = await session.execute(stmt)
            context["filings_count"] = result.scalar() or 0

        except Exception as e:
            logger.error(f"Error getting activist context: {e}")

        return context

    async def get_company_context(
        self,
        session: AsyncSession,
        cik: str
    ) -> dict[str, Any]:
        """
        Get historical context for a company.

        Returns context including:
        - recent_8k_count: Number of 8-Ks in last 30 days
        - recent_insider_activity: Summary of recent insider trading
        - institutional_ownership_trend: Whether institutions are buying/selling
        """
        context = {
            "recent_8k_count": 0,
            "recent_insider_buys": 0,
            "recent_insider_sells": 0,
            "insider_net_value": 0.0,
        }

        try:
            cutoff = date.today() - timedelta(days=30)

            # Recent 8-K count
            stmt = (
                select(func.count())
                .select_from(MaterialEventModel)
                .where(MaterialEventModel.company_cik == cik)
                .where(MaterialEventModel.filing_date >= cutoff)
            )
            result = await session.execute(stmt)
            context["recent_8k_count"] = result.scalar() or 0

            # Recent insider activity
            stmt = (
                select(
                    InsiderTransactionModel.transaction_type,
                    func.count().label("count"),
                    func.sum(InsiderTransactionModel.total_value).label("value"),
                )
                .where(InsiderTransactionModel.company_cik == cik)
                .where(InsiderTransactionModel.transaction_date >= cutoff)
                .group_by(InsiderTransactionModel.transaction_type)
            )
            result = await session.execute(stmt)

            for row in result:
                if row.transaction_type == "P":
                    context["recent_insider_buys"] = row.count
                    context["insider_net_value"] += float(row.value or 0)
                elif row.transaction_type == "S":
                    context["recent_insider_sells"] = row.count
                    context["insider_net_value"] -= float(row.value or 0)

        except Exception as e:
            logger.error(f"Error getting company context: {e}")

        return context

    async def save_insider_transaction(
        self,
        session: AsyncSession,
        transaction: InsiderTransaction
    ):
        """Save an insider transaction to the database."""
        try:
            model = InsiderTransactionModel(
                accession_number=transaction.filing.accession_number,
                company_cik=transaction.filing.cik,
                filing_date=transaction.filing.filing_date,
                transaction_date=transaction.transaction_date,
                transaction_type=transaction.transaction_type.value,
                shares=transaction.shares,
                price_per_share=transaction.price_per_share,
                total_value=transaction.total_value,
                shares_owned_after=transaction.shares_owned_after,
                is_derivative=transaction.is_derivative,
                underlying_security=transaction.underlying_security,
            )
            session.add(model)
            await session.flush()
        except Exception as e:
            logger.error(f"Error saving insider transaction: {e}")

    async def save_institutional_holding(
        self,
        session: AsyncSession,
        holding: InstitutionalHolding,
        previous_holding: InstitutionalHolding | None = None
    ):
        """Save an institutional holding to the database."""
        try:
            # Calculate changes
            change_shares = None
            change_percent = None
            is_new = previous_holding is None
            is_exit = False

            if previous_holding:
                change_shares = holding.shares - previous_holding.shares
                if previous_holding.shares > 0:
                    change_percent = (change_shares / previous_holding.shares) * 100

            model = InstitutionalHoldingModel(
                institution_cik=holding.institution_cik,
                institution_name=holding.institution_name,
                company_cik=holding.company_cik,
                company_name=holding.company_name,
                cusip=holding.cusip,
                filing_date=holding.filing.filing_date,
                shares=holding.shares,
                value=holding.value,
                previous_shares=previous_holding.shares if previous_holding else None,
                change_shares=change_shares,
                change_percent=change_percent,
                is_new_position=is_new,
                is_exit=is_exit,
                put_call=holding.put_call,
                investment_discretion=holding.investment_discretion,
            )
            session.add(model)
            await session.flush()
        except Exception as e:
            logger.error(f"Error saving institutional holding: {e}")

    async def save_large_stakeholder(
        self,
        session: AsyncSession,
        stakeholder: LargeStakeholder
    ):
        """Save a large stakeholder filing to the database."""
        try:
            # Get previous stake for context
            context = await self.get_activist_context(
                session,
                stakeholder.filer_cik,
                stakeholder.subject_company_cik
            )

            model = LargeStakeholderModel(
                accession_number=stakeholder.filing.accession_number,
                filer_cik=stakeholder.filer_cik,
                filer_name=stakeholder.filer_name,
                company_cik=stakeholder.subject_company_cik,
                company_name=stakeholder.subject_company_name,
                cusip=stakeholder.subject_company_cusip,
                filing_date=stakeholder.filing.filing_date,
                form_type=stakeholder.form_type,
                percent_owned=stakeholder.percent_owned,
                shares_owned=stakeholder.shares_owned,
                is_activist=stakeholder.is_activist,
                purpose=stakeholder.purpose,
                previous_percent=context.get("previous_percent"),
                percent_change=(
                    stakeholder.percent_owned - context["previous_percent"]
                    if context.get("previous_percent") is not None
                    else None
                ),
            )
            session.add(model)
            await session.flush()
        except Exception as e:
            logger.error(f"Error saving large stakeholder: {e}")

    async def get_cluster_buys(
        self,
        session: AsyncSession,
        days: int = 7,
        min_insiders: int = 2
    ) -> list[dict[str, Any]]:
        """
        Find companies with cluster insider buying.

        Returns list of companies where multiple insiders bought recently.
        """
        clusters = []
        cutoff = date.today() - timedelta(days=days)

        try:
            # Find companies with multiple insider purchases
            stmt = (
                select(
                    InsiderTransactionModel.company_cik,
                    func.count(func.distinct(InsiderTransactionModel.insider_id)).label("insider_count"),
                    func.sum(InsiderTransactionModel.total_value).label("total_value"),
                )
                .where(InsiderTransactionModel.transaction_type == "P")
                .where(InsiderTransactionModel.transaction_date >= cutoff)
                .group_by(InsiderTransactionModel.company_cik)
                .having(func.count(func.distinct(InsiderTransactionModel.insider_id)) >= min_insiders)
            )
            result = await session.execute(stmt)

            for row in result:
                # Get company info
                company = await session.get(CompanyModel, row.company_cik)
                company_name = company.name if company else "Unknown"
                ticker = company.ticker if company else None

                clusters.append({
                    "company_cik": row.company_cik,
                    "company_name": company_name,
                    "ticker": ticker,
                    "insider_count": row.insider_count,
                    "total_value": float(row.total_value or 0),
                })

        except Exception as e:
            logger.error(f"Error finding cluster buys: {e}")

        return sorted(clusters, key=lambda x: x["total_value"], reverse=True)

    async def get_institutional_consensus(
        self,
        session: AsyncSession,
        min_funds: int = 3
    ) -> list[dict[str, Any]]:
        """
        Find stocks where multiple tracked institutions are adding.

        Returns list of stocks with institutional buying consensus.
        """
        consensus = []

        try:
            # Get the most recent quarter
            stmt = (
                select(func.max(InstitutionalHoldingModel.report_date))
            )
            result = await session.execute(stmt)
            latest_quarter = result.scalar()

            if not latest_quarter:
                return consensus

            # Find stocks where multiple tracked institutions added
            tracked_ciks = [inst.cik for inst in self.config.tracked_institutions]

            stmt = (
                select(
                    InstitutionalHoldingModel.company_cik,
                    InstitutionalHoldingModel.company_name,
                    func.count().label("fund_count"),
                    func.sum(InstitutionalHoldingModel.change_shares).label("net_shares"),
                )
                .where(InstitutionalHoldingModel.institution_cik.in_(tracked_ciks))
                .where(InstitutionalHoldingModel.report_date == latest_quarter)
                .where(InstitutionalHoldingModel.change_shares > 0)
                .group_by(
                    InstitutionalHoldingModel.company_cik,
                    InstitutionalHoldingModel.company_name
                )
                .having(func.count() >= min_funds)
            )
            result = await session.execute(stmt)

            for row in result:
                consensus.append({
                    "company_cik": row.company_cik,
                    "company_name": row.company_name,
                    "fund_count": row.fund_count,
                    "net_shares_added": row.net_shares,
                })

        except Exception as e:
            logger.error(f"Error finding institutional consensus: {e}")

        return sorted(consensus, key=lambda x: x["fund_count"], reverse=True)
