"""Real-time alert dispatcher for SEC Filing Research Agent."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Callable, Any

from ..config import get_config, Config
from ..models import (
    Filing, FilingCategory, Priority, Alert,
    InsiderTransaction, MaterialEvent, IPORegistration, LargeStakeholder,
)
from ..processing.scorer import ScoringResult
from ..processing.categorizer import FilingCategorizer


logger = logging.getLogger(__name__)


class AlertDispatcher:
    """Dispatch real-time alerts for high-priority SEC filings."""

    def __init__(self, config: Config | None = None):
        """Initialize the alert dispatcher."""
        self.config = config or get_config()
        self.alerts_dir = Path(self.config.alerts_directory)
        self.alerts_dir.mkdir(parents=True, exist_ok=True)

        self.categorizer = FilingCategorizer()
        self._callbacks: list[Callable[[Alert], Any]] = []

    def add_callback(self, callback: Callable[[Alert], Any]):
        """Add a callback to be called for each alert."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[Alert], Any]):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def should_alert(self, score_result: ScoringResult) -> bool:
        """Determine if a filing should trigger an alert."""
        return score_result.priority in (Priority.CRITICAL, Priority.HIGH)

    def create_alert(
        self,
        filing: Filing,
        score_result: ScoringResult,
        parsed_data: Any = None,
        historical_context: str = ""
    ) -> Alert:
        """Create an alert from a filing and its score."""
        # Generate headline based on category
        headline = self._generate_headline(filing, score_result, parsed_data)

        # Generate summary
        summary = self._generate_summary(filing, score_result, parsed_data)

        # Build details dict
        details = {
            "signals": score_result.signals,
            "form_type": filing.form_type,
            "filing_date": str(filing.filing_date),
        }

        if parsed_data:
            details["parsed_data"] = self._serialize_parsed_data(parsed_data)

        # Get ticker if available
        ticker = None
        if hasattr(filing, "raw_data") and filing.raw_data:
            ticker = filing.raw_data.get("ticker")

        return Alert(
            timestamp=datetime.now(),
            priority=score_result.priority,
            priority_score=score_result.score,
            category=score_result.category,
            headline=headline,
            company_name=filing.company_name,
            ticker=ticker,
            summary=summary,
            details=details,
            historical_context=historical_context,
            filing=filing,
            sec_url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={filing.cik}&type={filing.form_type}",
        )

    def _generate_headline(
        self,
        filing: Filing,
        score_result: ScoringResult,
        parsed_data: Any
    ) -> str:
        """Generate alert headline."""
        category = score_result.category
        company = filing.company_name[:30]

        if category == FilingCategory.INSIDER_TRADING:
            if isinstance(parsed_data, InsiderTransaction):
                if parsed_data.transaction_type.value == "P":
                    return f"Insider Purchase: {company} - {parsed_data.insider_title}"
                else:
                    return f"Insider Sale: {company} - {parsed_data.insider_title}"
            return f"Insider Activity: {company}"

        elif category == FilingCategory.IPO:
            if isinstance(parsed_data, IPORegistration):
                if parsed_data.is_amendment:
                    return f"IPO Amendment: {company}"
                return f"New IPO Filing: {company}"
            return f"IPO Registration: {company}"

        elif category == FilingCategory.MATERIAL_EVENT:
            if isinstance(parsed_data, MaterialEvent):
                items = ", ".join(parsed_data.items[:2])
                return f"Material Event: {company} ({items})"
            return f"8-K Filing: {company}"

        elif category == FilingCategory.ACTIVIST:
            if isinstance(parsed_data, LargeStakeholder):
                if parsed_data.is_activist:
                    return f"Activist 13D: {parsed_data.filer_name} → {company}"
                return f"Large Stake: {parsed_data.filer_name} → {company}"
            return f"Large Stakeholder: {company}"

        elif category == FilingCategory.INSTITUTIONAL:
            return f"Institutional Change: {company}"

        return f"SEC Filing: {company} ({filing.form_type})"

    def _generate_summary(
        self,
        filing: Filing,
        score_result: ScoringResult,
        parsed_data: Any
    ) -> str:
        """Generate alert summary."""
        lines = []

        # Add signals
        if score_result.signals:
            lines.append("**Key Signals:**")
            for signal in score_result.signals[:5]:
                lines.append(f"• {signal}")

        # Add category-specific details
        if isinstance(parsed_data, InsiderTransaction):
            lines.append("")
            lines.append(f"**Transaction:** {parsed_data.transaction_type.value}")
            lines.append(f"**Value:** ${parsed_data.total_value:,.0f}")
            lines.append(f"**Shares:** {parsed_data.shares:,}")
            if parsed_data.shares_owned_after:
                lines.append(f"**Holdings After:** {parsed_data.shares_owned_after:,}")

        elif isinstance(parsed_data, IPORegistration):
            lines.append("")
            if parsed_data.proposed_max_offering:
                lines.append(f"**Offering Size:** ${parsed_data.proposed_max_offering:,.0f}")
            lines.append(f"**Industry:** {parsed_data.industry}")
            if parsed_data.lead_underwriters:
                lines.append(f"**Underwriters:** {', '.join(parsed_data.lead_underwriters[:2])}")

        elif isinstance(parsed_data, MaterialEvent):
            lines.append("")
            lines.append(f"**Items:** {', '.join(parsed_data.items)}")
            if parsed_data.event_summary:
                lines.append(f"**Summary:** {parsed_data.event_summary[:200]}")

        elif isinstance(parsed_data, LargeStakeholder):
            lines.append("")
            lines.append(f"**Stake:** {parsed_data.percent_owned:.1f}%")
            lines.append(f"**Shares:** {parsed_data.shares_owned:,}")
            if parsed_data.purpose:
                lines.append(f"**Intent:** {parsed_data.purpose[:150]}...")

        return "\n".join(lines)

    def _serialize_parsed_data(self, parsed_data: Any) -> dict:
        """Serialize parsed data for storage."""
        if isinstance(parsed_data, InsiderTransaction):
            return {
                "type": "insider_transaction",
                "insider_name": parsed_data.insider_name,
                "insider_title": parsed_data.insider_title,
                "transaction_type": parsed_data.transaction_type.value,
                "shares": parsed_data.shares,
                "total_value": parsed_data.total_value,
            }
        elif isinstance(parsed_data, IPORegistration):
            return {
                "type": "ipo_registration",
                "industry": parsed_data.industry,
                "offering": parsed_data.proposed_max_offering,
                "is_amendment": parsed_data.is_amendment,
            }
        elif isinstance(parsed_data, MaterialEvent):
            return {
                "type": "material_event",
                "items": parsed_data.items,
                "summary": parsed_data.event_summary,
            }
        elif isinstance(parsed_data, LargeStakeholder):
            return {
                "type": "large_stakeholder",
                "filer": parsed_data.filer_name,
                "percent": parsed_data.percent_owned,
                "is_activist": parsed_data.is_activist,
            }
        return {}

    async def dispatch(self, alert: Alert):
        """Dispatch an alert through all configured channels."""
        # Save to file
        self._save_alert_file(alert)

        # Log
        logger.info(
            f"ALERT [{alert.priority.value.upper()}]: {alert.headline} "
            f"(Score: {alert.priority_score})"
        )

        # Call registered callbacks
        for callback in self._callbacks:
            try:
                result = callback(alert)
                if hasattr(result, "__await__"):
                    await result
            except Exception as e:
                logger.error(f"Alert callback error: {e}")

    def _save_alert_file(self, alert: Alert):
        """Save alert to a markdown file."""
        timestamp_str = alert.timestamp.strftime("%Y%m%d_%H%M%S")
        filename = f"alert_{timestamp_str}_{alert.category.value}.md"
        filepath = self.alerts_dir / filename

        content = self._format_alert_markdown(alert)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        logger.debug(f"Alert saved to {filepath}")

    def _format_alert_markdown(self, alert: Alert) -> str:
        """Format alert as markdown."""
        priority_emoji = {
            Priority.CRITICAL: "🔴",
            Priority.HIGH: "🟠",
            Priority.MEDIUM: "🟡",
            Priority.LOW: "🟢",
            Priority.MONITOR: "⚪",
        }

        emoji = priority_emoji.get(alert.priority, "")
        category_emoji = self.categorizer.get_category_emoji(alert.category)

        lines = [
            f"# {emoji} SEC FILING ALERT - {alert.priority.value.upper()}",
            "",
            f"**{category_emoji} {alert.headline}**",
            "",
            f"**Company:** {alert.company_name}",
        ]

        if alert.ticker:
            lines.append(f"**Ticker:** {alert.ticker}")

        lines.extend([
            f"**Time:** {alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
            f"**Score:** {alert.priority_score}",
            "",
            "---",
            "",
            alert.summary,
            "",
        ])

        if alert.historical_context:
            lines.extend([
                "---",
                "",
                "**Historical Context:**",
                alert.historical_context,
                "",
            ])

        if alert.filing:
            filing_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={alert.filing.cik}"
            lines.extend([
                "---",
                "",
                f"**Filing URL:** [{alert.filing.accession_number}]({filing_url})",
            ])

        return "\n".join(lines)

    def format_console_alert(self, alert: Alert) -> str:
        """Format alert for console output."""
        priority_markers = {
            Priority.CRITICAL: "🔴 CRITICAL",
            Priority.HIGH: "🟠 HIGH",
            Priority.MEDIUM: "🟡 MEDIUM",
            Priority.LOW: "🟢 LOW",
            Priority.MONITOR: "⚪ MONITOR",
        }

        marker = priority_markers.get(alert.priority, "ALERT")

        lines = [
            "",
            "=" * 60,
            f"  {marker}: {alert.headline}",
            "=" * 60,
            f"  Company: {alert.company_name}",
            f"  Score: {alert.priority_score}",
            "",
        ]

        for signal in alert.details.get("signals", [])[:3]:
            lines.append(f"  • {signal}")

        lines.append("=" * 60)
        lines.append("")

        return "\n".join(lines)


# Convenience function
async def send_alert(
    filing: Filing,
    score_result: ScoringResult,
    parsed_data: Any = None,
    historical_context: str = ""
):
    """Convenience function to send an alert."""
    dispatcher = AlertDispatcher()
    alert = dispatcher.create_alert(filing, score_result, parsed_data, historical_context)
    await dispatcher.dispatch(alert)
