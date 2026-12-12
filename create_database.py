#!/usr/bin/env python3
"""
Create SQLite database from soccer_schema.sql schema file.
Database name: SoccerDB
"""

import csv
import sqlite3
from pathlib import Path


def load_country_iso_rows(project_dir: Path):
    """Read country_codes_manual.csv before the database is rebuilt."""
    csv_path = project_dir / "SoccerDB" / "assets" / "country_codes_manual.csv"
    if not csv_path.exists():
        print(f"Warning: {csv_path} not found; skipping ISO code population")
        return []
    rows = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            numeric_code = (row.get("isoNumeric") or "").strip()
            rows.append((
                int(numeric_code) if numeric_code else None,
                (row.get("isoAlpha2") or "").strip() or None,
                (row.get("isoAlpha3") or "").strip() or None,
                int(row["countryId"]),
            ))
    return rows


def create_database(db_name: str = "SoccerDB", schema_file: str = "soccer_schema.sql") -> None:
    """
    Create SQLite database by executing SQL schema file.

    Args:
        db_name: Name of the database file (without .db extension)
        schema_file: Path to the SQL schema file
    """
    project_dir = Path(__file__).resolve().parent
    db_path = project_dir / db_name / f"{db_name}.db"
    print("database path:",db_path)
    iso_rows = load_country_iso_rows(project_dir)

    # Read the SQL schema file
    schema_path = Path(schema_file)
    if not schema_path.is_absolute():
        schema_path = project_dir / schema_path
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_file}")

    with open(schema_path, "r", encoding="utf-8") as f:
        sql_script = f.read()

    # Delete only the database file, leaving all other files in the directory intact
    db_dir = db_path.parent
    if db_path.exists():
        db_path.unlink()
        print(f"Deleted existing database: {db_path}")

    # Create database directory
    db_dir.mkdir(exist_ok=True)

    # Create database and execute schema
    conn = sqlite3.connect(db_path)

    try:
        conn.executescript(sql_script)
        conn.commit()
        print(f"Database '{db_name}' created successfully at: {db_path}")

        # List created tables
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        print(f"Created {len(tables)} tables: {', '.join(tables)}")
        if iso_rows:
            conn.executemany(
                'UPDATE "Country" SET isoNumericalCode = ?, isoAlpha2Code = ?, isoAlpha3Code = ? WHERE countryId = ?',
                iso_rows,
            )
            conn.commit()
            print(f"Populated ISO code columns for {len(iso_rows)} Country records from country_codes_manual.csv")


    finally:
        conn.close()


if __name__ == "__main__":
    create_database()
