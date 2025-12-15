"""Daily report generator for SEC Filing Research Agent."""

import logging
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Any

from ..config import get_config, Config
from ..models import (
    Filing, FilingCategory, Priority, DailyReport,
    InsiderTransaction, InstitutionalHolding, MaterialEvent,
    IPORegistration, LargeStakeholder, TransactionType,
)
from ..processing.scorer import ScoringResult


logger = logging.getLogger(__name__)


class ReportGenerator:
    """Generate daily intelligence reports from SEC filings."""

    def __init__(self, config: Config | None = None):
        """Initialize the report generator."""
        self.config = config or get_config()
        self.reports_dir = Path(self.config.reports_directory)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate_daily_report(
        self,
        report_date: date,
        filings_data: dict[str, Any],
    ) -> str:
        """
        Generate a daily intelligence report.

        Args:
            report_date: The date of the report
            filings_data: Dictionary containing categorized filing data:
                - ipo_registrations: List of IPORegistration with scores
                - insider_transactions: List of (InsiderTransaction, ScoringResult)
                - institutional_holdings: List of InstitutionalHolding changes
                - material_events: List of (MaterialEvent, ScoringResult)
                - activist_filings: List of (LargeStakeholder, ScoringResult)
                - cluster_buys: List of cluster buy signals
                - summary_stats: Dict with counts

        Returns:
            The markdown report content
        """
        now = datetime.now()

        # Build report sections
        sections = []

        # Header
        sections.append(self._generate_header(report_date, now))

        # Executive summary
        sections.append(self._generate_executive_summary(filings_data))

        # IPO Registrations
        if filings_data.get("ipo_registrations"):
            sections.append(self._generate_ipo_section(filings_data["ipo_registrations"]))

        # Insider Trading
        if filings_data.get("insider_transactions"):
            sections.append(self._generate_insider_section(
                filings_data["insider_transactions"],
                filings_data.get("cluster_buys", [])
            ))

        # Institutional Holdings
        if filings_data.get("institutional_holdings"):
            sections.append(self._generate_institutional_section(
                filings_data["institutional_holdings"]
            ))

        # Material Events
        if filings_data.get("material_events"):
            sections.append(self._generate_material_events_section(
                filings_data["material_events"]
            ))

        # Activist Activity
        if filings_data.get("activist_filings"):
            sections.append(self._generate_activist_section(
                filings_data["activist_filings"]
            ))

        # Risk Signals
        risk_signals = self._collect_risk_signals(filings_data)
        if risk_signals:
            sections.append(self._generate_risk_section(risk_signals))

        # Footer
        sections.append(self._generate_footer())

        report = "\n\n".join(sections)

        return report

    def _generate_header(self, report_date: date, generated_at: datetime) -> str:
        """Generate the report header."""
        return f"""═══════════════════════════════════════════════════════════════════════════════
                    SEC FILING DAILY INTELLIGENCE REPORT
                    Report Date: {report_date.strftime('%B %d, %Y')}
                    Generated: {generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}
═══════════════════════════════════════════════════════════════════════════════"""

    def _generate_executive_summary(self, data: dict) -> str:
        """Generate executive summary section."""
        stats = data.get("summary_stats", {})

        summary = """## 📊 EXECUTIVE SUMMARY

| Metric | Count |
|--------|-------|
| Total Filings Processed | {total} |
| Critical Priority Signals | {critical} |
| High Priority Signals | {high} |
| New IPO Registrations | {ipo} |
| Significant Insider Activity | {insider} |
| Notable Institutional Changes | {institutional} |
| Material Events | {events} |
| Activist Activity | {activist} |""".format(
            total=stats.get("total", 0),
            critical=stats.get("critical", 0),
            high=stats.get("high", 0),
            ipo=stats.get("ipo", 0),
            insider=stats.get("insider", 0),
            institutional=stats.get("institutional", 0),
            events=stats.get("events", 0),
            activist=stats.get("activist", 0),
        )

        return summary

    def _generate_ipo_section(self, registrations: list[tuple[IPORegistration, ScoringResult]]) -> str:
        """Generate IPO registrations section."""
        lines = ["## 🚀 NEW IPO REGISTRATIONS", ""]

        for reg, score_result in registrations:
            priority_emoji = self._priority_emoji(score_result.priority)

            lines.append(f"### {reg.filing.company_name} {priority_emoji}")
            lines.append(f"- **Industry:** {reg.industry}")
            lines.append(f"- **Form:** {reg.filing.form_type} | **Filed:** {reg.filing.filing_date}")

            if reg.proposed_max_offering:
                lines.append(f"- **Seeking:** ${reg.proposed_max_offering:,.0f}")

            if reg.share_price_low and reg.share_price_high:
                lines.append(f"- **Price Range:** ${reg.share_price_low:.2f} - ${reg.share_price_high:.2f}")

            if reg.is_amendment:
                lines.append(f"- **Status:** Amendment #{reg.amendment_number}")
            else:
                lines.append("- **Status:** Initial Filing")

            if reg.lead_underwriters:
                lines.append(f"- **Lead Underwriters:** {', '.join(reg.lead_underwriters[:3])}")

            if reg.business_description:
                lines.append(f"- **Business:** {reg.business_description[:200]}...")

            lines.append(f"- **Signal Score:** {score_result.score} ({score_result.priority.value})")
            lines.append(f"- **Signals:** {'; '.join(score_result.signals)}")
            lines.append("")

        return "\n".join(lines)

    def _generate_insider_section(
        self,
        transactions: list[tuple[InsiderTransaction, ScoringResult]],
        cluster_buys: list[dict]
    ) -> str:
        """Generate insider trading section."""
        lines = ["## 💼 INSIDER TRADING SIGNALS", ""]

        # Cluster buys first
        if cluster_buys:
            lines.append("### 🟢 CLUSTER BUY ALERTS")
            lines.append("")
            for cluster in cluster_buys[:5]:
                lines.append(f"**{cluster['company_name']}** ({cluster.get('ticker', 'N/A')})")
                lines.append(f"- {cluster['insider_count']} insiders buying")
                lines.append(f"- Total value: ${cluster['total_value']:,.0f}")
                lines.append("")

        # Separate buys and sells
        buys = [(t, s) for t, s in transactions if t.transaction_type == TransactionType.PURCHASE]
        sells = [(t, s) for t, s in transactions if t.transaction_type == TransactionType.SALE]

        # Notable purchases
        if buys:
            lines.append("### 🟢 NOTABLE PURCHASES")
            lines.append("")
            lines.append("| Insider | Company | Title | Value | Shares | Score |")
            lines.append("|---------|---------|-------|-------|--------|-------|")

            for trans, score_result in sorted(buys, key=lambda x: x[1].score, reverse=True)[:10]:
                lines.append(
                    f"| {trans.insider_name[:20]} | {trans.filing.company_name[:20]} | "
                    f"{trans.insider_title[:15]} | ${trans.total_value:,.0f} | "
                    f"{trans.shares:,} | {score_result.score} |"
                )

            lines.append("")

        # Notable sells
        if sells:
            significant_sells = [(t, s) for t, s in sells if t.total_value >= 1_000_000]
            if significant_sells:
                lines.append("### 🔴 NOTABLE SELLS (>$1M)")
                lines.append("")
                lines.append("| Insider | Company | Title | Value | % of Holdings |")
                lines.append("|---------|---------|-------|-------|---------------|")

                for trans, _ in sorted(significant_sells, key=lambda x: x[0].total_value, reverse=True)[:5]:
                    pct = "N/A"
                    if trans.shares_owned_after > 0:
                        pct = f"{trans.shares / (trans.shares + trans.shares_owned_after) * 100:.0f}%"
                    lines.append(
                        f"| {trans.insider_name[:20]} | {trans.filing.company_name[:20]} | "
                        f"{trans.insider_title[:15]} | ${trans.total_value:,.0f} | {pct} |"
                    )

                lines.append("")

        return "\n".join(lines)

    def _generate_institutional_section(
        self,
        holdings: list[tuple[InstitutionalHolding, ScoringResult]]
    ) -> str:
        """Generate institutional holdings section."""
        lines = ["## 🏛️ INSTITUTIONAL HOLDINGS (13F)", ""]

        # Separate by type of change
        new_positions = [(h, s) for h, s in holdings if h.is_new_position]
        increases = [(h, s) for h, s in holdings if h.change_percent and h.change_percent > 25]
        exits = [(h, s) for h, s in holdings if h.is_exit]

        if new_positions:
            lines.append("### New Positions by Notable Funds")
            lines.append("")
            lines.append("| Fund | Company | Shares | Value | Score |")
            lines.append("|------|---------|--------|-------|-------|")

            for holding, score_result in sorted(new_positions, key=lambda x: x[1].score, reverse=True)[:10]:
                value_str = f"${holding.value * 1000:,.0f}" if holding.value else "N/A"
                lines.append(
                    f"| {holding.institution_name[:25]} | {holding.company_name[:20]} | "
                    f"{holding.shares:,} | {value_str} | {score_result.score} |"
                )

            lines.append("")

        if increases:
            lines.append("### Significant Position Increases (>25%)")
            lines.append("")
            lines.append("| Fund | Company | Change | New Shares |")
            lines.append("|------|---------|--------|------------|")

            for holding, _ in sorted(increases, key=lambda x: x[0].change_percent or 0, reverse=True)[:10]:
                lines.append(
                    f"| {holding.institution_name[:25]} | {holding.company_name[:20]} | "
                    f"+{holding.change_percent:.0f}% | {holding.shares:,} |"
                )

            lines.append("")

        if exits:
            lines.append("### Position Exits")
            lines.append("")
            for holding, _ in exits[:5]:
                lines.append(f"- **{holding.institution_name}** exited **{holding.company_name}**")

            lines.append("")

        return "\n".join(lines)

    def _generate_material_events_section(
        self,
        events: list[tuple[MaterialEvent, ScoringResult]]
    ) -> str:
        """Generate material events section."""
        lines = ["## ⚡ MATERIAL EVENTS (8-K)", ""]

        for event, score_result in sorted(events, key=lambda x: abs(x[1].score), reverse=True)[:10]:
            priority_emoji = self._priority_emoji(score_result.priority)

            lines.append(f"### {event.filing.company_name} {priority_emoji}")
            lines.append(f"- **Filed:** {event.filing.filing_date}")
            lines.append(f"- **Items:** {', '.join(event.items)}")

            if event.item_descriptions:
                desc_list = [f"{k}: {v}" for k, v in list(event.item_descriptions.items())[:3]]
                lines.append(f"- **Events:** {'; '.join(desc_list)}")

            if event.event_summary:
                lines.append(f"- **Summary:** {event.event_summary}")

            lines.append(f"- **Impact Score:** {score_result.score}")
            lines.append(f"- **Signals:** {'; '.join(score_result.signals)}")
            lines.append("")

        return "\n".join(lines)

    def _generate_activist_section(
        self,
        filings: list[tuple[LargeStakeholder, ScoringResult]]
    ) -> str:
        """Generate activist/large stakeholder section."""
        lines = ["## 🦈 ACTIVIST & LARGE STAKE ACTIVITY", ""]

        # 13D filings (activist intent)
        activist_filings = [(f, s) for f, s in filings if f.is_activist]
        passive_filings = [(f, s) for f, s in filings if not f.is_activist]

        if activist_filings:
            lines.append("### 13D Filings (Active Intent)")
            lines.append("")
            lines.append("| Investor | Target | Stake | Score |")
            lines.append("|----------|--------|-------|-------|")

            for stake, score_result in sorted(activist_filings, key=lambda x: x[1].score, reverse=True):
                lines.append(
                    f"| {stake.filer_name[:25]} | {stake.subject_company_name[:20]} | "
                    f"{stake.percent_owned:.1f}% | {score_result.score} |"
                )

            lines.append("")

            # Show purposes
            for stake, _ in activist_filings[:3]:
                if stake.purpose:
                    lines.append(f"**{stake.filer_name}** on **{stake.subject_company_name}:**")
                    lines.append(f"> {stake.purpose[:300]}...")
                    lines.append("")

        if passive_filings:
            lines.append("### 13G Filings (Passive Stakes >5%)")
            lines.append("")

            for stake, _ in passive_filings[:5]:
                lines.append(
                    f"- **{stake.filer_name}** acquired {stake.percent_owned:.1f}% "
                    f"of **{stake.subject_company_name}**"
                )

            lines.append("")

        return "\n".join(lines)

    def _collect_risk_signals(self, data: dict) -> list[dict]:
        """Collect risk signals from all filings."""
        risks = []

        # Red flag 8-K items
        for event, score in data.get("material_events", []):
            if score.score < 0:
                risks.append({
                    "type": "8-K Red Flag",
                    "company": event.filing.company_name,
                    "details": "; ".join(score.signals),
                    "score": score.score,
                })

        # Large insider sells
        for trans, score in data.get("insider_transactions", []):
            if trans.transaction_type == TransactionType.SALE and trans.total_value >= 5_000_000:
                risks.append({
                    "type": "Large Insider Sale",
                    "company": trans.filing.company_name,
                    "details": f"{trans.insider_name} sold ${trans.total_value:,.0f}",
                    "score": score.score,
                })

        return sorted(risks, key=lambda x: x["score"])[:10]

    def _generate_risk_section(self, risks: list[dict]) -> str:
        """Generate risk signals section."""
        lines = ["## ⚠️ RISK SIGNALS", ""]

        lines.append("| Company | Type | Details |")
        lines.append("|---------|------|---------|")

        for risk in risks:
            lines.append(f"| {risk['company'][:25]} | {risk['type']} | {risk['details'][:50]} |")

        lines.append("")
        return "\n".join(lines)

    def _generate_footer(self) -> str:
        """Generate report footer."""
        return """───────────────────────────────────────────────────────────────────────────────

*Report generated by SEC Filing Research Agent*
*Data source: [SEC EDGAR](https://www.sec.gov/edgar)*

═══════════════════════════════════════════════════════════════════════════════"""

    def _priority_emoji(self, priority: Priority) -> str:
        """Get emoji for priority level."""
        emojis = {
            Priority.CRITICAL: "🔴",
            Priority.HIGH: "🟠",
            Priority.MEDIUM: "🟡",
            Priority.LOW: "🟢",
            Priority.MONITOR: "⚪",
        }
        return emojis.get(priority, "")

    def save_report(self, content: str, report_date: date) -> Path:
        """Save report to file."""
        filename = f"sec_daily_report_{report_date.strftime('%Y%m%d')}.md"
        filepath = self.reports_dir / filename

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        logger.info(f"Report saved to {filepath}")
        return filepath

    def get_latest_report(self) -> Path | None:
        """Get the path to the latest report."""
        reports = sorted(self.reports_dir.glob("sec_daily_report_*.md"), reverse=True)
        return reports[0] if reports else None
