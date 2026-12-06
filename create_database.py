#!/usr/bin/env python3
"""
Create SQLite database from soccer_schema.sql schema file.
Database name: SoccerDB
"""

import sqlite3
from pathlib import Path
import shutil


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

    # Read the SQL schema file
    schema_path = Path(schema_file)
    if not schema_path.is_absolute():
        schema_path = project_dir / schema_path
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_file}")

    with open(schema_path, "r") as f:
        sql_script = f.read()

    # Check if database exists and delete it if so
    db_dir = db_path.parent
    if db_dir.exists():
        shutil.rmtree(db_dir)
        print(f"Deleted existing database directory: {db_dir}")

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

    finally:
        conn.close()


if __name__ == "__main__":
    create_database()
