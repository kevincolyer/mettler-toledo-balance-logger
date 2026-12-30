#!/usr/bin/env python3
"""
Mettler Toledo balance application (MT-SICS over RS232).

Offers a menu of the plugins in the plugins/ folder, connects to the
balance and runs the chosen one. Works on Windows and Linux (requires
pyserial).

Balance setup (Menu > Peripherals > Host > Define):
    9600 baud, 8 bit / no parity, handshake none, end-of-line <CR><LF>

Usage:
    python balance_logger.py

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

import sys
from types import ModuleType

from balance_app.config import load_config
from balance_app.connection import connect, query_serial_settings
from balance_app.console import ask
from balance_app.plugin import Context, discover, plugin_id, plugin_settings


def choose_plugin(plugins: list[ModuleType]) -> ModuleType | None:
    """Show the menu; returns None if the user quits."""
    print("\nWhat would you like to do?")
    for number, plugin in enumerate(plugins, start=1):
        print(f"  {number}. {plugin.NAME} - {plugin.DESCRIPTION}")
    print("  q. Quit")
    while True:
        answer = ask("Choose", 1).lower()
        if answer == "q":
            return None
        if answer in [str(n) for n in range(1, len(plugins) + 1)]:
            return plugins[int(answer) - 1]
        print(f"  Please enter a number from 1 to {len(plugins)}, or q.")


def main() -> None:
    print("=" * 60)
    print(" Mettler Toledo balance application (MT-SICS)")
    print("=" * 60)

    try:
        plugins = discover()
        if not plugins:
            sys.exit("No usable plugins found in the plugins folder.")
        plugin = choose_plugin(plugins)
        if plugin is None:
            return
        print(f"\n=== {plugin.NAME} ===")

        config = query_serial_settings(load_config())
        balance, info = connect(config)
        try:
            plugin.run(Context(plugin_id(plugin), balance, info, config,
                               plugin_settings(plugin, config)))
        finally:
            balance.close()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(130)


if __name__ == "__main__":
    main()
