#!/usr/bin/env python3
"""
Fake MT-SICS balance for trying out the application without hardware.

Creates a virtual serial port (Linux and macOS only) and answers on it. The
first weight is 1 g and each one after that is 1 mg heavier.

Usage:
    python tools/fake_balance.py

Then run balance_logger.py in another terminal and enter the port shown.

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

import os
import select
import sys

try:
    import pty
    import tty
except ImportError:
    sys.exit("The fake balance needs Linux or macOS.")

START_MG = 1000
STEP_MG = 1


class FakeBalance:
    def __init__(self) -> None:
        self.weight_mg = START_MG
        self.key_sends = False   # set by ST 1

    def weigh(self) -> str:
        line = f"S S {self.weight_mg / 1000:10.5f} g"
        self.weight_mg += STEP_MG
        return line

    def reply(self, command: str) -> str:
        if command in ("S", "SI"):
            return self.weigh()
        if command == "I2":
            return 'I2 A "AX105 (fake) 109.00000 g"'
        if command == "I4":
            return 'I4 A "FAKE0001"'
        if command == "ST":
            return f"ST A {int(self.key_sends)}"
        if command in ("ST 0", "ST 1"):
            self.key_sends = command == "ST 1"
            return "ST A"
        return "ES"


def main() -> None:
    balance = FakeBalance()
    # The app's end stays open here too, so the app can disconnect and reconnect.
    port, app_end = pty.openpty()
    tty.setraw(app_end)

    def send(line: str) -> None:
        print(f"  sent     {line}", flush=True)
        os.write(port, line.encode("ascii") + b"\r\n")

    print(f"Fake balance ready on serial port:  {os.ttyname(app_end)}")
    print("Press Enter here to act as the balance's print key, or Ctrl-C to quit.",
          flush=True)

    inputs = [port, sys.stdin]
    received = b""
    try:
        while True:
            ready = select.select(inputs, [], [])[0]
            if port in ready:
                received += os.read(port, 1024)
                *lines, received = received.split(b"\r\n")
                for raw in lines:
                    command = raw.decode("ascii", errors="replace")
                    print(f"  received {command}")
                    send(balance.reply(command))
            if sys.stdin in ready:
                if not sys.stdin.readline():
                    inputs.remove(sys.stdin)   # no keyboard; keep answering the app
                elif balance.key_sends:
                    print("  print key pressed")
                    send(balance.weigh())
                else:
                    print("  print key pressed, but ignored: the app hasn't turned it on (ST 1)")
    except KeyboardInterrupt:
        print("\nFake balance stopped.")


if __name__ == "__main__":
    main()
