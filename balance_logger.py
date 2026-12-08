#!/usr/bin/env python3
"""
Mettler Toledo AX105 balance logger (MT-SICS over RS232).

Polls the balance at a fixed interval and writes the readings, in grams,
to a CSV file. Works on Windows and Linux (requires pyserial).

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

import csv
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    sys.exit("pyserial is not installed. Install it with:  pip install pyserial")


APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "balance_config.json"

DEFAULT_CONFIG = {
    "port": "COM1" if sys.platform.startswith("win") else "/dev/ttyUSB0",
    "baudrate": 9600,
    "framing": "8N",          # 8 bit / none
    "stopbits": 1,
    "handshake": "none",      # none | xonxoff | rtscts
    "eol": "CRLF",            # CRLF | CR | LF
    "timeout": 2.0,           # seconds to wait for a reply
    "interval": 10.0,         # seconds between readings
    "output_dir": str(APP_DIR),
}

BAUD_RATES = [150, 300, 600, 1200, 2400, 4800, 9600, 19200]

# Bits/parity combinations supported by the AX balance.
FRAMINGS = {
    "8N": (serial.EIGHTBITS, serial.PARITY_NONE, "8 bit / none"),
    "7E": (serial.SEVENBITS, serial.PARITY_EVEN, "7 bit / even"),
    "7O": (serial.SEVENBITS, serial.PARITY_ODD, "7 bit / odd"),
    "7N": (serial.SEVENBITS, serial.PARITY_NONE, "7 bit / none"),
}

EOLS = {"CRLF": b"\r\n", "CR": b"\r", "LF": b"\n"}

# Conversion factors from the balance's unit to grams.
UNIT_TO_GRAMS = {
    "g": 1.0,
    "mg": 1e-3,
    "kg": 1e3,
    "ug": 1e-6,
    "µg": 1e-6,
    "ct": 0.2,               # metric carat
    "oz": 28.349523125,
    "ozt": 31.1034768,       # troy ounce
    "lb": 453.59237,
    "dwt": 1.55517384,       # pennyweight
    "gn": 0.06479891,        # grain
    "gr": 0.06479891,
}


# --------------------------------------------------------------------------- #
# Console helpers
# --------------------------------------------------------------------------- #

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


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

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
    return config


def save_config(config: dict) -> None:
    try:
        with CONFIG_FILE.open("w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2)
        print(f"Settings saved to {CONFIG_FILE}")
    except OSError as exc:
        print(f"Warning: could not save settings ({exc}).")


def query_serial_settings(config: dict) -> dict:
    print("\n--- Serial port settings (press Enter to accept the value in brackets) ---")

    # Ignore placeholder ports with no hardware behind them (common on Linux).
    ports = sorted((p for p in serial.tools.list_ports.comports() if p.hwid != "n/a"),
                   key=lambda p: p.device)
    if ports:
        print("Available serial ports:")
        for p in ports:
            print(f"  {p.device:<16} {p.description}")
        if config["port"] not in [p.device for p in ports] and len(ports) == 1:
            config["port"] = ports[0].device
    else:
        print("No serial ports detected (is the USB-serial adapter plugged in?).")

    config["port"] = ask("Serial port", config["port"])

    while True:
        try:
            baud = int(ask("Baud rate", config["baudrate"]))
        except ValueError:
            print("  Please enter a whole number.")
            continue
        if baud not in BAUD_RATES:
            print(f"  The balance supports: {', '.join(map(str, BAUD_RATES))}")
            continue
        config["baudrate"] = baud
        break

    print("Bits/parity: " + ", ".join(f"{k} = {v[2]}" for k, v in FRAMINGS.items()))
    config["framing"] = ask_choice("Bits/parity", list(FRAMINGS), config["framing"])
    config["handshake"] = ask_choice("Handshake", ["none", "xonxoff", "rtscts"],
                                     config["handshake"])
    config["eol"] = ask_choice("End-of-line", list(EOLS), config["eol"])
    return config


# --------------------------------------------------------------------------- #
# MT-SICS balance
# --------------------------------------------------------------------------- #

class BalanceError(Exception):
    pass


class Balance:
    """Minimal MT-SICS level 0 client."""

    def __init__(self, config: dict):
        bytesize, parity, _ = FRAMINGS[config["framing"]]
        self.eol = EOLS[config["eol"]]
        self.timeout = float(config["timeout"])
        self.ser = serial.Serial(
            port=config["port"],
            baudrate=int(config["baudrate"]),
            bytesize=bytesize,
            parity=parity,
            stopbits=serial.STOPBITS_ONE,
            xonxoff=config["handshake"] == "xonxoff",
            rtscts=config["handshake"] == "rtscts",
            timeout=self.timeout,
            write_timeout=self.timeout,
        )
        # Some USB adapters need DTR/RTS asserted and a moment to settle.
        try:
            if config["handshake"] != "rtscts":
                self.ser.rts = True
            self.ser.dtr = True
        except (OSError, serial.SerialException):
            pass  # not supported by every adapter/driver
        time.sleep(0.2)
        self.ser.reset_input_buffer()

    def close(self) -> None:
        if self.ser.is_open:
            self.ser.close()

    def command(self, cmd: str) -> str:
        """Send a command and return the first response line (without EOL)."""
        self.ser.reset_input_buffer()
        self.ser.write(cmd.encode("ascii") + b"\r\n")  # commands always end CR LF
        self.ser.flush()
        raw = self.ser.read_until(self.eol)
        if not raw.endswith(self.eol):
            raise BalanceError(f"no response to '{cmd}' within {self.timeout} s")
        line = raw[: -len(self.eol)].decode("ascii", errors="replace").strip("\r\n")
        if line in ("ES", "ET", "EL"):
            meaning = {"ES": "syntax error", "ET": "transmission error",
                       "EL": "logical error"}[line]
            raise BalanceError(f"'{cmd}' -> {line} ({meaning})")
        return line

    @staticmethod
    def _quoted(line: str) -> str:
        """Return the text between the first pair of quotes, or the tail."""
        if '"' in line:
            parts = line.split('"')
            if len(parts) >= 3:
                return parts[1]
        return line.split(" ", 2)[-1]

    def identify(self) -> dict:
        """Query serial number (I4) and type/capacity (I2)."""
        info = {}
        resp = self.command("I4")
        if not resp.startswith("I4 A"):
            raise BalanceError(f"unexpected reply to I4: {resp!r}")
        info["serial"] = self._quoted(resp)
        try:
            resp = self.command("I2")
            if resp.startswith("I2 A"):
                info["type"] = self._quoted(resp)
        except BalanceError:
            pass  # I2 is optional for the ping
        return info

    def read_weight(self, stable_only: bool = False) -> tuple[str, float, str]:
        """
        Read the weight. Returns (status, value_in_grams, unit_reported).
        status is 'S' (stable) or 'D' (dynamic/unstable).
        """
        cmd = "S" if stable_only else "SI"
        resp = self.command(cmd)
        # Expected: "S S     12.3456 g"  (ID, status, 10-char value, unit)
        if not resp.startswith("S "):
            raise BalanceError(f"unexpected reply: {resp!r}")
        status_char = resp[2:3]
        if status_char == "I":
            raise BalanceError("balance busy (command not executable now)")
        if status_char == "+":
            raise BalanceError("overload")
        if status_char == "-":
            raise BalanceError("underload (is the pan in place?)")
        if status_char not in ("S", "D"):
            raise BalanceError(f"unexpected status in reply: {resp!r}")

        body = resp[4:]
        # Value is a right-aligned 10-character field; on DeltaRange balances
        # (e.g. AX105DR) the last digit can be blank outside the fine range,
        # so split on whitespace rather than relying on fixed columns.
        tokens = body.split()
        if len(tokens) < 2:
            raise BalanceError(f"cannot parse weight: {resp!r}")
        unit = tokens[-1]
        value_text = "".join(tokens[:-1])
        try:
            value = float(value_text)
        except ValueError:
            raise BalanceError(f"cannot parse weight: {resp!r}") from None

        factor = UNIT_TO_GRAMS.get(unit) or UNIT_TO_GRAMS.get(unit.lower())
        if factor is None:
            raise BalanceError(
                f"balance unit '{unit}' cannot be converted to grams; "
                "set unit 1 on the balance to g")
        return status_char, value * factor, unit


# --------------------------------------------------------------------------- #
# Main program
# --------------------------------------------------------------------------- #

def connect(config: dict) -> tuple[Balance, dict]:
    """Open the port and ping the balance; loop until OK or the user quits."""
    while True:
        print(f"\nOpening {config['port']} at {config['baudrate']} baud, "
              f"{FRAMINGS[config['framing']][2]}, handshake {config['handshake']}...")
        balance = None
        try:
            balance = Balance(config)
            info = balance.identify()
            print("Communication OK.")
            print(f"  Balance type/capacity : {info.get('type', 'n/a')}")
            print(f"  Serial number         : {info['serial']}")
            return balance, info
        except (serial.SerialException, BalanceError, OSError) as exc:
            if balance:
                balance.close()
            print(f"Communication FAILED: {exc}")
            print("Check the cable, the port name and that the balance interface is set to "
                  "'Host' with matching settings.")
            if not ask_yes_no("Change settings and retry?", True):
                sys.exit(1)
            config = query_serial_settings(config)


def ask_run_settings(config: dict) -> tuple[float, timedelta | None, bool]:
    print("\n--- Recording settings ---")
    interval = ask_float("Reading interval in seconds", config["interval"], minimum=0.5)
    config["interval"] = interval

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


def choose_output_file(config: dict) -> Path:
    default_name = f"balance_{datetime.now():%Y%m%d_%H%M%S}.csv"
    out_dir = Path(ask("Output folder", config["output_dir"])).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    config["output_dir"] = str(out_dir)
    name = ask("CSV file name", default_name)
    if not name.lower().endswith(".csv"):
        name += ".csv"
    return out_dir / name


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


def main() -> None:
    print("=" * 60)
    print(" Mettler Toledo AX105 balance logger (MT-SICS)")
    print("=" * 60)

    try:
        config = load_config()
        config = query_serial_settings(config)
        balance, info = connect(config)
        try:
            interval, duration, stable_only = ask_run_settings(config)
            out_path = choose_output_file(config)
            save_config(config)
            record(balance, out_path, interval, duration, stable_only)
        finally:
            balance.close()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(130)


if __name__ == "__main__":
    main()
