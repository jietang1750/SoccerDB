#!/usr/bin/env python3
"""
Update or insert data into SoccerDB SQLite database from MySQL excel4soccer.
"""

import csv
import sqlite3
import mysql.connector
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


def fetch_data(query, batch_size=2000):
    """
    Universal function to fetch data from MySQL database.

    Args:
        query: SQL query string to execute

    Yields:
        Batches of dictionaries containing query results
    """
    conn = get_mysql_connection()
    try:
        cursor = conn.cursor(dictionary=True, buffered=False)
        cursor.execute(query)
        while True:
            batch = cursor.fetchmany(batch_size)
            if not batch:
                break
            yield batch
    finally:
        # Closing an unbuffered cursor with unread rows raises "Unread result found".
        # Closing the connection releases the server result without masking the original error.
        conn.close()


def upsert_data(table_name, batches, columns=None, db_path=None):
    """
    Universal function to insert or update data in SQLite database.

    Args:
        table_name: Name of the target SQLite table
        batches: Iterable batches of dictionaries containing records
        columns: Optional list of column names (defaults to dict keys)
    """
    conn = get_sqlite_connection(db_path)
    cursor = conn.cursor()
    count = 0
    try:
        for batch in batches:
            if not batch:
                continue
            batch_columns = columns or list(batch[0].keys())
            column_names = ", ".join(batch_columns)
            values_template = ", ".join(["?"] * len(batch_columns))
            values = ([row.get(col) for col in batch_columns] for row in batch)
            cursor.executemany(
                f'INSERT OR REPLACE INTO "{table_name}" ({column_names}) VALUES ({values_template})',
                values,
            )
            count += len(batch)
        conn.commit()
        return count
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
        close_batches = getattr(batches, "close", None)
        if close_batches is not None:
            close_batches()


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


def load_database(db_path):
    """Load all source data into a staging SQLite database."""
    # Update UpdateId table
    print("Fetching UpdateId data from MySQL...")
    data = fetch_data("SELECT * FROM excel4soccer.UpdateId")
    count = upsert_data("UpdateId", data, ["updateId", "updateContent", "updateDateTime", "dataSet"], db_path=db_path)
    print(f"Fetched and imported {count} records into UpdateId of the staging database")

    # Update Country table
    print("\nFetching Country data from MySQL...")
    query = """
        SELECT
            id as countryId,
            code as countryCode,
            alternateCode as alternateCountryCode,
            countryName,
            alternateCountryName1,
            alternateCountryName2,
            displayName as displayCountryName,
            shortDisplayName as shortDisplayCountryName,
            continent,
            federation,
            FIFA as isFIFA,
            updateId
        FROM excel4soccer.FIFACountry
    """
    data = fetch_data(query)
    columns = [
        "countryId", "countryCode", "alternateCountryCode", "countryName",
        "alternateCountryName1", "alternateCountryName2", "displayCountryName",
        "shortDisplayCountryName", "continent", "federation", "isFIFA", "updateId"
    ]
    count = upsert_data("Country", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Country of the staging database")
    populate_country_iso_codes(db_path)

    # Update Leagues table
    print("\nFetching Leagues data from MySQL...")
    query = """
        SELECT 
            id AS leagueId, alternateId AS alternateLeagueId,
            name as leagueName,
            abbreviation as leagueAbbreviation,
            shortName as leagueShortName,
            midsizeName,
            slug as leagueSlug,
            updateId
        FROM
            excel4soccer.Leagues
        UNION
        SELECT DISTINCT
            s.leagueId AS leagueId,
            NULL AS alternateLeagueId,
            NULL AS leagueName,
            NULL AS leagueAbbreviation,
            NULL AS leagueShortName,
            NULL AS midsizeName,
            NULL AS leagueSlug,
            NULL AS updateId
        FROM excel4soccer.SeasonTypeLeagueId s
        LEFT JOIN excel4soccer.Leagues l ON l.id = s.leagueId
        WHERE s.leagueId IS NOT NULL AND l.id IS NULL
        UNION
        SELECT DISTINCT
            f.leagueId,
            NULL, NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.Fixtures f
        LEFT JOIN excel4soccer.Leagues l ON l.id = f.leagueId
        WHERE f.leagueId IS NOT NULL AND l.id IS NULL;
    """
    data = fetch_data(query)
    columns = [
        "leagueId", "alternateLeagueId", "leagueName", "leagueAbbreviation",
        "leagueShortName", "midsizeName", "leagueSlug", "updateId"
    ]
    count = upsert_data("Leagues", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Leagues of the staging database")

    # Update SeasonInfo table
    print("\nFetching SeasonInfo data from MySQL...")
    query = """
           SELECT 
            s.typeId AS seasonTypeId,
            s.year,
            s.seasonName,
            s.seasonSlug as seasonNameSlug,
            s.leagueId,
            s.matches as totalMatches,
            s.teams as totalTeams,
            s.isInternational,
            s.countryId,
            st.updateId
        FROM
            excel4soccer.SeasonTypeLeagueId s
        join
            SeasonType st on st.typeId = s.typeId
        UNION
        SELECT DISTINCT f.seasonType, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.Fixtures f
        LEFT JOIN excel4soccer.SeasonTypeLeagueId s ON s.typeId = f.seasonType
        WHERE f.seasonType IS NOT NULL AND s.typeId IS NULL
        UNION
        SELECT DISTINCT p.seasonType, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.PlayerStatsDB p
        LEFT JOIN excel4soccer.SeasonTypeLeagueId s ON s.typeId = p.seasonType
        WHERE p.seasonType IS NOT NULL AND s.typeId IS NULL
        UNION
        SELECT DISTINCT p.seasonType, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.PlayerInTeam p
        LEFT JOIN excel4soccer.SeasonTypeLeagueId s ON s.typeId = p.seasonType
        WHERE p.seasonType IS NOT NULL AND s.typeId IS NULL
        UNION
        SELECT DISTINCT p.seasonType, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.Standings p
        LEFT JOIN excel4soccer.SeasonTypeLeagueId s ON s.typeId = p.seasonType
        WHERE p.seasonType IS NOT NULL AND s.typeId IS NULL; 
    """
    data = fetch_data(query)
    columns = [
        "seasonTypeId", "year", "seasonName", "seasonNameSlug", "leagueId",
        "totalMatches", "totalTeams", "isInternational", "countryId", "updateId"
    ]
    count = upsert_data("SeasonInfo", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into SeasonInfo of the staging database")

    # Update StatusTupe` table
    print("\nFetching StatusType data from MySQL...")
    query = """
        SELECT 
            id AS statusTypeId,
            name AS statusName,
            state AS statusState,
            updateId
        FROM
            excel4soccer.StatusType; 
    """
    data = fetch_data(query)
    columns = [
        "statusTypeId", "statusName", "statusState", "updateId"
    ]
    count = upsert_data("StatusType", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into StatusType of the staging database")

    # Update Venue table
    print("\nFetching Venue data from MySQL...")
    query = """
        SELECT 
            id AS venueId,
            fullName AS venueFullName,
            shortName AS venueShortName,
            capacity AS venueCapacity,
            city AS venueCity,
            country AS venueCountry,
            updateId
        FROM
            excel4soccer.Venues
        UNION
        SELECT DISTINCT
            f.venueId,
            NULL, NULL, NULL, NULL, NULL, NULL
        FROM excel4soccer.Fixtures f
        LEFT JOIN excel4soccer.Venues v ON v.id = f.venueId
        WHERE f.venueId IS NOT NULL AND v.id IS NULL;
    """
    data = fetch_data(query)
    columns = [
        "venueId", "venueFullName", "venueShortName", "venueCapacity",
        "venueCity", "venueCountry",
        "updateId"
    ]
    count = upsert_data("Venue", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Venue of the staging database")

    # Update TeamInfo table
    print("\nFetching TeamInfo data from MySQL...")
    query = """
        SELECT 
            teamId,
            location AS teamLocation,
            name AS teamName,
            abbreviation AS teamAbbreviation,
            displayName AS teamDisplayName,
            shortDisplayName AS teamShortDisplayName,
            slug AS teamSlug,
            logoURL AS teamLogoURL,
            color AS teamColor,
            alternateColor AS teamAlternateColor,
            venueId AS homeVenueId,
            countryId AS homeCountryId,
            isCountry,
            updateId
        FROM
            excel4soccer.Teams2;
    """
    data = fetch_data(query)
    columns = [
        "teamId", "teamLocation", "teamName", "teamAbbreviation", "teamDisplayName",
        "teamShortDisplayName", "teamSlug", "teamLogoURL", "teamColor", "teamAlternateColor",
        "homeVenueId", "homeCountryId", "isCountry", "updateId"
    ]
    count = upsert_data("TeamInfo", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into TeamInfo of the staging database")

    # Update PlayersIndex table
    print("\nFetching PlayersIndex data from MySQL...")
    query = """
        SELECT 
            id AS playerId,
            displayName,
            updateId
        FROM
            excel4soccer.Athletes;
    """
    data = fetch_data(query)
    columns = [
        "playerId", "displayName", "updateId"
    ]
    count = upsert_data("PlayersIndex", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into PlayersIndex of the staging database")

    # Update Fixtures table
    print("\nFetching Fixtures data from MySQL...")
    query = """
        SELECT 
            eventId,
            seasonType as seasonTypeId,
            leagueId,
            date,
            venueId,
            attendance,
            statusId as statusTypeId,
            clock as clockValue,
            displayClock,
            homeTeamId,
            awayTeamId,
            homeTeamScore,
            awayTeamScore,
            homeTeamShootoutScore,
            awayTeamShootoutScore,
            homeTeamForm,
            awayTeamForm,
            updateId
        FROM
            excel4soccer.Fixtures;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "seasonTypeId", "leagueId", "date", "venueId", "attendance",
        "statusTypeId", "clockValue", "displayClock",
        "homeTeamId", "awayTeamId", "homeTeamScore", "awayTeamScore",
        "homeTeamShootoutScore", "awayTeamShootoutScore", "homeTeamForm",
        "awayTeamForm", "updateId"
    ]
    count = upsert_data("Fixtures", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Fixtures of the staging database")

    # Update TeamStats table
    print("\nFetching TeamStats data from MySQL...")
    query = """
        SELECT 
            t.eventId,
            t.teamId,
            t.teamOrder,
            if (t.teamOrder=0, 'home','away') as homeAway,
            t.possessionPct,
            t.foulsCommitted,
            t.yellowCards,
            t.redCards,
            t.offsides,
            t.wonCorners,
            t.saves,
            t.totalShots,
            t.shotsOnTarget,
            t.shotPct,
            t.penaltyKickGoals,
            t.penaltyKickShots,
            t.accuratePasses,
            t.totalPasses,
            t.passPct,
            t.accurateCrosses,
            t.totalCrosses,
            t.crossPct,
            t.accurateLongBalls,
            t.longballPct,
            t.blockedShots,
            t.effectiveTackles,
            t.totalTackles,
            t.tacklePct,
            t.interceptions,
            t.effectiveClearance,
            t.totalClearance,
            t.goalAssists,
            t.totalGoals,
            t.goalDifference,
            t.goalsConceded,
            t.updateId
        FROM
            excel4soccer.TeamStats t
                INNER JOIN
            (SELECT 
                f.eventId
            FROM
                excel4soccer.Fixtures f 
            WHERE
                f.statusId=28) a ON a.eventId = t.eventId
        where possessionPct != -1
        ORDER BY t.eventId, t.teamOrder;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "teamId", "teamOrder", "homeAway", "possessionPct",
        "foulsCommitted", "yellowCards", "redCards", "offsides", "wonCorners",
        "saves", "totalShots", "shotsOnTarget", "shotPct", "penaltyKickGoals",
        "penaltyKickShots", "accuratePasses", "totalPasses", "passPct",
        "accurateCrosses", "totalCrosses", "crossPct", "accurateLongBalls",
        "longballPct", "blockedShots", "effectiveTackles",
        "totalTackles", "tacklePct", "interceptions", "effectiveClearance",
        "totalClearance", "goalAssists", "totalGoals", "goalDifference",
        "goalsConceded", "updateId"
    ]
    count = upsert_data("TeamStats", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into TeamStats of the staging database")

    # Update PlayerInfo table
    print("\nFetching PlayerInfo data from MySQL...")
    query = """
        SELECT 
            p.id AS playerId,
            p.firstName,
            p.middleName,
            p.lastName,
            p.displayName,
            p.weight,
            p.height,
            p.age,
            p.dateOfBirth,
            IF(fc.id IS NULL,
                IF(p.flag_alt LIKE 'Sint Maarten',
                    'SXM',
                    IF(p.flag_alt LIKE 'Netherlands Antilles',
                        'ANT',
                        IF(p.flag_alt LIKE 'Bonaire', 'BES', ''))),
                fc.code) AS citizenshipCountryAbbreviation,
            IF(fc.id IS NULL,
                IF(p.flag_alt LIKE 'Sint Maarten',
                    'Sint Maarten',
                    IF(p.flag_alt LIKE 'Netherlands Antilles',
                        'Netherlands Antilles',
                        IF(p.flag_alt LIKE 'Bonaire',
                            'Bonaire',
                            'none'))),
                fc.countryName) AS citizenship,
            IF(fc.id IS NULL, 0, fc.id) AS countryId,
            p.positionDisplayName,
            p.updateId
        FROM
            excel4soccer.PlayerDB p
                LEFT JOIN
            excel4soccer.FIFACountry fc ON fc.code = p.citizenshipCountryAbbreviation
                OR p.flag_alt = fc.countryName
                OR p.flag_alt = fc.alternateCountryName1
        ORDER BY playerId;
    """
    data = fetch_data(query)
    columns = [
        "playerId", "firstName", "middleName", "lastName", "displayName",
        "weight", "height", "age", "dateOfBirth", "citizenshipCountryAbbreviation",
        "citizenship", "countryId", "positionDisplayName", "updateId"
    ]
    count = upsert_data("PlayerInfo", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into PlayerInfo of the staging database")

    # Update PlayerStatsByMatch table
    print("\nFetching PlayerStatsByMatch data from MySQL...")
    query = """
        SELECT 
            eventId,
            teamId,
            athleteId AS playerId,
            appearances,
            subIns,
            foulsCommitted,
            foulsSuffered,
            yellowCards,
            redCards,
            ownGoals,
            offsides,
            goalAssists,
            shotsOnTarget,
            totalShots,
            totalGoals,
            goalsConceded,
            shotsFaced,
            saves,
            updateId
        FROM
            excel4soccer.PlayerStats;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "teamId", "playerId", "appearances", "subIns", "foulsCommitted",
        "foulsSuffered", "yellowCards", "redCards", "ownGoals", "offsides",
        "goalAssists", "shotsOnTarget", "totalShots", "totalGoals", "goalsConceded",
        "saves", "shotsFaced", "updateId"
    ]
    count = upsert_data("PlayerStatsByMatch", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into PlayerStatsByMatch of the staging database")

    # Update PlayerStatsBySeason table
    print("\nFetching PlayerStatsBySeason data from MySQL...")
    query = """
        SELECT 
            id as playerId,
            seasonType as seasonTypeId,
            appearances_value as appearances,
            subIns_value as subIns,
            foulsCommitted_value as foulsCommitted,
            foulsSuffered_value as foulsSuffered,
            redCards_value as redCards,
            yellowCards_value as yellowCards,
            ownGoals_value as ownGoals,
            offsides_value as offsides,
            goalAssists_value as goalAssists,
            shotsOnTarget_value as shotsOnTarget,
            totalShots_value as totalShots,
            totalGoals_value as totalGoals,
            saves_value as saves,
            shotsFaced_value as shotsFaced,
            goalsConceded_value as goalsConceded,
            updateId
        FROM
            excel4soccer.PlayerStatsDB;
    """
    data = fetch_data(query)
    columns = [
        "playerId", "seasonTypeId", "appearances", "subIns", "foulsCommitted",
        "foulsSuffered", "redCards", "yellowCards", "ownGoals", "offsides",
        "goalAssists", "shotsOnTarget", "totalShots", "totalGoals", "saves",
        "shotsFaced", "goalsConceded", "updateId"
    ]
    count = upsert_data("PlayerStatsBySeason", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into PlayerStatsBySeason of the staging database")

    # Update Lineup table
    print("\nFetching Lineup data from MySQL...")
    query = """
        SELECT 
            tr.eventId,
            f.seasonType AS seasonTypeId,
            tr.teamId,
            tr.uniformType,
            tr.uniformColor,
            IF(tr.homeAway = 'home', 0, 1) AS teamOrder,
            tr.homeAway,
            tr.winner,
            tr.formation,
            tr.starter,
            tr.jersey,
            tr.athleteId as playerId,
            tr.athleteDisplayName,
            tr.position,
            tr.formationPlace,
            tr.subbedIn,
            tr.subbedInForAthleteId,
            IF(at1.displayName IS NULL,
                '',
                at1.displayName) AS subbedInForAthleteName,
            if (tr.subbedInForAthleteJersey = -1,"",tr.subbedInForAthleteJersey) as subbedInForAthleteJersey,
            IF(a.clockValue IS NULL,
                '',
                a.clockValue) AS subbedInClockValue,
            IF(a.clockDisplayValue IS NULL,
                '',
                a.clockDisplayVAlue) AS subbedInClockDisplayValue,
            tr.subbedOut,
            tr.subbedOutForAthleteId,
            IF(at2.displayName IS NULL,
                '',
                at2.displayName) AS subbedOutForAthleteName,
            if (tr.subbedOutForAthleteJersey = -1,"",tr.subbedOutForAthleteJersey) as subbedOutForAthleteJersey,
            IF(a.clockValue IS NULL,
                '',
                a.clockValue) AS subbedOutClockValue,
            IF(a.clockDisplayValue IS NULL,
                '',
                a.clockDisplayVAlue) AS subbedOutClockDisplayValue,
            tr.updateId
        FROM
            excel4soccer.TeamRoster tr
                LEFT JOIN
            (SELECT 
                k1.eventId,
                    k1.teamId,
                    k1.clockValue,
                    k1.clockDisplayValue,
                    k2.participant,
                    k2.keyEventOrder
            FROM
                excel4soccer.KeyEvents k1
            LEFT JOIN excel4soccer.KeyEventParticipants k2 ON k1.keyEventId = k2.keyEventId
            WHERE
                k1.typeId = 76) a ON tr.athleteDisplayName = a.participant
                AND a.eventId = tr.eventId
                LEFT JOIN
            excel4soccer.Athletes at1 ON at1.id = subbedInForAthleteId
                LEFT JOIN
            excel4soccer.Athletes at2 ON at2.id = subbedOutForAthleteId
                JOIN
            excel4soccer.Fixtures f ON f.eventId = tr.eventId
            /*where f.seasonType =13481*/
        ORDER BY tr.eventId , tr.homeAway DESC , tr.starter DESC , tr.formationPlace , tr.jersey;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "seasonTypeId", "teamId", "uniformType", "uniformColor",
        "teamOrder", "homeAway", "winner", "formation", "starter",
        "jersey", "playerId", "athleteDisplayName", "position", "formationPlace",
        "subbedIn", "subbedInForAthleteId", "subbedInForAthleteName",
        "subbedInForAthleteJersey", "subbedInClockValue",
        "subbedInClockDisplayValue", "subbedOut", "subbedOutForAthleteId",
        "subbedOutForAthleteName", "subbedOutForAthleteJersey",
        "subbedOutClockValue", "subbedOutClockDisplayValue", "updateId"
    ]
    count = upsert_data("Lineup", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Lineup of the staging database")

    # Update TeamRoster table
    print("\nFetching TeamRoster data from MySQL...")
    query = """
        SELECT 
            pt.athleteId AS playerId,
            pt.playerDisplayName,
            if (pt.jersey = -1,"",pt.jersey) as jersey,
            if (p.name IS NULL, "", p.name) AS position,
            pt.teamId,
            pt.teamName,
            pt.seasonType AS seasonTypeId,
            pt.seasonYear AS year,
            pt.seasonName,
            pt.league AS midSizeName,
            pt.hasStats,
            cast(pt.timestamp as datetime) AS rosterUpdateTimestamp,
            pt.updateId
        FROM
            excel4soccer.PlayerInTeam pt
                JOIN
            (SELECT 
                x.*
            FROM
                (SELECT 
                teamId, seasonType, MAX(updateId) AS updateId
            FROM
                excel4soccer.PlayerInTeam
            GROUP BY teamId , seasonType) x ) a ON a.updateId = pt.updateId and a.teamId=pt.teamId and a.seasonType = pt.seasonType
                left JOIN
            excel4soccer.PositionType p ON p.id = pt.positionId
        ORDER BY a.updateId;
    """
    data = fetch_data(query)
    columns = [
        "playerId", "playerDisplayName", "jersey", "position", "teamId",
        "teamName", "seasonTypeId",
        "year", "seasonName", "midSizeName", "hasStats", "rosterUpdateTimestamp",
        "updateId"
    ]
    count = upsert_data("TeamRoster", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into TeamRoster of the staging database")

    # Update KeyEvents table
    print("\nFetching KeyEvents data from MySQL...")
    query = """
        SELECT 
            ke.keyEventId,
            ke.eventId,
            ke.keyEventOrder,
            kt.keyEventName,
            ke.period,
            ke.clockValue,
            ke.clockDisplayValue,
            ke.scoringPlay,
            ke.shootout,
            ke.keyEventText,
            ke.keyEventShortText,
            ke.teamId,
            t.displayName AS teamTeam,
            if (kpa.athleteId IS NULL, NULL, kpa.athleteId) AS playerId,
            if (kpa.athleteId IS NULL, "",kpa.participant) AS participant,
            ke.goalPositionX,
            ke.goalPositionY,
            ke.fieldPositionX,
            ke.fieldPositionY,
            ke.fieldPosition2X,
            ke.fieldPosition2Y,
            ke.updateId
        FROM
            excel4soccer.KeyEvents ke
                JOIN
            excel4soccer.KeyEventType kt ON kt.keyEventId = ke.typeId
                JOIN
            excel4soccer.Teams2 t ON t.teamid = ke.teamId
                LEFT JOIN
            (SELECT 
                kp.*, tr.athleteId
            FROM
                excel4soccer.KeyEventParticipants kp
            LEFT JOIN TeamRoster tr ON tr.eventId = kp.eventId
                AND kp.participant = tr.athleteDisplayName) kpa ON kpa.keyEventId = ke.keyEventId
        ORDER BY ke.eventId , ke.keyEventOrder;
    """
    data = fetch_data(query)
    columns = [
        "keyEventId", "eventId", "keyEventOrder", "keyEventName", "period",
        "clockValue", "clockDisplayValue", "scoringPlay", "shootout",
        "keyEventText", "keyEventShortText", "teamId", "teamTeam",
        "playerId", "participant",
        "goalPositionX", "goalPositionY", "fieldPositionX", "fieldPositionY",
        "fieldPosition2X", "fieldPosition2Y", "updateId"
    ]
    count = upsert_data("KeyEvents", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into KeyEvents of the staging database")

    # Update Commentary table
    print("\nFetching Commentary data from MySQL...")
    query = """
        SELECT 
            c.eventId,
            f.seasonType AS seasonTypeId,
            sl.seasonName,
            sl.leagueId,
            sl.midsizeName,
            sl.leagueName,
            t1.name AS homeTeamName,
            t2.name AS awayTeamName,
            c.commentaryOrder,
            c.clockValue,
            c.clockDisplayValue,
            c.commentaryText,
            NULL AS keyEventId,
            c.updateId
        FROM
            excel4soccer.Commentary c
                JOIN
            excel4soccer.Fixtures f ON f.eventId = c.eventId
                JOIN
            excel4soccer.Teams2 t1 ON t1.teamId = f.homeTeamId
                JOIN
            excel4soccer.Teams2 t2 ON t2.teamId = f.awayTeamId
                JOIN
            excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = f.seasonType
            order by c.eventId, c.commentaryOrder;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "seasonTypeId", "seasonName", "leagueId", "midsizeName",
        "leagueName", "homeTeamName", "awayTeamName", "commentaryOrder",
        "clockValue", "clockDisplayValue", "commentaryText", "keyEventId",
        "updateId"
    ]
    count = upsert_data("Commentary", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Commentary of the staging database")

    # Update Details table
    print("\nFetching Details data from MySQL...")
    query = """
        SELECT 
            d.eventId,
            f.seasonType AS seasonTypeId,
            sl.seasonName,
            sl.leagueId,
            sl.midsizeName,
            sl.leagueName,
            d.teamId,
            t.name AS teamName,
            d.detailOrder,
            kt.keyEventName,
            d.clockValue,
            d.clockDisplayValue,
            IF(d.athletesInvolved = - 1,
                NULL,
                a.id) AS playerId,
            IF(d.athletesInvolved = - 1,
                'TBD',
                a.displayName) AS playerDisplayName,
            d.scoringPlay,
            d.scoreValue,
            d.yellowCard,
            d.redCard,
            d.penaltyKick,
            d.ownGoal,
            d.shootout,
            d.updateId
        FROM
            excel4soccer.Details d
                JOIN
            excel4soccer.Fixtures f ON f.eventId = d.eventId
                JOIN
            excel4soccer.Teams2 t ON t.teamId = d.teamId
                JOIN
            excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = f.seasonType
                LEFT JOIN
            excel4soccer.KeyEventType kt on kt.keyEventId = d.typeId
                LEFT JOIN
            excel4soccer.Athletes a ON a.id = d.athletesInvolved;
    """
    data = fetch_data(query)
    columns = [
        "eventId", "seasonTypeId", "seasonName", "leagueId", "midsizeName",
        "leagueName", "teamId", "teamName", "detailOrder",
        "keyEventName", "clockValue", "clockDisplayValue",
        "playerId", "playerDisplayName", "scoringPlay",
        "scoreValue", "yellowCard", "redCard", "penaltyKick", "ownGoal",
        "shootout", "updateId"
    ]
    count = upsert_data("Details", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Details of the staging database")

    # Update Standings table
    print("\nFetching Standings data from MySQL...")
    query = """
        SELECT 
            s.year,
            s.seasonType AS seasonTypeId,
            sl.seasonName,
            sl.leagueId,
            sl.midsizeName,
            sl.leagueName,
            s.teamId,
            t.name AS teamName,
            s.gamesPlayed,
            s.losses,
            s.pointDifferential,
            s.points,
            s.pointsAgainst,
            s.pointsFor,
            s.streak,
            s.ties,
            s.wins,
            s.awayGamesPlayed,
            s.awayLosses,
            s.awayPointsAgainst,
            s.awayPointsFor,
            s.awayTies,
            s.awayWins,
            s.deductions,
            s.homeGamesPlayed,
            s.homeLosses,
            s.homePointsAgainst,
            s.homePointsFor,
            s.homeTies,
            s.homeWins,
            s.ppg,
            s.teamRank,
            s.rankChange,
            s.timeStamp,
            s.updateId
        FROM
            excel4soccer.Standings s
                JOIN
            excel4soccer.Teams2 t ON t.teamId = s.teamId
                JOIN
            excel4soccer.SeasonTypeLeagueId sl ON sl.typeId = s.seasonType;
    """
    data = fetch_data(query)
    columns = [
        "year", "seasonTypeId", "seasonName", "leagueId", "midsizeName",
        "leagueName", "teamId", "teamName",
        "gamesPlayed", "losses", "pointDifferential",
        "points", "pointsAgainst", "pointsFor", "streak", "ties", "wins",
        "awayGamesPlayed", "awayLosses", "awayPointsAgainst", "awayPointsFor",
        "awayTies", "awayWins", "deductions", "homeGamesPlayed", "homeLosses",
        "homePointsAgainst", "homePointsFor", "homeTies", "homeWins", "ppg",
        "teamRank", "rankChange", "timeStamp", "updateId"
    ]
    count = upsert_data("Standings", data, columns, db_path=db_path)
    print(f"Fetched and imported {count} records into Standings of the staging database")


def main():
    """Build a staging database and publish it only after a successful load."""
    project_dir = Path(__file__).resolve().parent
    database_path = project_dir / "SoccerDB" / "SoccerDB.db"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path = project_dir / "soccer_schema.sql"

    with tempfile.NamedTemporaryFile(
        prefix=".SoccerDB-", suffix=".staging.db", dir=database_path.parent, delete=False
    ) as staging_file:
        staging_path = Path(staging_file.name)

    try:
        connection = get_sqlite_connection(staging_path)
        try:
            connection.executescript(schema_path.read_text(encoding="utf-8"))
        finally:
            connection.close()

        load_database(staging_path)
        print("Successfully loaded data into staging database.  Now transfer data into SoccerDB.")

        sidecars = [Path(f"{database_path}{suffix}") for suffix in ("-wal", "-shm", "-journal")]
        if any(path.exists() for path in sidecars):
            raise RuntimeError(
                "Cannot safely replace the active database while SQLite sidecar files exist"
            )
        if database_path.exists():
            database_mode = database_path.stat().st_mode & 0o777
            os.chmod(staging_path, database_mode)

        os.replace(staging_path, database_path)
        print(f"Database refresh completed: {database_path}")
    finally:
        for path in (
            staging_path,
            Path(f"{staging_path}-journal"),
            Path(f"{staging_path}-wal"),
            Path(f"{staging_path}-shm"),
        ):
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
