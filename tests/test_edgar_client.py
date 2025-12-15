"""Tests for SEC EDGAR client."""

import pytest
from datetime import date

from sec_agent.ingestion.edgar_client import SECEdgarClient
from sec_agent.models import FilingCategory


@pytest.fixture
def client():
    """Create a test client."""
    return SECEdgarClient()


@pytest.mark.asyncio
async def test_normalize_cik(client):
    """Test CIK normalization."""
    assert client._normalize_cik("320193") == "0000320193"
    assert client._normalize_cik("0000320193") == "0000320193"
    assert client._normalize_cik("1") == "0000000001"


@pytest.mark.asyncio
async def test_categorize_form(client):
    """Test form type categorization."""
    assert client._categorize_form("4") == FilingCategory.INSIDER_TRADING
    assert client._categorize_form("4/A") == FilingCategory.INSIDER_TRADING
    assert client._categorize_form("8-K") == FilingCategory.MATERIAL_EVENT
    assert client._categorize_form("13F-HR") == FilingCategory.INSTITUTIONAL
    assert client._categorize_form("SC 13D") == FilingCategory.ACTIVIST
    assert client._categorize_form("S-1") == FilingCategory.IPO
    assert client._categorize_form("S-3") == FilingCategory.OFFERING
    assert client._categorize_form("10-K") == FilingCategory.OTHER


@pytest.mark.asyncio
async def test_lookup_cik(client):
    """Test ticker to CIK lookup."""
    try:
        cik = await client.lookup_cik("AAPL")
        assert cik is not None
        assert len(cik) == 10
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_get_company_info(client):
    """Test getting company information."""
    try:
        # Apple's CIK
        company = await client.get_company_info("320193")
        assert company is not None
        assert company.name is not None
        assert "APPLE" in company.name.upper()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_get_filing_url(client):
    """Test filing URL generation."""
    url = client.get_filing_url("320193", "0000320193-24-000001")
    assert "320193" in url
    assert "0000320193" in url
