import sys
import csv
import time
from collections import deque
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt

from neurosdk.scanner import Scanner
from neurosdk.cmn_types import (
    SensorFamily,
    SensorCommand, SensorADCInput,
    CallibriSignalType, SensorGain, SensorDataOffset,
    SensorExternalSwitchInput, SensorSamplingFrequency, SensorFilter,
)


# ============================ CONFIG ============================
SIGNAL_MODE     = "EMG"     # "EMG" or "ECG"
RECORD_SECONDS  = 30        # how long to record, in seconds
SAMPLING_HZ     = 1000      # 125 / 250 / 500 / 1000 / 2000  (use 1000 for ECG, 500-1000 for EMG)
TARGET_SERIAL   = None      # e.g. "1234567" to force a specific device; None = first found
OUTPUT_CSV      = None      # e.g. "session1.csv"; None = auto-named with timestamp
SCAN_SECONDS    = 10        # how long to look for the sensor before giving up
MAINS_HZ = 60
ENV_WINDOW_MS = 100
# ===============================================================


def _try_set(obj, attr_candidates, value):
    """Set the first attribute that accepts the value, WITHOUT calling getters.
    hasattr() would invoke the property getter, and some Callibri getters are
    buggy in this SDK build, so we attempt setattr directly instead."""
    for attr in attr_candidates:
        try:
            setattr(obj, attr, value)
            return True
        except AttributeError:
            continue                       # this build lacks that property name
        except Exception as e:
            print(f"    (could not set {attr}: {e})")
            return False
    return False
#
#
# def configure_signal_type(sensor, mode):
#     """Best-effort: tell the Callibri whether we want EMG or ECG."""
#     try:
#         from neurosdk.cmn_types import CallibriSignalType
#     except Exception:
#         print("    (CallibriSignalType not available in this SDK build - using device default)")
#         return
#     wanted = getattr(CallibriSignalType, mode, None)
#     if wanted is None:
#         print(f"    (signal type '{mode}' not found; leaving device default)")
#         return
#     if _try_set(sensor, ("signal_type", "SignalType"), wanted):
#         print(f"    signal type set to {mode}")


def configure_callibri(sensor, mode, hz):
    # 1. Route the amplifier input to the physical electrodes (MOST IMPORTANT)
    _try_set(sensor, ("ext_sw_input",), SensorExternalSwitchInput.Electrodes)
    _try_set(sensor, ("adc_input",), SensorADCInput.Electrodes)

    # 2. Gain and baseline offset (good defaults for both EMG and ECG)
    _try_set(sensor, ("gain",), SensorGain.Gain6)
    _try_set(sensor, ("data_offset",), SensorDataOffset.DataOffset3)

    # 3. Signal type: EMG or ECG
    wanted = getattr(CallibriSignalType, mode, None)
    if wanted is not None:
        if _try_set(sensor, ("signal_type",), wanted):
            print(f"    signal type set to {mode}")
    else:
        print(f"    (signal type '{mode}' not found; leaving default)")

    # 4. Sampling frequency
    freq = getattr(SensorSamplingFrequency, f"FrequencyHz{hz}", None)
    if freq is not None:
        if _try_set(sensor, ("sampling_frequency",), freq):
            print(f"    sampling frequency set to {hz} Hz")
    else:
        print(f"    (sampling {hz} Hz not available; leaving default)")

    notch = (SensorFilter.BSFBwhLvl2CutoffFreq55_65Hz if int(MAINS_HZ) == 60
             else SensorFilter.BSFBwhLvl2CutoffFreq45_55Hz)
    desired = [notch,
               SensorFilter.HPFBwhLvl2CutoffFreq10Hz,
               SensorFilter.LPFBwhLvl2CutoffFreq400Hz]
    try:
        supported = [f for f in desired if sensor.is_supported_filter(f)]
    except Exception:
        supported = desired
    if _try_set(sensor, ("hardware_filters",), supported):
        print(f"    hardware filters: {[f.name for f in supported]}")

    # Read back what actually took (skip signal_type — its getter is broken in this SDK build)
    for attr in ("ext_sw_input", "gain", "data_offset", "sampling_frequency", "adc_input"):
        try:
            print(f"    {attr} = {getattr(sensor, attr)}")
        except Exception as e:
            print(f"    ({attr} read failed: {e})")
        print(f"    signal_type  = {mode}  (set OK; read-back skipped due to SDK getter bug)")


# def configure_sampling(sensor, hz):
#     """Best-effort: set the sampling frequency."""
#     try:
#         from neurosdk.cmn_types import SensorSamplingFrequency
#     except Exception:
#         return
#     freq = getattr(SensorSamplingFrequency, f"FrequencyHz{hz}", None)
#     if freq is None:
#         print(f"    (sampling {hz} Hz not available; leaving device default)")
#         return
#     if _try_set(sensor, ("sampling_frequency", "SamplingFrequency"), freq):
#         print(f"    sampling frequency set to {hz} Hz")


def main():
    print(f"Scanning for Callibri (up to {SCAN_SECONDS}s)...")
    scanner = Scanner([SensorFamily.LEBrainBit,
                       SensorFamily.LEBrainBit2,
                       SensorFamily.LECallibri,
                       SensorFamily.LEHeadband,
                       SensorFamily.LEHeadPhones2])

    found = {}

    def on_sensors_changed(_scanner, sensors):
        for s in sensors:
            key = getattr(s, "SerialNumber", None) or getattr(s, "Address", None) or s.Name
            if key not in found:
                found[key] = s
                print(f"  found: {s.Name}  serial={getattr(s, 'SerialNumber', '?')}")

    scanner.sensorsChanged = on_sensors_changed
    scanner.start()

    # Wait for a device (or the target serial) to show up
    deadline = time.time() + SCAN_SECONDS
    chosen_info = None
    while time.time() < deadline:
        if found:
            if TARGET_SERIAL:
                for info in found.values():
                    if str(getattr(info, "SerialNumber", "")) == str(TARGET_SERIAL):
                        chosen_info = info
                        break
                if chosen_info:
                    break
            else:
                chosen_info = next(iter(found.values()))
                break
        time.sleep(0.5)

    scanner.stop()

    if chosen_info is None:
        sys.exit(
            "\n[ERROR] No Callibri sensor found.\n"
            "  - Make sure it is charged and switched on (LED blinking).\n"
            "  - Pair/enable it in Windows Bluetooth settings first.\n"
            "  - Keep it within ~1 meter during scanning.\n"
        )

    print(f"\nConnecting to {chosen_info.Name} ...")
    sensor = scanner.create_sensor(chosen_info)   # blocking
    print("Connected.")
    try:
        print(f"  serial number : {sensor.serial_number}")
    except Exception:
        pass

    # Configure the amplifier
    print("Configuring:")
    # configure_signal_type(sensor, SIGNAL_MODE)
    # configure_sampling(sensor, SAMPLING_HZ)

    configure_callibri(sensor, SIGNAL_MODE, SAMPLING_HZ)

    sensor.ext_sw_input = SensorExternalSwitchInput.Electrodes
    sensor.adc_input = SensorADCInput.Electrodes
    sensor.exec_command(SensorCommand.StartSignal)  # contact is measured while acquiring
    print(sensor.electrode_state)  # Normal / HighResistance / Detached

    # Prepare CSV output
    out_path = OUTPUT_CSV or f"callibri_{SIGNAL_MODE}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    csv_file = open(out_path, "w", newline="")
    writer = csv.writer(csv_file)
    writer.writerow(["index", "time_s", "raw_uV", "env_uV"])

    time_stamps = []
    readings_raw = []
    readings_env = []

    state = {"n": 0}
    dt = 1.0 / SAMPLING_HZ

    win = max(1, int(SAMPLING_HZ * ENV_WINDOW_MS / 1000.0))
    sq_window = deque(maxlen=win)

    sq_sum = {"v": 0.0}


    def on_signal(_sensor, data):
        # 'data' is a list of packets; each packet has PackNum and Samples (volts)
        for packet in data:
            samples = getattr(packet, "Samples", None)
            if samples is None:
                continue
            for v in samples:
                uv = v * 1_000_000.0
                sq = uv ** 2
                if len(sq_window) == win:
                    sq_sum["v"] -= sq_window[0]
                sq_window.append(sq)
                sq_sum["v"] += sq
                env = (sq_sum["v"] / len(sq_window)) ** 0.5
                idx = state["n"]
                time_stamps.append(round(idx * dt, 6))
                readings_raw.append(round(uv, 4))
                readings_env.append(round(env, 4))
                writer.writerow([idx, round(idx * dt, 6), round(uv, 4), round(env, 4)])
                state["n"] += 1

    sensor.signalDataReceived = on_signal

    print(f"\nRecording {SIGNAL_MODE} for {RECORD_SECONDS}s -> {out_path}")
    print("(press Ctrl+C to stop early)\n")

    sensor.exec_command(SensorCommand.StartSignal)
    start = time.time()
    try:
        while time.time() - start < RECORD_SECONDS:
            elapsed = time.time() - start
            env_now = (sq_sum["v"] / len(sq_window)) ** 0.5 if sq_window else 0.0
            print(f"\r  {elapsed:5.1f}s   samples: {state['n']:>8}", end="", flush=True)
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\n  stopped by user.")
    finally:
        try:
            sensor.exec_command(SensorCommand.StopSignal)
        except Exception:
            pass
        sensor.signalDataReceived = None
        csv_file.close()

    dur = state["n"] * dt
    print(f"\n\nDone. Wrote {state['n']} samples (~{dur:.1f}s) to:\n  {out_path}")

    # readings_env = np.array(readings_env)
    # readings_raw = np.array(readings_raw)

    # combined_readings = np.array([readings_raw, readings_env])
    combined_readings = np.array([readings_raw, readings_env])
    print(len(time_stamps))
    print(combined_readings.shape)
    print(f"\n\n Plotting graph")
    labels = ['Filtered Signal', 'Envelope']
    # plt.plot(time_stamps, combined_readings)

    for i in range(combined_readings.shape[0]):
        plt.plot(np.array(time_stamps), combined_readings[i], label=labels[i])

    plt.xlabel("Timestamp")
    plt.ylabel("Sensor Readings")
    plt.title("Sensor Readings with Time")
    plt.savefig(f"callibri_{SIGNAL_MODE}_{datetime.now():%Y%m%d_%H%M%S}.png")
    plt.show()

    # Clean up
    try:
        del sensor
        del scanner
    except Exception:
        pass


if __name__ == "__main__":
    main()