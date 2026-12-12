#!/usr/bin/env python3
"""Serve a date- and league-selectable soccer match browser."""

from datetime import date, datetime, time, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import re
from string import Template
from urllib.parse import parse_qs, urlencode, urlsplit


PROJECT_DIR = Path(__file__).resolve().parent
DATABASE_PATH = PROJECT_DIR / "SoccerDB" / "SoccerDB.db"
PAGE_PATH = PROJECT_DIR / "web" / "templates" / "index.html"
SEASON_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "seasons.html"
SEASON_MATCHES_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "season_matches.html"
MATCH_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "match.html"
SEASON_LEAGUE_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "season_league.html"
SEASON_STANDINGS_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "season_standings.html"
SEASON_PLAYER_STATS_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "season_player_stats.html"
PLAYER_BIO_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "player_bio.html"
TEAM_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "team.html"
TEAM_MATCHES_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "team_matches.html"
TEAM_SQUAD_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "team_squad.html"
FLAGS_DIR = PROJECT_DIR / "SoccerDB" / "assets" / "Country_flags"
RED_CARD_IMAGE_PATH = PROJECT_DIR / "SoccerDB" / "assets" / "red_card.png"


def database_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{DATABASE_PATH}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def date_range(match_date: date) -> tuple[str, str]:
    start = datetime.combine(match_date, time.min).isoformat(sep=" ")
    end = datetime.combine(match_date + timedelta(days=1), time.min).isoformat(sep=" ")
    return start, end


def get_leagues(match_date: date) -> list[sqlite3.Row]:
    """Return the competitions represented in the database for a date."""
    start, end = date_range(match_date)
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT DISTINCT
                f.leagueId AS league_id,
                CASE
                    WHEN f.leagueId IS NULL THEN 'Unknown competition'
                    ELSE COALESCE(NULLIF(l.leagueName, ''), 'Unknown competition (#' || f.leagueId || ')')
                END AS league_name
            FROM Fixtures f
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            WHERE f.date >= ? AND f.date < ?
            ORDER BY league_name COLLATE NOCASE
            """,
            (start, end),
        ).fetchall()
    finally:
        connection.close()


def get_season_years() -> list[str]:
    """Return the distinct season years represented in the season table."""
    connection = database_connection()
    try:
        rows = connection.execute(
            """
            SELECT DISTINCT CAST(year AS TEXT) AS season_year
            FROM SeasonInfo
            WHERE year IS NOT NULL AND TRIM(CAST(year AS TEXT)) <> ''
            ORDER BY CAST(year AS INTEGER) DESC, season_year DESC
            """
        ).fetchall()
        return [row["season_year"] for row in rows]
    finally:
        connection.close()


def get_leagues_for_season_year(
    season_year: str,
    season_scope: str = "all",
    country_filter: str = "all",
) -> list[sqlite3.Row]:
    """Return competitions represented by seasons for the selected year."""
    where = "CAST(si.year AS TEXT) = ?"
    params: list[object] = [season_year]
    if season_scope == "international":
        where += " AND si.isInternational = 1"
    elif season_scope == "domestic":
        where += " AND si.isInternational = 0"
    if country_filter != "all":
        where += " AND si.countryId = ?"
        params.append(int(country_filter))
    connection = database_connection()
    try:
        return connection.execute(
            f"""
            SELECT DISTINCT
                si.leagueId AS league_id,
                CASE
                    WHEN si.leagueId IS NULL THEN 'Unknown competition'
                    ELSE COALESCE(NULLIF(l.leagueName, ''), 'Unknown competition (#' || si.leagueId || ')')
                END AS league_name
            FROM SeasonInfo si
            LEFT JOIN Leagues l ON l.leagueId = si.leagueId
            WHERE {where}
            ORDER BY league_name COLLATE NOCASE
            """,
            params,
        ).fetchall()
    finally:
        connection.close()


def get_countries_for_season_year(
    season_year: str,
    season_scope: str = "all",
    league_filter: str = "all",
) -> list[sqlite3.Row]:
    """Return countries represented by seasons for the selected year."""
    where = "CAST(si.year AS TEXT) = ? AND si.countryId IS NOT NULL"
    params: list[object] = [season_year]
    if season_scope == "international":
        where += " AND si.isInternational = 1"
    elif season_scope == "domestic":
        where += " AND si.isInternational = 0"
    if league_filter == "unknown":
        where += " AND si.leagueId IS NULL"
    elif league_filter != "all":
        where += " AND si.leagueId = ?"
        params.append(int(league_filter))
    connection = database_connection()
    try:
        return connection.execute(
            f"""
            SELECT DISTINCT
                si.countryId AS country_id,
                COALESCE(NULLIF(c.countryName, ''), 'Country #' || si.countryId)
                    AS country_name
            FROM SeasonInfo si
            LEFT JOIN Country c ON c.countryId = si.countryId
            WHERE {where}
            ORDER BY country_name COLLATE NOCASE
            """,
            params,
        ).fetchall()
    finally:
        connection.close()


def get_matches(match_date: date, league_filter: str = "all") -> list[sqlite3.Row]:
    """Return all matches on a date, optionally limited to one competition."""
    start, end = date_range(match_date)
    where = "f.date >= ? AND f.date < ?"
    params: list[object] = [start, end]
    if league_filter == "unknown":
        where += " AND f.leagueId IS NULL"
    elif league_filter != "all":
        where += " AND f.leagueId = ?"
        params.append(int(league_filter))

    connection = database_connection()
    try:
        return connection.execute(
            f"""
            SELECT
                f.eventId,
                f.date,
                COALESCE(l.leagueName, 'Unknown competition') AS league_name,
                si.seasonName AS season_name,
                COALESCE(home.teamDisplayName, home.teamName, 'Unknown home team') AS home_team,
                home.teamAbbreviation AS home_abbreviation,
                home.teamLogoURL AS home_logo,
                f.homeTeamId AS home_team_id,
                COALESCE(away.teamDisplayName, away.teamName, 'Unknown away team') AS away_team,
                away.teamAbbreviation AS away_abbreviation,
                away.teamLogoURL AS away_logo,
                f.awayTeamId AS away_team_id,
                f.homeTeamScore AS home_score,
                f.awayTeamScore AS away_score,
                s.statusName AS status_name,
                s.statusState AS status_state,
                f.displayClock,
                v.venueFullName AS venue_name,
                f.attendance,
                f.seasonTypeId
            FROM Fixtures f
            LEFT JOIN SeasonInfo si ON si.seasonTypeId = f.seasonTypeId
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            LEFT JOIN TeamInfo home ON home.teamId = f.homeTeamId
            LEFT JOIN TeamInfo away ON away.teamId = f.awayTeamId
            LEFT JOIN StatusType s ON s.statusTypeId = f.statusTypeId
            LEFT JOIN Venue v ON v.venueId = f.venueId
            WHERE {where}
            ORDER BY f.date, league_name, home_team, away_team
            """,
            params,
        ).fetchall()
    finally:
        connection.close()


def get_seasons_for_year(
    season_year: str,
    league_filter: str = "all",
    season_scope: str = "all",
    country_filter: str = "all",
) -> list[sqlite3.Row]:
    """Return season summaries for the selected year and optional league."""
    where = "CAST(si.year AS TEXT) = ?"
    params: list[object] = [season_year]
    if country_filter != "all":
        where += " AND si.countryId = ?"
        params.append(int(country_filter))
    if league_filter == "unknown":
        where += " AND si.leagueId IS NULL"
    elif league_filter != "all":
        where += " AND si.leagueId = ?"
        params.append(int(league_filter))
    if season_scope == "international":
        where += " AND si.isInternational = 1"
    elif season_scope == "domestic":
        where += " AND si.isInternational = 0"

    connection = database_connection()
    try:
        return connection.execute(
            f"""
            SELECT
                si.seasonTypeId AS season_type_id,
                si.leagueId AS league_id,
                COALESCE(NULLIF(si.seasonName, ''), 'Season ' || si.seasonTypeId) AS season_name,
                COALESCE(NULLIF(season_league.leagueName, ''), 'Unknown competition') AS league_name,
                COALESCE(NULLIF(season_league.midsizeName, ''), NULLIF(season_league.leagueName, ''), 'Unknown competition') AS league_midsize_name,
                c.isoAlpha2Code AS country_iso_alpha2,
                COALESCE(NULLIF(c.countryName, ''), '') AS country_name,
                si.totalMatches AS total_matches,
                si.isInternational AS is_international
            FROM SeasonInfo si
            LEFT JOIN Leagues season_league ON season_league.leagueId = si.leagueId
            LEFT JOIN Country c ON c.countryId = si.countryId
            WHERE {where}
            ORDER BY COALESCE(NULLIF(season_league.leagueName, ''), 'Unknown competition') COLLATE NOCASE,
                     season_name COLLATE NOCASE
            """,
            params,
        ).fetchall()
    finally:
        connection.close()


def get_season_detail(season_type_id: int) -> sqlite3.Row | None:
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT si.seasonTypeId AS season_type_id, CAST(si.year AS TEXT) AS season_year,
                   COALESCE(NULLIF(si.seasonName, ''), 'Season ' || si.seasonTypeId) AS season_name,
                   si.leagueId AS league_id,
                   COALESCE(NULLIF(l.leagueName, ''), 'Unknown competition') AS league_name,
                   COALESCE(NULLIF(l.midsizeName, ''), NULLIF(l.leagueName, ''), '') AS league_midsize_name,
                   si.totalMatches AS total_matches,
                   si.isInternational AS is_international,
                   COALESCE(NULLIF(c.countryName, ''), '') AS country_name,
                   c.isoAlpha2Code AS country_iso_alpha2
            FROM SeasonInfo si
            LEFT JOIN Leagues l ON l.leagueId = si.leagueId
            LEFT JOIN Country c ON c.countryId = si.countryId
            WHERE si.seasonTypeId = ?
            """,
            (season_type_id,),
        ).fetchone()
    finally:
        connection.close()


def get_matches_for_season(season_type_id: int) -> list[sqlite3.Row]:
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT
                f.eventId,
                f.date,
                COALESCE(l.leagueName, 'Unknown competition') AS league_name,
                si.seasonName AS season_name,
                COALESCE(home.teamDisplayName, home.teamName, 'Unknown home team') AS home_team,
                home.teamAbbreviation AS home_abbreviation,
                home.teamLogoURL AS home_logo,
                f.homeTeamId AS home_team_id,
                COALESCE(away.teamDisplayName, away.teamName, 'Unknown away team') AS away_team,
                away.teamAbbreviation AS away_abbreviation,
                away.teamLogoURL AS away_logo,
                f.awayTeamId AS away_team_id,
                f.homeTeamScore AS home_score,
                f.awayTeamScore AS away_score,
                s.statusName AS status_name,
                s.statusState AS status_state,
                f.displayClock,
                v.venueFullName AS venue_name,
                f.attendance,
                f.seasonTypeId
            FROM Fixtures f
            JOIN SeasonInfo si ON si.seasonTypeId = f.seasonTypeId
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            LEFT JOIN TeamInfo home ON home.teamId = f.homeTeamId
            LEFT JOIN TeamInfo away ON away.teamId = f.awayTeamId
            LEFT JOIN StatusType s ON s.statusTypeId = f.statusTypeId
            LEFT JOIN Venue v ON v.venueId = f.venueId
            WHERE f.seasonTypeId = ?
            ORDER BY f.date, league_name, home_team, away_team
            """,
            (season_type_id,),
        ).fetchall()
    finally:
        connection.close()


def get_standings_for_season(season_type_id: int) -> tuple[list[sqlite3.Row], str | None]:
    """Return the league table rows and their last-update time for a season."""
    connection = database_connection()
    try:
        standings = connection.execute(
            """
            SELECT teamRank AS team_rank,
                   COALESCE(NULLIF(t.teamDisplayName, ''), NULLIF(t.teamName, ''), s.teamName, 'Unknown team') AS team_name,
                   t.teamAbbreviation AS team_abbreviation, t.teamLogoURL AS team_logo,
                   gamesPlayed AS games_played,
                   wins, ties AS draws, losses, pointsFor AS goals_for,
                   pointsAgainst AS goals_against, pointDifferential AS goal_difference,
                   points
            FROM Standings s
            LEFT JOIN TeamInfo t ON t.teamId = s.teamId
            WHERE s.seasonTypeId = ?
            ORDER BY CASE WHEN s.teamRank IS NULL THEN 1 ELSE 0 END, s.teamRank,
                     s.points DESC, team_name COLLATE NOCASE
            """,
            (season_type_id,),
        ).fetchall()
        updated_at = connection.execute(
            """
            SELECT MAX(u.updateDateTime)
            FROM Standings s
            LEFT JOIN UpdateId u ON u.updateId = s.updateId
            WHERE s.seasonTypeId = ?
            """,
            (season_type_id,),
        ).fetchone()[0]
        return standings, updated_at
    finally:
        connection.close()


def get_player_stats_for_season(season_type_id: int) -> list[sqlite3.Row]:
    """Return per-player season statistics for a season."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT COALESCE(NULLIF(p.displayName, ''), NULLIF(pi.displayName, ''),
                            'Player #' || ps.playerId) AS player_name,
                   ps.playerId AS player_id,
                   pi.positionDisplayName AS position,
                   COALESCE(t.teamDisplayName, t.teamName, '') AS team_name,
                   t.teamAbbreviation AS team_abbreviation,
                   t.teamLogoURL AS team_logo,
                   ps.appearances, ps.subIns, ps.totalGoals, ps.goalAssists,
                   ps.totalShots, ps.shotsOnTarget, ps.foulsCommitted,
                   ps.yellowCards, ps.redCards
            FROM PlayerStatsBySeason ps
            LEFT JOIN PlayersIndex p ON p.playerId = ps.playerId
            LEFT JOIN PlayerInfo pi ON pi.playerId = ps.playerId
            LEFT JOIN TeamInfo t ON t.teamId = COALESCE(
                (
                    SELECT tr.teamId
                    FROM TeamRoster tr
                    WHERE tr.playerId = ps.playerId AND tr.seasonTypeId = ps.seasonTypeId
                    ORDER BY tr.hasStats DESC, tr.rosterUpdateTimestamp DESC
                    LIMIT 1
                ),
                (
                    SELECT ln.teamId
                    FROM Lineup ln
                    WHERE ln.playerId = ps.playerId AND ln.seasonTypeId = ps.seasonTypeId
                    ORDER BY ln.eventId DESC
                    LIMIT 1
                ),
                (
                    SELECT pm.teamId
                    FROM PlayerStatsByMatch pm
                    JOIN Fixtures f ON f.eventId = pm.eventId
                    WHERE pm.playerId = ps.playerId AND f.seasonTypeId = ps.seasonTypeId
                    ORDER BY f.date DESC
                    LIMIT 1
                )
            )
            WHERE ps.seasonTypeId = ?
            ORDER BY ps.totalGoals DESC, ps.appearances DESC, player_name COLLATE NOCASE
            """,
            (season_type_id,),
        ).fetchall()
    finally:
        connection.close()


def format_player_height(inches) -> str:
    """Convert a stored height in inches to centimeters and feet/inches."""
    try:
        value = float(inches)
    except (TypeError, ValueError):
        return "-"
    if not 40 <= value <= 120:
        return "-"
    total_inches = int(round(value))
    feet = total_inches // 12
    remaining = total_inches % 12
    centimeters = round(value * 2.54)
    return f"{centimeters} cm ({feet}'{remaining}{chr(34)})"


def format_player_weight(pounds) -> str:
    """Convert a stored weight in pounds to kilograms and pounds."""
    try:
        value = float(pounds)
    except (TypeError, ValueError):
        return "-"
    if not 70 <= value <= 400:
        return "-"
    kilograms = round(value * 0.45359237)
    return f"{kilograms} kg ({round(value)} lb)"


def format_date_of_birth(raw) -> str:
    """Format a stored date-of-birth string as day month year."""
    if not raw:
        return "-"
    try:
        parsed = date.fromisoformat(str(raw).split("T", 1)[0])
    except ValueError:
        return "-"
    return f"{parsed.day} {parsed.strftime('%B')} {parsed.year}"


def get_player_bio(player_id: int) -> sqlite3.Row | None:
    """Return biography fields for a single player with country flag data."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT COALESCE(NULLIF(pi.displayName, ''), 'Player #' || pi.playerId) AS player_name,
                   pi.firstName, pi.middleName, pi.lastName,
                   pi.weight, pi.height, pi.dateOfBirth,
                   pi.citizenship, pi.positionDisplayName,
                   c.countryName, c.isoAlpha2Code
            FROM PlayerInfo pi
            LEFT JOIN Country c ON c.countryId = pi.countryId
            WHERE pi.playerId = ?
            """,
            (player_id,),
        ).fetchone()
    finally:
        connection.close()


def get_match_brief(event_id: int) -> sqlite3.Row | None:
    """Return status and scoreline for a single match."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT f.eventId,
                   s.statusState AS status_state,
                   COALESCE(home.teamDisplayName, home.teamName, 'Unknown home team') AS home_team,
                   COALESCE(away.teamDisplayName, away.teamName, 'Unknown away team') AS away_team,
                   f.homeTeamScore AS home_score,
                   f.awayTeamScore AS away_score
            FROM Fixtures f
            LEFT JOIN StatusType s ON s.statusTypeId = f.statusTypeId
            LEFT JOIN TeamInfo home ON home.teamId = f.homeTeamId
            LEFT JOIN TeamInfo away ON away.teamId = f.awayTeamId
            WHERE f.eventId = ?
            """,
            (event_id,),
        ).fetchone()
    finally:
        connection.close()


def get_player_match_stats(event_id: int, player_id: int) -> sqlite3.Row | None:
    """Return a player's statistics for a single match, if recorded."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT totalGoals, goalAssists, totalShots, shotsOnTarget, offsides,
                   foulsCommitted, foulsSuffered, yellowCards, redCards, saves,
                   shotsFaced
            FROM PlayerStatsByMatch
            WHERE eventId = ? AND playerId = ?
            """,
            (event_id, player_id),
        ).fetchone()
    finally:
        connection.close()


def render_match_stats_section(match: sqlite3.Row, stats: sqlite3.Row) -> str:
    """Render a player's per-match statistics as a tile grid."""
    if match["home_score"] is not None and match["away_score"] is not None:
        context = (
            f"{match['home_team']} {match['home_score']} {chr(8211)} "
            f"{match['away_score']} {match['away_team']}"
        )
    else:
        context = f"{match['home_team']} vs {match['away_team']}"
    stat_items = [
        ("Goals", stats["totalGoals"]),
        ("Assists", stats["goalAssists"]),
        ("Shots", stats["totalShots"]),
        ("On target", stats["shotsOnTarget"]),
        ("Offsides", stats["offsides"]),
        ("Fouls", stats["foulsCommitted"]),
        ("Fouls drawn", stats["foulsSuffered"]),
        ("Yellow cards", stats["yellowCards"]),
        ("Red cards", stats["redCards"]),
    ]
    if (stats["saves"] or 0) > 0 or (stats["shotsFaced"] or 0) > 0:
        stat_items.append(("Saves", stats["saves"]))
        stat_items.append(("Shots faced", stats["shotsFaced"]))
    tiles = []
    for label, value in stat_items:
        display = "-" if value is None else str(value)
        tiles.append(
            f'<div class="stat-tile"><span class="stat-value">{escape(display)}</span>'
            f'<span class="stat-label">{escape(label)}</span></div>'
        )
    return (
        '<section class="bio-card match-stats-card" aria-label="Match statistics">'
        '<div class="bio-card-title">This match</div>'
        f'<div class="match-stats-context">{escape(context)}</div>'
        f'<div class="stat-grid">{"".join(tiles)}</div>'
        '</section>'
    )


def format_match_date_time(value: str | None) -> str:
    if not value:
        return "Time TBC"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed = parsed.astimezone()
        date_part = parsed.strftime("%b %d, %Y").replace(" 0", " ")
        return f"{date_part} · {parsed.strftime('%H:%M %Z')}"
    except ValueError:
        return value


def format_status(row: sqlite3.Row) -> tuple[str, str]:
    status_name = row["status_name"] or ""
    status_state = (row["status_state"] or "").lower()
    if status_name:
        label = status_name.removeprefix("STATUS_").replace("_", " ").title()
    elif status_state == "pre":
        label = "Scheduled"
    elif status_state == "in":
        label = "Live"
    elif status_state == "post":
        label = "Finished"
    else:
        label = "Status unavailable"
    tone = "live" if status_state == "in" else "finished" if status_state == "post" else "scheduled"
    return label, tone


def render_team(
    name: str, abbreviation: str | None, logo_url: str | None, side: str,
    team_id: int | None = None,
) -> str:
    initials = escape((abbreviation or "⚽")[:4])
    logo_html = ""
    if logo_url and logo_url.startswith("https://a.espncdn.com/"):
        logo_html = (
            f'<img src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
            'referrerpolicy="no-referrer" onerror="this.style.display=\'none\'">'
        )
    cell = (
        f'<div class="team-cell {side}">'
        f'<span class="team-mark" aria-hidden="true"><span>{initials}</span>{logo_html}</span>'
        f'<span class="team-name">{escape(name)}</span>'
        "</div>"
    )
    if team_id is not None:
        return f'<a class="team-link" href="/team?teamId={team_id}">{cell}</a>'
    return cell


def render_matches(
    matches: list[sqlite3.Row],
    selected_date: date,
    selected_league: str,
    season_type_id: int | None = None,
    season_year: str | None = None,
) -> str:
    if not matches:
        empty_message = (
            "There are no fixtures in SoccerDB for this season."
            if season_type_id is not None
            else "There are no fixtures in SoccerDB for this date and league."
        )
        return (
            '<tr><td colspan="8"><div class="empty-state">'
            '<span class="empty-ball" aria-hidden="true">⚽</span>'
            "<h2>No matches found</h2>"
            f"<p>{escape(empty_message)}</p>"
            "</div></td></tr>"
        )

    rows = []
    for match in matches:
        status, tone = format_status(match)
        status_name = (match["status_name"] or "").upper()
        scores_available = (
            match["home_score"] is not None
            and match["away_score"] is not None
            and match["status_state"] in ("in", "post")
            and status_name not in {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_ABANDONED"}
        )
        score = (
            f"{match['home_score']} – {match['away_score']}"
            if scores_available
            else "–"
        )
        venue = match["venue_name"] or "Venue TBC"
        attendance = (
            f"{match['attendance']:,}"
            if match["attendance"] is not None and match["attendance"] >= 0
            else "—"
        )
        if season_type_id is None:
            detail_params = {
                "eventId": match["eventId"],
                "league": selected_league,
                "date": selected_date.isoformat(),
            }
        else:
            detail_params = {
                "eventId": match["eventId"],
                "league": selected_league,
                "from": "season_detail",
                "seasonTypeId": season_type_id,
                "year": season_year or "",
            }
        detail_url = "/match?" + urlencode(detail_params)
        rows.append(
            f'<a class="match-card" href="{escape(detail_url, quote=True)}" '
            f'aria-label="Match information: {escape(match["home_team"])} vs {escape(match["away_team"])}">'
            '<div class="match-card-top">'
            f'<span class="match-date">{escape(format_match_date_time(match["date"]))}</span>'
            f'<span class="competition">{escape(match["league_name"])}</span>'
            f'<span class="status {tone}">{escape(status)}</span>'
            '</div><div class="match-card-teams">'
            f'{render_team(match["home_team"], match["home_abbreviation"], match["home_logo"], "home-team")}'
            f'<span class="score">{escape(score)}</span>'
            f'{render_team(match["away_team"], match["away_abbreviation"], match["away_logo"], "away-team")}'
            '</div><div class="match-card-meta">'
            f'<span>Venue: {escape(venue)}</span><span>Attendance: {escape(attendance)}</span>'
            '</div></a>'
        )
    return "\n".join(rows)


def render_league_options(leagues: list[sqlite3.Row], selected_league: str) -> str:
    options = ['<option value="all">All leagues</option>']
    for league in leagues:
        league_id = "unknown" if league["league_id"] is None else str(league["league_id"])
        selected = " selected" if league_id == selected_league else ""
        options.append(
            f'<option value="{escape(league_id, quote=True)}"{selected}>'
            f'{escape(league["league_name"])}</option>'
        )
    return "\n".join(options)


def render_season_year_options(season_years: list[str], selected_year: str) -> str:
    return "\n".join(
        f'<option value="{escape(year, quote=True)}"'
        f'{" selected" if year == selected_year else ""}>{escape(year)}</option>'
        for year in season_years
    )


def render_flag(iso_alpha2: str) -> str:
    """Return markup for a local flag PNG from SoccerDB/assets/Country_flags.

    File names are the Country table's isoAlpha2Code values (stored in
    capital letters) converted to lower case with a .png extension,
    e.g. ES -> es.png and GB-ENG -> gb-eng.png.
    """
    name = (iso_alpha2 or "").strip().lower()
    if not re.fullmatch(r"[a-z]{2}(?:-[a-z]{3})?", name):
        return ""
    if not (FLAGS_DIR / f"{name}.png").is_file():
        return ""
    url = f"/flags/{name}.png"
    return (
        f'<img class="flag-image" src="{url}" width="24" height="16" '
        'alt="" loading="lazy">'
    )


def render_season_cards(
    seasons: list[sqlite3.Row], selected_year: str, selected_league: str,
    selected_country: str = "all",
) -> str:
    if not seasons:
        return (
            '<div class="empty-state"><span class="empty-ball" aria-hidden="true">⚽</span>'
            "<h2>No seasons found</h2>"
            "<p>There are no seasons in SoccerDB for this year and league.</p></div>"
        )

    cards = []
    for season in seasons:
        international = season["is_international"]
        season_type = (
            "International"
            if international in (1, True, "1")
            else "Domestic" if international in (0, False, "0") else "Type unavailable"
        )
        country_html = ""
        if international in (0, False, "0"):
            flag_html = render_flag(season["country_iso_alpha2"])
            country_name = (season["country_name"] or "").strip()
            if flag_html:
                country_html = (
                    f'<span class="season-country season-flag" title="{escape(country_name)}">'
                    f'<span class="flag" aria-hidden="true">{flag_html}</span>'
                    f'{escape(country_name)}</span>'
                )
            else:
                country_html = (
                    '<span class="season-country">Country unavailable</span>'
                )
        total_matches = season["total_matches"]
        total_label = f"{total_matches:,}" if isinstance(total_matches, int) else "—"
        season_url = "/season?" + urlencode(
            {
                "seasonTypeId": season["season_type_id"],
                "year": selected_year,
                "league": selected_league,
                "country": selected_country,
            }
        )
        cards.append(
            f'<a class="season-card" href="{escape(season_url, quote=True)}">'
            '<div class="season-card-top">'
            f'<span class="season-league">{escape(season["league_name"])}</span>'
            f'<span class="season-type">{escape(season_type)}</span>'
            '</div>'
            f'<h3>{escape(season["season_name"])}</h3>'
            '<div class="season-region-line">'
            f'<span class="season-midsize">{escape(season["league_midsize_name"])}</span>'
            f'{country_html}</div>'
            f'<p><strong>{escape(total_label)}</strong> total matches</p>'
            '</a>'
        )
    return "\n".join(cards)


def render_page(
    selected_date: date,
    matches: list[sqlite3.Row],
    leagues: list[sqlite3.Row],
    selected_league: str,
    error: str = "",
) -> bytes:
    template = Template(PAGE_PATH.read_text(encoding="utf-8"))
    date_label = selected_date.strftime("%A, %B %d, %Y").replace(" 0", " ")
    return template.safe_substitute(
        selected_date=selected_date.isoformat(),
        date_label=escape(date_label),
        match_count=f"{len(matches):,}",
        match_rows=render_matches(matches, selected_date, selected_league),
        league_options=render_league_options(leagues, selected_league),
        selected_league=escape(selected_league, quote=True),
        previous_date=(selected_date - timedelta(days=1)).isoformat(),
        next_date=(selected_date + timedelta(days=1)).isoformat(),
        today_date=date.today().isoformat(),
        error_html=f'<p class="error" role="alert">{escape(error)}</p>' if error else "",
    ).encode("utf-8")


def render_season_page(
    selected_year: str,
    season_years: list[str],
    seasons: list[sqlite3.Row],
    leagues: list[sqlite3.Row],
    selected_league: str,
    selected_scope: str = "all",
    error: str = "",
    selected_country: str = "all",
    countries: list[sqlite3.Row] | None = None,
) -> bytes:
    template = Template(SEASON_PAGE_PATH.read_text(encoding="utf-8"))
    return template.safe_substitute(
        season_year=escape(selected_year),
        season_year_options=render_season_year_options(season_years, selected_year),
        season_count=f"{len(seasons):,}",
        season_rows=render_season_cards(
            seasons, selected_year, selected_league, selected_country
        ),
        league_options=render_league_options(leagues, selected_league),
        selected_league=escape(selected_league, quote=True),
        scope_options=render_season_scope_options(selected_scope),
        scope_label=SEASON_SCOPE_LABELS.get(selected_scope, "All"),
        country_options=render_country_options(countries or [], selected_country),
        error_html=f'<p class="error" role="alert">{escape(error)}</p>' if error else "",
    ).encode("utf-8")


SEASON_SCOPE_LABELS = {
    "all": "All seasons",
    "international": "International",
    "domestic": "Domestic",
}


def render_country_options(countries: list[sqlite3.Row], selected_country: str) -> str:
    options = ['<option value="all">All countries</option>']
    for country in countries:
        country_id = str(country["country_id"])
        selected = " selected" if country_id == selected_country else ""
        options.append(
            f'<option value="{escape(country_id, quote=True)}"{selected}>'
            f'{escape(country["country_name"])}</option>'
        )
    return "\n".join(options)


def render_season_scope_options(selected_scope: str) -> str:
    return "\n".join(
        f'<option value="{value}"{" selected" if value == selected_scope else ""}>{label}</option>'
        for value, label in SEASON_SCOPE_LABELS.items()
    )


def season_view_urls(season: sqlite3.Row) -> dict[str, str]:
    """Build the query strings for a season's section pages."""
    base = {
        "seasonTypeId": season["season_type_id"],
        "year": season["season_year"] or "",
        "league": season["league_id"] if season["league_id"] is not None else "all",
    }
    return {
        "hub_url": "/season?" + urlencode(base),
        "fixtures_url": "/season/fixtures?" + urlencode(base),
        "standings_url": "/season/standings?" + urlencode(base),
        "stats_url": "/season/player-stats?" + urlencode(base),
    }


def render_league_info_card(season: sqlite3.Row) -> str:
    """Return the league info card shown on the season overview page."""
    international = season["is_international"]
    season_type = (
        "International"
        if international in (1, True, "1")
        else "Domestic" if international in (0, False, "0") else "Type unavailable"
    )
    flag_html = render_flag(season["country_iso_alpha2"])
    country_name = (season["country_name"] or "").strip()
    country_html = ""
    if international in (0, False, "0"):
        if flag_html:
            country_html = (
                f'<span class="season-country season-flag" title="{escape(country_name)}">'
                f'<span class="flag" aria-hidden="true">{flag_html}</span>'
                f'{escape(country_name)}</span>'
            )
        elif country_name:
            country_html = f'<span class="season-country">{escape(country_name)}</span>'
    total_matches = season["total_matches"]
    total_label = f"{total_matches:,}" if isinstance(total_matches, int) else "\u2014"
    midsize = (season["league_midsize_name"] or "").strip()
    return (
        '<div class="season-card league-info-card">'
        '<div class="season-card-top">'
        f'<span class="season-league">{escape(season["league_name"])}</span>'
        f'<span class="season-type">{escape(season_type)}</span>'
        '</div>'
        f'<h3>{escape(season["season_name"])}</h3>'
        '<div class="season-region-line">'
        f'<span class="season-midsize">{escape(midsize)}</span>'
        f'{country_html}</div>'
        f'<p><strong>{escape(total_label)}</strong> total matches</p>'
        '</div>'
    )


def render_section_nav(urls: dict[str, str], active: str) -> str:
    labels = [
        ("overview", "hub_url", "Season overview"),
        ("fixtures", "fixtures_url", "Fixtures"),
        ("standings", "standings_url", "Standings"),
        ("stats", "stats_url", "Player Stats"),
    ]
    links = []
    for key, url_key, label in labels:
        if active == "overview" and key == "overview":
            continue
        css = "day-link active" if key == active else "day-link"
        links.append(
            f'<a class="{css}" href="{escape(urls[url_key], quote=True)}">'
            f'{escape(label)}</a>'
        )
    return '<div class="section-nav">' + "".join(links) + '</div>'


def render_player_stats_table(
    players: list[sqlite3.Row], base_params: dict[str, str] | None = None
) -> str:
    if not players:
        return '<p class="detail-empty">No player statistics are available for this season.</p>'
    headers = [
        "Player", "Team", "Pos", "Apps", "Subs", "Goals", "Assists",
        "Shots", "On target", "Fouls", "YC", "RC",
    ]
    head_cells = "".join(f"<th>{escape(h)}</th>" for h in headers)
    rows = []
    for row in players:
        team_html = (
            render_team(row["team_name"], row["team_abbreviation"], row["team_logo"], "stats-team")
            if row["team_name"] else "-"
        )
        values = [
            row["position"] or "-",
            row["appearances"], row["subIns"], row["totalGoals"], row["goalAssists"],
            row["totalShots"], row["shotsOnTarget"], row["foulsCommitted"],
            row["yellowCards"], row["redCards"],
        ]
        player_name = str(row["player_name"])
        player_id = row["player_id"] if "player_id" in row.keys() else None
        if player_id is not None and base_params:
            player_url = "/player?" + urlencode({**base_params, "playerId": player_id})
            name_cell = (
                f'<th scope="row"><a class="player-link" '
                f'href="{escape(player_url, quote=True)}">{escape(player_name)}</a></th>'
            )
        else:
            name_cell = f'<th scope="row">{escape(player_name)}</th>'
        cells = [name_cell]
        cells.append(f'<td class="stats-team-cell">{team_html}</td>')
        cells.extend(
            f'<td>{escape(str(value))}</td>' for value in values
        )
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<div class="league-table-wrap"><table class="league-table stats-table">'
        f'<thead><tr>{head_cells}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def render_season_league_page(season: sqlite3.Row) -> bytes:
    template = Template(SEASON_LEAGUE_PAGE_PATH.read_text(encoding="utf-8"))
    urls = season_view_urls(season)
    return template.safe_substitute(
        league_name=escape(season["league_name"]),
        season_name=escape(season["season_name"]),
        season_year=escape(season["season_year"] or ""),
        league_card=render_league_info_card(season),
        section_nav=render_section_nav(urls, "overview"),
    ).encode("utf-8")


def render_season_standings_page(
    season: sqlite3.Row, standings: list[sqlite3.Row], updated_at: str | None
) -> bytes:
    template = Template(SEASON_STANDINGS_PAGE_PATH.read_text(encoding="utf-8"))
    urls = season_view_urls(season)
    return template.safe_substitute(
        league_name=escape(season["league_name"]),
        season_name=escape(season["season_name"]),
        season_year=escape(season["season_year"] or ""),
        section_nav=render_section_nav(urls, "standings"),
        standings_table=render_league_table(standings, updated_at),
        team_count=f"{len(standings):,}",
    ).encode("utf-8")


def render_season_player_stats_page(
    season: sqlite3.Row, players: list[sqlite3.Row]
) -> bytes:
    template = Template(SEASON_PLAYER_STATS_PAGE_PATH.read_text(encoding="utf-8"))
    urls = season_view_urls(season)
    base_params = {
        "seasonTypeId": str(season["season_type_id"]),
        "year": season["season_year"] or "",
        "league": str(season["league_id"]) if season["league_id"] is not None else "all",
    }
    return template.safe_substitute(
        league_name=escape(season["league_name"]),
        season_name=escape(season["season_name"]),
        season_year=escape(season["season_year"] or ""),
        section_nav=render_section_nav(urls, "stats"),
        player_stats_table=render_player_stats_table(players, base_params),
        player_count=f"{len(players):,}",
    ).encode("utf-8")


def render_season_matches_page(
    season: sqlite3.Row,
    matches: list[sqlite3.Row],
    selected_league: str,
) -> bytes:
    template = Template(SEASON_MATCHES_PAGE_PATH.read_text(encoding="utf-8"))
    season_name = season["season_name"]
    return template.safe_substitute(
        season_name=escape(season_name),
        season_year=escape(season["season_year"] or ""),
        league_name=escape(season["league_name"]),
        section_nav=render_section_nav(season_view_urls(season), "fixtures"),
        match_count=f"{len(matches):,}",
        match_rows=render_matches(
            matches,
            date.today(),
            selected_league,
            season["season_type_id"],
            season["season_year"],
        ),
    ).encode("utf-8")


def get_match_detail(
    event_id: int,
) -> tuple[
    sqlite3.Row | None,
    list[sqlite3.Row],
    list[sqlite3.Row],
    list[sqlite3.Row],
    list[sqlite3.Row],
    list[sqlite3.Row],
    str | None,
]:
    """Load match metadata, stats, lineup, events, commentary, and current standings."""
    connection = database_connection()
    try:
        match = connection.execute(
            """
            SELECT
                f.eventId,
                f.date,
                f.seasonTypeId,
                f.leagueId,
                f.homeTeamId AS home_team_id,
                f.awayTeamId AS away_team_id,
                COALESCE(l.leagueName, 'Unknown competition') AS league_name,
                COALESCE(home.teamDisplayName, home.teamName, 'Unknown home team') AS home_team,
                home.teamAbbreviation AS home_abbreviation,
                home.teamLogoURL AS home_logo,
                COALESCE(away.teamDisplayName, away.teamName, 'Unknown away team') AS away_team,
                away.teamAbbreviation AS away_abbreviation,
                away.teamLogoURL AS away_logo,
                f.homeTeamScore AS home_score,
                f.awayTeamScore AS away_score,
                s.statusName AS status_name,
                s.statusState AS status_state,
                v.venueFullName AS venue_name,
                f.attendance
            FROM Fixtures f
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            LEFT JOIN TeamInfo home ON home.teamId = f.homeTeamId
            LEFT JOIN TeamInfo away ON away.teamId = f.awayTeamId
            LEFT JOIN StatusType s ON s.statusTypeId = f.statusTypeId
            LEFT JOIN Venue v ON v.venueId = f.venueId
            WHERE f.eventId = ?
            """,
            (event_id,),
        ).fetchone()
        if match is None:
            return None, [], [], [], [], [], None

        team_stats = connection.execute(
            """
            SELECT teamId AS team_id, possessionPct, foulsCommitted, yellowCards,
                   redCards, offsides, wonCorners, saves, totalShots, shotsOnTarget,
                   shotPct, penaltyKickGoals, penaltyKickShots, accuratePasses,
                   totalPasses, passPct, accurateCrosses, totalCrosses, crossPct,
                   accurateLongBalls, longballPct, blockedShots, effectiveTackles,
                   totalTackles, tacklePct, interceptions, effectiveClearance,
                   totalClearance
            FROM TeamStats
            WHERE eventId = ?
            """,
            (event_id,),
        ).fetchall()

        lineups = connection.execute(
            """
            SELECT
                l.teamId AS team_id,
                l.homeAway AS home_away,
                l.formation,
                l.starter,
                l.jersey,
                l.playerId AS player_id,
                COALESCE(NULLIF(l.athleteDisplayName, ''), p.displayName, 'Unknown player') AS player_name,
                l.position,
                l.formationPlace,
                l.subbedIn,
                l.subbedInClockDisplayValue,
                l.subbedOut,
                l.subbedOutClockDisplayValue
            FROM Lineup l
            LEFT JOIN PlayersIndex p ON p.playerId = l.playerId
            WHERE l.eventId = ?
            ORDER BY l.teamOrder, l.starter DESC, l.formationPlace, CAST(l.jersey AS INTEGER), player_name
            """,
            (event_id,),
        ).fetchall()

        key_events = connection.execute(
            """
            SELECT
                keyEventName AS event_name,
                period,
                clockDisplayValue AS clock,
                keyEventText AS event_text,
                keyEventShortText AS short_text,
                teamId AS team_id,
                teamTeam AS team_name,
                participant,
                scoringPlay,
                shootout
            FROM KeyEvents
            WHERE eventId = ?
            ORDER BY period, keyEventOrder, keyEventId
            """,
            (event_id,),
        ).fetchall()
        commentary = connection.execute(
            """
            SELECT clockDisplayValue AS clock, commentaryText AS text
            FROM Commentary
            WHERE eventId = ?
            ORDER BY commentaryOrder
            """,
            (event_id,),
        ).fetchall()

        standings = connection.execute(
            """
            SELECT teamRank AS team_rank,
                   COALESCE(NULLIF(t.teamDisplayName, ''), NULLIF(t.teamName, ''), s.teamName, 'Unknown team') AS team_name,
                   t.teamAbbreviation AS team_abbreviation, t.teamLogoURL AS team_logo,
                   gamesPlayed AS games_played,
                   wins, ties AS draws, losses, pointsFor AS goals_for,
                   pointsAgainst AS goals_against, pointDifferential AS goal_difference,
                   points
            FROM Standings s
            LEFT JOIN TeamInfo t ON t.teamId = s.teamId
            WHERE s.seasonTypeId = ? AND s.leagueId = ?
            ORDER BY CASE WHEN s.teamRank IS NULL THEN 1 ELSE 0 END, s.teamRank,
                     s.points DESC, team_name COLLATE NOCASE
            """,
            (match["seasonTypeId"], match["leagueId"]),
        ).fetchall()
        standings_updated_at = connection.execute(
            """
            SELECT MAX(u.updateDateTime)
            FROM Standings s
            LEFT JOIN UpdateId u ON u.updateId = s.updateId
            WHERE s.seasonTypeId = ? AND s.leagueId = ?
            """,
            (match["seasonTypeId"], match["leagueId"]),
        ).fetchone()[0]

        return match, team_stats, lineups, key_events, commentary, standings, standings_updated_at
    finally:
        connection.close()


def render_lineup_team(match: sqlite3.Row, lineups: list[sqlite3.Row], team_side: str) -> str:
    team_id = match[f"{team_side}_team_id"]
    team_rows = [row for row in lineups if row["team_id"] == team_id]
    team_name = match[f"{team_side}_team"]
    team_header = render_team(
        team_name,
        match[f"{team_side}_abbreviation"],
        match[f"{team_side}_logo"],
        "lineup-team",
    )
    formation = next((row["formation"] for row in team_rows if row["formation"]), "Formation unavailable")

    if not team_rows:
        player_content = '<p class="detail-empty">No match lineup data is available.</p>'
    else:
        player_rows = []
        for player in team_rows:
            jersey = player["jersey"]
            try:
                jersey_number = int(jersey)
            except (TypeError, ValueError):
                jersey_number = -1
            jersey_label = f"#{jersey}" if jersey_number >= 0 else "—"
            notes = []
            if player["subbedIn"]:
                notes.append(f"In {player['subbedInClockDisplayValue'] or ''}".strip())
            if player["subbedOut"]:
                notes.append(f"Out {player['subbedOutClockDisplayValue'] or ''}".strip())
            note = " · ".join(notes)
            player_id = player["player_id"] if "player_id" in player.keys() else None
            if player_id is not None:
                player_params = {"playerId": player_id, "eventId": match["eventId"]}
                match_date = (match["date"] or "")[:10]
                if match_date:
                    player_params["date"] = match_date
                if match["leagueId"] is not None:
                    player_params["league"] = match["leagueId"]
                player_href = escape(
                    "/player?" + urlencode(player_params), quote=True
                )
                name_html = (
                    f'<a class="player-name player-link" href="{player_href}">'
                    f'{escape(player["player_name"])}</a>'
                )
            else:
                name_html = (
                    f'<span class="player-name">{escape(player["player_name"])}</span>'
                )
            player_rows.append(
                '<div class="player-row">'
                f'<span class="jersey">{escape(jersey_label)}</span>'
                f'{name_html}'
                f'<span class="player-position">{escape(player["position"] or "")}</span>'
                f'<span class="player-role {"starter" if player["starter"] else "substitute"}">'
                f'{"Starter" if player["starter"] else "Substitute"}</span>'
                f'<span class="player-note">{escape(note)}</span>'
                '</div>'
            )
        player_content = "".join(player_rows)

    return (
        '<section class="squad-panel">'
        '<div class="squad-heading">'
        f'<div>{team_header}</div><span class="formation">{escape(formation)}</span>'
        '</div>'
        '<div class="player-list">'
        '<div class="player-list-head"><span>No.</span><span>Player</span><span>Position</span><span>Role</span><span>Changes</span></div>'
        f'{player_content}</div></section>'
    )


TEAM_STAT_ROWS = (
    ("Possession", "possessionPct", "percent_direct"),
    ("Total shots", "totalShots", "number"),
    ("Shots on target", "shotsOnTarget", "number"),
    ("Shot accuracy", "shotPct", "percent_ratio"),
    ("Corners", "wonCorners", "number"),
    ("Fouls", "foulsCommitted", "number"),
    ("Yellow cards", "yellowCards", "number"),
    ("Red cards", "redCards", "number"),
    ("Offsides", "offsides", "number"),
    ("Saves", "saves", "number"),
    ("Passes completed", "accuratePasses", "number"),
    ("Total passes", "totalPasses", "number"),
    ("Pass accuracy", "passPct", "percent_ratio"),
    ("Crosses completed", "accurateCrosses", "number"),
    ("Total crosses", "totalCrosses", "number"),
    ("Cross accuracy", "crossPct", "percent_ratio"),
    ("Tackles completed", "effectiveTackles", "number"),
    ("Total tackles", "totalTackles", "number"),
    ("Tackle success", "tacklePct", "percent_ratio"),
    ("Interceptions", "interceptions", "number"),
    ("Clearances", "effectiveClearance", "number"),
    ("Penalty goals", "penaltyKickGoals", "number"),
    ("Penalty shots", "penaltyKickShots", "number"),
)


def render_team_stats(
    match: sqlite3.Row, team_stats: list[sqlite3.Row]
) -> str:
    stats_by_team = {row["team_id"]: row for row in team_stats}
    home_stats = stats_by_team.get(match["home_team_id"])
    away_stats = stats_by_team.get(match["away_team_id"])
    if not home_stats and not away_stats:
        return '<p class="detail-empty">No team statistics are available for this match.</p>'

    def format_stat(value: object, style: str) -> str:
        if value is None or value == -1:
            return "—"
        if style == "percent_direct":
            return f"{value:g}%"
        if style == "percent_ratio":
            return f"{value * 100:g}%"
        return f"{value:,}" if isinstance(value, int) else str(value)

    rows = []
    for label, column, style in TEAM_STAT_ROWS:
        home_value = home_stats[column] if home_stats else None
        away_value = away_stats[column] if away_stats else None
        if home_value in (None, -1) and away_value in (None, -1):
            continue
        rows.append(
            '<div class="team-stat-row">'
            f'<span>{escape(label)}</span>'
            f'<strong>{escape(format_stat(home_value, style))}</strong>'
            f'<strong>{escape(format_stat(away_value, style))}</strong>'
            '</div>'
        )
    if not rows:
        return '<p class="detail-empty">No team statistics are available for this match.</p>'
    home_header = render_team(
        match["home_team"], match["home_abbreviation"], match["home_logo"], "home-team"
    )
    away_header = render_team(
        match["away_team"], match["away_abbreviation"], match["away_logo"], "away-team"
    )
    return (
        '<div class="team-stats-table">'
        '<div class="team-stat-head"><span>Stats</span>'
        f'<span>{home_header}</span><span>{away_header}</span></div>'
        + "".join(rows)
        + '</div>'
    )


def render_league_table(standings: list[sqlite3.Row], updated_at: str | None) -> str:
    if not standings:
        return '<p class="detail-empty">No league table is available for this season.</p>'

    updated_label = (
        format_match_date_time(updated_at)
        if updated_at
        else "Update time unavailable"
    )
    rows = []
    for row in standings:
        values = (
            row["team_rank"],
            row["team_name"] or "Unknown team",
            row["games_played"],
            row["wins"],
            row["draws"],
            row["losses"],
            row["goals_for"],
            row["goals_against"],
            row["goal_difference"],
            row["points"],
        )
        cells = [
            f'<td class="league-position">{escape(str(values[0]) if values[0] is not None else "—")}</td>',
            '<th scope="row">'
            f'{render_team(str(values[1]), row["team_abbreviation"], row["team_logo"], "league-team")}'
            '</th>',
        ]
        cells.extend(
            f'<td>{escape(str(value) if value is not None else "—")}</td>'
            for value in values[2:]
        )
        rows.append("<tr>" + "".join(cells) + "</tr>")

    return (
        f'<p class="standings-update">Table updated: {escape(updated_label)}</p>'
        '<div class="league-table-wrap"><table class="league-table">'
        '<thead><tr><th scope="col">Pos</th><th scope="col">Team</th>'
        '<th scope="col">P</th><th scope="col">W</th><th scope="col">D</th>'
        '<th scope="col">L</th><th scope="col">GF</th><th scope="col">GA</th>'
        '<th scope="col">GD</th><th scope="col">Pts</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def render_goal_details(match: sqlite3.Row, key_events: list[sqlite3.Row]) -> str:
    goals_by_team: dict[int, list[str]] = {
        match["home_team_id"]: [],
        match["away_team_id"]: [],
    }
    for event in key_events:
        if not event["scoringPlay"] or event["shootout"]:
            continue
        team_id = event["team_id"]
        if team_id not in goals_by_team:
            continue
        text = event["event_text"] or ""
        scorer_match = re.search(r"^Goal!\s+.*?\.\s+(.+?)\s+\([^()]+\)", text)
        short_text = event["short_text"] or "Goal"
        scorer = scorer_match.group(1) if scorer_match else re.sub(
            r"\s+(?:Goal(?:\s*-.*)?|Penalty\s*-\s*Scored)$", "", short_text
        )
        is_penalty = "penalty" in (event["event_name"] or "").lower() or "penalty" in text.lower()
        is_own_goal = "own goal" in (event["event_name"] or "").lower() or "own goal" in text.lower()
        if is_penalty and scorer == short_text:
            scorer = re.sub(r"\s+Penalty\s*-\s*Scored$", "", scorer)
        if is_penalty:
            scorer += " (P)"
        if is_own_goal:
            scorer += " (OG)"
        clock = event["clock"] or "—"
        goals_by_team[team_id].append(
            f'<li><span>{escape(scorer)} <time>{escape(clock)}</time></span></li>'
        )

    if not any(goals_by_team.values()):
        return ""
    home_goals = goals_by_team[match["home_team_id"]]
    away_goals = goals_by_team[match["away_team_id"]]
    return (
        '<div class="goal-details" aria-label="Goal scorers">'
        f'<ul class="home-goals">{"".join(home_goals)}</ul>'
        '<span aria-hidden="true"></span>'
        f'<ul class="away-goals">{"".join(away_goals)}</ul>'
        '</div>'
    )


RED_CARD_EVENT_NAMES = frozenset({
    "Red Card",
    "VAR - Red Card Given",
    "VAR - (Red) Card Upgrade",
})


def render_red_card_section(match: sqlite3.Row, key_events: list[sqlite3.Row]) -> str:
    """Render the red cards shown for each team below the goal scorers."""
    cards_by_team: dict[int, list[str]] = {
        match["home_team_id"]: [],
        match["away_team_id"]: [],
    }
    seen: set[tuple[int, str]] = set()
    for event in key_events:
        if (event["event_name"] or "") not in RED_CARD_EVENT_NAMES:
            continue
        team_id = event["team_id"]
        if team_id not in cards_by_team:
            continue
        player = (event["participant"] or "").strip()
        if not player:
            continue
        dedupe_key = (team_id, player.casefold())
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        clock = event["clock"] or ""
        clock_html = f" <time>{escape(clock)}</time>" if clock else ""
        cards_by_team[team_id].append(
            '<li><span><img class="red-card-image" src="/static/red_card.png" '
            f'alt="Red card" loading="lazy">{escape(player)}{clock_html}</span></li>'
        )

    if not any(cards_by_team.values()):
        return ""
    home_cards = cards_by_team[match["home_team_id"]]
    away_cards = cards_by_team[match["away_team_id"]]
    return (
        '<div class="red-card-details" aria-label="Red cards">'
        f'<ul class="home-cards">{"".join(home_cards)}</ul>'
        '<span aria-hidden="true"></span>'
        f'<ul class="away-cards">{"".join(away_cards)}</ul>'
        '</div>'
    )


def render_key_events(events: list[sqlite3.Row]) -> str:
    if not events:
        return '<p class="timeline-empty">No key events are available for this match.</p>'

    items = []
    for event in events:
        label = event["event_name"] or "Match event"
        text = event["event_text"] or event["short_text"] or label
        clock = event["clock"] or (f"Period {event['period']}" if event["period"] else "")
        details = []
        if event["team_name"]:
            details.append(event["team_name"])
        if event["participant"]:
            details.append(event["participant"])
        tags = []
        if event["scoringPlay"]:
            tags.append('<span class="event-tag scoring">Score</span>')
        if event["shootout"]:
            tags.append('<span class="event-tag">Shootout</span>')
        items.append(
            '<article class="timeline-item key-event">'
            f'<time>{escape(clock)}</time>'
            '<div class="timeline-copy">'
            f'<div class="timeline-title">{escape(label)} {"".join(tags)}</div>'
            f'<p>{escape(text)}</p>'
            f'<span class="timeline-detail">{escape(" · ".join(details))}</span>'
            '</div></article>'
        )
    return '<div class="timeline">' + "".join(items) + "</div>"


def render_commentary(commentary: list[sqlite3.Row]) -> str:
    if not commentary:
        return '<p class="timeline-empty">No commentary is available for this match.</p>'

    items = []
    for row in commentary:
        clock = row["clock"] or "—"
        items.append(
            '<article class="timeline-item commentary-item">'
            f'<time>{escape(clock)}</time>'
            f'<p>{escape(row["text"] or "")}</p>'
            '</article>'
        )
    return '<div class="timeline commentary-list">' + "".join(items) + "</div>"


def render_match_page(
    match: sqlite3.Row,
    team_stats: list[sqlite3.Row],
    lineups: list[sqlite3.Row],
    key_events: list[sqlite3.Row],
    commentary: list[sqlite3.Row],
    standings: list[sqlite3.Row],
    standings_updated_at: str | None,
    back_url: str,
) -> bytes:
    template = Template(MATCH_PAGE_PATH.read_text(encoding="utf-8"))
    status, tone = format_status(match)
    status_name = (match["status_name"] or "").upper()
    scores_available = (
        match["home_score"] is not None
        and match["away_score"] is not None
        and match["status_state"] in ("in", "post")
        and status_name not in {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_ABANDONED"}
    )
    score = f"{match['home_score']} – {match['away_score']}" if scores_available else "–"
    attendance = (
        f"{match['attendance']:,}"
        if match["attendance"] is not None and match["attendance"] >= 0
        else "Not reported"
    )
    lineup_content = (
        render_lineup_team(match, lineups, "home")
        + render_lineup_team(match, lineups, "away")
    )
    return template.safe_substitute(
        back_url=escape(back_url, quote=True),
        home_title=escape(match["home_team"]),
        away_title=escape(match["away_team"]),
        date_time=escape(format_match_date_time(match["date"])),
        league_name=escape(match["league_name"]),
        home_team=render_team(
            match["home_team"], match["home_abbreviation"], match["home_logo"],
            "home-team", match["home_team_id"],
        ),
        away_team=render_team(
            match["away_team"], match["away_abbreviation"], match["away_logo"],
            "away-team", match["away_team_id"],
        ),
        score=escape(score),
        goal_details=render_goal_details(match, key_events),
        red_card_details=render_red_card_section(match, key_events),
        status=escape(status),
        status_tone=tone,
        venue=escape(match["venue_name"] or "Venue TBC"),
        attendance=escape(attendance),
        team_stats_content=render_team_stats(match, team_stats),
        league_table_content=render_league_table(standings, standings_updated_at),
        lineup_content=lineup_content,
        key_events_content=render_key_events(key_events),
        commentary_content=render_commentary(commentary),
    ).encode("utf-8")


def get_team_summary(team_id: int) -> sqlite3.Row | None:
    """Return overview information for one team."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT t.teamId AS team_id,
                   COALESCE(NULLIF(t.teamDisplayName, ''), NULLIF(t.teamName, ''), 'Unknown team') AS team_name,
                   COALESCE(NULLIF(t.teamLocation, ''), '') AS team_location,
                   t.teamAbbreviation AS team_abbreviation,
                   t.teamLogoURL AS team_logo,
                   COALESCE(NULLIF(c.countryName, ''), '') AS country_name,
                   c.isoAlpha2Code AS country_iso_alpha2,
                   COALESCE(NULLIF(v.venueFullName, ''), '') AS venue_name
            FROM TeamInfo t
            LEFT JOIN Country c ON c.countryId = t.homeCountryId
            LEFT JOIN Venue v ON v.venueId = t.homeVenueId
            WHERE t.teamId = ?
            """,
            (team_id,),
        ).fetchone()
    finally:
        connection.close()


def get_team_match_windows(
    team_id: int, start: int | None = None, season_year: str | None = None,
    league_id: int | None = None, opponent_id: int | None = None,
) -> tuple[list[sqlite3.Row], int, int, int, int]:
    """Return a 10-match window for a team plus the previous/next window starts.

    Matches include every competition (league, cup and friendly). By default
    the window shows the next 10 upcoming matches; when none exist it falls
    back to the most recent 10.
    """
    connection = database_connection()
    try:
        clauses = ["(f.homeTeamId = ? OR f.awayTeamId = ?)"]
        params = [team_id, team_id]
        if season_year:
            clauses.append(
                "f.seasonTypeId IN (SELECT seasonTypeId FROM SeasonInfo WHERE year = ?)"
            )
            params.append(season_year)
        if league_id is not None:
            clauses.append("f.leagueId = ?")
            params.append(league_id)
        if opponent_id is not None:
            clauses.append(
                "CASE WHEN f.homeTeamId = ? THEN f.awayTeamId ELSE f.homeTeamId END = ?"
            )
            params.extend([team_id, opponent_id])
        where_sql = " AND ".join(clauses)
        index_rows = connection.execute(
            f"""
            SELECT f.eventId, f.date
            FROM Fixtures f
            WHERE {where_sql}
            ORDER BY f.date, f.eventId
            """,
            params,
        ).fetchall()
    finally:
        connection.close()

    total = len(index_rows)
    today_str = date.today().isoformat()
    base = total
    for i, row in enumerate(index_rows):
        if (row["date"] or "")[:10] >= today_str:
            base = i
            break
    if base == total:
        base = max(0, total - 10)
    if start is None:
        start = base
    start = max(0, min(start, max(0, total - 1)))
    window = index_rows[start:start + 10]
    prev_start = max(0, start - 10)
    next_start = min(max(0, total - 1), start + 10)
    if not window:
        return [], start, prev_start, next_start, total

    event_ids = [row["eventId"] for row in window]
    placeholders = ",".join("?" * len(event_ids))
    connection = database_connection()
    try:
        matches = connection.execute(
            f"""
            SELECT
                f.eventId,
                f.date,
                COALESCE(l.leagueName, 'Unknown competition') AS league_name,
                COALESCE(home.teamDisplayName, home.teamName, 'Unknown home team') AS home_team,
                home.teamAbbreviation AS home_abbreviation,
                home.teamLogoURL AS home_logo,
                f.homeTeamId AS home_team_id,
                COALESCE(away.teamDisplayName, away.teamName, 'Unknown away team') AS away_team,
                away.teamAbbreviation AS away_abbreviation,
                away.teamLogoURL AS away_logo,
                f.awayTeamId AS away_team_id,
                f.homeTeamScore AS home_score,
                f.awayTeamScore AS away_score,
                s.statusName AS status_name,
                s.statusState AS status_state,
                f.displayClock,
                v.venueFullName AS venue_name,
                f.attendance
            FROM Fixtures f
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            LEFT JOIN TeamInfo home ON home.teamId = f.homeTeamId
            LEFT JOIN TeamInfo away ON away.teamId = f.awayTeamId
            LEFT JOIN StatusType s ON s.statusTypeId = f.statusTypeId
            LEFT JOIN Venue v ON v.venueId = f.venueId
            WHERE f.eventId IN ({placeholders})
            ORDER BY f.date, f.eventId
            """,
            event_ids,
        ).fetchall()
    finally:
        connection.close()
    return matches, start, prev_start, next_start, total


def get_team_seasons(team_id: int) -> list[str]:
    """Return the distinct season years a team has appeared in, newest first."""
    connection = database_connection()
    try:
        rows = connection.execute(
            """
            SELECT DISTINCT CAST(si.year AS TEXT) AS season_year
            FROM Fixtures f
            JOIN SeasonInfo si ON si.seasonTypeId = f.seasonTypeId
            WHERE (f.homeTeamId = ? OR f.awayTeamId = ?)
              AND si.year IS NOT NULL
            ORDER BY season_year DESC
            """,
            (team_id, team_id),
        ).fetchall()
    finally:
        connection.close()
    return [row["season_year"] for row in rows if row["season_year"]]


def get_team_leagues(team_id: int, season_year: str | None = None) -> list[sqlite3.Row]:
    """Return the distinct competitions a team has appeared in, most played first.

    When season_year is provided, only competitions with matches in that
    season are returned.
    """
    connection = database_connection()
    try:
        if season_year:
            return connection.execute(
                """
                SELECT f.leagueId AS league_id,
                       COALESCE(NULLIF(l.leagueName, ''), 'Unknown competition') AS league_name,
                       COUNT(*) AS match_count
                FROM Fixtures f
                LEFT JOIN Leagues l ON l.leagueId = f.leagueId
                JOIN SeasonInfo si ON si.seasonTypeId = f.seasonTypeId
                WHERE (f.homeTeamId = ? OR f.awayTeamId = ?)
                  AND si.year = ?
                GROUP BY f.leagueId, l.leagueName
                ORDER BY match_count DESC, league_name ASC
                """,
                (team_id, team_id, season_year),
            ).fetchall()
        return connection.execute(
            """
            SELECT f.leagueId AS league_id,
                   COALESCE(NULLIF(l.leagueName, ''), 'Unknown competition') AS league_name,
                   COUNT(*) AS match_count
            FROM Fixtures f
            LEFT JOIN Leagues l ON l.leagueId = f.leagueId
            WHERE f.homeTeamId = ? OR f.awayTeamId = ?
            GROUP BY f.leagueId, l.leagueName
            ORDER BY match_count DESC, league_name ASC
            """,
            (team_id, team_id),
        ).fetchall()
    finally:
        connection.close()


def get_team_opponents(team_id: int, season_year: str | None = None) -> list[sqlite3.Row]:
    """Return the distinct opponents a team has faced, most played first.

    When season_year is provided, only opponents faced in that season are
    returned.
    """
    connection = database_connection()
    try:
        if season_year:
            return connection.execute(
                """
                SELECT
                    CASE WHEN f.homeTeamId = ? THEN f.awayTeamId ELSE f.homeTeamId END AS opponent_id,
                    COALESCE(ti.teamDisplayName, ti.teamName, 'Unknown team') AS opponent_name,
                    COUNT(*) AS match_count
                FROM Fixtures f
                JOIN TeamInfo ti ON ti.teamId = CASE WHEN f.homeTeamId = ? THEN f.awayTeamId ELSE f.homeTeamId END
                JOIN SeasonInfo si ON si.seasonTypeId = f.seasonTypeId
                WHERE (f.homeTeamId = ? OR f.awayTeamId = ?)
                  AND si.year = ?
                GROUP BY opponent_id, opponent_name
                ORDER BY match_count DESC, opponent_name ASC
                """,
                (team_id, team_id, team_id, team_id, season_year),
            ).fetchall()
        return connection.execute(
            """
            SELECT
                CASE WHEN f.homeTeamId = ? THEN f.awayTeamId ELSE f.homeTeamId END AS opponent_id,
                COALESCE(ti.teamDisplayName, ti.teamName, 'Unknown team') AS opponent_name,
                COUNT(*) AS match_count
            FROM Fixtures f
            JOIN TeamInfo ti ON ti.teamId = CASE WHEN f.homeTeamId = ? THEN f.awayTeamId ELSE f.homeTeamId END
            WHERE f.homeTeamId = ? OR f.awayTeamId = ?
            GROUP BY opponent_id, opponent_name
            ORDER BY match_count DESC, opponent_name ASC
            """,
            (team_id, team_id, team_id, team_id),
        ).fetchall()
    finally:
        connection.close()


def get_team_squad(team_id: int) -> tuple[list[sqlite3.Row], str]:
    """Return the most up-to-date roster row for each player of a team."""
    connection = database_connection()
    try:
        rows = connection.execute(
            """
            SELECT playerId, playerDisplayName, jersey, position, seasonName,
                   rosterUpdateTimestamp
            FROM TeamRoster
            WHERE teamId = ?
            ORDER BY rosterUpdateTimestamp DESC
            """,
            (team_id,),
        ).fetchall()
    finally:
        connection.close()

    latest_ts = rows[0]["rosterUpdateTimestamp"] if rows else None
    squad = []
    season_label = ""
    for row in rows:
        if latest_ts is not None and row["rosterUpdateTimestamp"] != latest_ts:
            continue
        squad.append(row)
        if not season_label:
            season_label = row["seasonName"] or ""

    def jersey_key(row: sqlite3.Row) -> tuple[int, str]:
        jersey = (row["jersey"] or "").strip()
        return (int(jersey), "") if jersey.isdigit() else (10 ** 6, jersey)

    squad.sort(key=jersey_key)
    return squad, season_label


def render_team_summary_card(team: sqlite3.Row) -> str:
    logo_url = team["team_logo"] or ""
    logo_html = (
        f'<img src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
        'referrerpolicy="no-referrer">'
        if logo_url.startswith("https://a.espncdn.com/") else ""
    )
    flag_html = render_flag(team["country_iso_alpha2"])
    country_name = (team["country_name"] or "").strip()
    country_html = ""
    if flag_html:
        country_html = (
            f'<span class="season-country season-flag" title="{escape(country_name)}">'
            f'<span class="flag" aria-hidden="true">{flag_html}</span>'
            f'{escape(country_name)}</span>'
        )
    elif country_name:
        country_html = f'<span class="season-country">{escape(country_name)}</span>'
    location = (team["team_location"] or "").strip()
    venue = (team["venue_name"] or "").strip()
    return (
        '<div class="season-card league-info-card team-summary-card">'
        f'<div class="team-summary-logo">{logo_html}</div>'
        f'<h3>{escape(team["team_name"])}</h3>'
        '<div class="season-region-line">'
        f'<span class="season-midsize">{escape(location)}</span>'
        f'{country_html}</div>'
        f'<p><strong>Venue:</strong> {escape(venue or "Venue unavailable")}</p>'
        '</div>'
    )


def render_team_page(team: sqlite3.Row) -> bytes:
    template = Template(TEAM_PAGE_PATH.read_text(encoding="utf-8"))
    team_id = team["team_id"]
    logo_url = team["team_logo"] or ""
    logo_html = (
        f'<img class="team-heading-logo" src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
        'referrerpolicy="no-referrer" onerror="this.style.display=\'none\'">'
        if logo_url.startswith("https://a.espncdn.com/") else ""
    )
    return template.safe_substitute(
        team_name=escape(team["team_name"]),
        team_location=escape(team["team_location"] or ""),
        team_logo=logo_html,
        team_card=render_team_summary_card(team),
        matches_url=escape("/team/matches?" + urlencode({"teamId": team_id}), quote=True),
        squad_url=escape("/team/squad?" + urlencode({"teamId": team_id}), quote=True),
    ).encode("utf-8")


def render_team_match_cards(matches: list[sqlite3.Row]) -> str:
    if not matches:
        return (
            '<div class="empty-state"><span class="empty-ball" aria-hidden="true">'
            "\u26bd</span><h2>No matches found</h2>"
            "<p>There are no fixtures in SoccerDB for this team in this window.</p></div>"
        )
    cards = []
    for match in matches:
        status, tone = format_status(match)
        status_name = (match["status_name"] or "").upper()
        scores_available = (
            match["home_score"] is not None
            and match["away_score"] is not None
            and match["status_state"] in ("in", "post")
            and status_name not in {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_ABANDONED"}
        )
        score = (
            f"{match['home_score']} \u2013 {match['away_score']}"
            if scores_available else "\u2013"
        )
        venue = match["venue_name"] or "Venue TBC"
        attendance = (
            f"{match['attendance']:,}"
            if isinstance(match["attendance"], int) and match["attendance"] >= 0
            else "\u2014"
        )
        detail_url = "/match?" + urlencode({
            "eventId": match["eventId"],
            "date": (match["date"] or "")[:10],
        })
        cards.append(
            f'<a class="match-card" href="{escape(detail_url, quote=True)}" '
            f'aria-label="Match information: {escape(match["home_team"])} vs {escape(match["away_team"])}">'
            '<div class="match-card-top">'
            f'<span class="match-date">{escape(format_match_date_time(match["date"]))}</span>'
            f'<span class="competition">{escape(match["league_name"])}</span>'
            f'<span class="status {tone}">{escape(status)}</span>'
            '</div><div class="match-card-teams">'
            f'{render_team(match["home_team"], match["home_abbreviation"], match["home_logo"], "home-team")}'
            f'<span class="score">{escape(score)}</span>'
            f'{render_team(match["away_team"], match["away_abbreviation"], match["away_logo"], "away-team")}'
            '</div><div class="match-card-meta">'
            f'<span>Venue: {escape(venue)}</span><span>Attendance: {escape(attendance)}</span>'
            '</div></a>'
        )
    return "\n".join(cards)


def render_team_matches_page(
    team: sqlite3.Row,
    matches: list[sqlite3.Row],
    start: int,
    prev_start: int,
    next_start: int,
    total: int,
    seasons: list[str] | None = None,
    selected_season: str | None = None,
    leagues: list[sqlite3.Row] | None = None,
    selected_league: int | None = None,
    opponents: list[sqlite3.Row] | None = None,
    selected_opponent: int | None = None,
) -> bytes:
    template = Template(TEAM_MATCHES_PAGE_PATH.read_text(encoding="utf-8"))
    team_id = team["team_id"]
    base_params = {"teamId": team_id}
    if selected_season:
        base_params["season"] = selected_season
    if selected_league is not None:
        base_params["league"] = selected_league
    if selected_opponent is not None:
        base_params["opponent"] = selected_opponent
    prev_url = escape(
        "/team/matches?" + urlencode({**base_params, "start": prev_start}), quote=True
    )
    next_url = escape(
        "/team/matches?" + urlencode({**base_params, "start": next_start}), quote=True
    )
    season_parts = []
    if selected_season:
        season_parts.append('<option value="">All seasons</option>')
    else:
        season_parts.append('<option value="" selected>All seasons</option>')
    for year in seasons or []:
        if selected_season == year:
            season_parts.append(
                f'<option value="{escape(year, quote=True)}" selected>{escape(year)}</option>'
            )
        else:
            season_parts.append(
                f'<option value="{escape(year, quote=True)}">{escape(year)}</option>'
            )
    season_options_html = "".join(season_parts)
    league_parts = []
    if selected_league is None:
        league_parts.append('<option value="" selected>All leagues</option>')
    else:
        league_parts.append('<option value="">All leagues</option>')
    for lg in leagues or []:
        sel = (
            " selected"
            if selected_league is not None
            and str(lg["league_id"]) == str(selected_league)
            else ""
        )
        league_parts.append(
            f'<option value="{lg["league_id"]}"{sel}>{escape(lg["league_name"])}</option>'
        )
    league_options_html = "".join(league_parts)
    opponent_parts = []
    if selected_opponent is None:
        opponent_parts.append('<option value="" selected>All opponents</option>')
    else:
        opponent_parts.append('<option value="">All opponents</option>')
    for op in opponents or []:
        sel = (
            " selected"
            if selected_opponent is not None
            and str(op["opponent_id"]) == str(selected_opponent)
            else ""
        )
        opponent_parts.append(
            f'<option value="{op["opponent_id"]}"{sel}>{escape(op["opponent_name"])}</option>'
        )
    opponent_options_html = "".join(opponent_parts)
    if matches:
        window_label = f"Matches {start + 1}-{start + len(matches)} of {total}"
    else:
        window_label = "No matches in this window"
    logo_url = team["team_logo"] or ""
    logo_html = (
        f'<img src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
        'referrerpolicy="no-referrer">'
        if logo_url.startswith("https://a.espncdn.com/") else ""
    )
    return template.safe_substitute(
        team_id=team_id,
        team_name=escape(team["team_name"]),
        team_location=escape(team["team_location"] or ""),
        team_logo_html=logo_html,
        team_overview_url=escape("/team?" + urlencode({"teamId": team_id}), quote=True),
        previous_url=prev_url,
        next_url=next_url,
        season_options=season_options_html,
        league_options=league_options_html,
        opponent_options=opponent_options_html,
        window_label=escape(window_label),
        match_count=f"{len(matches):,}",
        match_rows=render_team_match_cards(matches),
    ).encode("utf-8")


def render_team_squad_page(team: sqlite3.Row, squad: list[sqlite3.Row], season_label: str) -> bytes:
    template = Template(TEAM_SQUAD_PAGE_PATH.read_text(encoding="utf-8"))
    team_id = team["team_id"]
    logo_url = team["team_logo"] or ""
    logo_html = (
        f'<img src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
        'referrerpolicy="no-referrer">'
        if logo_url.startswith("https://a.espncdn.com/") else ""
    )
    rows = []
    for row in squad:
        player_name = escape(row["playerDisplayName"] or "Unknown player")
        player_id = row["playerId"] if "playerId" in row.keys() else None
        if player_id is not None:
            player_url = "/player?" + urlencode({"playerId": player_id})
            name_cell = (
                f'<th scope="row"><a class="player-link" '
                f'href="{escape(player_url, quote=True)}">{player_name}</a></th>'
            )
        else:
            name_cell = f'<th scope="row">{player_name}</th>'
        rows.append(
            "<tr>"
            f'<td class="league-position">{escape(row["jersey"] or "-")}</td>'
            f'{name_cell}'
            f'<td>{escape(row["position"] or "-")}</td>'
            "</tr>"
        )
    if rows:
        table_html = (
            '<div class="league-table-wrap"><table class="league-table squad-table">'
            '<thead><tr><th>#</th><th>Player</th><th>Position</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        table_html = '<p class="detail-empty">No roster data is available for this team.</p>'
    return template.safe_substitute(
        team_name=escape(team["team_name"]),
        team_location=escape(team["team_location"] or ""),
        season_label=escape(season_label or "Season unavailable"),
        squad_table=table_html,
        player_count=f"{len(squad):,}",
        matches_url=escape("/team/matches?" + urlencode({"teamId": team_id}), quote=True),
        team_url=escape("/team?" + urlencode({"teamId": team_id}), quote=True),
        team_logo_html=logo_html,
    ).encode("utf-8")


def get_player_current_team(player_id: int) -> sqlite3.Row | None:
    """Return the player's default club team, with logo data."""
    connection = database_connection()
    try:
        return connection.execute(
            """
            SELECT COALESCE(NULLIF(t.teamDisplayName, ''), t.teamName, '') AS team_name,
                   t.teamLogoURL AS team_logo
            FROM TeamInfo t
            WHERE t.teamId = COALESCE(
                (
                    SELECT tr.teamId
                    FROM TeamRoster tr
                    JOIN TeamInfo club ON club.teamId = tr.teamId
                    WHERE tr.playerId = ? AND club.isCountry = 0
                    ORDER BY tr.rosterUpdateTimestamp DESC, tr.hasStats DESC
                    LIMIT 1
                ),
                (
                    SELECT ln.teamId
                    FROM Lineup ln
                    JOIN TeamInfo club ON club.teamId = ln.teamId
                    WHERE ln.playerId = ? AND club.isCountry = 0
                    ORDER BY ln.eventId DESC
                    LIMIT 1
                ),
                (
                    SELECT pm.teamId
                    FROM PlayerStatsByMatch pm
                    JOIN TeamInfo club ON club.teamId = pm.teamId
                    JOIN Fixtures f ON f.eventId = pm.eventId
                    WHERE pm.playerId = ? AND club.isCountry = 0
                    ORDER BY f.date DESC
                    LIMIT 1
                )
            )
            """,
            (player_id, player_id, player_id),
        ).fetchone()
    finally:
        connection.close()


def get_player_season_appearances(player_id: int) -> list[dict]:
    """Return appearance totals grouped by season year and league."""
    connection = database_connection()
    try:
        season_rows = connection.execute(
            """
            SELECT ps.seasonTypeId, si.year, si.leagueId AS league_id,
                   COALESCE(NULLIF(l.leagueName, ''),
                            'Unknown competition') AS league_name,
                   ps.appearances, ps.subIns
            FROM PlayerStatsBySeason ps
            LEFT JOIN SeasonInfo si ON si.seasonTypeId = ps.seasonTypeId
            LEFT JOIN Leagues l ON l.leagueId = si.leagueId
            WHERE ps.playerId = ?
            ORDER BY si.year DESC, si.seasonTypeId DESC
            """,
            (player_id,),
        ).fetchall()
        team_by_season: dict = {}
        team_queries = (
            """
            SELECT seasonTypeId, teamId FROM (
                SELECT tr.seasonTypeId, tr.teamId,
                       ROW_NUMBER() OVER (
                           PARTITION BY tr.seasonTypeId
                           ORDER BY tr.hasStats DESC, tr.rosterUpdateTimestamp DESC
                       ) AS rn
                FROM TeamRoster tr
                WHERE tr.playerId = ?
            ) WHERE rn = 1
            """,
            """
            SELECT seasonTypeId, teamId FROM (
                SELECT ln.seasonTypeId, ln.teamId,
                       ROW_NUMBER() OVER (
                           PARTITION BY ln.seasonTypeId
                           ORDER BY ln.eventId DESC
                       ) AS rn
                FROM Lineup ln
                WHERE ln.playerId = ?
            ) WHERE rn = 1
            """,
            """
            SELECT seasonTypeId, teamId FROM (
                SELECT f.seasonTypeId AS seasonTypeId, pm.teamId AS teamId,
                       ROW_NUMBER() OVER (
                           PARTITION BY f.seasonTypeId
                           ORDER BY f.date DESC
                       ) AS rn
                FROM PlayerStatsByMatch pm
                JOIN Fixtures f ON f.eventId = pm.eventId
                WHERE pm.playerId = ?
            ) WHERE rn = 1
            """,
        )
        for sql in team_queries:
            for row in connection.execute(sql, (player_id,)):
                team_by_season.setdefault(row["seasonTypeId"], row["teamId"])
        season_league: dict = {}
        season_ids = sorted(
            set(team_by_season) | {row["seasonTypeId"] for row in season_rows}
        )
        if season_ids:
            stid_placeholders = ", ".join("?" for _ in season_ids)
            for info in connection.execute(
                "SELECT seasonTypeId, leagueId FROM SeasonInfo"
                f" WHERE seasonTypeId IN ({stid_placeholders})",
                season_ids,
            ):
                season_league[info["seasonTypeId"]] = info["leagueId"]
        league_candidates: dict = {}
        for season_type_id, team_id in team_by_season.items():
            league_id = season_league.get(season_type_id)
            if league_id is None:
                continue
            league_candidates.setdefault(league_id, []).append(
                (season_type_id, team_id)
            )
        for candidates in league_candidates.values():
            candidates.sort(key=lambda pair: pair[0], reverse=True)
        teams: dict = {}
        team_ids = sorted(
            {team_id for team_id in team_by_season.values() if team_id is not None}
        )
        if team_ids:
            placeholders = ", ".join("?" for _ in team_ids)
            for team in connection.execute(
                "SELECT teamId,"
                " COALESCE(NULLIF(teamDisplayName, ''), teamName, '') AS team_name,"
                " teamLogoURL AS team_logo"
                f" FROM TeamInfo WHERE teamId IN ({placeholders})",
                team_ids,
            ):
                teams[team["teamId"]] = team
        groups: dict = {}
        order: list = []
        for row in season_rows:
            year = row["year"] or "-"
            key = (year, row["league_name"])
            group = groups.get(key)
            if group is None:
                group = {
                    "year": year,
                    "league_name": row["league_name"],
                    "appearances": 0,
                    "subIns": 0,
                    "team_id": None,
                    "team_season": None,
                }
                groups[key] = group
                order.append(key)
            group["appearances"] += row["appearances"] or 0
            group["subIns"] += row["subIns"] or 0
            team_id = team_by_season.get(row["seasonTypeId"])
            if team_id is None:
                candidates = league_candidates.get(row["league_id"]) or ()
                if candidates:
                    team_id = candidates[0][1]
            if team_id is not None:
                season_id = row["seasonTypeId"]
                if group["team_id"] is None or season_id > group["team_season"]:
                    group["team_id"] = team_id
                    group["team_season"] = season_id
        results = []
        for key in order:
            group = groups[key]
            team = teams.get(group["team_id"]) if group["team_id"] is not None else None
            team_name = ((team["team_name"] if team is not None else "") or "").strip()
            team_logo = ((team["team_logo"] if team is not None else "") or "").strip()
            results.append(
                {
                    "year": group["year"],
                    "league_name": group["league_name"],
                    "appearances": group["appearances"],
                    "subIns": group["subIns"],
                    "team_names": [team_name] if team_name else [],
                    "team_logo": team_logo,
                }
            )
        return results
    finally:
        connection.close()


def render_player_season_appearances(rows: list[dict]) -> str:
    """Render the per-season appearance table for the player bio page."""
    if not rows:
        return ""
    body = []
    for row in rows:
        apps = row["appearances"] or 0
        subs = row["subIns"] or 0
        starts = max(apps - subs, 0)
        team_names = [name for name in (row.get("team_names") or []) if name]
        if team_names:
            logo_url = (row.get("team_logo") or "").strip()
            logo_html = (
                '<img class="team-logo" src="'
                + escape(logo_url, quote=True)
                + '" alt="" loading="lazy" referrerpolicy="no-referrer">'
                if logo_url.startswith("https://a.espncdn.com/") else ""
            )
            team_cell = (
                f'<td class="season-team-cell">{logo_html}'
                f'<span>{escape(", ".join(team_names))}</span></td>'
            )
        else:
            team_cell = '<td class="season-team-cell">-</td>'
        body.append(
            "<tr>"
            f'<td class="season-year-cell">{escape(str(row["year"] or "-"))}</td>'
            f'<td class="season-league-cell">{escape(row["league_name"] or "-")}</td>'
            f"{team_cell}"
            f"<td>{starts}</td>"
            f"<td>{subs}</td>"
            f'<td class="apps-total">{apps}</td>'
            "</tr>"
        )
    body_html = "".join(body)
    return (
        '<section class="bio-card season-apps-card" aria-label="Season appearances">'
        '<div class="bio-card-title">Season appearances</div>'
        '<div class="season-apps-wrap"><table class="season-apps-table">'
        "<thead><tr><th>Year</th><th>League</th><th>Team</th><th>Starts</th>"
        "<th>Subs</th><th>Total apps</th></tr></thead>"
        f'<tbody>{body_html}</tbody></table></div>'
        "</section>"
    )


def render_player_bio_page(
    player: sqlite3.Row, back_url: str, back_label: str,
    match_stats_html: str = "",
    season_appearances_html: str = "",
    team: sqlite3.Row | None = None,
) -> bytes:
    """Render the player biography page."""
    template = Template(PLAYER_BIO_PAGE_PATH.read_text(encoding="utf-8"))
    name = player["player_name"]
    position = (player["positionDisplayName"] or "").strip() or "-"
    if position != "-":
        position_html = f'<span class="position-badge">{escape(position)}</span>'
    else:
        position_html = "-"
    citizenship_html = "-"
    country_name = (player["countryName"] or player["citizenship"] or "").strip()
    if country_name:
        flag_html = render_flag(player["isoAlpha2Code"])
        if flag_html:
            citizenship_html = (
                f'<span class="bio-flag" aria-hidden="true">{flag_html}</span>'
                f"<span>{escape(country_name)}</span>"
            )
        else:
            citizenship_html = escape(country_name)
    team_html = "-"
    if team is not None:
        team_name = (team["team_name"] or "").strip()
        if team_name:
            logo_url = (team["team_logo"] or "").strip()
            logo_html = (
                '<img class="team-logo" src="'
                + escape(logo_url, quote=True)
                + '" alt="" loading="lazy" referrerpolicy="no-referrer">'
                if logo_url.startswith("https://a.espncdn.com/") else ""
            )
            team_html = f"{logo_html}<span>{escape(team_name)}</span>"
    bio_rows = [
        ("Team", team_html),
        ("Position", position_html),
        ("Date of birth", escape(format_date_of_birth(player["dateOfBirth"]))),
        ("Citizenship", citizenship_html),
        ("Height", escape(format_player_height(player["height"]))),
        ("Weight", escape(format_player_weight(player["weight"]))),
    ]
    rows_html = "".join(
        f'<div class="bio-row"><span class="bio-label">{escape(label)}</span>'
        f'<span class="bio-value">{value}</span></div>'
        for label, value in bio_rows
    )
    return template.safe_substitute(
        page_title=escape(name),
        player_name=escape(name),
        back_url=escape(back_url, quote=True),
        back_label=escape(back_label),
        bio_rows=rows_html,
        match_stats=match_stats_html,
        season_appearances=season_appearances_html,
    ).encode("utf-8")


class MatchBrowserHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        request = urlsplit(self.path)
        query = parse_qs(request.query)
        if request.path == "/match":
            self.show_match(query)
            return
        if request.path == "/seasons":
            self.show_seasons(query)
            return
        if request.path == "/season":
            self.show_season(query)
            return
        if request.path.startswith("/season/"):
            if request.path == "/season/fixtures":
                self.show_season_fixtures(query)
            elif request.path == "/season/standings":
                self.show_season_standings(query)
            elif request.path == "/season/player-stats":
                self.show_season_stats(query)
            else:
                self.send_error(404, "Page not found")
            return
        if request.path == "/static/red_card.png":
            self.serve_red_card_image()
            return
        if request.path.startswith("/flags/"):
            self.serve_flag(request.path)
            return
        if request.path == "/player":
            self.show_player(query)
            return
        if request.path == "/team":
            self.show_team(query)
            return
        if request.path.startswith("/team/"):
            if request.path == "/team/matches":
                self.show_team_matches(query)
            elif request.path == "/team/squad":
                self.show_team_squad(query)
            else:
                self.send_error(404, "Page not found")
            return
        if request.path != "/":
            self.send_error(404, "Page not found")
            return

        raw_date = query.get("date", [date.today().isoformat()])[0]
        try:
            selected_date = date.fromisoformat(raw_date)
            if selected_date.isoformat() != raw_date:
                raise ValueError("Use YYYY-MM-DD")
        except ValueError:
            selected_date = date.today()
            self.send_html(render_page(selected_date, [], [], "all", "Choose a valid date."), status=400)
            return

        try:
            leagues = get_leagues(selected_date)
            valid_leagues = {
                "unknown" if row["league_id"] is None else str(row["league_id"])
                for row in leagues
            }
            selected_league = query.get("league", ["all"])[0]
            if selected_league != "all" and selected_league not in valid_leagues:
                selected_league = "all"
            matches = get_matches(selected_date, selected_league)
            page = render_page(selected_date, matches, leagues, selected_league)
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            page = render_page(selected_date, [], [], "all", "Could not read matches from SoccerDB.")
            self.send_html(page, status=500)
            self.log_error("Database error: %s", exc)

    def show_seasons(self, query: dict[str, list[str]]) -> None:
        current_year = str(date.today().year)
        season_years = [current_year]
        selected_year = current_year
        try:
            season_years = get_season_years()
            if current_year not in season_years:
                season_years.insert(0, current_year)

            requested_year = query.get("year", [current_year])[0]
            if requested_year in season_years:
                selected_year = requested_year

            selected_scope = query.get("scope", ["all"])[0]
            if selected_scope not in SEASON_SCOPE_LABELS:
                selected_scope = "all"

            selected_country = query.get("country", ["all"])[0]
            all_countries = get_countries_for_season_year(selected_year, selected_scope)
            valid_countries = {str(row["country_id"]) for row in all_countries}
            if selected_country != "all" and selected_country not in valid_countries:
                selected_country = "all"

            leagues = get_leagues_for_season_year(
                selected_year, selected_scope, selected_country
            )
            valid_leagues = {
                "unknown" if row["league_id"] is None else str(row["league_id"])
                for row in leagues
            }
            selected_league = query.get("league", ["all"])[0]
            if selected_league != "all" and selected_league not in valid_leagues:
                selected_league = "all"
            countries = get_countries_for_season_year(
                selected_year, selected_scope, selected_league
            )
            seasons = get_seasons_for_year(
                selected_year, selected_league, selected_scope, selected_country
            )
            self.send_html(
                render_season_page(
                    selected_year,
                    season_years,
                    seasons,
                    leagues,
                    selected_league,
                    selected_scope,
                    selected_country=selected_country,
                    countries=countries,
                )
            )
        except (OSError, sqlite3.Error) as exc:
            page = render_season_page(
                selected_year,
                season_years,
                [],
                [],
                "all",
                "all",
                "Could not read season information from SoccerDB.",
            )
            self.send_html(page, status=500)
            self.log_error("Database error: %s", exc)

    def load_season_or_none(self, query: dict[str, list[str]]):
        try:
            season_type_id = int(query.get("seasonTypeId", [""])[0])
        except ValueError:
            self.send_error(400, "A valid seasonTypeId is required")
            return None
        season = get_season_detail(season_type_id)
        if season is None:
            self.send_error(404, "Season not found")
        return season

    def show_season(self, query: dict[str, list[str]]) -> None:
        try:
            season = self.load_season_or_none(query)
            if season is None:
                return
            self.send_html(render_season_league_page(season))
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read season information from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_season_fixtures(self, query: dict[str, list[str]]) -> None:
        try:
            season = self.load_season_or_none(query)
            if season is None:
                return
            matches = get_matches_for_season(season["season_type_id"])
            requested_league = query.get("league", ["all"])[0]
            if requested_league not in {"all", "unknown"} and not requested_league.isdigit():
                requested_league = (
                    "unknown" if season["league_id"] is None else str(season["league_id"])
                )
            page = render_season_matches_page(
                season, matches, requested_league
            )
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read season matches from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_season_standings(self, query: dict[str, list[str]]) -> None:
        try:
            season = self.load_season_or_none(query)
            if season is None:
                return
            standings, updated_at = get_standings_for_season(season["season_type_id"])
            page = render_season_standings_page(season, standings, updated_at)
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read standings from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_season_stats(self, query: dict[str, list[str]]) -> None:
        try:
            season = self.load_season_or_none(query)
            if season is None:
                return
            players = get_player_stats_for_season(season["season_type_id"])
            page = render_season_player_stats_page(season, players)
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read player statistics from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_player(self, query: dict[str, list[str]]) -> None:
        raw_player_id = query.get("playerId", [""])[0]
        if not raw_player_id.lstrip("-").isdigit():
            self.send_error(400, "A valid playerId is required")
            return
        player_id = int(raw_player_id)
        try:
            player = get_player_bio(player_id)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read player information from SoccerDB")
            self.log_error("Database error: %s", exc)
            return
        if player is None:
            self.send_error(404, "Player not found")
            return
        raw_event_id = query.get("eventId", [""])[0]
        season_type_id = query.get("seasonTypeId", [""])[0]
        match_stats_html = ""
        if raw_event_id.lstrip("-").isdigit():
            event_id = int(raw_event_id)
            back_params = {"eventId": raw_event_id}
            if query.get("date", [""])[0]:
                back_params["date"] = query.get("date", [""])[0]
            if query.get("league", [""])[0]:
                back_params["league"] = query.get("league", [""])[0]
            back_url = "/match?" + urlencode(back_params)
            back_label = "Back to match"
            try:
                match = get_match_brief(event_id)
                if match is not None and (match["status_state"] or "").lower() == "post":
                    stats = get_player_match_stats(event_id, player_id)
                    if stats is not None:
                        match_stats_html = render_match_stats_section(match, stats)
            except (OSError, sqlite3.Error) as exc:
                self.log_error("Database error: %s", exc)
        elif season_type_id.lstrip("-").isdigit():
            back_url = "/season/player-stats?" + urlencode({
                "seasonTypeId": season_type_id,
                "year": query.get("year", [""])[0],
                "league": query.get("league", ["all"])[0],
            })
            back_label = "Back to player stats"
        else:
            back_url = "/seasons"
            back_label = "Back to seasons"
        try:
            season_appearances_html = render_player_season_appearances(
                get_player_season_appearances(player_id)
            )
        except (OSError, sqlite3.Error) as exc:
            season_appearances_html = ""
            self.log_error("Database error: %s", exc)
        try:
            team = get_player_current_team(player_id)
        except (OSError, sqlite3.Error) as exc:
            team = None
            self.log_error("Database error: %s", exc)
        try:
            page = render_player_bio_page(
                player, back_url, back_label, match_stats_html,
                season_appearances_html, team,
            )
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read player information from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_match(self, query: dict[str, list[str]]) -> None:
        try:
            event_id = int(query.get("eventId", [""])[0])
        except ValueError:
            self.send_error(400, "A valid eventId is required")
            return

        raw_date = query.get("date", [date.today().isoformat()])[0]
        try:
            selected_date = date.fromisoformat(raw_date)
            if selected_date.isoformat() != raw_date:
                raise ValueError("Use YYYY-MM-DD")
        except ValueError:
            selected_date = date.today()

        selected_league = query.get("league", ["all"])[0]
        if selected_league not in {"all", "unknown"} and not selected_league.isdigit():
            selected_league = "all"
        source = query.get("from", [""])[0]
        source_year = query.get("year", [""])[0]
        source_season_type_id = query.get("seasonTypeId", [""])[0]
        if source == "season_detail" and source_season_type_id.isdigit():
            back_url = "/season?" + urlencode(
                {
                    "seasonTypeId": source_season_type_id,
                    "year": source_year,
                    "league": selected_league,
                }
            )
        elif source == "season" and source_year and len(source_year) <= 32:
            back_url = "/seasons?" + urlencode(
                {"year": source_year, "league": selected_league}
            )
        else:
            back_url = "/?" + urlencode(
                {"date": selected_date.isoformat(), "league": selected_league}
            )

        try:
            (
                match,
                team_stats,
                lineups,
                key_events,
                commentary,
                standings,
                standings_updated_at,
            ) = get_match_detail(event_id)
            if match is None:
                self.send_error(404, "Match not found")
                return
            self.send_html(
                render_match_page(
                    match,
                    team_stats,
                    lineups,
                    key_events,
                    commentary,
                    standings,
                    standings_updated_at,
                    back_url,
                )
            )
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read match information from SoccerDB")
            self.log_error("Database error: %s", exc)

    def load_team_or_none(self, query: dict[str, list[str]]):
        try:
            team_id = int(query.get("teamId", [""])[0])
        except ValueError:
            self.send_error(400, "A valid teamId is required")
            return None
        team = get_team_summary(team_id)
        if team is None:
            self.send_error(404, "Team not found")
        return team

    def show_team(self, query: dict[str, list[str]]) -> None:
        try:
            team = self.load_team_or_none(query)
            if team is None:
                return
            self.send_html(render_team_page(team))
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read team information from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_team_matches(self, query: dict[str, list[str]]) -> None:
        try:
            team = self.load_team_or_none(query)
            if team is None:
                return
            raw_start = query.get("start", [""])[0]
            start = int(raw_start) if raw_start.lstrip("-").isdigit() else None
            season_year = query.get("season", [""])[0].strip() or None
            raw_league = query.get("league", [""])[0].strip()
            league_id = int(raw_league) if raw_league.lstrip("-").isdigit() else None
            raw_opponent = query.get("opponent", [""])[0].strip()
            opponent_id = int(raw_opponent) if raw_opponent.lstrip("-").isdigit() else None
            seasons = get_team_seasons(team["team_id"])
            leagues = get_team_leagues(team["team_id"], season_year)
            if league_id is not None and not any(
                lg["league_id"] == league_id for lg in leagues
            ):
                league_id = None
            opponents = get_team_opponents(team["team_id"], season_year)
            if opponent_id is not None and not any(
                op["opponent_id"] == opponent_id for op in opponents
            ):
                opponent_id = None
            matches, start, prev_start, next_start, total = get_team_match_windows(
                team["team_id"], start, season_year, league_id, opponent_id
            )
            page = render_team_matches_page(
                team, matches, start, prev_start, next_start, total,
                seasons, season_year, leagues, league_id, opponents, opponent_id,
            )
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read team matches from SoccerDB")
            self.log_error("Database error: %s", exc)

    def show_team_squad(self, query: dict[str, list[str]]) -> None:
        try:
            team = self.load_team_or_none(query)
            if team is None:
                return
            squad, season_label = get_team_squad(team["team_id"])
            page = render_team_squad_page(team, squad, season_label)
            self.send_html(page)
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read team squad from SoccerDB")
            self.log_error("Database error: %s", exc)

    def send_html(self, content: bytes, status: int = 200) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Browsers may cancel a request while navigating or refreshing.
            # Do not let a disconnected client trigger a second error response.
            self.close_connection = True

    def serve_red_card_image(self) -> None:
        if not RED_CARD_IMAGE_PATH.is_file():
            self.send_error(404, "Image not found")
            return
        content = RED_CARD_IMAGE_PATH.read_bytes()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def serve_flag(self, path: str) -> None:
        file_name = path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[a-z]{2}(?:-[a-z]{3})?\.png", file_name):
            self.send_error(404, "Flag not found")
            return
        flag_path = FLAGS_DIR / file_name
        if not flag_path.is_file():
            self.send_error(404, "Flag not found")
            return
        content = flag_path.read_bytes()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def log_message(self, format_string: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {format_string % args}")


def main() -> None:
    host = "127.0.0.1"
    port = 3333
    server = ThreadingHTTPServer((host, port), MatchBrowserHandler)
    print(f"Soccer match browser running at http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping match browser...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
