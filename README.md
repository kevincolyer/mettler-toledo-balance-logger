# Mettler Toledo AX105 balance logger

Works with a Mettler Toledo AX105 balance over RS232, using the MT-SICS protocol. Runs on Windows and Linux. A start-up menu offers the available applications, each of which is a [plugin](#writing-a-plugin):

- **Timed logger:** logs weight readings to CSV (in grams) at a fixed interval.
- **Autologger:** logs a stable weight to CSV each time you press the print key on the balance or the spacebar on the computer.

It should also work with other balances that speak MT-SICS over RS232, as it only uses basic commands (`I2`, `I4`, `S` and `SI`, plus `ST` for the autologger's print key option). Set the app's serial settings to match your balance; menu names and factory settings may differ from those described below.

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
1. Shows a menu of plugins to choose from.
2. Loads `balance_config.json`, if it exists, and asks you to confirm the serial settings.
3. Pings the balance (`I4` serial number, `I2` type/capacity) and reports the result.
4. Runs the plugin you chose.

### Timed logger

1. Asks for the reading interval, then whether to stop with Ctrl-C or after a time limit (hours/minutes).
2. Polls the balance with `SI` (immediate reading), or with `S` (wait for a stable reading) if you choose that.
3. Saves to a CSV file named after the plugin and the start time, such as `timed_logger_20260131_142530.csv`. You can add a label: `timed_logger_salt_20260131_142530.csv`.
4. Writes `timestamp, elapsed_s, weight_g, stable, note` to the CSV after every reading.

### Autologger

1. Turns on the balance's `ST` function, so that it sends a stable weight whenever its print/transfer key is pressed. If the balance doesn't support this, you can still use the spacebar.
2. Pressing the spacebar sends `S`, which asks the balance for a weight once it has settled. Further presses are ignored until that reading arrives.
3. Saves to a file such as `autologger_20260131_142530.csv`, with the columns `timestamp, elapsed_s, weight_g, stable, source, note`. `source` is `balance` or `spacebar`.
4. Runs until you press Ctrl-C, then turns `ST` off again.

If the print key does nothing, check that "Print key" isn't set to "Off" in the balance's weighing settings.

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

## Writing a plugin

Add a Python file to the `plugins/` folder and it appears in the menu. Files whose names start with `_` are ignored. For example, `plugins/single_reading.py`:

```python
from balance_app.console import ask_yes_no

NAME = "Single reading"
DESCRIPTION = "Show one weight"
DEFAULT_SETTINGS = {"stable_only": True}   # optional


def run(ctx):
    stable = ask_yes_no("Wait for a stable value?", ctx.settings["stable_only"])
    ctx.settings["stable_only"] = stable
    ctx.save()
    status, grams, unit = ctx.balance.read_weight(stable)
    print(f"{grams:.5f} g")
```

`run` is called once the balance is connected, and the app closes the connection afterwards. It receives:

- `ctx.balance`: `read_weight()` for the weight in grams, or `command("...")` for any MT-SICS command with a one-line reply. To react to readings as they arrive, use `send()`, `poll_line()` and `parse_weight()`, as `plugins/autologger.py` does. Weight and command errors raise `BalanceError` (from `balance_app.mtsics`) for problems such as overload or a timeout.
- `ctx.info`: the balance's `serial` number and, if reported, its `type`.
- `ctx.ask_output_file()`: asks where to save and returns a CSV path with the plugin's file name and a timestamp in it. Use this for any data your plugin saves, so users can tell files apart.
- `ctx.config`: settings shared by all plugins, such as `output_dir`.
- `ctx.settings`: this plugin's own settings, kept in `balance_config.json` when you call `ctx.save()`.

`balance_app.console` has helpers for asking questions, and `KeyReader` for single key presses. A plugin that fails to load is skipped with a warning.

## Testing without a balance

On Linux or macOS, `python tools/fake_balance.py` creates a virtual serial port and answers like a balance. The first weight is 1 g, and each one after that is 1 mg heavier. Leave it running, start the app in another terminal and enter the port it shows, such as `/dev/pts/5`. Press Enter in the fake balance's terminal to act as the balance's print key.

## Manuals

The manuals are Mettler Toledo's copyright, so they are not included here. Download them from Mettler Toledo:

- [Operating Instructions: AX and MX/UMX Balances](https://www.mt.com/au/en/home/library/operating-instructions/laboratory-weighing/AX_MX_UMX_2xx-3xx.html) (download page)
- [Reference Manual: MT-SICS Interface Commands for NewClassic Balances](https://www.mt.com/dam/product_organizations/laboratory_weighing/basic_weighing/Products/MT-SICS/MANUALS/en/MT-SICS_NewClassic_en_30014405.pdf) (PDF)
- [MT-SICS manual for AX/MX/UMX Balances](https://www.mt.com/dam/P5/labtec/phased-out/1-documents/ax-mx-umx-sics-ba-11780417.pdf) (PDF)

## Licence

Copyright (C) 2026 Kevin Colyer, BlockCraft Consulting

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY; see the [LICENSE](LICENSE) file for details.

For paid support please email Kevin Colyer, BlockCraft Consulting, kevin@thecolyers.net.
