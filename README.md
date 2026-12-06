# Soccer Database Management System

A Python-based application for managing a soccer database with schema creation, data updates, and database operations.

## Overview

This project provides tools to:
- Create and manage a soccer database schema
- Update player and team statistics
- Perform database operations for soccer analytics

## Project Structure

```
.
├── main.py                  # Main application entry point
├── create_database.py       # Database initialization script
├── update_tables.py         # Table update operations
├── update_tables_recent.py  # Recent table updates
├── soccer_schema.sql        # Database schema definition
├── continue_tutorial.py     # Tutorial/continuation scripts
├── SoccerDB/                # Database directory
└── .venv/                   # Python virtual environment
```

## Prerequisites

- Python 3.7+
- SQLite3 (included with Python)
- Required Python packages (if any)

## Setup

1. Clone the repository:
```bash
git clone <repository-url>
cd <repository-name>
```

2. Create and activate virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. Install dependencies (if any):
```bash
pip install -r requirements.txt
```

## Usage

### Create Database
```bash
python create_database.py
```

### Update Tables
```bash
python update_tables.py
```

### Run Main Application
```bash
python main.py
```

The local match browser starts at `http://127.0.0.1:3333`. Choose a date and
optionally a league to view matches with team logos, scores, venue, and attendance.
Click a match to see its starting lineup, substitutes, and recorded changes. The page reads
directly from `SoccerDB/SoccerDB.db`.

## Database Schema

The database schema is defined in `soccer_schema.sql` and includes tables for:
- Players
- Teams
- Matches
- Statistics
- Other soccer-related entities

## Features

- Automated database creation and schema management
- Player and team statistics updates
- Recent data synchronization
- Modular script structure for easy maintenance

## Configuration

Modify the database connection settings in the respective Python scripts as needed.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## License

[Add your license information here]

## Contact

[Add your contact information here]
