"""Minimal workflow demo for premier_league_api."""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path
from typing import Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

APIClient = None
EmptyResponse = None
create_competitions_file = None
competitions_module = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a minimal premier_league_api workflow."
    )
    parser.add_argument(
        "--competition",
        default="EN_PR",
        help="Competition abbreviation from premier_league_api.competitions.",
    )
    parser.add_argument(
        "--season",
        default=None,
        help="Season label such as 2023/24. Defaults to the latest local label.",
    )
    parser.add_argument(
        "--gameweek",
        type=int,
        default=1,
        help="Gameweek number to inspect.",
    )
    parser.add_argument(
        "--player",
        default="Saka",
        help="Player name to search for.",
    )
    parser.add_argument(
        "--refresh-competitions",
        action="store_true",
        help="Regenerate competitions.py if the local season catalog is outdated.",
    )
    return parser.parse_args()


def get_competition_class(abbreviation: str):
    if competitions_module is None:
        raise RuntimeError("API modules are not loaded.")
    competition_cls = getattr(competitions_module, abbreviation, None)
    if competition_cls is None or not hasattr(competition_cls, "seasons"):
        raise ValueError(
            f"Unknown competition '{abbreviation}'. "
            "Check premier_league_api.competitions for valid abbreviations."
        )
    return competition_cls


def latest_local_season_label(competition_cls) -> str:
    return next(iter(competition_cls.seasons))


def resolve_competition_and_season(
    competition_abbr: str, season_label: str | None, refresh_competitions: bool
) -> Tuple[object, str, int]:
    global competitions_module  # pylint: disable=global-statement

    competition_cls = get_competition_class(competition_abbr)
    chosen_label = season_label or latest_local_season_label(competition_cls)
    season_id = competition_cls.get_season_by_label(chosen_label)

    if season_id is None and refresh_competitions:
        create_competitions_file()
        competitions_module = importlib.reload(competitions_module)
        competition_cls = get_competition_class(competition_abbr)
        if season_label is None:
            chosen_label = latest_local_season_label(competition_cls)
        season_id = competition_cls.get_season_by_label(chosen_label)

    if season_id is None:
        raise ValueError(
            f"Season '{chosen_label}' was not found for {competition_abbr}. "
            "Try --refresh-competitions or pick another season label."
        )

    return competition_cls, chosen_label, season_id


def choose_player(search_results, requested_name: str):
    requested_name_lower = requested_name.lower()
    for player in search_results:
        if player.fullName.lower() == requested_name_lower:
            return player
    return search_results[0]


def print_header(title: str) -> None:
    print()
    print(title)
    print("-" * len(title))


def print_fixtures(fixtures: Sequence[object]) -> None:
    for fixture in fixtures:
        print(f"[{fixture.id}] {fixture.abbr_score}")


def print_fixture_events(fixture, limit: int = 5) -> None:
    if not fixture.events:
        print("No fixture events returned.")
        return

    print(f"Showing the first {min(limit, len(fixture.events))} events:")
    for event in fixture.events[:limit]:
        print(f"  {event.timeLabel or '?'} | {event.type} | {event.description}")


def print_player_stats(player, stat_names: Sequence[str]) -> None:
    for stat_name in stat_names:
        stat = getattr(player, stat_name, None)
        if stat is not None:
            print(f"  {stat_name}: {stat.value}")


def load_api_modules() -> None:
    global APIClient  # pylint: disable=global-statement
    global EmptyResponse  # pylint: disable=global-statement
    global create_competitions_file  # pylint: disable=global-statement
    global competitions_module  # pylint: disable=global-statement

    if APIClient is not None and competitions_module is not None:
        return

    from premier_league_api import (  # pylint: disable=import-outside-toplevel
        APIClient as imported_client,
        EmptyResponse as imported_empty_response,
        create_competitions_file as imported_create_competitions_file,
    )
    import premier_league_api.competitions as imported_competitions_module

    APIClient = imported_client
    EmptyResponse = imported_empty_response
    create_competitions_file = imported_create_competitions_file
    competitions_module = imported_competitions_module


def main() -> int:
    args = parse_args()

    try:
        load_api_modules()
    except ModuleNotFoundError as exc:
        print(
            f"Missing dependency: {exc.name}. Install requirements.txt first.",
            file=sys.stderr,
        )
        return 1

    try:
        competition_cls, season_label, season_id = resolve_competition_and_season(
            competition_abbr=args.competition,
            season_label=args.season,
            refresh_competitions=args.refresh_competitions,
        )

        client = APIClient()

        teams = client.get_teams_in_season(season_id)
        gameweeks = client.get_gameweeks(season_id)
        fixtures = client.get_fixtures(season_id=season_id, gameweek=args.gameweek)
        player_hits = client.search_player(args.player)

        print_header("Season context")
        print(f"Competition: {competition_cls.description} ({competition_cls.abbreviation})")
        print(f"Competition ID: {competition_cls.id}")
        print(f"Season: {season_label}")
        print(f"Season ID: {season_id}")
        print(f"Teams in season: {len(teams)}")
        print(f"Gameweeks in season: {len(gameweeks)}")

        print_header(f"Gameweek {args.gameweek} fixtures")
        if fixtures:
            print_fixtures(fixtures)
            fixture = client.get_fixture(fixtures[0].id)
            print_header("Fixture detail")
            print(f"Fixture ID: {fixture.id}")
            print(f"Score: {fixture.score}")
            print(f"Venue: {fixture.stadium}, {fixture.city}")
            print(f"Attendance: {fixture.attendance}")
            print(f"Match clock: {fixture.time}")
            print_fixture_events(fixture)
        else:
            print("No fixtures returned for the requested gameweek.")

        print_header(f"Player search: {args.player}")
        if not player_hits:
            print("No matching players were found.")
            return 0

        selected_player = choose_player(player_hits, args.player)
        print(f"Search hits: {len(player_hits)}")
        print(f"Selected player: {selected_player.fullName} (ID {selected_player.id})")
        print(f"Search summary: goals={selected_player.goals}, assists={selected_player.assists}")

        player = client.get_player(
            player_id=selected_player.id,
            comp_id=competition_cls.id,
            season_id=season_id,
            generate_stats=True,
        )

        print_header("Player detail")
        print(f"Full name: {player.fullName}")
        print(f"Position: {player.position} / {player.positionInfo}")
        print(f"Birth country: {player.birthCountry.country}")
        print(f"National team: {player.nationalTeam.country}")
        print(f"Birthday: {player.birthday}")
        print("Selected stats:")
        print_player_stats(
            player,
            stat_names=(
                "appearances",
                "goals",
                "goal_assist",
                "accurate_pass",
                "mins_played",
            ),
        )
        return 0

    except ValueError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"Runtime error: {exc}", file=sys.stderr)
        return 1
    except EmptyResponse:
        print("The API returned an empty response.", file=sys.stderr)
        return 1
    except Exception as exc:
        if exc.__class__.__module__.startswith("requests"):
            print(f"Request failed: {exc}", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    raise SystemExit(main())
