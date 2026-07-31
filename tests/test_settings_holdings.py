"""
tests/test_settings_holdings.py — Unit tests for CSV import and holdings conversion helpers.

These tests cover the pure logic functions that don't require a running Streamlit session:
  - _holdings_to_df
  - _df_to_holdings
  - _match_column
  - _guess_account_type
  - _parse_quicken_csv
  - _parse_csv_import (via a mock uploaded file)
"""
import io
import sys
import types

# ---------------------------------------------------------------------------
# Stub out streamlit before importing the module under test so we don't need
# a running Streamlit server.
# ---------------------------------------------------------------------------
_st_stub = types.ModuleType("streamlit")
_st_stub.cache_data = types.SimpleNamespace(clear=lambda: None)
sys.modules.setdefault("streamlit", _st_stub)

import pandas as pd
import pytest

from app.settings_holdings import (
    _df_to_holdings,
    _guess_account_type,
    _holdings_to_df,
    _match_column,
    _parse_csv_import,
    _parse_quicken_csv,
)


# ── _holdings_to_df ────────────────────────────────────────────────────────────

class TestHoldingsToDf:
    def test_basic_conversion(self):
        holdings = [
            {"account": "401k", "estimated_value": 50000, "notes": "employer match"},
            {"account": "Brokerage", "estimated_value": 20000, "notes": None},
        ]
        df = _holdings_to_df(holdings)
        assert len(df) == 2
        assert df.iloc[0]["Account / Name"] == "401k"
        assert df.iloc[0]["Estimated Value ($)"] == 50000
        assert df.iloc[0]["Notes"] == "employer match"
        assert df.iloc[1]["Account / Name"] == "Brokerage"

    def test_empty_list_returns_placeholder_row(self):
        df = _holdings_to_df([])
        assert len(df) == 1
        assert df.iloc[0]["Account / Name"] == ""

    def test_ticker_fallback_when_no_account_key(self):
        holdings = [{"ticker": "MSFT", "estimated_value": 1000}]
        df = _holdings_to_df(holdings)
        assert df.iloc[0]["Account / Name"] == "MSFT"

    def test_total_estimated_value_fallback(self):
        holdings = [{"account": "IRA", "total_estimated_value": 75000}]
        df = _holdings_to_df(holdings)
        assert df.iloc[0]["Estimated Value ($)"] == 75000

    def test_invalid_value_defaults_to_zero(self):
        holdings = [{"account": "Mystery", "estimated_value": "n/a"}]
        df = _holdings_to_df(holdings)
        assert df.iloc[0]["Estimated Value ($)"] == 0

    def test_account_type_inferred_from_name(self):
        # "IRA" appears before "Roth IRA" in _ACCOUNT_TYPES so it matches first
        holdings = [{"account": "My IRA account", "estimated_value": 0}]
        df = _holdings_to_df(holdings)
        assert df.iloc[0]["Type"] == "IRA"

    def test_primary_exposure_used_as_notes_fallback(self):
        holdings = [{"account": "ETF", "estimated_value": 0, "primary_exposure": "Tech"}]
        df = _holdings_to_df(holdings)
        assert df.iloc[0]["Notes"] == "Tech"


# ── _df_to_holdings ────────────────────────────────────────────────────────────

class TestDfToHoldings:
    def test_basic_roundtrip(self):
        df = pd.DataFrame([
            {"Account / Name": "401k", "Estimated Value ($)": 50000, "Notes": "employer"},
            {"Account / Name": "Brokerage", "Estimated Value ($)": 20000, "Notes": ""},
        ])
        result = _df_to_holdings(df)
        assert len(result) == 2
        assert result[0]["account"] == "401k"
        assert result[0]["estimated_value"] == 50000
        assert result[0]["notes"] == "employer"
        assert result[1]["notes"] is None  # empty string → None

    def test_blank_name_rows_are_skipped(self):
        df = pd.DataFrame([
            {"Account / Name": "", "Estimated Value ($)": 1000, "Notes": ""},
            {"Account / Name": "  ", "Estimated Value ($)": 1000, "Notes": ""},
            {"Account / Name": "IRA", "Estimated Value ($)": 5000, "Notes": ""},
        ])
        result = _df_to_holdings(df)
        assert len(result) == 1
        assert result[0]["account"] == "IRA"

    def test_none_value_treated_as_zero(self):
        df = pd.DataFrame([
            {"Account / Name": "IRA", "Estimated Value ($)": None, "Notes": ""},
        ])
        result = _df_to_holdings(df)
        assert result[0]["estimated_value"] == 0

    def test_empty_df_returns_empty_list(self):
        df = pd.DataFrame(columns=["Account / Name", "Estimated Value ($)", "Notes"])
        assert _df_to_holdings(df) == []


# ── roundtrip ─────────────────────────────────────────────────────────────────

class TestRoundtrip:
    def test_holdings_to_df_to_holdings(self):
        original = [
            {"account": "401k", "estimated_value": 50000, "notes": "match"},
            {"account": "Roth IRA", "estimated_value": 12000, "notes": None},
        ]
        df = _holdings_to_df(original)
        recovered = _df_to_holdings(df)
        assert recovered[0]["account"] == "401k"
        assert recovered[0]["estimated_value"] == 50000
        assert recovered[0]["notes"] == "match"
        assert recovered[1]["account"] == "Roth IRA"
        assert recovered[1]["notes"] is None


# ── _match_column ──────────────────────────────────────────────────────────────

class TestMatchColumn:
    @pytest.mark.parametrize("col,expected", [
        ("Account / Name", "Account / Name"),
        ("account name", "Account / Name"),
        ("ticker",        "Account / Name"),
        ("symbol",        "Account / Name"),
        ("Balance",       "Estimated Value ($)"),
        ("market value",  "Estimated Value ($)"),
        ("Market Val",    "Estimated Value ($)"),
        ("Notes",         "Notes"),
        ("memo",          "Notes"),
        ("type",          "Type"),
        ("account type",  "Type"),
    ])
    def test_known_aliases(self, col, expected):
        assert _match_column(col) == expected

    def test_unrecognised_column_returns_none(self):
        assert _match_column("foobar_xyz") is None

    def test_case_insensitive(self):
        assert _match_column("BALANCE") == "Estimated Value ($)"

    def test_underscore_normalised(self):
        assert _match_column("market_value") == "Estimated Value ($)"


# ── _guess_account_type ────────────────────────────────────────────────────────

class TestGuessAccountType:
    @pytest.mark.parametrize("name,expected", [
        ("My 401k Plan",         "401k"),
        ("Roth IRA - Fidelity",  "Roth IRA"),
        ("Traditional IRA",      "IRA"),
        ("Robinhood Brokerage",  "Brokerage"),
        ("Individual Account",   "Brokerage"),
        ("Bitcoin wallet",       "Other"),
        ("Something random",     "Other"),
    ])
    def test_type_detection(self, name, expected):
        assert _guess_account_type(name) == expected


# ── _parse_quicken_csv ─────────────────────────────────────────────────────────

class TestParseQuickenCsv:
    def _make_quicken_bytes(self) -> bytes:
        content = (
            "Portfolio Value - By Account\n"
            "Date,12/31/2024\n"
            "\n"
            "Security,Price,Shares,Market Value\n"
            "My 401k,,\n"
            " MSFT,400.00,10,4000.00\n"
            " NVDA,120.00,20,2400.00\n"
            "Robinhood Brokerage,,\n"
            " VOO,500.00,5,2500.00\n"
            "Totals,,,\n"
        )
        return content.encode("utf-8")

    def test_detects_quicken_format(self):
        result = _parse_quicken_csv(self._make_quicken_bytes())
        assert result is not None

    def test_returns_none_for_non_quicken(self):
        content = b"Account / Name,Estimated Value ($)\nMy 401k,50000\n"
        assert _parse_quicken_csv(content) is None

    def test_account_values_aggregated(self):
        result = _parse_quicken_csv(self._make_quicken_bytes())
        row_401k = result[result["Account / Name"] == "My 401k"].iloc[0]
        assert row_401k["Estimated Value ($)"] == 6400

    def test_account_type_inferred(self):
        result = _parse_quicken_csv(self._make_quicken_bytes())
        row_401k = result[result["Account / Name"] == "My 401k"].iloc[0]
        assert row_401k["Type"] == "401k"


# ── _parse_csv_import ──────────────────────────────────────────────────────────

class _FakeUpload:
    """Minimal stand-in for Streamlit's UploadedFile."""
    def __init__(self, content: str):
        self._data = content.encode("utf-8")

    def read(self) -> bytes:
        return self._data


class TestParseCsvImport:
    def test_template_format(self):
        csv = "Account / Name,Type,Estimated Value ($),Notes\n401k,401k,50000,employer\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert not df.empty
        assert df.iloc[0]["Account / Name"] == "401k"
        assert df.iloc[0]["Estimated Value ($)"] == 50000
        assert warnings == []

    def test_alternate_column_names(self):
        csv = "name,balance\nMy IRA,30000\nBrokerage,15000\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert not df.empty
        assert len(df) == 2
        assert df.iloc[0]["Account / Name"] == "My IRA"
        assert df.iloc[0]["Estimated Value ($)"] == 30000

    def test_dollar_signs_and_commas_stripped_from_values(self):
        csv = "account,value\nIRA,\"$1,500\"\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert df.iloc[0]["Estimated Value ($)"] == 1500

    def test_missing_value_column_defaults_to_zero(self):
        csv = "account\nBrokerage\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert df.iloc[0]["Estimated Value ($)"] == 0
        assert any("value" in w.lower() for w in warnings)

    def test_missing_name_column_returns_error(self):
        csv = "foo,bar\n1,2\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert df.empty
        assert any("account" in w.lower() or "name" in w.lower() for w in warnings)

    def test_blank_name_rows_dropped(self):
        csv = "Account / Name,Estimated Value ($)\n,5000\nIRA,10000\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert len(df) == 1
        assert df.iloc[0]["Account / Name"] == "IRA"

    def test_unknown_type_normalised_to_other(self):
        csv = "Account / Name,Type,Estimated Value ($)\nMyFund,HEDGE,9999\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert df.iloc[0]["Type"] == "Other"

    def test_known_type_preserved(self):
        csv = "Account / Name,Type,Estimated Value ($)\nRetirement,401k,80000\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert df.iloc[0]["Type"] == "401k"

    def test_empty_csv_returns_error(self):
        df, warnings = _parse_csv_import(_FakeUpload(""))
        assert df.empty

    def test_semicolon_delimiter(self):
        csv = "Account / Name;Estimated Value ($)\nBrokerage;25000\n"
        df, warnings = _parse_csv_import(_FakeUpload(csv))
        assert not df.empty
        assert df.iloc[0]["Estimated Value ($)"] == 25000
