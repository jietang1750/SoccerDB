# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SoccerDB is a data ETL pipeline that syncs soccer/football data from a MySQL database (excel4soccer) to a local SQLite database (SoccerDB). The project maintains 19 tables covering teams, players, fixtures, stats, standings, and match events.

## Key Files

| File | Purpose |
|------|---------|
| `create_database.py` | Creates the SQLite database by executing the schema file |
| `update_tables.py` | Full sync: fetches ALL data from MySQL and upserts into SQLite |
| `update_tables_recent.py` | Incremental sync: fetches only data from the last 4 weeks |
| `soccer_schema.sql` | SQLite schema with 19 tables and foreign keys |
| `SoccerDB/SoccerDB.db` | Local SQLite database (~1GB) |

## Common Commands

```bash
# Create/recreate the SQLite database schema
python3 create_database.py

# Run full MySQL -> SQLite sync
python3 update_tables.py

# Run incremental sync (last 4 weeks only)
python3 update_tables_recent.py
```

## Database Schema (19 tables)

**Reference/lookup tables:** UpdateId, Country, Leagues, SeasonInfo, StatusType, Venue

**Entity tables:** TeamInfo, PlayersIndex, PlayerInfo

**Match data:** Fixtures, TeamStats, PlayerStatsByMatch, Lineup, KeyEvents, Commentary, Details

**Roster/standings:** TeamRoster, PlayerStatsBySeason, Standings

**Key relationships:**
- UpdateId is the parent table for data versioning (all tables reference it)
- Fixtures links to SeasonInfo, Leagues, Venue, StatusType, TeamInfo (home/away)
- PlayerStatsByMatch and Lineup are keyed by (eventId, teamId, playerId)
- TeamStats and PlayerStatsBySeason have composite primary keys

## Architecture Notes

- Data flows: MySQL (excel4soccer) -> Python ETL -> SQLite (SoccerDB)
- Both `update_tables.py` and `update_tables_recent.py` use the same `upsert_data()` pattern: `INSERT OR REPLACE`
- `update_tables_recent.py` uses `updateId` thresholds to avoid re-fetching old data
- MySQL credentials are hardcoded in the scripts (localhost, user: jtang, database: excel4soccer)
- No test framework, no config files - scripts are standalone