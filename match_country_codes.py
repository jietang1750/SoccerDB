"""Match ISO 3166 two-character country codes from country_codes-iso3166.csv
to the FIFACountry table in the excel4soccer MySQL database on the database
server.

FIFACountry.id is Excel4soccer's internal sequential id, NOT the ISO numeric
code (id=4 is Benin, while ISO 4 is Afghanistan), so rows are joined through
the 3-letter FIFA code / country name instead, and the ISO numeric code is
carried along as extra context. Most FIFA codes equal the ISO alpha-3 code;
exceptions (TAN/TZA, KUW/KWT, ...) fall back to name and alias matching.

Usage:  python match_country_codes.py
Output: SoccerDB/assets/country_codes.csv
"""

import csv
import sys
from pathlib import Path

import mysql.connector

BASE_DIR = Path(__file__).resolve().parent
ISO_CSV_PATH = BASE_DIR / "SoccerDB" / "assets" / "country_codes-iso3166.csv"
OUTPUT_PATH = BASE_DIR / "SoccerDB" / "assets" / "country_codes.csv"

# Fallbacks for names where excel4soccer diverges from ISO 3166 short names.
NAME_ALIASES = {
    "tanzania": "TZ",                  # ISO: "Tanzania, United Republic of" (FIFA code TAN != TZA)
    "vietnam": "VN",                   # ISO: "Viet Nam"
    "palestine": "PS",                 # ISO: "Palestine, State of"
    "south korea": "KR",               # ISO: "Korea, Republic of"
    "korea republic": "KR",            # FIFA displayName for South Korea
    "north korea": "KP",               # ISO: "Korea, Democratic People's Rep..."
    "ivory coast": "CI",               # ISO: "Cote d'Ivoire" (usually matches via CIV)
    "cote d'ivoire": "CI",
    "russia": "RU",                    # ISO: "Russian Federation"
    "china pr": "CN",                  # FIFA displayName for China
    "iran": "IR",                      # ISO: "Iran, Islamic Republic of"
    "usa": "US",                       # ISO: "United States"
    "curacao": "CW",                   # ISO: "Curacao" (with cedilla)
    "turkey": "TR",                    # ISO: "Turkiye"
    "macedonia": "MK",                 # ISO: "North Macedonia"
}


def load_iso_rows():
    """Return (by_alpha3, by_name, by_alpha2) lookup dicts from the ISO CSV."""
    with open(ISO_CSV_PATH, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    by_alpha3 = {r["Alpha-3 code"]: r for r in rows}
    by_name = {r["Country"].strip().lower(): r for r in rows}
    by_alpha2 = {r["Alpha-2 code"]: r for r in rows}
    return by_alpha3, by_name, by_alpha2


def fetch_fifa_countries():
    """Return all FIFACountry rows from the excel4soccer MySQL database."""
    conn = mysql.connector.connect(
        option_files=str(BASE_DIR / ".my.cnf"),
        option_groups=["client"],
    )
    cur = conn.cursor()
    cur.execute(
        "SELECT id, code, countryName FROM excel4soccer.FIFACountry ORDER BY id"
    )
    rows = cur.fetchall()
    conn.close()
    return rows


def find_iso_match(fifa_code, fifa_name, by_alpha3, by_name):
    """Locate the ISO row for one FIFACountry record; returns (iso_row, method)."""
    if fifa_code and fifa_code in by_alpha3:
        return by_alpha3[fifa_code], "alpha3"
    name_key = (fifa_name or "").strip().lower()
    if name_key in by_name:
        return by_name[name_key], "name"
    if name_key in NAME_ALIASES:
        return None, f"alias:{NAME_ALIASES[name_key]}"
    return None, ""


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    by_alpha3, by_name, by_alpha2 = load_iso_rows()
    countries = fetch_fifa_countries()

    fieldnames = [
        "countryId", "fifaCode", "fifaCountryName",
        "isoAlpha2", "isoAlpha3", "isoNumeric", "isoCountry", "matchMethod",
    ]
    matched = unmatched = 0
    unmatched_rows = []

    with open(OUTPUT_PATH, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for country_id, fifa_code, fifa_name in countries:
            iso_row, method = find_iso_match(fifa_code, fifa_name, by_alpha3, by_name)
            if iso_row is None and method.startswith("alias:"):
                iso_row = by_alpha2.get(method.split(":", 1)[1])
                method = "alias"
            if iso_row is not None:
                matched += 1
                writer.writerow({
                    "countryId": country_id,
                    "fifaCode": fifa_code,
                    "fifaCountryName": fifa_name,
                    "isoAlpha2": iso_row["Alpha-2 code"],
                    "isoAlpha3": iso_row["Alpha-3 code"],
                    "isoNumeric": iso_row["Numeric"],
                    "isoCountry": iso_row["Country"],
                    "matchMethod": method,
                })
            else:
                unmatched += 1
                unmatched_rows.append((country_id, fifa_code, fifa_name))
                writer.writerow({
                    "countryId": country_id,
                    "fifaCode": fifa_code,
                    "fifaCountryName": fifa_name,
                    "isoAlpha2": "",
                    "isoAlpha3": "",
                    "isoNumeric": "",
                    "isoCountry": "",
                    "matchMethod": "",
                })

    print(f"Wrote {OUTPUT_PATH}")
    print(f"Matched: {matched}/{len(countries)}   Unmatched: {unmatched}")
    if unmatched_rows:
        print("Unmatched rows (no ISO 3166 entry / football-only teams):")
        for row in unmatched_rows:
            print("  ", row)


if __name__ == "__main__":
    main()