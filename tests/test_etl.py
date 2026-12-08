import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import etl


class ExtractDataTests(unittest.TestCase):
    def test_extracts_json_object(self):
        response = Mock()
        response.json.return_value = {
            "base": "USD",
            "date": "2026-12-08",
            "rates": {"EUR": 0.85},
        }

        with patch("etl.requests.get", return_value=response) as get:
            result = etl.extract_data("https://example.test/rates")

        get.assert_called_once_with("https://example.test/rates", timeout=30)
        response.raise_for_status.assert_called_once_with()
        self.assertEqual(result["base"], "USD")

    def test_rejects_empty_url(self):
        with self.assertRaises(ValueError):
            etl.extract_data(" ")

    def test_rejects_non_object_response(self):
        response = Mock()
        response.json.return_value = []

        with patch("etl.requests.get", return_value=response):
            with self.assertRaisesRegex(ValueError, "JSON object"):
                etl.extract_data("https://example.test/rates")


class TransformDataTests(unittest.TestCase):
    def test_transforms_and_sorts_rates(self):
        result = etl.transform_data(
            {
                "base": " usd ",
                "date": "2026-12-08",
                "rates": {"ngn": 1450, "eur": 0.85},
            }
        )

        self.assertEqual(list(result["target_currency"]), ["EUR", "NGN"])
        self.assertEqual(result.iloc[0]["base_currency"], "USD")
        self.assertEqual(result.iloc[0]["rate"], 0.85)
        self.assertEqual(result.iloc[0]["rate_date"], "2026-12-08")
        self.assertTrue(result["extracted_at_utc"].str.endswith("+00:00").all())

    def test_rejects_missing_rates(self):
        with self.assertRaisesRegex(ValueError, "No rates"):
            etl.transform_data(
                {"base": "USD", "date": "2026-12-08", "rates": {}}
            )

    def test_rejects_invalid_rate(self):
        with self.assertRaisesRegex(ValueError, "Invalid exchange rate"):
            etl.transform_data(
                {
                    "base": "USD",
                    "date": "2026-12-08",
                    "rates": {"EUR": "not-a-rate"},
                }
            )


class LoadDataTests(unittest.TestCase):
    def test_loads_database_and_csv_and_is_idempotent(self):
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

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "nested", "rates.db")
            csv_path = os.path.join(temp_dir, "nested", "rates.csv")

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

            self.assertEqual(count, 1)
            self.assertEqual(row, ("2026-12-08", "USD", "EUR", 0.85))
            self.assertTrue(os.path.isfile(csv_path))
            with open(csv_path, encoding="utf-8") as csv_file:
                self.assertIn("target_currency", csv_file.read())


if __name__ == "__main__":
    unittest.main()
