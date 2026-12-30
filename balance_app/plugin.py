"""
Finding plugins, and the context they are run with.

A plugin is a module in the plugins/ folder that defines:

    NAME              title shown in the menu
    DESCRIPTION       one-line summary shown in the menu
    DEFAULT_SETTINGS  (optional) dict of the plugin's own saved settings
    run(ctx)          the application; ctx is a Context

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

import importlib
import pkgutil
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType

import plugins

from .config import save_config
from .console import ask
from .mtsics import Balance


@dataclass
class Context:
    """What a plugin is given to work with."""

    plugin_id: str     # the plugin's module name, e.g. "timed_logger"
    balance: Balance   # connected and responding; closed by the application
    info: dict         # "serial" and, if the balance reports it, "type"
    config: dict       # shared settings, e.g. config["output_dir"]
    settings: dict     # this plugin's own settings

    def save(self) -> None:
        """Save the shared settings and this plugin's settings."""
        save_config(self.config)

    def ask_output_file(self) -> Path:
        """
        Ask for the output folder and an optional label, and return the CSV path.
        The name always has the plugin and a timestamp in it, e.g.
        timed_logger_20260131_142530.csv or timed_logger_salt_20260131_142530.csv
        """
        out_dir = Path(ask("Output folder", self.config["output_dir"])).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        self.config["output_dir"] = str(out_dir)
        label = ask("Label to add to the CSV file name (optional)")
        label = re.sub(r"[^\w.-]+", "-", label.removesuffix(".csv")).strip("-.")
        parts = [self.plugin_id, label, f"{datetime.now():%Y%m%d_%H%M%S}"]
        return out_dir / ("_".join(p for p in parts if p) + ".csv")


def plugin_id(plugin: ModuleType) -> str:
    return plugin.__name__.rpartition(".")[2]


def discover() -> list[ModuleType]:
    """Import all plugins, sorted by file name. A broken one is reported and skipped."""
    found = []
    for name in sorted(m.name for m in pkgutil.iter_modules(plugins.__path__)):
        if name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"plugins.{name}")
            missing = [a for a in ("NAME", "DESCRIPTION", "run") if not hasattr(module, a)]
            if missing:
                raise AttributeError(f"missing {', '.join(missing)}")
        except Exception as exc:  # one bad plugin must not stop the others
            print(f"Warning: skipping plugin '{name}' ({type(exc).__name__}: {exc})")
            continue
        found.append(module)
    return found


def plugin_settings(plugin: ModuleType, config: dict) -> dict:
    """Return the plugin's settings (stored in config), with defaults filled in."""
    settings = config["plugins"].setdefault(plugin_id(plugin), {})
    for key, value in getattr(plugin, "DEFAULT_SETTINGS", {}).items():
        settings.setdefault(key, value)
    return settings
