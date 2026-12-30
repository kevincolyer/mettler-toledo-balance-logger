"""
Asking for the serial port settings and connecting to the balance.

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

from .console import ask, ask_choice, ask_yes_no
from .mtsics import BAUD_RATES, EOLS, FRAMINGS, Balance, BalanceError

import serial
import serial.tools.list_ports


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
