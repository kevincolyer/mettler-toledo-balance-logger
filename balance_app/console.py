"""
Console prompts shared by the application and its plugins.

Copyright (C) 2026 Kevin Colyer, BlockCraft Consulting

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

from __future__ import annotations


def ask(prompt: str, default=None) -> str:
    """Prompt the user; empty input returns the default."""
    suffix = f" [{default}]" if default is not None else ""
    answer = input(f"{prompt}{suffix}: ").strip()
    return answer if answer else ("" if default is None else str(default))


def ask_choice(prompt: str, choices: list[str], default: str) -> str:
    lookup = {c.lower(): c for c in choices}
    while True:
        answer = ask(f"{prompt} ({'/'.join(choices)})", default).lower()
        if answer in lookup:
            return lookup[answer]
        print(f"  Please enter one of: {', '.join(choices)}")


def ask_float(prompt: str, default: float, minimum: float = 0.0) -> float:
    while True:
        try:
            value = float(ask(prompt, default))
        except ValueError:
            print("  Please enter a number.")
            continue
        if value < minimum:
            print(f"  Value must be at least {minimum}.")
            continue
        return value


def ask_yes_no(prompt: str, default: bool = True) -> bool:
    answer = ask_choice(prompt, ["y", "n"], "y" if default else "n")
    return answer == "y"
