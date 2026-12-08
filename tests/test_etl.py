import os
import sqlite3
import sys
from unittest.mock import Mock

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import etl


def test_extracts_json_object(monkeypatch):
    response = Mock()
    response.json.return_value = {
        "base": "USD",
        "date": "2026-12-08",
        "rates": {"EUR": 0.85},
    }
    get = Mock(return_value=response)
    monkeypatch.setattr(etl.requests, "get", get)

    result = etl.extract_data("https://example.test/rates")

    get.assert_called_once_with("https://example.test/rates", timeout=30)
    response.raise_for_status.assert_called_once_with()
    assert result["base"] == "USD"


def test_rejects_empty_url():
    with pytest.raises(ValueError):
        etl.extract_data(" ")


def test_rejects_non_object_response(monkeypatch):
    response = Mock()
    response.json.return_value = []
    monkeypatch.setattr(etl.requests, "get", Mock(return_value=response))

    with pytest.raises(ValueError, match="JSON object"):
        etl.extract_data("https://example.test/rates")


def test_transforms_and_sorts_rates():
    result = etl.transform_data(
        {
            "base": " usd ",
            "date": "2026-12-08",
            "rates": {"ngn": 1450, "eur": 0.85},
        }
    )

    assert list(result["target_currency"]) == ["EUR", "NGN"]
    assert result.iloc[0]["base_currency"] == "USD"
    assert result.iloc[0]["rate"] == 0.85
    assert result.iloc[0]["rate_date"] == "2026-12-08"
    assert result["extracted_at_utc"].str.endswith("+00:00").all()


def test_rejects_missing_rates():
    with pytest.raises(ValueError, match="No rates"):
        etl.transform_data(
            {"base": "USD", "date": "2026-12-08", "rates": {}}
        )


def test_rejects_invalid_rate():
    with pytest.raises(ValueError, match="Invalid exchange rate"):
        etl.transform_data(
            {
                "base": "USD",
                "date": "2026-12-08",
                "rates": {"EUR": "not-a-rate"},
            }
        )


def test_loads_database_and_csv_and_is_idempotent(tmp_path):
    df = pd.DataFrame(
        [
            {
                "rate_date": "2026-12-08",
                "base_currency": "USD",
                "target_currency": "EUR",
                "rate": 0.85,
                "extracted_at_utc": "2026-12-08T10:00:00+00:00",
            }
        ]
    )
    db_path = str(tmp_path / "nested" / "rates.db")
    csv_path = str(tmp_path / "nested" / "rates.csv")

    etl.load_data(df, db_path, csv_path)
    etl.load_data(df, db_path, csv_path)

    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM exchange_rates"
        ).fetchone()[0]
        row = conn.execute(
            "SELECT rate_date, base_currency, target_currency, rate "
            "FROM exchange_rates"
        ).fetchone()
    finally:
        conn.close()

    assert count == 1
    assert row == ("2026-12-08", "USD", "EUR", 0.85)
    assert os.path.isfile(csv_path)
    with open(csv_path, encoding="utf-8") as csv_file:
        assert "target_currency" in csv_file.read()
