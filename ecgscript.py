import sys
import csv
import time
from datetime import datetime

from neurosdk.scanner import Scanner
from neurosdk.cmn_types import (
    SensorFamily, SensorCommand,
    SensorExternalSwitchInput, SensorADCInput,
    SensorGain, SensorDataOffset, CallibriSignalType, SensorSamplingFrequency,
)
from callibri_ecg.callibri_ecg_lib import CallibriMath
from callibri_ecg.cmn_types import NetworkFrequency

# ============================ CONFIG ============================
SAMPLING_HZ    = 250                    # 250 is standard for ECG (matches the math lib)
MAINS_HZ       = NetworkFrequency.Hz60  # US = Hz60, Europe/most = Hz50
RECORD_SECONDS = 60
SCAN_SECONDS   = 10
OUTPUT_CSV     = None                   # None = auto-named
# ===============================================================

CHUNK = SAMPLING_HZ // 10               # 25 samples per push at 250 Hz


def _try_set(sensor, attr, value):
    try:
        setattr(sensor, attr, value)
    except Exception as e:
        print(f"    (could not set {attr}: {e})")


def configure_ecg(sensor, hz):
    _try_set(sensor, "ext_sw_input", SensorExternalSwitchInput.Electrodes)
    _try_set(sensor, "adc_input", SensorADCInput.Electrodes)   # digitize electrodes, not resistance
    _try_set(sensor, "gain", SensorGain.Gain6)
    _try_set(sensor, "data_offset", SensorDataOffset.DataOffset3)
    _try_set(sensor, "signal_type", CallibriSignalType.ECG)
    fr = getattr(SensorSamplingFrequency, f"FrequencyHz{hz}", None)
    if fr is not None:
        _try_set(sensor, "sampling_frequency", fr)
    print(f"    configured ECG, {hz} Hz, input=Electrodes")


def main():
    print(f"Scanning up to {SCAN_SECONDS}s...")
    scanner = Scanner([SensorFamily.LECallibri])
    found = {}

    def on_found(_s, sensors):
        for x in sensors:
            found.setdefault(getattr(x, "SerialNumber", None) or x.Name, x)

    scanner.sensorsChanged = on_found
    scanner.start()
    t = time.time()
    while time.time() - t < SCAN_SECONDS and not found:
        time.sleep(0.5)
    scanner.stop()
    if not found:
        sys.exit("\n[ERROR] No Callibri found. Sensor on? Bluetooth on? Within 1 m?")

    sensor = scanner.create_sensor(next(iter(found.values())))
    print(f"Connected: {sensor.serial_number}")
    print("Configuring:")
    configure_ecg(sensor, SAMPLING_HZ)

    # ---- ECG math helper ----
    math = CallibriMath(SAMPLING_HZ, SAMPLING_HZ // 2, 30)
    math.set_network_frequency(MAINS_HZ)

    # ---- CSV outputs ----
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = OUTPUT_CSV or f"callibri_ECG_raw_{stamp}.csv"
    hr_path = f"callibri_ECG_hr_{stamp}.csv"
    raw_f = open(raw_path, "w", newline="")
    raw_w = csv.writer(raw_f)
    raw_w.writerow(["index", "time_s", "value_uV"])
    hr_f = open(hr_path, "w", newline="")
    hr_w = csv.writer(hr_f)
    hr_w.writerow(["time_s", "hr_bpm", "rr_s", "stress_index"])

    state = {"n": 0}
    buf = []
    dt = 1.0 / SAMPLING_HZ

    def process_buffer():
        while len(buf) >= CHUNK:
            chunk = [float(x) for x in buf[:CHUNK]]
            del buf[:CHUNK]
            math.push_and_process_data(chunk)
            if math.rr_detected():
                hr = math.get_hr()
                rr = math.get_rr()
                si = math.get_pressure_index()
                math.set_rr_checked()
                tnow = state["n"] * dt
                hr_w.writerow([round(tnow, 3), round(hr, 1), round(rr, 3), round(si, 1)])
                print(f"\r  t={tnow:6.1f}s   HR={hr:5.1f} bpm   "
                      f"RR={rr:5.3f}s   SI={si:6.1f}        ", end="", flush=True)

    def on_signal(_sensor, data):
        for packet in data:
            for v in (getattr(packet, "Samples", None) or []):
                idx = state["n"]
                raw_w.writerow([idx, round(idx * dt, 6), round(v * 1_000_000.0, 4)])
                buf.append(float(v))
                state["n"] += 1
        process_buffer()

    sensor.signalDataReceived = on_signal
    sensor.exec_command(SensorCommand.StartSignal)

    print(f"\nRecording ECG for {RECORD_SECONDS}s. Stay still; HR appears after ~10s warm-up.\n")
    start = time.time()
    try:
        while time.time() - start < RECORD_SECONDS:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\n  stopped.")
    finally:
        try:
            sensor.exec_command(SensorCommand.StopSignal)
        except Exception:
            pass
        sensor.signalDataReceived = None
        raw_f.close()
        hr_f.close()

    print(f"\n\nDone.\n  raw ECG : {raw_path}\n  HR/RR/SI: {hr_path}")
    try:
        del sensor
        del scanner
    except Exception:
        pass


if __name__ == "__main__":
    main()