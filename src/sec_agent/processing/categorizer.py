"""Filing categorization for SEC filings."""

import logging
from typing import Any

from ..models import Filing, FilingCategory


logger = logging.getLogger(__name__)


# Form type to category mapping
FORM_CATEGORY_MAP = {
    # Insider Trading (Form 3, 4, 5)
    "3": FilingCategory.INSIDER_TRADING,
    "3/A": FilingCategory.INSIDER_TRADING,
    "4": FilingCategory.INSIDER_TRADING,
    "4/A": FilingCategory.INSIDER_TRADING,
    "5": FilingCategory.INSIDER_TRADING,
    "5/A": FilingCategory.INSIDER_TRADING,

    # Institutional Holdings (13F)
    "13F-HR": FilingCategory.INSTITUTIONAL,
    "13F-HR/A": FilingCategory.INSTITUTIONAL,
    "13F-NT": FilingCategory.INSTITUTIONAL,
    "13F-NT/A": FilingCategory.INSTITUTIONAL,

    # Activist / Large Stakeholders (13D/13G)
    "SC 13D": FilingCategory.ACTIVIST,
    "SC 13D/A": FilingCategory.ACTIVIST,
    "SC 13G": FilingCategory.ACTIVIST,
    "SC 13G/A": FilingCategory.ACTIVIST,
    "13D": FilingCategory.ACTIVIST,
    "13D/A": FilingCategory.ACTIVIST,
    "13G": FilingCategory.ACTIVIST,
    "13G/A": FilingCategory.ACTIVIST,

    # IPO Registrations (S-1, F-1)
    "S-1": FilingCategory.IPO,
    "S-1/A": FilingCategory.IPO,
    "F-1": FilingCategory.IPO,
    "F-1/A": FilingCategory.IPO,
    "S-11": FilingCategory.IPO,
    "S-11/A": FilingCategory.IPO,

    # Material Events (8-K)
    "8-K": FilingCategory.MATERIAL_EVENT,
    "8-K/A": FilingCategory.MATERIAL_EVENT,
    "8-K12B": FilingCategory.MATERIAL_EVENT,
    "8-K12B/A": FilingCategory.MATERIAL_EVENT,
    "8-K12G3": FilingCategory.MATERIAL_EVENT,
    "8-K15D5": FilingCategory.MATERIAL_EVENT,

    # Secondary Offerings (S-3, 424B)
    "S-3": FilingCategory.OFFERING,
    "S-3/A": FilingCategory.OFFERING,
    "S-3ASR": FilingCategory.OFFERING,
    "S-3D": FilingCategory.OFFERING,
    "424B1": FilingCategory.OFFERING,
    "424B2": FilingCategory.OFFERING,
    "424B3": FilingCategory.OFFERING,
    "424B4": FilingCategory.OFFERING,
    "424B5": FilingCategory.OFFERING,
    "424B7": FilingCategory.OFFERING,
    "424B8": FilingCategory.OFFERING,
    "EFFECT": FilingCategory.OFFERING,
}


class FilingCategorizer:
    """Categorize SEC filings by type and significance."""

    def __init__(self):
        """Initialize the categorizer."""
        self.category_map = FORM_CATEGORY_MAP

    def categorize(self, filing: Filing) -> FilingCategory:
        """
        Categorize a filing based on its form type.

        Args:
            filing: The filing to categorize

        Returns:
            FilingCategory enum value
        """
        form_type = filing.form_type.upper().strip()

        # Direct lookup
        if form_type in self.category_map:
            return self.category_map[form_type]

        # Pattern matching for variants
        if form_type.startswith("4"):
            return FilingCategory.INSIDER_TRADING
        if "13F" in form_type:
            return FilingCategory.INSTITUTIONAL
        if "13D" in form_type or "13G" in form_type:
            return FilingCategory.ACTIVIST
        if form_type.startswith("S-1") or form_type.startswith("F-1"):
            return FilingCategory.IPO
        if form_type.startswith("8-K"):
            return FilingCategory.MATERIAL_EVENT
        if form_type.startswith("S-3") or form_type.startswith("424"):
            return FilingCategory.OFFERING

        return FilingCategory.OTHER

    def is_tracked_form(self, form_type: str) -> bool:
        """Check if a form type is one we track."""
        normalized = form_type.upper().strip()
        return (
            normalized in self.category_map or
            any(normalized.startswith(prefix) for prefix in ["4", "8-K", "S-1", "F-1", "S-3", "424"])
            or "13F" in normalized
            or "13D" in normalized
            or "13G" in normalized
        )

    def get_parser_type(self, category: FilingCategory) -> str:
        """Get the parser type needed for a category."""
        parser_map = {
            FilingCategory.INSIDER_TRADING: "form4",
            FilingCategory.INSTITUTIONAL: "form13f",
            FilingCategory.ACTIVIST: "form13d",
            FilingCategory.IPO: "forms1",
            FilingCategory.MATERIAL_EVENT: "form8k",
            FilingCategory.OFFERING: "forms3",
        }
        return parser_map.get(category, "unknown")

    def get_category_description(self, category: FilingCategory) -> str:
        """Get a human-readable description of a category."""
        descriptions = {
            FilingCategory.INSIDER_TRADING: "Insider Trading Activity",
            FilingCategory.INSTITUTIONAL: "Institutional Holdings",
            FilingCategory.ACTIVIST: "Activist / Large Stakeholder",
            FilingCategory.IPO: "IPO Registration",
            FilingCategory.MATERIAL_EVENT: "Material Event",
            FilingCategory.OFFERING: "Secondary Offering",
            FilingCategory.OTHER: "Other Filing",
        }
        return descriptions.get(category, "Unknown")

    def get_category_emoji(self, category: FilingCategory) -> str:
        """Get an emoji representation for a category."""
        emojis = {
            FilingCategory.INSIDER_TRADING: "💼",
            FilingCategory.INSTITUTIONAL: "🏛️",
            FilingCategory.ACTIVIST: "🦈",
            FilingCategory.IPO: "🚀",
            FilingCategory.MATERIAL_EVENT: "⚡",
            FilingCategory.OFFERING: "📈",
            FilingCategory.OTHER: "📄",
        }
        return emojis.get(category, "📄")

    def should_alert(self, category: FilingCategory) -> bool:
        """Check if a category should potentially trigger alerts."""
        alertable = {
            FilingCategory.INSIDER_TRADING,
            FilingCategory.ACTIVIST,
            FilingCategory.IPO,
            FilingCategory.MATERIAL_EVENT,
        }
        return category in alertable

    def get_form_types_for_category(self, category: FilingCategory) -> list[str]:
        """Get all form types that belong to a category."""
        return [
            form_type
            for form_type, cat in self.category_map.items()
            if cat == category
        ]

    def categorize_batch(self, filings: list[Filing]) -> dict[FilingCategory, list[Filing]]:
        """
        Categorize a batch of filings.

        Returns a dictionary mapping categories to lists of filings.
        """
        result: dict[FilingCategory, list[Filing]] = {cat: [] for cat in FilingCategory}

        for filing in filings:
            category = self.categorize(filing)
            filing.category = category
            result[category].append(filing)

        return result

    def filter_by_category(
        self,
        filings: list[Filing],
        categories: list[FilingCategory]
    ) -> list[Filing]:
        """Filter filings to only include specified categories."""
        return [
            f for f in filings
            if self.categorize(f) in categories
        ]

    def get_summary(self, filings: list[Filing]) -> dict[str, int]:
        """Get a summary count of filings by category."""
        categorized = self.categorize_batch(filings)
        return {
            self.get_category_description(cat): len(filing_list)
            for cat, filing_list in categorized.items()
            if filing_list  # Only include non-empty categories
        }
