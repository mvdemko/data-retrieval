"""A league team's registered players, as TennisLink's Player Roster report shows them."""

from datetime import date

from pydantic import BaseModel


class RosterPlayer(BaseModel):
    """A player registered on a team.

    Phone numbers are on the report too, but they aren't collected.
    """

    name: str
    usta_number: str
    # When the player's USTA membership expires
    membership_expires: date | None
    ntrp_rating: float | None
    # The letter after the rating: C (computer), S (self-rated), A (appeal), and so on
    rating_type: str | None
    rating_date: date | None
    local_matches_played: int
    championship_matches_played: int
    total_matches_played: int


class TeamRoster(BaseModel):
    team_name: str
    team_number: str
    section: str
    district: str
    league: str
    flight: str
    # For example "9.0/X": the team's NTRP level and gender (X is mixed)
    team_ntrp_gender: str
    season_start: date | None
    season_end: date | None
    # The report's own timestamp, for example "12/05/2026 5:34 PM EST"
    as_of: str
    players: list[RosterPlayer]
