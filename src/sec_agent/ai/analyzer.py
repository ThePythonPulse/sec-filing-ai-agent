"""AI-powered analyzer using Claude for intelligent SEC filing analysis."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anthropic import Anthropic
from dotenv import load_dotenv

from .prompts import SYSTEM_PROMPTS

# Load .env file from project root
_project_root = Path(__file__).parent.parent.parent.parent
_env_path = _project_root / ".env"
if _env_path.exists():
    load_dotenv(_env_path)


@dataclass
class AIInsight:
    """Represents an AI-generated insight."""
    summary: str
    signal_strength: str  # CRITICAL, HIGH, MEDIUM, LOW
    key_points: list[str]
    recommendation: str
    confidence: float  # 0.0 to 1.0


class AIAnalyzer:
    """AI-powered analyzer for SEC filings using Claude."""

    def __init__(self, api_key: str | None = None, model: str = "claude-sonnet-4-20250514"):
        """Initialize the AI analyzer.

        Args:
            api_key: Anthropic API key. If not provided, reads from ANTHROPIC_API_KEY env var.
            model: Claude model to use.
        """
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")

        self.client = Anthropic(api_key=self.api_key)
        self.model = model
        self.system_prompt = SYSTEM_PROMPTS["agent"]

    def _call_claude(self, prompt: str, max_tokens: int = 1024) -> str:
        """Make a call to Claude API."""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=self.system_prompt,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return response.content[0].text

    def analyze_insider_transaction(
        self,
        insider_name: str,
        insider_title: str,
        company_name: str,
        action: str,
        shares: int,
        price: float,
        value: float,
        shares_after: int,
        context: dict[str, Any] | None = None
    ) -> AIInsight:
        """Analyze an insider transaction and provide AI-powered insights.

        Args:
            insider_name: Name of the insider
            insider_title: Title/role of the insider
            company_name: Name of the company
            action: BUY, SELL, or AWARD
            shares: Number of shares transacted
            price: Price per share
            value: Total transaction value
            shares_after: Shares owned after transaction
            context: Additional historical context

        Returns:
            AIInsight with analysis results
        """
        context_str = ""
        if context:
            if context.get("cluster_buy_count", 0) > 1:
                context_str += f"CLUSTER BUYING: {context['cluster_buy_count']} insiders buying recently. "
            if context.get("last_purchase_days_ago"):
                context_str += f"Last purchase was {context['last_purchase_days_ago']} days ago. "
            if context.get("is_first_purchase"):
                context_str += "This is their FIRST purchase. "

        if not context_str:
            context_str = "No unusual historical patterns detected."

        prompt = f"""{SYSTEM_PROMPTS['transaction_significance']}

Insider: {insider_name} ({insider_title})
Company: {company_name}
Action: {action} {shares:,} shares @ ${price:.2f}
Total Value: ${value:,.0f}
Shares Owned After: {shares_after:,}

Historical Context: {context_str}

Provide your analysis in this format:
SIGNAL: [CRITICAL/HIGH/MEDIUM/LOW]
ANALYSIS: [Your 2-3 sentence analysis]
KEY POINTS:
- [Point 1]
- [Point 2]
RECOMMENDATION: [Brief actionable recommendation]"""

        response = self._call_claude(prompt, max_tokens=500)
        return self._parse_insight_response(response)

    def analyze_material_event(
        self,
        company_name: str,
        filing_date: str,
        items: list[str],
        event_text: str | None = None
    ) -> AIInsight:
        """Analyze an 8-K material event filing.

        Args:
            company_name: Name of the company
            filing_date: Date of the filing
            items: List of 8-K item codes (e.g., ["1.01", "9.01"])
            event_text: Optional extracted text from the filing

        Returns:
            AIInsight with analysis results
        """
        items_str = ", ".join(items) if items else "Not specified"

        prompt = f"""{SYSTEM_PROMPTS['material_event_analysis']}

Company: {company_name}
Filing Date: {filing_date}
Items Reported: {items_str}
{f'Event Details: {event_text[:1000]}...' if event_text and len(event_text) > 1000 else f'Event Details: {event_text}' if event_text else ''}

Provide your analysis in this format:
SIGNAL: [CRITICAL/HIGH/MEDIUM/LOW]
CLASSIFICATION: [CATALYST/NEUTRAL/RED FLAG]
ANALYSIS: [Your 2-3 sentence analysis]
KEY POINTS:
- [Point 1]
- [Point 2]
RECOMMENDATION: [Brief actionable recommendation]"""

        response = self._call_claude(prompt, max_tokens=500)
        return self._parse_insight_response(response)

    def generate_daily_intelligence_brief(
        self,
        insider_transactions: list[dict[str, Any]],
        material_events: list[dict[str, Any]],
        summary_stats: dict[str, Any]
    ) -> str:
        """Generate an AI-powered daily intelligence brief.

        Args:
            insider_transactions: List of processed insider transactions
            material_events: List of processed material events
            summary_stats: Summary statistics for the day

        Returns:
            Formatted intelligence brief as markdown string
        """
        # Build context for Claude
        insider_summary = self._summarize_transactions(insider_transactions)
        events_summary = self._summarize_events(material_events)

        prompt = f"""{SYSTEM_PROMPTS['daily_summary']}

TODAY'S DATA:

INSIDER TRADING ACTIVITY:
{insider_summary}

MATERIAL EVENTS (8-K):
{events_summary}

STATISTICS:
- Total filings analyzed: {summary_stats.get('total_filings', 0)}
- Insider transactions: {summary_stats.get('insider_count', 0)}
- Material events: {summary_stats.get('events_count', 0)}
- Critical signals: {summary_stats.get('critical', 0)}
- High priority signals: {summary_stats.get('high', 0)}

Generate the intelligence brief now."""

        response = self._call_claude(prompt, max_tokens=1500)
        return response

    def _summarize_transactions(self, transactions: list[dict[str, Any]]) -> str:
        """Create a summary of transactions for the prompt."""
        if not transactions:
            return "No significant insider transactions today."

        lines = []
        for t in transactions[:10]:  # Limit to top 10
            action = t.get('action', 'UNKNOWN')
            name = t.get('insider_name', 'Unknown')
            title = t.get('insider_title', '')
            company = t.get('company', 'Unknown')
            value = t.get('value', 0)
            score = t.get('score', 0)

            lines.append(f"- {name} ({title}) {action} at {company}: ${value:,.0f} [Score: {score}]")

        return "\n".join(lines)

    def _summarize_events(self, events: list[dict[str, Any]]) -> str:
        """Create a summary of material events for the prompt."""
        if not events:
            return "No significant material events today."

        lines = []
        for e in events[:10]:  # Limit to top 10
            company = e.get('company', 'Unknown')
            items = e.get('items', [])
            score = e.get('score', 0)

            items_str = ", ".join(items[:3]) if items else "N/A"
            lines.append(f"- {company}: Items {items_str} [Score: {score}]")

        return "\n".join(lines)

    def _parse_insight_response(self, response: str) -> AIInsight:
        """Parse Claude's response into an AIInsight object."""
        lines = response.strip().split("\n")

        signal = "MEDIUM"
        analysis = ""
        key_points = []
        recommendation = ""

        current_section = None

        for line in lines:
            line = line.strip()
            if line.startswith("SIGNAL:"):
                signal = line.replace("SIGNAL:", "").strip()
                # Normalize signal
                signal = signal.upper()
                if signal not in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
                    signal = "MEDIUM"
            elif line.startswith("ANALYSIS:"):
                analysis = line.replace("ANALYSIS:", "").strip()
                current_section = "analysis"
            elif line.startswith("CLASSIFICATION:"):
                # Include in analysis
                classification = line.replace("CLASSIFICATION:", "").strip()
                analysis = f"[{classification}] {analysis}"
            elif line.startswith("KEY POINTS:"):
                current_section = "points"
            elif line.startswith("RECOMMENDATION:"):
                recommendation = line.replace("RECOMMENDATION:", "").strip()
                current_section = "recommendation"
            elif line.startswith("- ") and current_section == "points":
                key_points.append(line[2:])
            elif current_section == "analysis" and line and not line.startswith(("KEY", "RECOMMENDATION")):
                analysis += " " + line
            elif current_section == "recommendation" and line:
                recommendation += " " + line

        # Map signal to confidence
        confidence_map = {"CRITICAL": 0.95, "HIGH": 0.8, "MEDIUM": 0.6, "LOW": 0.4}
        confidence = confidence_map.get(signal, 0.5)

        return AIInsight(
            summary=analysis.strip(),
            signal_strength=signal,
            key_points=key_points,
            recommendation=recommendation.strip(),
            confidence=confidence
        )
