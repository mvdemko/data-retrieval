"""Log in to TennisLink, or print a league team's roster as JSON.

    retrieve-usta-team-roster login [--url URL]
    retrieve-usta-team-roster roster TEAM_URL [--show-browser]
    retrieve-usta-team-roster flight TEAM_URL [--show-browser]

`login` opens a visible Chrome window and waits for you to log in. `roster` prints
one team's roster; `flight` prints the roster of every team in its flight. Both
exit with status 2 when TennisLink needs logging in again.
"""

import argparse
import logging
import sys
from pathlib import Path

from data_retrieval.usta.leagues import client

EXIT_LOGIN_REQUIRED = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=client.DEFAULT_PROFILE_DIR,
        help="Chrome profile that holds the TennisLink login",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    login = commands.add_parser("login", help="Log in to TennisLink in a Chrome window")
    login.add_argument("--url", default=client.TENNISLINK_URL, help="Page to open")
    login.add_argument(
        "--timeout", type=int, default=600, help="Seconds to wait for the login"
    )

    roster = commands.add_parser("roster", help="Print a team's roster as JSON")
    roster.add_argument("team_url", help="The team's Stats & Standings link")
    roster.add_argument(
        "--show-browser", action="store_true", help="Run Chrome in a visible window"
    )

    flight = commands.add_parser(
        "flight", help="Print every roster in a team's flight as JSON"
    )
    flight.add_argument("team_url", help="The team's Stats & Standings link")
    flight.add_argument(
        "--show-browser", action="store_true", help="Run Chrome in a visible window"
    )

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")

    if args.command == "login":
        logged_in = client.open_login_window(args.url, args.profile_dir, args.timeout)
        print("Logged in." if logged_in else "Not logged in.")
        return 0 if logged_in else 1

    fetch = (
        client.fetch_team_roster
        if args.command == "roster"
        else client.fetch_flight_rosters
    )
    try:
        result = fetch(args.team_url, args.profile_dir, headless=not args.show_browser)
    except client.LoginRequired as e:
        print(f"{e}. Run `retrieve-usta-team-roster login` first.", file=sys.stderr)
        return EXIT_LOGIN_REQUIRED
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
