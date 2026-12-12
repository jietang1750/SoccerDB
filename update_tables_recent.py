#!/usr/bin/env python3
"""
Update or insert recent data into SoccerDB SQLite database from MySQL excel4soccer.
Only fetches data from the last 4 weeks based on updateDateTime.
Uses updateId to determine which records to fetch.
"""

import argparse
import csv
import sqlite3
import mysql.connector
from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile


def get_mysql_connection():
    """Establish connection to MySQL database."""
    return mysql.connector.connect(
        option_files=str(Path(__file__).resolve().parent / ".my.cnf"),
        option_groups=["client"],
    )


def get_sqlite_connection(db_path=None):
    """Establish connection to SQLite database."""
    if db_path is None:
        db_path = Path(__file__).resolve().parent / "SoccerDB" / "SoccerDB.db"
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_date_threshold():
    """Get the date threshold for the last 4 weeks from today."""
    today = datetime.now()
    four_weeks_ago = today - timedelta(weeks=4)
    return four_weeks_ago.strftime("%Y-%m-%d %H:%M:%S")


def get_min_update_id(sql_query, db_path=None):
    """
    Get the minimum updateId for a table where the corresponding update time is closest to the cutoff date.

    Args:
        sql_query: SQL query to fetch MIN(updateId) from the table

    Returns:
        The updateId with the updateDateTime closest to (but not before) the cutoff date, or None if no data found
        (meaning all data in the table is already up to date)
    """
    conn = get_sqlite_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(sql_query)
        result = cursor.fetchone()
        cursor.close()
    finally:
        conn.close()
    return result[0] if result else None


def populate_country_iso_codes(db_path):
    """Populate Country ISO code columns from SoccerDB/assets/country_codes_manual.csv."""
    csv_path = Path(__file__).resolve().parent / "SoccerDB" / "assets" / "country_codes_manual.csv"
    conn = sqlite3.connect(db_path)
    updates = []
    try:
        table_columns = {row[1] for row in conn.execute('PRAGMA table_info("Country")')}
        missing = {"isoNumericalCode", "isoAlpha2Code", "isoAlpha3Code"} - table_columns
        if missing:
            print(f"Skipping ISO code population: Country table is missing column(s) "
                  f"{', '.join(sorted(missing))}; recreate the database with the updated soccer_schema.sql")
            return
        with open(csv_path, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                numeric_code = (row.get("isoNumeric") or "").strip()
                updates.append((
                    int(numeric_code) if numeric_code else None,
                    (row.get("isoAlpha2") or "").strip() or None,
                    (row.get("isoAlpha3") or "").strip() or None,
                    int(row["countryId"]),
                ))
        conn.executemany(
            'UPDATE "Country" SET isoNumericalCode = ?, isoAlpha2Code = ?, isoAlpha3Code = ? WHERE countryId = ?',
            updates,
        )
        conn.commit()
    finally:
        conn.close()
    print(f"Populated ISO code columns for {len(updates)} Country records from {csv_path.name}")


def fetch_recent_data(query):
    """
    Fetch recent data from MySQL database filtered by updateDateTime.

    Args:
        query: SQL query string with updateDateTime filter already included

    Returns:
        List of dictionaries containing query results
    """
    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(query)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data


def upsert_data(table_name, data, columns=None, db_path=None):
    """
    Insert or update data in SQLite database.

    Args:
        table_name: Name of the target SQLite table
        data: List of dictionaries containing records
        columns: Optional list of column names (defaults to dict keys)
    """
    conn = get_sqlite_connection(db_path)
    cursor = conn.cursor()
    try:
        if not data:
            return

        if columns is None:
            columns = list(data[0].keys())

        column_names = ", ".join(f'"{col}"' for col in columns)
        values_template = ", ".join(["?"] * len(columns))
        table_info = cursor.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        primary_key = [row[1] for row in sorted(table_info, key=lambda row: row[5]) if row[5]]
        if not primary_key or not set(primary_key).issubset(columns):
            raise ValueError(f"Upsert columns for {table_name} must include its primary key")

        conflict_target = ", ".join(f'"{col}"' for col in primary_key)
        update_columns = [col for col in columns if col not in primary_key]
        if update_columns:
            conflict_action = "DO UPDATE SET " + ", ".join(
                f'"{col}" = excluded."{col}"' for col in update_columns
            )
        else:
            conflict_action = "DO NOTHING"
        insert_sql = (
            f'INSERT INTO "{table_name}" ({column_names}) VALUES ({values_template}) '
            f'ON CONFLICT ({conflict_target}) {conflict_action}'
        )

        for row in data:
            values = [row.get(col) for col in columns]
            cursor.execute(insert_sql, values)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


# Configuration for each table to be updated
TABLES = [
    {
        "name": "UpdateId",
        "min_id_query": None,
        "fetch_query": "SELECT * FROM excel4soccer.UpdateId WHERE updateId > {min_update_id}",
        "columns": ["updateId", "updateContent", "updateDateTime", "dataSet"],
    },
    {
        "name": "Country",
        "min_id_query": "SELECT a.updateId as UpdateId, 'Country' as TableName, u.updateDateTime FROM Country a JOIN UpdateId u ON u.updateId = a.updateId WHERE u.updateDateTime >= '{date_threshold}' GROUP BY a.updateId ORDER BY a.updateId ASC LIMIT 1",
        "fetch_query": "SELECT id as countryId, code as countryCode, alternateCode as alternateCountryCode, countryName, alternateCountryName1, alternateCountryName2, displayName as displayCountryName, shortDisplayName as shortDisplayCountryName, continent, federation, FIFA as isFIFA, updateId FROM excel4soccer.FIFACountry WHERE id > 0 AND updateId > {min_update_id}",
        "columns": ["countryId", "countryCode", "alternateCountryCode", "countryName", "alternateCountryName1", "alternateCountryName2", "displayCountryName", "shortDisplayCountryName", "continent", "federation", "isFIFA", "updateId"],
    },
    {
        "name": "Leagues",
        "min_id_query": "SELECT a.updateId as UpdateId, 'Leagues' as TableName, u.updateDateTime FROM Leagues a JOIN UpdateId u ON u.updateId = a.updateId WHERE u.updateDateTime >= '{date_threshold}' GROUP BY a.updateId ORDER BY a.updateId ASC LIMIT 1",
        "fetch_query": "SELECT id AS leagueId, alternateId AS alternateLeagueId, name as leagueName, abbreviation as leagueAbbreviation, shortName as leagueShortName, midsizeName, slug as leagueSlug, updateId FROM excel4soccer.Leagues WHERE updateId > {min_update_id}",
        "columns": ["leagueId", "alternateLeagueId", "leagueName", "leagueAbbreviation", "leagueShortName", "midsizeName", "leagueSlug", "updateId"],
    },
    {
        "name": "SeasonInfo",
        "min_id_query": "SELECT a.updateId as UpdateId, 'SeasonInfo' as TableName, u.updateDateTime FROM SeasonInfo a JOIN UpdateId u ON u.updateId = a.updateId WHERE u.updateDateTime >= '{date_threshold}' GROUP BY a.updateId ORDER BY a.updateId ASC LIMIT 1",
        "fetch_query": "SELECT s.typeId AS seasonTypeId, s.year, s.seasonName, s.seasonSlug as seasonNameSlug, s.leagueId, s.matches as totalMatches, s.teams as totalTeams, s.isInternational, s.countryId, st.updateId FROM excel4soccer.SeasonTypeLeagueId s JOIN SeasonType st ON st.typeId = s.typeId",
        "columns": ["seasonTypeId", "year", "seasonName", "seasonNameSlug", "leagueId", "totalMatches", "totalTeams", "isInternational", "countryId", "updateId"],
    },
    {
        "name": "StatusType",
        "min_id_query": "SELECT a.updateId as UpdateId, 'StatusType' as TableName, u.updateDateTime FROM StatusType a JOIN UpdateId u ON u.updateId = a.updateId WHERE u.updateDateTime >= '{date_threshold}' GROUP BY a.updateId ORDER BY a.updateId ASC LIMIT 1",
        "fetch_query": "SELECT id AS statusTypeId, name AS statusName, state AS statusState, updateId FROM excel4soccer.StatusType WHERE updateId > {min_update_id}",
        "columns": ["statusTypeId", "statusName", "statusState", "updateId"],
    },
    {
        "name": "Venue",
        "min_id_query": None,
        "fetch_query": "SELECT id AS venueId, fullName AS venueFullName, shortName AS venueShortName, capacity AS venueCapacity, city AS venueCity, country AS venueCountry, updateId FROM excel4soccer.Venues WHERE updateId > {min_update_id}",
        "columns": ["venueId", "venueFullName", "venueShortName", "venueCapacity", "venueCity", "venueCountry", "updateId"],
    },
    {
        "name": "TeamInfo",
        "min_id_query": None,
        "fetch_query": "SELECT teamId, location AS teamLocation, name AS teamName, abbreviation AS teamAbbreviation, displayName AS teamDisplayName, shortDisplayName AS teamShortDisplayName, slug AS teamSlug, logoURL AS teamLogoURL, color AS teamColor, alternateColor AS teamAlternateColor, venueId AS homeVenueId, countryId AS homeCountryId, isCountry, updateId FROM excel4soccer.Teams2 WHERE updateTime >= '{date_threshold}' AND updateId > {min_update_id}",
        "columns": ["teamId", "teamLocation", "teamName", "teamAbbreviation", "teamDisplayName", "teamShortDisplayName", "teamSlug", "teamLogoURL", "teamColor", "teamAlternateColor", "homeVenueId", "homeCountryId", "isCountry", "updateId"],
    },
    {
        "name": "PlayersIndex",
        "min_id_query": None,
        "fetch_query": "SELECT id AS playerId, displayName, updateId FROM excel4soccer.Athletes WHERE updateTime >= '{date_threshold}' AND updateId > {min_update_id}",
        "columns": ["playerId", "displayName", "updateId"],
    },
    {
        "name": "Fixtures",
        "min_id_query": None,
        "fetch_query": "SELECT eventId, seasonType as seasonTypeId, leagueId, date, venueId, attendance, statusId as statusTypeId, clock as clockValue, displayClock, homeTeamId, awayTeamId, homeTeamScore, awayTeamScore, homeTeamShootoutScore, awayTeamShootoutScore, homeTeamForm, awayTeamForm, updateId FROM excel4soccer.Fixtures WHERE updateTime >= '{date_threshold}' AND updateId > {min_update_id}",
        "columns": ["eventId", "seasonTypeId", "leagueId", "date", "venueId", "attendance", "statusTypeId", "clockValue", "displayClock", "homeTeamId", "awayTeamId", "homeTeamScore", "awayTeamScore", "homeTeamShootoutScore", "awayTeamShootoutScore", "homeTeamForm", "awayTeamForm", "updateId"],
    },
    {
        "name": "TeamStats",
        "min_id_query": None,
        "fetch_query": "SELECT t.eventId, t.teamId, t.teamOrder, if (t.teamOrder=0, 'home','away') as homeAway, t.possessionPct, t.foulsCommitted, t.yellowCards, t.redCards, t.offsides, t.wonCorners, t.saves, t.totalShots, t.shotsOnTarget, t.shotPct, t.penaltyKickGoals, t.penaltyKickShots, t.accuratePasses, t.totalPasses, t.passPct, t.accurateCrosses, t.totalCrosses, t.crossPct, t.accurateLongBalls, t.longballPct, t.blockedShots, t.effectiveTackles, t.totalTackles, t.tacklePct, t.interceptions, t.effectiveClearance, t.totalClearance, t.goalAssists, t.totalGoals, t.goalDifference, t.goalsConceded, t.updateId FROM excel4soccer.TeamStats t INNER JOIN (SELECT f.eventId FROM excel4soccer.Fixtures f WHERE f.statusId=28 AND f.updateTime >= '{date_threshold}') a ON a.eventId = t.eventId WHERE possessionPct != -1 AND t.updateTime >= '{date_threshold}' AND t.updateId > {min_update_id}",
        "columns": ["eventId", "teamId", "teamOrder", "homeAway", "possessionPct", "foulsCommitted", "yellowCards", "redCards", "offsides", "wonCorners", "saves", "totalShots", "shotsOnTarget", "shotPct", "penaltyKickGoals", "penaltyKickShots", "accuratePasses", "totalPasses", "passPct", "accurateCrosses", "totalCrosses", "crossPct", "accurateLongBalls", "longballPct", "blockedShots", "effectiveTackles", "totalTackles", "tacklePct", "interceptions", "effectiveClearance", "totalClearance", "goalAssists", "totalGoals", "goalDifference", "goalsConceded", "updateId"],
    },
    {
        "name": "PlayerInfo",
        "min_id_query": None,
        "fetch_query": "SELECT p.id AS playerId, p.firstName, p.middleName, p.lastName, p.displayName, p.weight, p.height, p.age, p.dateOfBirth, IF(fc.id IS NULL, IF(p.flag_alt LIKE 'Sint Maarten', 'SXM', IF(p.flag_alt LIKE 'Netherlands Antilles', 'ANT', IF(p.flag_alt LIKE 'Bonaire', 'BES', ''))), fc.code) AS citizenshipCountryAbbreviation, IF(fc.id IS NULL, IF(p.flag_alt LIKE 'Sint Maarten', 'Sint Maarten', IF(p.flag_alt LIKE 'Netherlands Antilles', 'Netherlands Antilles', IF(p.flag_alt LIKE 'Bonaire', 'Bonaire', 'none'))), fc.countryName) AS citizenship, IF(fc.id IS NULL, 0, fc.id) AS countryId, p.positionDisplayName, p.updateId FROM excel4soccer.PlayerDB p LEFT JOIN excel4soccer.FIFACountry fc ON fc.code = p.citizenshipCountryAbbreviation OR p.flag_alt = fc.countryName OR p.flag_alt = fc.alternateCountryName1 WHERE p.updateId > {min_update_id}",
        "columns": ["playerId", "firstName", "middleName", "lastName", "displayName", "weight", "height", "age", "dateOfBirth", "citizenshipCountryAbbreviation", "citizenship", "countryId", "positionDisplayName", "updateId"],
    },
    {
        "name": "PlayerStatsByMatch",
        "min_id_query": None,
        "fetch_query": "SELECT eventId, teamId, athleteId AS playerId, appearances, subIns, foulsCommitted, foulsSuffered, yellowCards, redCards, ownGoals, offsides, goalAssists, shotsOnTarget, totalShots, totalGoals, goalsConceded, shotsFaced, saves, updateId FROM excel4soccer.PlayerStats WHERE updateTime >= '{date_threshold}' AND updateId > {min_update_id}",
        "columns": ["eventId", "teamId", "playerId", "appearances", "subIns", "foulsCommitted", "foulsSuffered", "ownGoals", "yellowCards", "redCards", "offsides", "goalAssists", "shotsOnTarget", "totalShots", "totalGoals", "goalsConceded", "saves", "shotsFaced", "updateId"],
    },
    {
        "name": "PlayerStatsBySeason",
        "min_id_query": None,
        "fetch_query": "SELECT id as playerId, seasonType as seasonTypeId, appearances_value as appearances, subIns_value as subIns, foulsCommitted_value as foulsCommitted, foulsSuffered_value as foulsSuffered, redCards_value as redCards, yellowCards_value as yellowCards, ownGoals_value as ownGoals, offsides_value as offsides, goalAssists_value as goalAssists, shotsOnTarget_value as shotsOnTarget, totalShots_value as totalShots, totalGoals_value as totalGoals, saves_value as saves, shotsFaced_value as shotsFaced, goalsConceded_value as goalsConceded, updateId FROM excel4soccer.PlayerStatsDB WHERE updateId > {min_update_id}",
        "columns": ["playerId", "seasonTypeId", "appearances", "subIns", "foulsCommitted", "foulsSuffered", "redCards", "yellowCards", "ownGoals", "offsides", "goalAssists", "shotsOnTarget", "totalShots", "totalGoals", "saves", "shotsFaced", "goalsConceded", "updateId"],
    },
    {
        "name": "Lineup",
        "min_id_query": None,
        "fetch_query": "SELECT tr.eventId, f.seasonType AS seasonTypeId, tr.teamId, tr.uniformType, tr.uniformColor, IF(tr.homeAway = 'home', 0, 1) AS teamOrder, tr.homeAway, tr.winner, tr.formation, tr.starter, tr.jersey, tr.athleteId as playerId, tr.athleteDisplayName, tr.position, tr.formationPlace, tr.subbedIn, tr.subbedInForAthleteId, IF(at1.displayName IS NULL, '', at1.displayName) AS subbedInForAthleteName, if (tr.subbedInForAthleteJersey = -1,\"\",tr.subbedInForAthleteJersey) as subbedInForAthleteJersey, IF(a.clockValue IS NULL, '', a.clockValue) AS subbedInClockValue, IF(a.clockDisplayValue IS NULL, '', a.clockDisplayVAlue) AS subbedInClockDisplayValue, tr.subbedOut, tr.subbedOutForAthleteId, IF(at2.displayName IS NULL, '', at2.displayName) AS subbedOutForAthleteName, if (tr.subbedOutForAthleteJersey = -1,\"\",tr.subbedOutForAthleteJersey) as subbedOutForAthleteJersey, IF(a.clockValue IS NULL, '', a.clockValue) AS subbedOutClockValue, IF(a.clockDisplayValue IS NULL, '', a.clockDisplayVAlue) AS subbedOutClockDisplayValue, tr.updateId FROM excel4soccer.TeamRoster tr LEFT JOIN (SELECT k1.eventId, k1.teamId, k1.clockValue, k1.clockDisplayValue, k2.participant, k2.keyEventOrder FROM excel4soccer.KeyEvents k1 LEFT JOIN excel4soccer.KeyEventParticipants k2 ON k1.keyEventId = k2.keyEventId WHERE k1.typeId = 76) a ON tr.athleteDisplayName = a.participant AND a.eventId = tr.eventId LEFT JOIN excel4soccer.Athletes at1 ON at1.id = subbedInForAthleteId LEFT JOIN excel4soccer.Athletes at2 ON at2.id = subbedOutForAthleteId JOIN excel4soccer.Fixtures f ON f.eventId = tr.eventId WHERE tr.updateTime >= '{date_threshold}' AND tr.updateId > {min_update_id}",
        "columns": ["eventId", "seasonTypeId", "teamId", "uniformType", "uniformColor", "teamOrder", "homeAway", "winner", "formation", "starter", "jersey", "playerId", "athleteDisplayName", "position", "formationPlace", "subbedIn", "subbedInForAthleteId", "subbedInForAthleteName", "subbedInForAthleteJersey", "subbedInClockValue", "subbedInClockDisplayValue", "subbedOut", "subbedOutForAthleteId", "subbedOutForAthleteName", "subbedOutForAthleteJersey", "subbedOutClockValue", "subbedOutClockDisplayValue", "updateId"],
    },
    {
        "name": "TeamRoster",
        "min_id_query": None,
        "fetch_query": "SELECT pt.athleteId AS playerId, pt.playerDisplayName, if (pt.jersey = -1,\"\",pt.jersey) as jersey, if (p.name IS NULL, \"\", p.name) AS position, pt.teamId, pt.teamName, pt.seasonType AS seasonTypeId, pt.seasonYear AS year, pt.seasonName, pt.league AS midSizeName, pt.hasStats, pt.timestamp, pt.updateId FROM excel4soccer.PlayerInTeam pt JOIN (SELECT x.* FROM (SELECT teamId, seasonType, MAX(updateId) AS updateId FROM excel4soccer.PlayerInTeam GROUP BY teamId, seasonType) x) a ON a.updateId = pt.updateId AND a.teamId = pt.teamId AND a.seasonType = pt.seasonType LEFT JOIN excel4soccer.PositionType p ON p.id = pt.positionId WHERE pt.updateId > {min_update_id}",
        "columns": ["playerId", "playerDisplayName", "jersey", "position", "teamId", "teamName", "seasonTypeId", "year", "seasonName", "midSizeName", "hasStats", "rosterUpdateTimestamp", "updateId"],
    },
    {
        "name": "KeyEvents",
        "min_id_query": None,
        "fetch_query": "SELECT ke.keyEventId, ke.eventId, ke.keyEventOrder, kt.keyEventName, ke.period, ke.clockValue, ke.clockDisplayValue, ke.scoringPlay, ke.shootout, ke.keyEventText, ke.keyEventShortText, ke.teamId, t.displayName AS teamTeam, if (kpa.athleteId IS NULL, NULL, kpa.athleteId) AS playerId, if (kpa.athleteId IS NULL, \"\",kpa.participant) AS participant, ke.goalPositionX, ke.goalPositionY, ke.fieldPositionX, ke.fieldPositionY, ke.fieldPosition2X, ke.fieldPosition2Y, ke.updateId FROM excel4soccer.KeyEvents ke JOIN excel4soccer.KeyEventType kt ON kt.keyEventId = ke.typeId JOIN excel4soccer.Teams2 t ON t.teamid = ke.teamId LEFT JOIN (SELECT kp.*, tr.athleteId FROM excel4soccer.KeyEventParticipants kp LEFT JOIN TeamRoster tr ON tr.eventId = kp.eventId AND kp.participant = tr.athleteDisplayName) kpa ON kpa.keyEventId = ke.keyEventId WHERE ke.updateId > {min_update_id}",
        "columns": ["keyEventId", "eventId", "keyEventOrder", "keyEventName", "period", "clockValue", "clockDisplayValue", "scoringPlay", "shootout", "keyEventText", "keyEventShortText", "teamId", "teamTeam", "playerId", "participant", "goalPositionX", "goalPositionY", "fieldPositionX", "fieldPositionY", "fieldPosition2X", "fieldPosition2Y", "updateId"],
    },
    {
        "name": "Commentary",
        "min_id_query": None,
        "fetch_query": "SELECT c.eventId, f.seasonType AS seasonTypeId, sl.seasonName, sl.leagueId, sl.midsizeName, sl.leagueName, t1.name AS homeTeamName, t2.name AS awayTeamName, c.commentaryOrder, c.clockValue, c.clockDisplayValue, c.commentaryText, NULL AS keyEventId, c.updateId FROM excel4soccer.Commentary c JOIN excel4soccer.Fixtures f ON f.eventId = c.eventId JOIN excel4soccer.Teams2 t1 ON t1.teamId = f.homeTeamId JOIN excel4soccer.Teams2 t2 ON t2.teamId = f.awayTeamId JOIN excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = f.seasonType WHERE c.updateId > {min_update_id}",
        "columns": ["eventId", "seasonTypeId", "seasonName", "leagueId", "midsizeName", "leagueName", "homeTeamName", "awayTeamName", "commentaryOrder", "clockValue", "clockDisplayValue", "commentaryText", "keyEventId", "updateId"],
    },
    {
        "name": "Details",
        "min_id_query": None,
        "fetch_query": "SELECT d.eventId, f.seasonType AS seasonTypeId, sl.seasonName, sl.leagueId, sl.midsizeName, sl.leagueName, d.teamId, t.name AS teamName, d.detailOrder, kt.keyEventName, d.clockValue, d.clockDisplayValue, IF(d.athletesInvolved = - 1, NULL, a.id) AS playerId, IF(d.athletesInvolved = - 1, 'TBD', a.displayName) AS playerDisplayName, d.scoringPlay, d.scoreValue, d.yellowCard, d.redCard, d.penaltyKick, d.ownGoal, d.shootout, d.updateId FROM excel4soccer.Details d JOIN excel4soccer.Fixtures f ON f.eventId = d.eventId JOIN excel4soccer.Teams2 t ON t.teamId = d.teamId JOIN excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = f.seasonType LEFT JOIN excel4soccer.KeyEventType kt on kt.keyEventId = d.typeId LEFT JOIN excel4soccer.Athletes a ON a.id = d.athletesInvolved WHERE d.updateId > {min_update_id}",
        "columns": ["eventId", "seasonTypeId", "seasonName", "leagueId", "midsizeName", "leagueName", "teamId", "teamName", "detailOrder", "keyEventName", "clockValue", "clockDisplayValue", "playerId", "playerDisplayName", "scoringPlay", "scoreValue", "yellowCard", "redCard", "penaltyKick", "ownGoal", "shootout", "updateId"],
    },
    {
        "name": "Standings",
        "min_id_query": None,
        "fetch_query": "SELECT s.year, s.seasonType AS seasonTypeId, sl.seasonName, sl.leagueId, sl.midsizeName, sl.leagueName, s.teamId, t.name AS teamName, s.gamesPlayed, s.losses, s.pointDifferential, s.points, s.pointsAgainst, s.pointsFor, s.streak, s.ties, s.wins, s.awayGamesPlayed, s.awayLosses, s.awayPointsAgainst, s.awayPointsFor, s.awayTies, s.awayWins, s.deductions, s.homeGamesPlayed, s.homeLosses, s.homePointsAgainst, s.homePointsFor, s.homeTies, s.homeWins, s.ppg, s.teamRank, s.rankChange, s.timeStamp, s.updateId FROM excel4soccer.Standings s JOIN excel4soccer.Teams2 t ON t.teamId = s.teamId JOIN excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = s.seasonType WHERE s.updateId > {min_update_id}",
        "columns": ["year", "seasonTypeId", "seasonName", "leagueId", "midsizeName", "leagueName", "teamId", "teamName", "gamesPlayed", "losses", "pointDifferential", "points", "pointsAgainst", "pointsFor", "streak", "ties", "wins", "awayGamesPlayed", "awayLosses", "awayPointsAgainst", "awayPointsFor", "awayTies", "awayWins", "deductions", "homeGamesPlayed", "homeLosses", "homePointsAgainst", "homePointsFor", "homeTies", "homeWins", "ppg", "teamRank", "rankChange", "timeStamp", "updateId"],
    },
]


def publish_staging_database(staging_path, database_path):
    """Publish a completed staging database to the active database path."""
    staging_path = Path(staging_path)
    database_path = Path(database_path)
    sidecars = [Path(f"{database_path}{suffix}") for suffix in ("-wal", "-shm", "-journal")]
    if any(path.exists() for path in sidecars):
        raise RuntimeError(
            "Cannot safely replace the active database while SQLite sidecar files exist. "
            f"The completed staging database is retained at: {staging_path}"
        )
    database_mode = database_path.stat().st_mode & 0o777
    os.chmod(staging_path, database_mode)
    try:
        os.replace(staging_path, database_path)
    except PermissionError as exc:
        raise RuntimeError(
            "Windows could not replace SoccerDB.db because the database or staging file "
            "is open in another program. Close programs using either file, then run "
            f"update_tables_recent.py --publish-staging \"{staging_path}\""
        ) from exc
    print(f"Recent database update completed: {database_path}")


def main():
    """Stage recent updates and publish them only after a successful load."""
    project_dir = Path(__file__).resolve().parent
    database_path = project_dir / "SoccerDB" / "SoccerDB.db"
    parser = argparse.ArgumentParser(description="Stage and apply recent SoccerDB updates")
    parser.add_argument(
        "--publish-staging",
        type=Path,
        help="publish an already-completed staging database without fetching again",
    )
    args = parser.parse_args()
    if args.publish_staging:
        publish_staging_database(args.publish_staging, database_path)
        return

    database_path.parent.mkdir(parents=True, exist_ok=True)
    if not database_path.exists():
        raise FileNotFoundError(f"SoccerDB database not found: {database_path}")

    with tempfile.NamedTemporaryFile(
        prefix=".SoccerDB-recent-", suffix=".staging.db", dir=database_path.parent, delete=False
    ) as staging_file:
        staging_path = Path(staging_file.name)

    keep_staging = False
    try:
        source = sqlite3.connect(database_path)
        staging = sqlite3.connect(staging_path)
        try:
            source.backup(staging)
        finally:
            staging.close()
            source.close()

        _update_staging_database(staging_path)
        print("Successfully loaded data into staging database.  Now transfer data into SoccerDB.")

        try:
            publish_staging_database(staging_path, database_path)
        except Exception:
            keep_staging = staging_path.exists()
            raise
    finally:
        if not keep_staging:
            for path in (
                staging_path,
                Path(f"{staging_path}-journal"),
                Path(f"{staging_path}-wal"),
                Path(f"{staging_path}-shm"),
            ):
                try:
                    path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    print(f"Could not remove temporary staging file {path}: {cleanup_error}")


def _update_staging_database(staging_path):
    """Apply recent MySQL updates to the staging database."""
    today = datetime.now()
    four_weeks_ago = today - timedelta(weeks=4)
    date_threshold = four_weeks_ago.strftime("%Y-%m-%d %H:%M:%S")
    print("=" * 60)
    print(f"Recent Data Update Script")
    print(f"Date Range: {four_weeks_ago.strftime('%Y-%m-%d')} to {today.strftime('%Y-%m-%d')}")
    print("=" * 60)

    # Get the updateId with updateDateTime closest to cutoff date for UpdateId table
    current_min_update_id = get_min_update_id(
        f"SELECT MIN(updateId) FROM UpdateId WHERE updateDateTime >= '{date_threshold}'",
        db_path=staging_path,
    )
    if current_min_update_id is None:
        current_min_update_id = 0

    print(f"\nCurrent min updateId in SQLite (closest to cutoff): {current_min_update_id}")
    print(f"Fetching data with updateDateTime >= {date_threshold} AND updateId > {current_min_update_id}\n")

    for table in TABLES:
        print(f"\nFetching {table['name']} data from MySQL...")

        if table["min_id_query"]:
            min_id_query = table["min_id_query"].format(date_threshold=date_threshold)
            min_update_id = get_min_update_id(min_id_query, db_path=staging_path)
            if min_update_id is None:
                min_update_id = current_min_update_id - 1
                print(
                    f"No recent {table['name']} rows in SQLite; using updateId "
                    f"{min_update_id} as the inclusive fetch boundary"
                )
            else:
                # Include the earliest update batch represented in SQLite; a strict `>`
                # would skip other rows from that same batch that may be missing locally.
                min_update_id -= 1
        else:
            min_update_id = current_min_update_id

        query = table["fetch_query"].format(
            min_update_id=min_update_id,
            date_threshold=date_threshold
        )
        data = fetch_recent_data(query)

        if data:
            upsert_data(table["name"], data, table["columns"], db_path=staging_path)
            print(f"Fetched and imported {len(data)} records into {table['name']} of the staging database")
        else:
            print(f"No new {table['name']} records found")

    print("\n" + "=" * 60)
    populate_country_iso_codes(staging_path)

    print("Recent data loaded into staging database.")
    print("=" * 60)


if __name__ == "__main__":
    main()
