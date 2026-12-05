"""Tests for parsing TennisLink's Player Roster report."""

from datetime import date
from pathlib import Path

import pytest

from data_retrieval.usta.leagues.client import parse_team_roster

FIXTURE = Path(__file__).parent / "fixtures" / "team_roster.html"


@pytest.fixture(scope="module")
def roster():
    return parse_team_roster(FIXTURE.read_text())


def test_team_details(roster):
    assert roster.team_name == "SD 9.0 Example TC/ Rivera"
    assert roster.team_number == "6500000001"
    assert roster.section == "USTA/SO. CALIFORNIA"
    assert roster.district == "SAN DIEGO"
    assert roster.league == "2027 Mixed Doubles 18 & Over Winter - SD"
    assert roster.flight == "SD - 9.0"
    assert roster.team_ntrp_gender == "9.0/X"
    assert roster.as_of == "12/05/2026 5:34 PM EST"


def test_season_dates(roster):
    assert roster.season_start == date(2027, 1, 9)
    assert roster.season_end == date(2027, 4, 4)


def test_skips_rows_that_are_not_players(roster):
    assert [p.name for p in roster.players] == [
        "Alex Rivera",
        "Jordan Lee",
        "Casey Morgan",
        "José Ortiz-Núñez",
    ]


def test_player_details(roster):
    jordan = roster.players[1]
    assert jordan.usta_number == "1000000002"
    assert jordan.membership_expires == date(2027, 6, 30)
    assert jordan.rating_date == date(2026, 12, 31)
    assert jordan.local_matches_played == 2
    assert jordan.championship_matches_played == 1
    assert jordan.total_matches_played == 3


def test_ratings(roster):
    # A whole rating shows as "4", not "4.0"
    assert [(p.ntrp_rating, p.rating_type) for p in roster.players] == [
        (4.5, "C"),
        (4.0, "C"),
        (5.0, "S"),
        (4.5, "C"),
    ]


def test_phone_numbers_are_not_kept(roster):
    assert "555-555-0100" not in roster.model_dump_json()


def test_page_without_roster():
    with pytest.raises(ValueError, match="no player roster"):
        parse_team_roster("<html><body><p>Log in</p></body></html>")
