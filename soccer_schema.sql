-- =====================================================
-- SQLite Database Schema for Soccer Data (newSoccerDB-v1)
-- Source: newSoccerDB-v1.xlsx - schema tab
-- 19 tables total
-- =====================================================

-- 1. UpdateId Table (Parent table - should be created first due to FKs)
CREATE TABLE IF NOT EXISTS "UpdateId" (
    updateId INT PRIMARY KEY,
    updateContent VARCHAR(40),
    updateDateTime TIMESTAMP,
    dataSet VARCHAR(40)
);

-- 2. Country Table
CREATE TABLE IF NOT EXISTS "Country" (
    countryId INT PRIMARY KEY,
    countryCode VARCHAR(10),
    alternateCountryCode VARCHAR(10),
    countryName VARCHAR(128),
    alternateCountryName1 VARCHAR(128),
    alternateCountryName2 VARCHAR(128),
    displayCountryName VARCHAR(128),
    shortDisplayCountryName VARCHAR(128),
    continent VARCHAR(128),
    federation VARCHAR(128),
    isFIFA INTEGER,
    isoNumericalCode INT,
    isoAlpha2Code VARCHAR(128),
    isoAlpha3Code VARCHAR(128),
    updateId INT,
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 3. Leagues Table
CREATE TABLE IF NOT EXISTS "Leagues" (
    leagueId INT PRIMARY KEY,
    alternateLeagueId INT,
    leagueName VARCHAR(200),
    leagueAbbreviation VARCHAR(100),
    leagueShortName VARCHAR(100),
    midsizeName VARCHAR(40),
    leagueSlug VARCHAR(100),
    updateId INT,
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 4. SeasonInfo Table
CREATE TABLE IF NOT EXISTS "SeasonInfo" (
    seasonTypeId INT PRIMARY KEY,
    year VARCHAR(20),
    seasonName VARCHAR(200),
    seasonNameSlug VARCHAR(100),
    leagueId INT,
    totalMatches BIGINT,
    totalTeams BIGINT,
    isInternational BIT,
    countryId INT,
    updateId INT,
    FOREIGN KEY (countryId) REFERENCES "Country"(countryId),
    FOREIGN KEY (leagueId) REFERENCES "Leagues"(leagueId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 5. StatusType Table
CREATE TABLE IF NOT EXISTS "StatusType" (
    statusTypeId INT PRIMARY KEY,
    statusName VARCHAR(50),
    statusState VARCHAR(20),
    updateId INT,
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 6. Venue Table
CREATE TABLE IF NOT EXISTS "Venue" (
    venueId INT PRIMARY KEY,
    venueFullName VARCHAR(255),
    venueShortName VARCHAR(128),
    venueCapacity INT,
    venueCity VARCHAR(255),
    venueCountry VARCHAR(128),
    updateId INT,
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 7. TeamInfo Table
CREATE TABLE IF NOT EXISTS "TeamInfo" (
    teamId INT PRIMARY KEY,
    teamLocation VARCHAR(255),
    teamName VARCHAR(255),
    teamAbbreviation VARCHAR(50),
    teamDisplayName VARCHAR(255),
    teamShortDisplayName VARCHAR(128),
    teamSlug VARCHAR(255),
    teamLogoURL VARCHAR(1024),
    teamColor VARCHAR(10),
    teamAlternateColor VARCHAR(10),
    homeVenueId INT,
    homeCountryId INT,
    isCountry INTEGER,
    updateId INT,
    FOREIGN KEY (homeVenueId) REFERENCES "Venue"(venueId),
    FOREIGN KEY (homeCountryId) REFERENCES "Country"(countryId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 8. PlayersIndex Table
CREATE TABLE IF NOT EXISTS "PlayersIndex" (
    playerId INT PRIMARY KEY,
    displayName VARCHAR(256),
    updateId INT,
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 9. Fixtures Table
CREATE TABLE IF NOT EXISTS "Fixtures" (
    eventId INT PRIMARY KEY,
    seasonTypeId INT,
    leagueId INT,
    date DATETIME,
    venueId INT,
    attendance INT,
    statusTypeId INT,
    clockValue INT,
    displayClock VARCHAR(20),
    homeTeamId INT,
    awayTeamId INT,
    homeTeamScore INT,
    awayTeamScore INT,
    homeTeamShootoutScore INT,
    awayTeamShootoutScore INT,
    homeTeamForm VARCHAR(10),
    awayTeamForm VARCHAR(10),
    updateId INT,
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (leagueId) REFERENCES "Leagues"(leagueId),
    FOREIGN KEY (venueId) REFERENCES "Venue"(venueId),
    FOREIGN KEY (statusTypeId) REFERENCES "StatusType"(statusTypeId),
    FOREIGN KEY (homeTeamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (awayTeamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 10. TeamStats Table
CREATE TABLE IF NOT EXISTS "TeamStats" (
    eventId INT,
    teamId INT,
    teamOrder TINYINT,
    homeAway VARCHAR(4),
    possessionPct FLOAT,
    foulsCommitted INT,
    yellowCards INT,
    redCards INT,
    offsides INT,
    wonCorners INT,
    saves INT,
    totalShots INT,
    shotsOnTarget INT,
    shotPct FLOAT,
    penaltyKickGoals INT,
    penaltyKickShots INT,
    accuratePasses INT,
    totalPasses INT,
    passPct FLOAT,
    accurateCrosses INT,
    totalCrosses INT,
    crossPct FLOAT,
    accurateLongBalls INT,
    longballPct FLOAT,
    blockedShots INT,
    effectiveTackles INT,
    totalTackles INT,
    tacklePct FLOAT,
    interceptions INT,
    effectiveClearance INT,
    totalClearance INT,
    goalAssists INT,
    totalGoals INT,
    goalDifference INT,
    goalsConceded INT,
    updateId INT,
    PRIMARY KEY (eventId, teamId),
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 11. PlayerInfo Table
CREATE TABLE IF NOT EXISTS "PlayerInfo" (
    playerId INT PRIMARY KEY,
    firstName VARCHAR(128),
    middleName VARCHAR(128),
    lastName VARCHAR(128),
    displayName VARCHAR(128),
    weight DOUBLE,
    height DOUBLE,
    age INT,
    dateOfBirth VARCHAR(100),
    citizenshipCountryAbbreviation VARCHAR(10),
    citizenship VARCHAR(128),
    countryId BIGINT,
    positionDisplayName VARCHAR(128),
    updateId INT,
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (countryId) REFERENCES "Country"(countryId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 12. PlayerStatsByMatch Table
CREATE TABLE IF NOT EXISTS "PlayerStatsByMatch" (
    eventId INT,
    teamId INT,
    playerId INT,
    appearances INT,
    subIns INT,
    foulsCommitted INT,
    foulsSuffered INT,
    ownGoals INT,
    yellowCards INT,
    redCards INT,
    offsides INT,
    goalAssists INT,
    shotsOnTarget INT,
    totalShots INT,
    totalGoals INT,
    goalsConceded INT,
    saves INT,
    shotsFaced INT,
    updateId INT,
    PRIMARY KEY (eventId, teamId, playerId),
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 13. PlayerStatsBySeason Table
CREATE TABLE IF NOT EXISTS "PlayerStatsBySeason" (
    playerId INT,
    seasonTypeId INT,
    appearances INT,
    subIns INT,
    foulsCommitted INT,
    foulsSuffered INT,
    redCards INT,
    yellowCards INT,
    ownGoals INT,
    offsides INT,
    goalAssists INT,
    shotsOnTarget INT,
    totalShots INT,
    totalGoals INT,
    saves INT,
    shotsFaced INT,
    goalsConceded INT,
    updateId INT,
    PRIMARY KEY (playerId, seasonTypeId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 14. Lineup Table
CREATE TABLE IF NOT EXISTS "Lineup" (
    eventId INT,
    seasonTypeId INT,
    teamId INT,
    uniformType VARCHAR(10),
    uniformColor VARCHAR(10),
    teamOrder INT,
    homeAway VARCHAR(10),
    winner INTEGER,
    formation VARCHAR(128),
    starter INTEGER,
    jersey INT,
    playerId INT,
    athleteDisplayName VARCHAR(256),
    position VARCHAR(128),
    formationPlace INT,
    subbedIn INTEGER,
    subbedInForAthleteId INT,
    subbedInForAthleteName VARCHAR(256),
    subbedInForAthleteJersey VARCHAR(11),
    subbedInClockValue VARCHAR(11),
    subbedInClockDisplayValue VARCHAR(128),
    subbedOut INTEGER,
    subbedOutForAthleteId INT,
    subbedOutForAthleteName VARCHAR(256),
    subbedOutForAthleteJersey VARCHAR(11),
    subbedOutClockValue VARCHAR(11),
    subbedOutClockDisplayValue VARCHAR(128),
    updateId INT,
    PRIMARY KEY (eventId, teamId, playerId),
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 15. TeamRoster Table
CREATE TABLE IF NOT EXISTS "TeamRoster" (
    playerId INT,
    playerDisplayName VARCHAR(256),
    jersey VARCHAR(11),
    position VARCHAR(128),
    teamId INT,
    teamName VARCHAR(255),
    seasonTypeId INT,
    year INT,
    seasonName VARCHAR(256),
    midSizeName VARCHAR(256),
    hasStats INTEGER,
    rosterUpdateTimestamp DATETIME,
    updateId INT,
    PRIMARY KEY (playerId, teamId, seasonTypeId, updateId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 16. KeyEvents Table
CREATE TABLE IF NOT EXISTS "KeyEvents" (
    keyEventId INT PRIMARY KEY,
    eventId INT,
    keyEventOrder INT,
    keyEventName VARCHAR(128),
    period INT,
    clockValue INT,
    clockDisplayValue VARCHAR(128),
    scoringPlay INTEGER,
    shootout INTEGER,
    keyEventText VARCHAR(1024),
    keyEventShortText VARCHAR(1024),
    teamId INT NOT NULL,
    teamTeam VARCHAR(255),
    playerId VARCHAR(11),
    participant VARCHAR(256),
    goalPositionX FLOAT,
    goalPositionY FLOAT,
    fieldPositionX FLOAT,
    fieldPositionY FLOAT,
    fieldPosition2X FLOAT,
    fieldPosition2Y FLOAT,
    updateId INT,
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 17. Commentary Table
CREATE TABLE IF NOT EXISTS "Commentary" (
    eventId INT,
    seasonTypeId INT,
    seasonName VARCHAR(200),
    leagueId INT,
    midsizeName VARCHAR(40),
    leagueName VARCHAR(200),
    homeTeamName VARCHAR(255),
    awayTeamName VARCHAR(255),
    commentaryOrder INT,
    clockValue INT,
    clockDisplayValue VARCHAR(10),
    commentaryText VARCHAR(4096),
    keyEventId INT,
    updateId INT,
    PRIMARY KEY (eventId, commentaryOrder),
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (leagueId) REFERENCES "Leagues"(leagueId),
    FOREIGN KEY (keyEventId) REFERENCES "KeyEvents"(keyEventId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 18. Details Table
CREATE TABLE IF NOT EXISTS "Details" (
    eventId INT,
    seasonTypeId INT,
    seasonName VARCHAR(200),
    leagueId INT,
    midsizeName VARCHAR(40),
    leagueName VARCHAR(200),
    teamId INT,
    teamName VARCHAR(255),
    detailOrder INT PRIMARY KEY,
    keyEventName VARCHAR(128),
    clockValue INT,
    clockDisplayValue VARCHAR(100),
    playerId BIGINT,
    playerDisplayName VARCHAR(256),
    scoringPlay INTEGER,
    scoreValue INT,
    yellowCard TINYINT,
    redCard TINYINT,
    penaltyKick TINYINT,
    ownGoal TINYINT,
    shootout TINYINT,
    updateId INT,
    FOREIGN KEY (eventId) REFERENCES "Fixtures"(eventId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (leagueId) REFERENCES "Leagues"(leagueId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (playerId) REFERENCES "PlayersIndex"(playerId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);

-- 19. Standings Table
CREATE TABLE IF NOT EXISTS "Standings" (
    year INT,
    seasonTypeId INT,
    seasonName VARCHAR(200),
    leagueId INT,
    midsizeName VARCHAR(40),
    leagueName VARCHAR(200),
    teamId INT,
    teamName VARCHAR(255),
    gamesPlayed INT,
    losses INT,
    pointDifferential INT,
    points INT,
    pointsAgainst INT,
    pointsFor INT,
    streak INT,
    ties INT,
    wins INT,
    awayGamesPlayed INT,
    awayLosses INT,
    awayPointsAgainst INT,
    awayPointsFor INT,
    awayTies INT,
    awayWins INT,
    deductions INT,
    homeGamesPlayed INT,
    homeLosses INT,
    homePointsAgainst INT,
    homePointsFor INT,
    homeTies INT,
    homeWins INT,
    ppg INT,
    teamRank INT,
    rankChange INT,
    timeStamp DATETIME,
    updateId INT,
    PRIMARY KEY (seasonTypeId, teamId),
    FOREIGN KEY (seasonTypeId) REFERENCES "SeasonInfo"(seasonTypeId),
    FOREIGN KEY (leagueId) REFERENCES "Leagues"(leagueId),
    FOREIGN KEY (teamId) REFERENCES "TeamInfo"(teamId),
    FOREIGN KEY (updateId) REFERENCES "UpdateId"(updateId)
);
