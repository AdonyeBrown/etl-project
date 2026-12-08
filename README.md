# ETL Pipeline

A daily Python ETL pipeline that extracts current foreign-exchange rates from
[Frankfurter](https://www.frankfurter.app/), transforms them into a tabular
format, and loads the result into SQLite and CSV outputs.

## Setup

```powershell
python -m pip install -r requirements.txt
```

## Run

```powershell
python scripts/etl.py
```

By default, the pipeline writes:

- `exchange_rates.db`
- `exchange_rates.csv`

Paths can be overridden with environment variables:

```powershell
$env:ETL_DB_PATH="data/rates.db"
$env:ETL_CSV_PATH="data/rates_latest.csv"
python scripts/etl.py
```

The SQLite table uses `(rate_date, base_currency, target_currency)` as its
primary key, so rerunning the pipeline updates existing rates rather than
creating duplicate rows.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Automation

GitHub Actions runs the pipeline every day at 06:00 UTC and also supports
manual runs. The SQLite and CSV outputs are uploaded as workflow artifacts.
