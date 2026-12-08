"""Read a league team's registered players from TennisLink.

TennisLink only shows rosters to a logged-in USTA account, and its login has a
captcha, so this never logs in by itself. It uses a dedicated Chrome profile:
`open_login_window` opens that profile in a visible window for the person to log in,
and the login cookies it saves let `fetch_team_roster` run headless afterwards.

The roster isn't in the team page's HTML. The page loads the team from the code in
its URL fragment (`#&&s=...`), and the Player Roster tab is an ASP.NET postback, so
the roster only exists after a real browser clicks that tab.
"""

import logging
import re
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import (
    SessionNotCreatedException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from data_retrieval.usta.leagues.models.roster import (
    FlightRosters,
    RosterPlayer,
    TeamRoster,
)

TENNISLINK_URL = "https://tennislink.usta.com/"
# Outside every repository, so the login cookies can't be committed
DEFAULT_PROFILE_DIR = Path.home() / ".usta-chrome-profile"

TEAM_HEADER_ID = "ctl00_mainContent_tblTeamAnchor"
ROSTER_TAB_ID = "ctl00_mainContent_lnkPlayerRosterForTeams"
ROSTER_PANEL_ID = "ctl00_mainContent_pnlPlayerRoster"
ROSTER_REPORT_HEADER_ID = "ctl00_mainContent_tblPlayRosterHeader"

# TennisLink's logout links are only in the page when an account is logged in. In
# a narrow window they're hidden in a menu, so check that they exist, not that
# they're visible.
LOGOUT_LINK = "//a[contains(@onclick, 'logOut') or contains(@onclick, 'signOut')]"
# Where TennisLink sends a browser that isn't logged in
LOGIN_PAGE_HOST = "account.usta.com"
TENNISLINK_HOST = "tennislink.usta.com"
WINDOW_SIZE = "1400,1000"
# Team names in the Team Summary's standings: every team in the flight
STANDINGS_TEAM_LINKS = (
    "//a[contains(@id, 'rptTeamStandings') and contains(@id, 'LinkButton12')]"
)

DATE_PATTERN = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")


class LoginRequired(Exception):
    """The Chrome profile isn't logged in to TennisLink, or the login expired."""


class ProfileInUse(Exception):
    """Another Chrome, such as an open login window, is using the profile."""


def get_webdriver(profile_dir: Path, headless: bool) -> webdriver.Chrome:
    profile_dir.mkdir(parents=True, exist_ok=True)
    chrome_options = webdriver.ChromeOptions()
    chrome_options.add_argument(f"--user-data-dir={profile_dir}")
    # Wide enough for TennisLink's desktop layout
    chrome_options.add_argument(f"--window-size={WINDOW_SIZE}")
    if headless:
        chrome_options.add_argument("--headless=new")
    chrome_options.add_experimental_option(
        "prefs", {"profile.default_content_setting_values.geolocation": 2}
    )

    service = Service(ChromeDriverManager().install())
    try:
        return webdriver.Chrome(service=service, options=chrome_options)
    except SessionNotCreatedException as e:
        if "user data directory is already in use" in str(e):
            raise ProfileInUse(
                f"The Chrome profile at {profile_dir} is already open. "
                "Close that Chrome window and try again."
            ) from e
        raise


def on_login_page(driver: webdriver.Chrome) -> bool:
    return LOGIN_PAGE_HOST in urlparse(driver.current_url).netloc


def is_logged_in(driver: webdriver.Chrome) -> bool:
    return TENNISLINK_HOST in urlparse(driver.current_url).netloc and bool(
        driver.find_elements(By.XPATH, LOGOUT_LINK)
    )


def open_login_window(
    url: str = TENNISLINK_URL,
    profile_dir: Path = DEFAULT_PROFILE_DIR,
    timeout: int = 600,
) -> bool:
    """Open a visible Chrome window and wait for the person to log in to TennisLink.

    Returns True once TennisLink shows its LOGOUT link, and closes the window so the
    profile is free for headless fetches. Returns False if the window is closed or
    `timeout` seconds pass first.
    """
    driver = get_webdriver(profile_dir, headless=False)
    try:
        driver.get(url)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if is_logged_in(driver):
                    logging.info("Logged in to TennisLink")
                    return True
            except WebDriverException:
                # The window was closed, or a page is mid-navigation
                if not _window_open(driver):
                    return False
            time.sleep(2)
        return False
    except WebDriverException:
        return False
    finally:
        try:
            driver.quit()
        except WebDriverException:
            pass


def _window_open(driver: webdriver.Chrome) -> bool:
    try:
        return bool(driver.window_handles)
    except WebDriverException:
        return False


def _open_team_page(driver: webdriver.Chrome, team_url: str, timeout: int) -> None:
    """Load a team page, raising LoginRequired if TennisLink wants a login."""
    driver.get(team_url)
    # Either the team page loads, or TennisLink redirects to the sign-in page
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: on_login_page(d) or d.find_elements(By.ID, TEAM_HEADER_ID)
        )
    except TimeoutException:
        raise ValueError(f"No team page found at {team_url}") from None
    if on_login_page(driver) or not is_logged_in(driver):
        raise LoginRequired("TennisLink isn't logged in")


def _click(driver: webdriver.Chrome, element) -> None:
    """Click with JavaScript: TennisLink's ads can cover links near the bottom."""
    driver.execute_script("arguments[0].click();", element)


def _read_roster(driver: webdriver.Chrome, timeout: int) -> TeamRoster:
    """Click the open team page's Player Roster tab and parse the roster."""
    _click(
        driver,
        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.ID, ROSTER_TAB_ID))
        ),
    )
    # The report header and the player table arrive together; a team with no
    # players yet has the header but no player table
    WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.ID, ROSTER_REPORT_HEADER_ID))
    )
    return parse_team_roster(driver.page_source)


def fetch_team_roster(
    team_url: str,
    profile_dir: Path = DEFAULT_PROFILE_DIR,
    headless: bool = True,
    timeout: int = 30,
) -> TeamRoster:
    """Open a team's TennisLink page, click Player Roster, and parse the roster.

    `team_url` is the team's Stats & Standings link, including its `#&&s=...` part.
    """
    driver = get_webdriver(profile_dir, headless)
    try:
        _open_team_page(driver, team_url, timeout)
        return _read_roster(driver, timeout)
    finally:
        driver.quit()


def fetch_flight_rosters(
    team_url: str,
    profile_dir: Path = DEFAULT_PROFILE_DIR,
    headless: bool = True,
    timeout: int = 30,
) -> FlightRosters:
    """Read the roster of every team in a team's flight, including its own.

    Starts from the team's page, whose standings list the flight's teams, and
    opens each one in turn. Other teams' rosters only have player names; their
    team numbers are hidden. Teams whose roster can't be read are listed in
    `unread` by their name in the standings.
    """
    driver = get_webdriver(profile_dir, headless)
    try:
        _open_team_page(driver, team_url, timeout)
        links = [
            (link.get_attribute("id"), link.text.strip())
            for link in driver.find_elements(By.XPATH, STANDINGS_TEAM_LINKS)
        ]
        rosters, unread = [], []
        for index, (link_id, standings_name) in enumerate(links):
            try:
                if index:
                    # Only the URL's fragment would change, which doesn't reload
                    # the page, so leave it first
                    driver.get("about:blank")
                    _open_team_page(driver, team_url, timeout)
                link = WebDriverWait(driver, timeout).until(
                    EC.presence_of_element_located((By.ID, link_id))
                )
                header = driver.find_element(By.ID, TEAM_HEADER_ID)
                _click(driver, link)
                # The postback replaces the team header with the clicked team's
                WebDriverWait(driver, timeout).until(EC.staleness_of(header))
                rosters.append(_read_roster(driver, timeout))
            except LoginRequired:
                raise
            except (WebDriverException, ValueError) as e:
                logging.warning(
                    "Couldn't read the roster for %s: %s",
                    standings_name,
                    type(e).__name__,
                )
                unread.append(standings_name)
        return FlightRosters(rosters=rosters, unread=unread)
    finally:
        driver.quit()


def parse_team_roster(html: str) -> TeamRoster:
    """Parse a team page whose Player Roster tab is open."""
    soup = BeautifulSoup(html, "html.parser")
    panel = soup.find(id=ROSTER_PANEL_ID)
    if panel is None:
        raise ValueError("The page has no player roster")

    tables = panel.find_all("table")
    team = _header_and_values(_find_table(tables, "Team Name"))
    league = _header_and_values(_find_table(tables, "USTA Section"))
    captain = _header_and_values(_find_table(tables, "Captain Name"))
    facility = _header_and_values(_find_table(tables, "Facility Name"))
    players_table, full_details = None, False
    for first_header, details in (("Usta#", True), ("Player", False)):
        try:
            players_table, full_details = _find_table(tables, first_header), details
            break
        except ValueError:
            pass
    # Other teams' numbers show as "*****"
    team_number = team.get("Team Number", "").strip("*")
    season_start, season_end = _league_dates(soup)

    report_header = panel.find(id=ROSTER_REPORT_HEADER_ID)
    as_of = ""
    if report_header:
        match = re.search(r"As of\s+(.+)", report_header.get_text(" ", strip=True))
        as_of = match.group(1) if match else ""

    return TeamRoster(
        team_name=team.get("Team Name", ""),
        team_number=team_number,
        section=league.get("USTA Section", ""),
        district=league.get("USTA District", ""),
        league=league.get("Local League / League Type", ""),
        flight=league.get("Flight Name", ""),
        team_ntrp_gender=league.get("Team NTRP/Gender", ""),
        captain_name=captain.get("Captain Name", ""),
        facility_name=facility.get("Facility Name", ""),
        facility_address=facility.get("Facility Address", ""),
        full_details=full_details,
        season_start=_parse_date(team.get("Season Start", "")) or season_start,
        season_end=season_end,
        as_of=as_of,
        players=_players(players_table) if players_table else [],
    )


def _cells(row) -> list:
    return row.find_all(["td", "th"], recursive=False)


def _text(cell) -> str:
    return cell.get_text(" ", strip=True)


def _find_table(tables: list, first_header: str):
    """Find the table whose first cell reads `first_header`."""
    for table in tables:
        row = table.find("tr")
        cells = _cells(row) if row else []
        if cells and _text(cells[0]) == first_header:
            return table
    raise ValueError(f"The roster has no table starting with {first_header!r}")


def _header_and_values(table) -> dict[str, str]:
    """Map a two-row table's headers to the values under them."""
    header_row, value_row = table.find_all("tr")[:2]
    return {
        _text(header): _text(value)
        for header, value in zip(_cells(header_row), _cells(value_row))
    }


def _league_dates(soup) -> tuple[date | None, date | None]:
    """Read the start and end of the League Date range in the team header."""
    header = soup.find(id=TEAM_HEADER_ID)
    if header is None:
        return None, None
    rows = header.find_all("tr")
    for row, next_row in zip(rows, rows[1:]):
        labels = [_text(cell) for cell in _cells(row)]
        if "League Date" in labels:
            values = _cells(next_row)
            index = labels.index("League Date")
            if index < len(values):
                dates = DATE_PATTERN.findall(_text(values[index]))
                if len(dates) >= 2:
                    return _parse_date(dates[0]), _parse_date(dates[1])
    return None, None


def _players(table) -> list[RosterPlayer]:
    rows = table.find_all("tr")
    columns = {_text(cell): i for i, cell in enumerate(_cells(rows[0]))}

    players = []
    for row in rows[1:]:
        cells = _cells(row)
        if len(cells) < len(columns):
            continue

        def column(name: str) -> str:
            return _text(cells[columns[name]]) if name in columns else ""

        rating = rating_type = rating_date = None
        if "NTRP/Rating Date" in columns:
            rating, rating_type, rating_date = _rating(
                cells[columns["NTRP/Rating Date"]]
            )
        players.append(
            RosterPlayer(
                name=column("Player"),
                usta_number=column("Usta#"),
                membership_expires=_parse_date(column("Expiry Date")),
                ntrp_rating=rating,
                rating_type=rating_type,
                rating_date=rating_date,
                local_matches_played=_parse_int(column("Local Matches Played")),
                championship_matches_played=_parse_int(column("Champ Matches Played")),
                total_matches_played=_parse_int(column("Total Matches Played")),
                local_wins_by_default=_parse_int(column("Local Wins by Default")),
                championship_wins_by_default=_parse_int(
                    column("Champ Wins by Default")
                ),
                total_wins_by_default=_parse_int(column("Total Wins by Default")),
            )
        )
    return players


def _rating(cell) -> tuple[float | None, str | None, date | None]:
    """Split a rating cell such as "4.5 / C / 12/31/2026", one value per line.

    Whole ratings appear without a decimal: 4.0 shows as "4".
    """
    rating = rating_type = rating_date = None
    for part in cell.get_text("|", strip=True).split("|"):
        if re.fullmatch(r"\d(?:\.\d)?", part):
            rating = float(part)
        elif re.fullmatch(r"[A-Z]", part):
            rating_type = part
        elif DATE_PATTERN.fullmatch(part):
            rating_date = _parse_date(part)
    return rating, rating_type, rating_date


def _parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _parse_int(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        return 0
