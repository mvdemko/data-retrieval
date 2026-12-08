"""A league team's registered players, as TennisLink's Player Roster report shows them."""

from datetime import date

from pydantic import BaseModel


class RosterPlayer(BaseModel):
    """A player registered on a team.

    Phone numbers are on the report too, but they aren't collected. Other teams'
    rosters only show names, so every other field keeps its default for them.
    """

    name: str
    usta_number: str = ""
    # When the player's USTA membership expires
    membership_expires: date | None = None
    ntrp_rating: float | None = None
    # The letter after the rating: C (computer), S (self-rated), A (appeal), and so on
    rating_type: str | None = None
    rating_date: date | None = None
    local_matches_played: int = 0
    championship_matches_played: int = 0
    total_matches_played: int = 0
    # Matches won because the other team defaulted (walkovers)
    local_wins_by_default: int = 0
    championship_wins_by_default: int = 0
    total_wins_by_default: int = 0


class TeamRoster(BaseModel):
    team_name: str
    # Empty for other teams, whose numbers TennisLink hides
    team_number: str
    section: str
    district: str
    league: str
    flight: str
    # For example "9.0/X": the team's NTRP level and gender (X is mixed)
    team_ntrp_gender: str
    captain_name: str = ""
    # The team's home courts
    facility_name: str = ""
    facility_address: str = ""
    # True for the logged-in captain's own team, whose roster has USTA numbers,
    # ratings and matches played. Other teams' rosters only have names.
    full_details: bool = True
    season_start: date | None
    season_end: date | None
    # The report's own timestamp, for example "12/05/2026 5:34 PM EST"
    as_of: str
    players: list[RosterPlayer]


class FlightRosters(BaseModel):
    """Every roster in a flight, as read from one team's standings."""

    rosters: list[TeamRoster]
    # Teams in the standings whose roster couldn't be read, by standings name.
    # Teams that haven't formed yet show only as their flight level, like "SD 9.0".
    unread: list[str] = []
