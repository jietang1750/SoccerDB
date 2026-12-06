#!/usr/bin/env python3
"""Serve a date- and league-selectable soccer match browser."""

from datetime import date, datetime, time, timedelta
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
MATCH_PAGE_PATH = PROJECT_DIR / "web" / "templates" / "match.html"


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


def format_match_date_time(value: str | None) -> str:
    if not value:
        return "Time TBC"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        date_part = parsed.strftime("%b %d, %Y").replace(" 0", " ")
        return f"{date_part} · {parsed.strftime('%H:%M')}"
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


def render_team(name: str, abbreviation: str | None, logo_url: str | None, side: str) -> str:
    initials = escape((abbreviation or "⚽")[:4])
    logo_html = ""
    if logo_url and logo_url.startswith("https://a.espncdn.com/"):
        logo_html = (
            f'<img src="{escape(logo_url, quote=True)}" alt="" loading="lazy" '
            'referrerpolicy="no-referrer" onerror="this.style.display=\'none\'">'
        )
    return (
        f'<div class="team-cell {side}">'
        f'<span class="team-mark" aria-hidden="true"><span>{initials}</span>{logo_html}</span>'
        f'<span class="team-name">{escape(name)}</span>'
        "</div>"
    )


def render_matches(matches: list[sqlite3.Row], selected_date: date, selected_league: str) -> str:
    if not matches:
        return (
            '<tr><td colspan="8"><div class="empty-state">'
            '<span class="empty-ball" aria-hidden="true">⚽</span>'
            "<h2>No matches found</h2>"
            "<p>There are no fixtures in SoccerDB for this date and league.</p>"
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
        detail_url = "/match?" + urlencode(
            {
                "eventId": match["eventId"],
                "date": selected_date.isoformat(),
                "league": selected_league,
            }
        )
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


def get_match_detail(
    event_id: int,
) -> tuple[sqlite3.Row | None, list[sqlite3.Row], list[sqlite3.Row], list[sqlite3.Row], list[sqlite3.Row]]:
    """Load match metadata, lineup, key events, and commentary."""
    connection = database_connection()
    try:
        match = connection.execute(
            """
            SELECT
                f.eventId,
                f.date,
                f.seasonTypeId,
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
            return None, [], [], [], []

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

        return match, team_stats, lineups, key_events, commentary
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
            player_rows.append(
                '<div class="player-row">'
                f'<span class="jersey">{escape(jersey_label)}</span>'
                f'<span class="player-name">{escape(player["player_name"])}</span>'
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
        '<div class="team-stat-head"><span>Statistic</span>'
        f'<span>{home_header}</span><span>{away_header}</span></div>'
        + "".join(rows)
        + '</div>'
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
            f'<li><span>{escape(scorer)}</span><time>{escape(clock)}</time></li>'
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
        home_team=render_team(match["home_team"], match["home_abbreviation"], match["home_logo"], "home-team"),
        away_team=render_team(match["away_team"], match["away_abbreviation"], match["away_logo"], "away-team"),
        score=escape(score),
        goal_details=render_goal_details(match, key_events),
        status=escape(status),
        status_tone=tone,
        venue=escape(match["venue_name"] or "Venue TBC"),
        attendance=escape(attendance),
        team_stats_content=render_team_stats(match, team_stats),
        lineup_content=lineup_content,
        key_events_content=render_key_events(key_events),
        commentary_content=render_commentary(commentary),
    ).encode("utf-8")


class MatchBrowserHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        request = urlsplit(self.path)
        query = parse_qs(request.query)
        if request.path == "/match":
            self.show_match(query)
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
        back_url = "/?" + urlencode(
            {"date": selected_date.isoformat(), "league": selected_league}
        )

        try:
            match, team_stats, lineups, key_events, commentary = get_match_detail(event_id)
            if match is None:
                self.send_error(404, "Match not found")
                return
            self.send_html(render_match_page(match, team_stats, lineups, key_events, commentary, back_url))
        except (OSError, sqlite3.Error) as exc:
            self.send_error(500, "Could not read match information from SoccerDB")
            self.log_error("Database error: %s", exc)

    def send_html(self, content: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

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
