# Callibri Muscle Tracker

Python scripts for recording **EMG** (muscle activity) and **ECG** (heart activity) from a [Neurotech Callibri](https://neurotech.pro/) Bluetooth LE sensor. Each script finds the sensor, configures it, records for a set time, and saves the data to CSV.

| Script | Signal | Output |
| --- | --- | --- |
| `emgscript.py` | EMG (can also record raw ECG via `SIGNAL_MODE`) | Raw and envelope CSV, plus a PNG plot |
| `ecgscript.py` | ECG with heart-rate analysis | Raw ECG CSV, plus a heart rate / RR interval / stress index CSV |

## Features

- Auto-discovers the Callibri over Bluetooth LE (or targets a specific serial number)
- Configures electrode input, gain, offset, signal type and sampling rate on the device
- **EMG:** hardware filtering (mains notch, 10 Hz high-pass, 400 Hz low-pass), a live 100 ms RMS envelope, a CSV log and a plot saved to PNG
- **ECG:** real-time R-peak detection through the Callibri ECG math library, giving heart rate (bpm), RR interval (s) and a stress index
- Progress shown in the terminal, and `Ctrl+C` stops a recording early without losing the data captured so far

## Requirements

- Python 3.9+
- A Callibri sensor, charged and switched on, with electrodes attached
- A Bluetooth LE adapter (the scripts' error messages assume Windows, where the sensor should be paired first)
- Python packages:
  - `numpy` and `matplotlib` (EMG script)
  - Neurotech's SDK, which provides the `neurosdk` module (PyPI: `pyneurosdk2`)
  - Neurotech's Callibri ECG library, which provides `callibri_ecg` (ECG script only)

The repository has no `requirements.txt`, and I haven't confirmed the exact PyPI package names. Check Neurotech's documentation for the current ones. A typical install looks like:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install numpy matplotlib pyneurosdk2
# plus the Callibri ECG library for ecgscript.py (see Neurotech docs)
```

## Usage

1. Turn on the Callibri (LED blinking) and keep it within about 1 m of the computer.
2. Attach the electrodes (muscle for EMG, chest for ECG).
3. Edit the config block at the top of the script if needed (see below).
4. Run:

```bash
python emgscript.py
# or
python ecgscript.py
```

While recording, the EMG script shows elapsed time and sample count. The ECG script shows live HR, RR and stress index once the first beats are detected (allow roughly 10 s of warm-up, and stay still).

## Configuration

Both scripts have a config block at the top.

### `emgscript.py`

| Setting | Default | Description |
| --- | --- | --- |
| `SIGNAL_MODE` | `"EMG"` | `"EMG"` or `"ECG"` signal type on the device |
| `RECORD_SECONDS` | `30` | Recording length |
| `SAMPLING_HZ` | `1000` | 125, 250, 500, 1000 or 2000 (500 to 1000 suggested for EMG) |
| `TARGET_SERIAL` | `None` | Serial number to connect to; `None` uses the first sensor found |
| `OUTPUT_CSV` | `None` | Output file name; `None` auto-names with a timestamp |
| `SCAN_SECONDS` | `10` | How long to search for the sensor |
| `MAINS_HZ` | `60` | `60` (US) or `50` (Europe) to pick the notch filter |
| `ENV_WINDOW_MS` | `100` | Window length for the RMS envelope |

### `ecgscript.py`

| Setting | Default | Description |
| --- | --- | --- |
| `SAMPLING_HZ` | `250` | Standard for ECG; matches the math library |
| `MAINS_HZ` | `NetworkFrequency.Hz60` | `Hz60` (US) or `Hz50` (Europe) |
| `RECORD_SECONDS` | `60` | Recording length |
| `SCAN_SECONDS` | `10` | How long to search for the sensor |
| `OUTPUT_CSV` | `None` | Raw ECG file name; `None` auto-names with a timestamp |

## Output Files

All files are written to the current directory and include a timestamp in the name.

**EMG** (`callibri_EMG_YYYYMMDD_HHMMSS.csv` and `.png`)

| Column | Meaning |
| --- | --- |
| `index` | Sample number |
| `time_s` | Time since start, in seconds |
| `raw_uV` | Signal in microvolts |
| `env_uV` | RMS envelope in microvolts (moving window of `ENV_WINDOW_MS`) |

**ECG** (`callibri_ECG_raw_*.csv` and `callibri_ECG_hr_*.csv`)

| File | Columns |
| --- | --- |
| Raw | `index`, `time_s`, `value_uV` |
| HR | `time_s`, `hr_bpm`, `rr_s`, `stress_index` (one row per detected beat) |

## How It Works

**EMG:** each sample is converted from volts to microvolts. The envelope is the root mean square over a sliding window, kept as a running sum of squares, so it costs very little per sample. After recording, raw signal and envelope are plotted together and saved.

**ECG:** samples are collected in chunks of 100 ms (25 samples at 250 Hz) and passed to the Callibri math library, which detects R peaks. On each detected beat the script reads heart rate, RR interval and stress index and logs them.

## Troubleshooting

- **No sensor found:** make sure it is charged and on, Bluetooth is enabled, and it is within about 1 m. On Windows, pair it in Bluetooth settings first.
- **Flat or noisy signal:** check electrode contact and skin preparation. The EMG script prints `electrode_state` (Normal, HighResistance or Detached) after starting acquisition.
- **Mains interference:** set `MAINS_HZ` to match your region (60 Hz US, 50 Hz Europe).
- **"could not set ..." messages:** some SDK builds lack certain properties. The scripts skip those settings and continue with device defaults.

## Notes and Known Quirks

- The EMG plot legend labels the raw trace "Filtered Signal". It is the signal as returned by the sensor, which has hardware filters applied, but no software filtering is added.
- In `emgscript.py`, the `signal_type` read-back line sits inside the `for` loop that reads back settings, so it prints once per setting. It is harmless, but it can be moved out of the loop.
- `emgscript.py` scans for several BrainBit, Headband and Headphones sensor families as well as Callibri, so with `TARGET_SERIAL = None` it connects to the first device of any of those types. Set `TARGET_SERIAL` if other Neurotech devices are nearby.
- `ecgscript.py` does not apply `OUTPUT_CSV` to the heart-rate file, which is always auto-named.
- The scripts connect to a sensor but never explicitly disconnect it; the objects are simply deleted at the end.
- No automated tests are included.

## Disclaimer

This is a hobby and research tool. It is not a medical device, and its heart rate and stress index values should not be used for diagnosis or treatment decisions.
