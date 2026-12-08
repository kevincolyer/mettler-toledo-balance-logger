# Mettler Toledo AX105 balance logger

Logs weight readings from a Mettler Toledo AX105 balance to CSV (in grams) over RS232, using the MT-SICS protocol. Runs on Windows and Linux.

## Setup

1. Install Python 3.9 or newer, then run: `pip install -r requirements.txt`
2. On the balance, go to Menu > Peripherals, select **Host**, then **Define**:
   9600 baud, 8 bit/none, handshake none, end-of-line `<CR><LF>`.
3. Connect the balance's RS232C port to the PC with a USB-serial adapter.
   - Windows: find the COMx port in Device Manager.
   - Linux: usually `/dev/ttyUSB0`. Your user must be in the `dialout` group.

## Run

    python balance_logger.py

The app:
1. Loads `balance_config.json`, if it exists, and asks you to confirm the serial settings.
2. Pings the balance (`I4` serial number, `I2` type/capacity) and reports the result.
3. Asks for the reading interval, then whether to stop with Ctrl-C or after a time limit (hours/minutes).
4. Polls the balance with `SI` (immediate reading), or with `S` (wait for a stable reading) if you choose that.
5. Writes `timestamp, elapsed_s, weight_g, stable, note` to the CSV after every reading.

Ctrl-C always stops recording cleanly. Errors such as overload or a timeout are logged as rows with a note, and recording continues.

## Notes

- **Factory handshake setting:** the balance ships with XON/XOFF handshake. On the balance, go to Peripherals > Host > Define and set handshake to "none", or choose `xonxoff` in the app to match.
- **Grams:** if the balance's display unit isn't grams, readings are converted to grams and the `note` column says so.
- **Last digit on the AX105:** this is a DeltaRange model, so outside the fine range the balance leaves the last digit blank. Those readings are recorded with one fewer decimal place.
- **Stable readings:** with the "wait for a stable reading" option, a reading can arrive late if the balance takes a while to settle.
- **Data safety:** the CSV is saved after every reading, so a crash or power loss keeps the data up to that point.
- **Timing:** readings stay on the interval schedule over long runs instead of slowly drifting later. If a reading overruns, the missed slots are skipped.
- **Linux permissions:** to open the serial port, your user usually has to be in the `dialout` group (`sudo usermod -aG dialout $USER`, then log out and back in).
- **Testing:** this has been tested against a simulated balance, not yet on a real AX105.

## Licence

Copyright (C) 2026 Kevin Colyer, BlockCraft Consulting

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY; see the [LICENSE](LICENSE) file for details.

For paid support please email Kevin Colyer, BlockCraft Consulting, kevin@thecolyers.net.
