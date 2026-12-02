"""Check a restaurant's menu file the way the production start-up does, before the app is restarted with it.

    uv run python -m orderline.menu_check menus/your-restaurant.yaml

Prints every missing translation, synonym, opening-hours problem and TODO, and exits 1 if there is any. A menu that passes
starts outside demo mode.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .menu import load_menu, translation_problems


def check(path: Path) -> list[str]:
    try:
        menu = load_menu(path)
    except (ValueError, KeyError, OSError) as problem:
        return [f"the menu file does not load: {type(problem).__name__}: {problem}"]
    problems = translation_problems(menu)
    hours = menu.restaurant.hours
    if hours is None:
        problems.append("no 'hours:' block under 'restaurant:'")
    elif not any(hours.weekly.values()):
        problems.append("every weekday in 'hours:' is closed: the agent would refuse every order")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("menu", type=Path)
    problems = check(parser.parse_args(argv).menu)
    for problem in problems:
        print(f"- {problem}")
    print("OK: this menu starts in production." if not problems else f"{len(problems)} problem(s): fix them before going live.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
