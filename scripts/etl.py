import logging
import os
import sqlite3
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Dict

import pandas as pd
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [%(levelname)s] - %(message)s",
)

logger = logging.getLogger(__name__)

API_URL = "https://api.frankfurter.app/latest?from=USD&to=EUR,GBP,NGN,JPY"
DB_PATH = os.getenv("ETL_DB_PATH", "exchange_rates.db")
CSV_PATH = os.getenv("ETL_CSV_PATH", "exchange_rates.csv")


def extract_data(url: str) -> Dict[str, Any]:
    """Extracts exchange rate data from the API."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("API URL must not be empty.")

    logger.info("Extracting data from %s...", url)
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("The API response must be a JSON object.")
    logger.info("Data extracted successfully.")
    return data


def transform_data(raw: Dict[str, Any]) -> pd.DataFrame:
    """Transforms the extracted data into a DataFrame."""
    logger.info("Transforming data...")
    if not isinstance(raw, dict):
        raise ValueError("The API response must be a dictionary.")

    base_currency = raw.get("base", "USD")
    rate_date = raw.get("date")
    rates = raw.get("rates", {})
    if not isinstance(rates, dict) or not rates:
        raise ValueError("No rates found in the API response.")
    if not isinstance(rate_date, str) or not rate_date.strip():
        raise ValueError("No rate date found in the API response.")
    if not isinstance(base_currency, str) or not base_currency.strip():
        raise ValueError("No base currency found in the API response.")

    base_currency = base_currency.upper().strip()
    rate_date = rate_date.strip()
    extracted_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for currency, value in rates.items():
        target_currency = str(currency).upper().strip()
        if not target_currency:
            raise ValueError("A target currency code must not be empty.")
        try:
            rate = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid exchange rate for {target_currency}: {value!r}"
            ) from exc
        if not isfinite(rate):
            raise ValueError(
                f"Exchange rate for {target_currency} must be a finite number."
            )
        rows.append(
            {
                "rate_date": rate_date,
                "base_currency": base_currency,
                "target_currency": target_currency,
                "rate": rate,
                "extracted_at_utc": extracted_at,
            }
        )

    df = pd.DataFrame(rows)
    df = df.sort_values("target_currency").reset_index(drop=True)
    logger.info("Data transformed successfully.")
    return df


def _ensure_parent_dir(path: str) -> None:
    """Creates the parent directory of a path if it has one."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def load_data(df: pd.DataFrame, db_path: str, csv_path: str) -> None:
    """Loads the data into a SQLite database (idempotent upsert) and a CSV."""
    required_columns = {
        "rate_date",
        "base_currency",
        "target_currency",
        "rate",
        "extracted_at_utc",
    }
    missing_columns = required_columns.difference(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Missing required DataFrame columns: {missing}")
    if not isinstance(db_path, str) or not db_path.strip():
        raise ValueError("SQLite database path must not be empty.")
    if not isinstance(csv_path, str) or not csv_path.strip():
        raise ValueError("CSV output path must not be empty.")

    _ensure_parent_dir(db_path)
    _ensure_parent_dir(csv_path)

    logger.info("Loading %d rows into SQLite database at %s...", len(df), db_path)
    records = list(df.itertuples(index=False, name=None))

    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS exchange_rates (
                    rate_date TEXT NOT NULL,
                    base_currency TEXT NOT NULL,
                    target_currency TEXT NOT NULL,
                    rate REAL NOT NULL,
                    extracted_at_utc TEXT NOT NULL,
                    PRIMARY KEY (rate_date, base_currency, target_currency)
                )
                """
            )
            conn.executemany(
                """
                INSERT INTO exchange_rates
                    (rate_date, base_currency, target_currency, rate, extracted_at_utc)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(rate_date, base_currency, target_currency) DO UPDATE SET
                    rate = excluded.rate,
                    extracted_at_utc = excluded.extracted_at_utc
                """,
                records,
            )
    finally:
        conn.close()
    logger.info("Data loaded into SQLite database successfully.")

    logger.info("Writing data to CSV at %s...", csv_path)
    df.to_csv(csv_path, index=False)
    logger.info("Data written to CSV successfully.")


def run_etl() -> None:
    """Runs the ETL process."""
    logger.info("Starting ETL process...")
    raw_data = extract_data(API_URL)
    transformed_data = transform_data(raw_data)
    load_data(transformed_data, DB_PATH, CSV_PATH)
    logger.info("ETL process completed successfully.")


if __name__ == "__main__":
    run_etl()