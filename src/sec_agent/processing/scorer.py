"""Priority scoring engine for SEC filings."""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from ..config import get_config, Config
from ..models import (
    Filing, FilingCategory, Priority,
    InsiderTransaction, TransactionType,
    InstitutionalHolding, MaterialEvent,
    IPORegistration, LargeStakeholder,
)


logger = logging.getLogger(__name__)


@dataclass
class ScoringResult:
    """Result of priority scoring."""
    score: int
    priority: Priority
    signals: list[str]
    category: FilingCategory


class PriorityScorer:
    """Score filings based on their investment signal value."""

    def __init__(self, config: Config | None = None):
        """Initialize the scorer."""
        self.config = config or get_config()
        self.scoring = self.config.scoring

        # Build tracked institution CIK set
        self.tracked_institution_ciks = {
            inst.cik for inst in self.config.tracked_institutions
        }
        self.tracked_activist_ciks = {
            act.cik for act in self.config.tracked_activists
        }

    def get_priority(self, score: int) -> Priority:
        """Convert a score to a priority level."""
        if score >= self.scoring.critical_threshold:
            return Priority.CRITICAL
        elif score >= self.scoring.high_threshold:
            return Priority.HIGH
        elif score >= self.scoring.medium_threshold:
            return Priority.MEDIUM
        elif score >= self.scoring.low_threshold:
            return Priority.LOW
        else:
            return Priority.MONITOR

    # =========================================================================
    # Insider Trading Scoring (Form 4)
    # =========================================================================

    def score_insider_transaction(
        self,
        transaction: InsiderTransaction,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """
        Score an insider transaction.

        Historical context should include:
        - last_purchase_date: Date of last purchase by this insider
        - last_purchase_days_ago: Days since last purchase
        - cluster_buy_count: Number of insiders buying in last 7 days
        - cluster_buy_value: Total value of cluster buying
        - insider_win_rate: Historical success rate of this insider's buys
        """
        score = 0
        signals = []
        context = historical_context or {}

        # Only score purchases positively
        if transaction.transaction_type == TransactionType.PURCHASE:
            # Base score for purchase
            score += 20
            signals.append("Insider purchase")

            # Officer/Director bonus
            if transaction.is_officer:
                score += 30
                signals.append(f"Officer purchase ({transaction.insider_title})")
            elif transaction.is_director:
                score += 20
                signals.append("Director purchase")

            # CEO/CFO gets extra weight
            title_lower = transaction.insider_title.lower()
            if "ceo" in title_lower or "chief executive" in title_lower:
                score += 50
                signals.append("CEO purchase - highest conviction")
            elif "cfo" in title_lower or "chief financial" in title_lower:
                score += 40
                signals.append("CFO purchase - high conviction")
            elif "president" in title_lower:
                score += 30
                signals.append("President purchase")

            # Value-based scoring
            if transaction.total_value >= 1_000_000:
                score += 70
                signals.append(f"Large purchase: ${transaction.total_value:,.0f}")
            elif transaction.total_value >= 500_000:
                score += 50
                signals.append(f"Significant purchase: ${transaction.total_value:,.0f}")
            elif transaction.total_value >= 100_000:
                score += 30
                signals.append(f"Notable purchase: ${transaction.total_value:,.0f}")

            # Historical context scoring
            if context.get("last_purchase_days_ago"):
                days_ago = context["last_purchase_days_ago"]
                if days_ago > 365:
                    score += 40
                    signals.append(f"First purchase in {days_ago // 365}+ years")
                elif days_ago > 180:
                    score += 20
                    signals.append(f"First purchase in {days_ago} days")

            # Cluster buying (multiple insiders)
            cluster_count = context.get("cluster_buy_count", 0)
            if cluster_count >= 3:
                score += 60
                signals.append(f"Cluster buy: {cluster_count} insiders buying")
            elif cluster_count >= 2:
                score += 30
                signals.append(f"Multiple insiders buying: {cluster_count}")

            # Insider track record
            win_rate = context.get("insider_win_rate")
            if win_rate and win_rate > 0.7:
                score += 20
                signals.append(f"Insider has {win_rate:.0%} historical success rate")

        elif transaction.transaction_type == TransactionType.SALE:
            # Sales are generally less informative but large ones matter
            if transaction.total_value >= 10_000_000:
                score -= 40
                signals.append(f"Large insider sale: ${transaction.total_value:,.0f}")
            elif transaction.total_value >= 5_000_000:
                score -= 20
                signals.append(f"Significant insider sale: ${transaction.total_value:,.0f}")

            # Check if it's a 10b5-1 plan (less concerning)
            # This would need to be parsed from the filing
            if context.get("is_10b5_1_plan"):
                score += 20  # Offset some of the negative
                signals.append("Sale under 10b5-1 plan (pre-planned)")

            # Officer dumping large portion is concerning
            if transaction.is_officer and transaction.shares_owned_after > 0:
                pct_sold = transaction.shares / (transaction.shares + transaction.shares_owned_after) * 100
                if pct_sold > 50:
                    score -= 50
                    signals.append(f"Officer sold {pct_sold:.0f}% of holdings")

        return ScoringResult(
            score=score,
            priority=self.get_priority(score),
            signals=signals,
            category=FilingCategory.INSIDER_TRADING,
        )

    # =========================================================================
    # Institutional Holdings Scoring (13F)
    # =========================================================================

    def score_institutional_holding(
        self,
        holding: InstitutionalHolding,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """
        Score an institutional holding change.

        Historical context should include:
        - is_tracked_institution: Whether this is a tracked notable fund
        - institution_type: Type of institution (quant, value, growth, etc.)
        - previous_position: Previous quarter's position for comparison
        """
        score = 0
        signals = []
        context = historical_context or {}

        institution_cik = holding.institution_cik

        # Check if this is a tracked institution
        is_tracked = institution_cik in self.tracked_institution_ciks
        is_activist = institution_cik in self.tracked_activist_ciks

        if is_tracked:
            score += 30
            signals.append(f"Notable institution: {holding.institution_name}")

        if is_activist:
            score += 20
            signals.append("Known activist investor")

        # New position
        if holding.is_new_position:
            score += 40
            signals.append("New position initiated")
            if is_tracked:
                score += 30
                signals.append("Notable fund new position - high signal")

        # Position exit
        elif holding.is_exit:
            score -= 30
            signals.append("Position exited")
            if is_tracked:
                score -= 20
                signals.append("Notable fund exit")

        # Position changes
        elif holding.change_percent is not None:
            if holding.change_percent >= 100:
                score += 40
                signals.append(f"Position doubled: +{holding.change_percent:.0f}%")
            elif holding.change_percent >= 50:
                score += 30
                signals.append(f"Major increase: +{holding.change_percent:.0f}%")
            elif holding.change_percent >= 25:
                score += 20
                signals.append(f"Significant increase: +{holding.change_percent:.0f}%")
            elif holding.change_percent <= -50:
                score -= 30
                signals.append(f"Major reduction: {holding.change_percent:.0f}%")
            elif holding.change_percent <= -25:
                score -= 15
                signals.append(f"Significant reduction: {holding.change_percent:.0f}%")

        # Value-based scoring (value is in thousands)
        value_usd = holding.value * 1000
        if value_usd >= 100_000_000:
            score += 20
            signals.append(f"Large position: ${value_usd / 1_000_000:.0f}M")
        elif value_usd >= 50_000_000:
            score += 10
            signals.append(f"Significant position: ${value_usd / 1_000_000:.0f}M")

        # Institution type bonus
        inst_type = context.get("institution_type", "")
        if inst_type == "quant" and holding.is_new_position:
            score += 10
            signals.append("Quant fund new position")
        elif inst_type == "value" and holding.is_new_position:
            score += 15
            signals.append("Value fund new position")

        return ScoringResult(
            score=score,
            priority=self.get_priority(score),
            signals=signals,
            category=FilingCategory.INSTITUTIONAL,
        )

    # =========================================================================
    # Material Events Scoring (8-K)
    # =========================================================================

    def score_material_event(
        self,
        event: MaterialEvent,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """Score a material event (8-K filing)."""
        score = 0
        signals = []

        # Item-based scoring
        for item in event.items:
            item_score, item_signal = self._score_8k_item(item)
            score += item_score
            if item_signal:
                signals.append(item_signal)

        # Red flag detection
        red_flags = {"1.03", "4.02", "2.06", "3.01"}
        if any(item in red_flags for item in event.items):
            score -= 50
            signals.append("RED FLAG: Potential negative event")

        # Positive catalysts
        if "2.01" in event.items:  # Acquisition
            score += 30
            signals.append("M&A activity reported")

        if "1.01" in event.items:  # Material agreement
            score += 20
            signals.append("New material agreement")

        return ScoringResult(
            score=score,
            priority=self.get_priority(score),
            signals=signals,
            category=FilingCategory.MATERIAL_EVENT,
        )

    def _score_8k_item(self, item_code: str) -> tuple[int, str]:
        """Score individual 8-K item codes."""
        scores = {
            "1.01": (30, "Material agreement"),
            "1.02": (-20, "Agreement terminated"),
            "1.03": (-80, "Bankruptcy/receivership"),
            "1.05": (-30, "Cybersecurity incident"),
            "2.01": (40, "Acquisition/disposition"),
            "2.02": (15, "Financial results"),
            "2.05": (-25, "Restructuring costs"),
            "2.06": (-40, "Material impairment"),
            "3.01": (-50, "Delisting notice"),
            "4.01": (-30, "Auditor change"),
            "4.02": (-70, "Non-reliance on financials"),
            "5.01": (20, "Change in control"),
            "5.02": (10, "Leadership change"),
            "7.01": (15, "Regulation FD disclosure"),
            "8.01": (5, "Other events"),
        }
        return scores.get(item_code, (0, ""))

    # =========================================================================
    # IPO Registration Scoring (S-1)
    # =========================================================================

    def score_ipo_registration(
        self,
        registration: IPORegistration,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """Score an IPO registration (S-1 filing)."""
        score = 0
        signals = []

        # Initial filing is significant
        if not registration.is_amendment:
            score += 80
            signals.append("New IPO registration filed")
        else:
            score += 30
            signals.append(f"IPO amendment #{registration.amendment_number}")

        # Industry/sector bonus
        high_interest_sectors = ["artificial intelligence", "technology", "biotechnology", "fintech"]
        if registration.industry.lower() in high_interest_sectors:
            score += 40
            signals.append(f"High-interest sector: {registration.industry}")

        # Size of offering
        if registration.proposed_max_offering:
            if registration.proposed_max_offering >= 1_000_000_000:
                score += 30
                signals.append(f"Large IPO: ${registration.proposed_max_offering / 1e9:.1f}B")
            elif registration.proposed_max_offering >= 500_000_000:
                score += 20
                signals.append(f"Significant IPO: ${registration.proposed_max_offering / 1e6:.0f}M")

        # Revenue (established business)
        if registration.revenue:
            if registration.revenue >= 100_000_000:
                score += 20
                signals.append(f"Established revenue: ${registration.revenue / 1e6:.0f}M")

        # Quality underwriters
        top_underwriters = ["Goldman Sachs", "Morgan Stanley", "J.P. Morgan", "JPMorgan"]
        if any(uw in registration.lead_underwriters for uw in top_underwriters):
            score += 20
            signals.append("Top-tier underwriters")

        return ScoringResult(
            score=score,
            priority=self.get_priority(score),
            signals=signals,
            category=FilingCategory.IPO,
        )

    # =========================================================================
    # Large Stakeholder Scoring (13D/13G)
    # =========================================================================

    def score_large_stakeholder(
        self,
        stakeholder: LargeStakeholder,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """Score a large stakeholder filing (13D/13G)."""
        score = 0
        signals = []
        context = historical_context or {}

        # Check if known activist
        is_known_activist = stakeholder.filer_cik in self.tracked_activist_ciks

        # 13D vs 13G (13D implies active intent)
        if stakeholder.is_activist:
            score += 50
            signals.append("13D filing - active intent")

            if is_known_activist:
                score += 40
                signals.append(f"Known activist: {stakeholder.filer_name}")
        else:
            score += 20
            signals.append("13G filing - passive stake > 5%")

        # Stake size
        if stakeholder.percent_owned >= 20:
            score += 40
            signals.append(f"Very large stake: {stakeholder.percent_owned:.1f}%")
        elif stakeholder.percent_owned >= 10:
            score += 25
            signals.append(f"Large stake: {stakeholder.percent_owned:.1f}%")
        elif stakeholder.percent_owned >= 5:
            score += 15
            signals.append(f"Significant stake: {stakeholder.percent_owned:.1f}%")

        # Stake changes
        if context.get("previous_percent") is not None:
            prev = context["previous_percent"]
            change = stakeholder.percent_owned - prev

            if change > 2:
                score += 30
                signals.append(f"Stake increased by {change:.1f}%")
            elif change < -2:
                score -= 20
                signals.append(f"Stake decreased by {abs(change):.1f}%")

        # Purpose analysis for 13D
        if stakeholder.purpose:
            purpose_lower = stakeholder.purpose.lower()
            if any(kw in purpose_lower for kw in ["sale", "merger", "acquisition"]):
                score += 30
                signals.append("Seeking strategic transaction")
            if any(kw in purpose_lower for kw in ["board", "director"]):
                score += 25
                signals.append("Seeking board representation")

        return ScoringResult(
            score=score,
            priority=self.get_priority(score),
            signals=signals,
            category=FilingCategory.ACTIVIST,
        )

    # =========================================================================
    # General Filing Scoring
    # =========================================================================

    def score_filing(
        self,
        filing: Filing,
        parsed_data: Any = None,
        historical_context: dict | None = None
    ) -> ScoringResult:
        """
        Score any filing based on its category.

        Args:
            filing: The filing to score
            parsed_data: Parsed data from the appropriate parser
            historical_context: Historical context for the filing
        """
        if parsed_data is None:
            # Basic scoring without parsed data
            return ScoringResult(
                score=10,
                priority=Priority.LOW,
                signals=["Filing received, pending analysis"],
                category=filing.category,
            )

        # Route to appropriate scorer
        if isinstance(parsed_data, InsiderTransaction):
            return self.score_insider_transaction(parsed_data, historical_context)
        elif isinstance(parsed_data, list) and parsed_data and isinstance(parsed_data[0], InsiderTransaction):
            # Multiple transactions - score the most significant
            results = [self.score_insider_transaction(t, historical_context) for t in parsed_data]
            return max(results, key=lambda r: r.score)
        elif isinstance(parsed_data, InstitutionalHolding):
            return self.score_institutional_holding(parsed_data, historical_context)
        elif isinstance(parsed_data, MaterialEvent):
            return self.score_material_event(parsed_data, historical_context)
        elif isinstance(parsed_data, IPORegistration):
            return self.score_ipo_registration(parsed_data, historical_context)
        elif isinstance(parsed_data, LargeStakeholder):
            return self.score_large_stakeholder(parsed_data, historical_context)

        # Default
        return ScoringResult(
            score=0,
            priority=Priority.LOW,
            signals=["Unknown filing type"],
            category=filing.category,
        )
