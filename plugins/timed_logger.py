"""
Timed logger: records the weight, in grams, to a CSV file at a fixed interval.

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

import csv
import time
from datetime import datetime, timedelta
from pathlib import Path

import serial

from balance_app.console import ask_choice, ask_float, ask_yes_no
from balance_app.mtsics import Balance, BalanceError
from balance_app.plugin import Context

NAME = "Timed logger"
DESCRIPTION = "Record the weight to a CSV file at a fixed interval"
DEFAULT_SETTINGS = {
    "interval": 10.0,         # seconds between readings
}


def run(ctx: Context) -> None:
    interval, duration, stable_only = ask_run_settings(ctx.settings)
    out_path = ctx.ask_output_file()
    ctx.save()
    record(ctx.balance, out_path, interval, duration, stable_only)


def ask_run_settings(settings: dict) -> tuple[float, timedelta | None, bool]:
    print("\n--- Recording settings ---")
    interval = ask_float("Reading interval in seconds", settings["interval"], minimum=0.5)
    settings["interval"] = interval

    mode = ask_choice("Stop recording with Ctrl-C (c) or after a time limit (t)?",
                      ["c", "t"], "c")
    duration = None
    if mode == "t":
        while True:
            hours = ask_float("  Hours", 0, minimum=0)
            minutes = ask_float("  Minutes", 0, minimum=0)
            duration = timedelta(hours=hours, minutes=minutes)
            if duration.total_seconds() > 0:
                break
            print("  The time limit must be greater than zero.")

    stable_only = not ask_yes_no(
        "Record immediately, stable or not (y), or wait for a stable value each time (n)?",
        True)
    return interval, duration, stable_only


def record(balance: Balance, out_path: Path, interval: float,
           duration: timedelta | None, stable_only: bool) -> None:
    start_wall = datetime.now()
    start = time.monotonic()
    end = start + duration.total_seconds() if duration else None
    count = errors = 0

    print(f"\nRecording to {out_path}")
    if duration:
        print(f"Will stop at {start_wall + duration:%Y-%m-%d %H:%M:%S} "
              f"(or press Ctrl-C to stop early).")
    else:
        print("Press Ctrl-C to stop.")
    print(f"{'Time':<20} {'Elapsed (s)':>12} {'Weight (g)':>14}  Stable")

    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["timestamp", "elapsed_s", "weight_g", "stable", "note"])
        fh.flush()

        next_t = start
        try:
            while True:
                now = time.monotonic()
                if end is not None and now >= end:
                    print("\nTime limit reached.")
                    break

                stamp = datetime.now()
                elapsed = now - start
                try:
                    status, grams, unit = balance.read_weight(stable_only)
                    note = "" if unit == "g" else f"converted from {unit}"
                    stable = "yes" if status == "S" else "no"
                    writer.writerow([stamp.isoformat(timespec="seconds"),
                                     f"{elapsed:.1f}", f"{grams:.5f}", stable, note])
                    print(f"{stamp:%Y-%m-%d %H:%M:%S} {elapsed:>12.1f} "
                          f"{grams:>14.5f}  {stable}")
                    count += 1
                except (BalanceError, serial.SerialException, OSError) as exc:
                    writer.writerow([stamp.isoformat(timespec="seconds"),
                                     f"{elapsed:.1f}", "", "", f"ERROR: {exc}"])
                    print(f"{stamp:%Y-%m-%d %H:%M:%S} {elapsed:>12.1f}  ERROR: {exc}")
                    errors += 1
                fh.flush()

                # Schedule from the start time so the interval does not drift.
                next_t += interval
                now = time.monotonic()
                if next_t < now:  # a reading overran; skip missed slots
                    next_t += ((now - next_t) // interval + 1) * interval
                if end is not None:
                    next_t_capped = min(next_t, end)
                else:
                    next_t_capped = next_t
                while True:
                    remaining = next_t_capped - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(remaining, 0.25))  # short sleeps keep Ctrl-C responsive
        except KeyboardInterrupt:
            print("\nStopped by user (Ctrl-C).")

    total = timedelta(seconds=round(time.monotonic() - start))
    print(f"\n{count} readings recorded, {errors} errors, run time {total}.")
    print(f"Data saved to {out_path}")
