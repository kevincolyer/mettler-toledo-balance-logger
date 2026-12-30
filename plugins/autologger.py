"""
Autologger: records a stable weight, in grams, to a CSV file each time the
print/transfer key on the balance, or the spacebar on the computer, is pressed.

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

from balance_app.console import KeyReader
from balance_app.mtsics import Balance, BalanceError
from balance_app.plugin import Context

NAME = "Autologger"
DESCRIPTION = "Record a stable weight when the balance's print key or the spacebar is pressed"

REPLY_LIMIT = 60.0   # seconds to wait for a spacebar reading before giving up
POLL_DELAY = 0.05    # seconds between checks for a key press or a reading


def run(ctx: Context) -> None:
    print()
    out_path = ctx.ask_output_file()
    ctx.save()

    # ST 1: send a stable weight whenever the balance's print/transfer key is pressed.
    try:
        reply = ctx.balance.command("ST 1")
        if reply != "ST A":
            raise BalanceError(f"unexpected reply to ST 1: {reply!r}")
        key_enabled = True
    except BalanceError as exc:
        key_enabled = False
        print(f"\nWarning: could not turn on logging from the balance's print key ({exc}).")

    try:
        record(ctx.balance, out_path, key_enabled)
    finally:
        if key_enabled:
            try:
                ctx.balance.command("ST 0")
            except (BalanceError, serial.SerialException, OSError):
                print("Note: the balance did not confirm that print key logging is off. "
                      "Switching it off and on again resets it.")


def record(balance: Balance, out_path: Path, key_enabled: bool) -> None:
    start = time.monotonic()
    count = errors = 0
    requested = None   # when the spacebar reading in progress was requested

    with out_path.open("w", newline="", encoding="utf-8") as fh, KeyReader() as keys:
        print(f"\nRecording to {out_path}")
        if key_enabled:
            print("Press the print key on the balance to record a stable weight.")
        if keys.available:
            print("Press the spacebar here to record a stable weight.")
        print("Press Ctrl-C to stop.")
        print(f"{'Time':<20} {'Elapsed (s)':>12} {'Weight (g)':>14}  Source")

        writer = csv.writer(fh)
        writer.writerow(["timestamp", "elapsed_s", "weight_g", "stable", "source", "note"])
        fh.flush()

        def log(source: str, line: str | None) -> bool:
            """Record a weight line, or a missing reply if line is None."""
            stamp = datetime.now()
            elapsed = time.monotonic() - start
            weight = stable = ""
            try:
                if line is None:
                    raise BalanceError(f"no stable weight within {REPLY_LIMIT:.0f} s")
                if line.startswith("S I"):
                    raise BalanceError("balance busy, or the weight did not settle")
                status, grams, unit = balance.parse_weight(line)
                weight = f"{grams:.5f}"
                stable = "yes" if status == "S" else "no"
                note = "" if unit == "g" else f"converted from {unit}"
            except BalanceError as exc:
                note = f"ERROR: {exc}"
            writer.writerow([stamp.isoformat(timespec="seconds"), f"{elapsed:.1f}",
                             weight, stable, source, note])
            fh.flush()
            print(f"{stamp:%Y-%m-%d %H:%M:%S} {elapsed:>12.1f} "
                  + (f"{weight:>14}  {source}" if weight else f" {note}"))
            return bool(weight)

        try:
            while True:
                while (key := keys.get()) is not None:
                    if key == " " and requested is None:
                        balance.send("S")   # the balance replies once it is stable
                        requested = time.monotonic()
                        print("Waiting for a stable weight...")

                while (line := balance.poll_line()) is not None:
                    if line.startswith("S ") or (line in ("ES", "ET", "EL") and requested):
                        source = "balance" if requested is None else "spacebar"
                        requested = None
                        if log(source, line):
                            count += 1
                        else:
                            errors += 1
                    elif line.startswith("I4 A"):
                        # Sent when the balance is switched on or reset, which
                        # turns ST off and cancels any request.
                        print("The balance was restarted.")
                        requested = None
                        if key_enabled:
                            balance.send("ST 1")

                if requested is not None and time.monotonic() - requested > REPLY_LIMIT:
                    requested = None
                    log("spacebar", None)
                    errors += 1
                time.sleep(POLL_DELAY)
        except KeyboardInterrupt:
            print("\nStopped by user (Ctrl-C).")
        except (serial.SerialException, OSError) as exc:
            print(f"\nStopped: lost the connection to the balance ({exc}).")

    total = timedelta(seconds=round(time.monotonic() - start))
    print(f"\n{count} readings recorded, {errors} errors, run time {total}.")
    print(f"Data saved to {out_path}")
