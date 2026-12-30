"""
Loading and saving balance_config.json.

Settings shared by every plugin are at the top level. Each plugin's own
settings are under "plugins", keyed by the plugin's module name.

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

import json
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = APP_DIR / "balance_config.json"

DEFAULT_CONFIG = {
    "port": "COM1" if sys.platform.startswith("win") else "/dev/ttyUSB0",
    "baudrate": 9600,
    "framing": "8N",          # 8 bit / none
    "stopbits": 1,
    "handshake": "none",      # none | xonxoff | rtscts
    "eol": "CRLF",            # CRLF | CR | LF
    "timeout": 2.0,           # seconds to wait for a reply
    "output_dir": str(APP_DIR),
}


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            with CONFIG_FILE.open("r", encoding="utf-8") as fh:
                config.update(json.load(fh))
            print(f"Loaded settings from {CONFIG_FILE}")
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Warning: could not read {CONFIG_FILE} ({exc}); using defaults.")
    else:
        print("No config file found; using defaults.")
    config.setdefault("plugins", {})
    if "interval" in config:  # file written before plugins existed
        config["plugins"].setdefault("timed_logger", {})["interval"] = config.pop("interval")
    return config


def save_config(config: dict) -> None:
    try:
        with CONFIG_FILE.open("w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2)
        print(f"Settings saved to {CONFIG_FILE}")
    except OSError as exc:
        print(f"Warning: could not save settings ({exc}).")
