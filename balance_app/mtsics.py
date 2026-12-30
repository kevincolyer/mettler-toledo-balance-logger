"""
MT-SICS client for Mettler Toledo balances over RS232.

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
import time

try:
    import serial
except ImportError:
    sys.exit("pyserial is not installed. Install it with:  pip install pyserial")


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
        self._received = b""  # partial line held by poll_line()

    def close(self) -> None:
        if self.ser.is_open:
            self.ser.close()

    def send(self, cmd: str) -> None:
        """Send a command without waiting for the reply; see poll_line()."""
        self.ser.write(cmd.encode("ascii") + b"\r\n")  # commands always end CR LF
        self.ser.flush()

    def poll_line(self) -> str | None:
        """Return the next line the balance has sent, or None if there isn't one yet."""
        self._received += self.ser.read(self.ser.in_waiting)
        raw, eol, rest = self._received.partition(self.eol)
        if not eol:
            return None
        self._received = rest
        return self._decode(raw)

    @staticmethod
    def _decode(raw: bytes) -> str:
        return raw.decode("ascii", errors="replace").strip("\r\n")

    def command(self, cmd: str) -> str:
        """Send a command and return the first response line (without EOL)."""
        self.ser.reset_input_buffer()
        self._received = b""
        self.send(cmd)
        raw = self.ser.read_until(self.eol)
        if not raw.endswith(self.eol):
            raise BalanceError(f"no response to '{cmd}' within {self.timeout} s")
        line = self._decode(raw)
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
        return self.parse_weight(self.command("S" if stable_only else "SI"))

    @staticmethod
    def parse_weight(resp: str) -> tuple[str, float, str]:
        """Parse a weight line from the balance; returns the same as read_weight()."""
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
