#!/usr/bin/env python3
"""
=============================================================
 Mini-LIDAR Calibration Pipeline v2.0
 ─────────────────────────────────────
 Collects, trains, and exports calibration for the sensor.

 Usage:
   python calibrate.py status  --port COM7 --api-key YOUR_KEY
   python calibrate.py collect --port COM7 --api-key YOUR_KEY
   python calibrate.py train   -i cal_data.csv
   python calibrate.py export  -i model.json -f serial
=============================================================
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.preprocessing import PolynomialFeatures
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.model_selection import cross_val_score, KFold
from sklearn.metrics import mean_absolute_error, r2_score
import joblib

from core import (
    get_api_key, fetch_weather, fetch_pm25,
    LOCATION_NAME, LATITUDE, LONGITUDE
)

try:
    import serial
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False
    print("[WARN] pyserial not installed. Run: pip install pyserial")

try:
    import matplotlib.pyplot as plt
    HAS_PLOT = True
except ImportError:
    HAS_PLOT = False

NUM_CHANNELS = 2
CHANNEL_NAMES = ["laser1", "laser2"]

def collect_data(port, baud, output, duration_s, api_key,
                 sample_interval=10):
    """
    Auto-collect calibration data from ESP32 serial.
    Fetches weather + PM2.5 reference from API.
    Auto-saves to CSV.
    """
    if not HAS_SERIAL:
        print("ERROR: pip install pyserial")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  Mini-LIDAR Calibration Data Collection")
    print(f"  Location: {LOCATION_NAME}")
    print(f"  Port: {port} @ {baud} baud")
    print(f"  Output: {output}")
    print(f"  Duration: {duration_s}s ({duration_s/60:.0f} min)")
    print(f"{'='*60}\n")

    # Test API
    print("[1/3] Testing API connection...")
    weather = fetch_weather(api_key)
    if weather:
        print(f"  [OK] Weather: {weather['temperature']:.1f}°C, "
              f"RH={weather['humidity']}%, P={weather['pressure']} hPa")
    else:
        print("  [WARN] Weather API unavailable")

    pm25_ref = fetch_pm25(api_key)
    if pm25_ref is not None:
        print(f"  [OK] PM2.5 reference ready")
    else:
        print("  [WARN] PM2.5 API unavailable")

    # Open serial
    print(f"\n[2/3] Opening {port}...")
    ser = serial.Serial(port, baud, timeout=2)
    time.sleep(2)

    ser.write(b'C')
    time.sleep(0.5)
    ser.flushInput()

    # Load existing or start fresh
    file_exists = Path(output).exists()
    if file_exists:
        df_existing = pd.read_csv(output)
        records = df_existing.to_dict("records")
        print(f"  Appending to existing file ({len(records)} samples)")
    else:
        records = []

    print(f"\n[3/3] Collecting... (Ctrl+C to stop)\n")
    print(f"  {'#':>4s}  {'raw0':>5s}  {'raw1':>5s}  "
          f"{'filt0':>8s}  {'filt1':>8s}  "
          f"{'T°C':>6s}  {'RH%':>5s}  "
          f"{'PM2.5':>7s}")
    print(f"  {'─'*4}  {'─'*5}  {'─'*5}  "
          f"{'─'*8}  {'─'*8}  "
          f"{'─'*6}  {'─'*5}  "
          f"{'─'*7}")

    last_api_call = 0
    cached_pm25 = None
    cached_weather = None
    count = len(records)

    start = time.time()
    try:
        while time.time() - start < duration_s:
            line = ser.readline().decode('utf-8', errors='ignore').strip()
            if not line.startswith("CAL,"):
                continue

            parts = line.split(",")
            if len(parts) != 9:
                continue

            raw0 = int(parts[1])
            raw1 = int(parts[2])
            filt0 = float(parts[3])
            filt1 = float(parts[4])
            temp_bme = float(parts[5])
            hum_bme = float(parts[6])
            pres_bme = float(parts[7])
            bme_ok = int(parts[8])

            # Weather: BME280 or API fallback
            now = time.time()
            if bme_ok:
                temp = temp_bme
                hum = hum_bme
                pres = pres_bme
            else:
                if now - last_api_call >= sample_interval or cached_weather is None:
                    cached_weather = fetch_weather(api_key)
                    last_api_call = now

                if cached_weather:
                    temp = cached_weather["temperature"]
                    hum = cached_weather["humidity"]
                    pres = cached_weather["pressure"]
                else:
                    temp = 0.0
                    hum = 0.0
                    pres = 0.0

            # Reference PM2.5
            if now - last_api_call >= sample_interval or cached_pm25 is None:
                new_pm25 = fetch_pm25(api_key)
                if new_pm25 is not None:
                    cached_pm25 = new_pm25
                last_api_call = now

            ref_pm25 = cached_pm25 if cached_pm25 is not None else 0.0

            # Save record
            count += 1
            record = {
                "timestamp": now,
                "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "raw0": raw0, "raw1": raw1,
                "filt0": filt0, "filt1": filt1,
                "temperature": temp,
                "humidity": hum,
                "pressure": pres,
                "bme_connected": bme_ok,
                "ref_pm25": ref_pm25,
            }
            records.append(record)

            print(f"  {count:4d}  {raw0:5d}  {raw1:5d}  "
                  f"{filt0:8.4f}  {filt1:8.4f}  "
                  f"{temp:6.1f}  {hum:5.1f}  "
                  f"{ref_pm25:7.1f}")

            # Auto-save every 10 samples
            if count % 10 == 0:
                df = pd.DataFrame(records)
                df.to_csv(output, index=False)

    except KeyboardInterrupt:
        print("\n\n  Collection stopped by user.")

    ser.write(b'N')
    ser.close()

    df = pd.DataFrame(records)
    df.to_csv(output, index=False)
    print(f"\n  Saved {len(records)} samples to {output}")

    if len(records) > 0:
        pm_vals = [r["ref_pm25"] for r in records if r["ref_pm25"] > 0]
        if pm_vals:
            print(f"  PM2.5 range: {min(pm_vals):.1f} – {max(pm_vals):.1f} µg/m³")
            print(f"  PM2.5 mean:  {np.mean(pm_vals):.1f} µg/m³")

    return df


# =============================================================
#  Train
# =============================================================
def train_model(input_path, order=2, model_type="polynomial"):
    df = pd.read_csv(input_path)
    df = df[df["ref_pm25"] > 0].copy()

    if len(df) < 10:
        print(f"ERROR: Only {len(df)} valid samples (need ≥10).")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  Training Calibration Model")
    print(f"  Samples: {len(df)}")
    print(f"  PM2.5 range: {df['ref_pm25'].min():.1f} – "
          f"{df['ref_pm25'].max():.1f} µg/m³")
    print(f"{'='*60}\n")

    feature_cols = ["filt0", "filt1", "temperature", "humidity"]
    X = df[feature_cols].values
    y = df["ref_pm25"].values

    if model_type == "polynomial":
        return _train_polynomial(X, y, feature_cols, order)
    elif model_type == "rf":
        return _train_ensemble(X, y, feature_cols, "rf")
    elif model_type == "gb":
        return _train_ensemble(X, y, feature_cols, "gb")
    else:
        print(f"Unknown model type: {model_type}")
        sys.exit(1)


def _train_polynomial(X, y, feature_names, order):
    print(f"─── Polynomial Regression (order={order}) ───\n")

    poly = PolynomialFeatures(degree=order, include_bias=True)
    X_poly = poly.fit_transform(X)

    model = Ridge(alpha=1.0)
    model.fit(X_poly, y)

    y_pred = model.predict(X_poly)
    mae = mean_absolute_error(y, y_pred)
    r2 = r2_score(y, y_pred)
    print(f"  Full model — MAE: {mae:.2f} µg/m³, R²: {r2:.4f}")

    cv = KFold(n_splits=min(5, len(y)), shuffle=True, random_state=42)
    cv_scores = cross_val_score(model, X_poly, y, cv=cv,
                                scoring="neg_mean_absolute_error")
    print(f"  CV MAE: {-cv_scores.mean():.2f} ± {cv_scores.std():.2f}\n")

    channel_coeffs = {}
    print(f"  Per-channel 1D fits (for ESP32):")
    for ch in range(NUM_CHANNELS):
        x_ch = X[:, ch].reshape(-1, 1)
        poly_1d = PolynomialFeatures(degree=order, include_bias=True)
        x_poly = poly_1d.fit_transform(x_ch)

        reg = LinearRegression()
        reg.fit(x_poly, y)

        y_pred_ch = reg.predict(x_poly)
        mae_ch = mean_absolute_error(y, y_pred_ch)
        r2_ch = r2_score(y, y_pred_ch)

        coeffs = [reg.intercept_] + list(reg.coef_[1:])
        channel_coeffs[ch] = coeffs

        coeff_str = ", ".join(f"{c:.6f}" for c in coeffs)
        print(f"    CH{ch}: [{coeff_str}]  MAE={mae_ch:.2f}  R²={r2_ch:.4f}")

    model_data = {
        "type": "polynomial",
        "order": order,
        "channel_coeffs": {str(k): v for k, v in channel_coeffs.items()},
        "full_model_mae": mae,
        "full_model_r2": r2,
        "n_samples": len(y),
        "location": LOCATION_NAME,
        "trained_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open("model.json", "w") as f:
        json.dump(model_data, f, indent=2)
    print(f"\n  Model saved to model.json")

    if HAS_PLOT:
        _plot_results(y, y_pred, "Polynomial Regression")

    return model_data


def _train_ensemble(X, y, feature_names, method):
    if method == "rf":
        model = RandomForestRegressor(
            n_estimators=200, max_depth=15,
            min_samples_leaf=5, random_state=42, n_jobs=-1)
        name = "Random Forest"
    else:
        model = GradientBoostingRegressor(
            n_estimators=300, max_depth=8,
            learning_rate=0.05, random_state=42)
        name = "Gradient Boosting"

    print(f"─── {name} ───\n")

    model.fit(X, y)
    y_pred = model.predict(X)
    mae = mean_absolute_error(y, y_pred)
    r2 = r2_score(y, y_pred)
    print(f"  Train — MAE: {mae:.2f} µg/m³, R²: {r2:.4f}")

    cv = KFold(n_splits=min(5, len(y)), shuffle=True, random_state=42)
    cv_scores = cross_val_score(model, X, y, cv=cv,
                                scoring="neg_mean_absolute_error")
    print(f"  CV MAE: {-cv_scores.mean():.2f} ± {cv_scores.std():.2f}\n")

    print(f"  Feature importances:")
    for fname, imp in sorted(zip(feature_names, model.feature_importances_),
                              key=lambda x: -x[1]):
        bar = "█" * int(imp * 40)
        print(f"    {fname:>15s}: {imp:.3f} {bar}")

    joblib.dump(model, "model_ensemble.pkl")
    print(f"\n  Model saved to model_ensemble.pkl")

    if HAS_PLOT:
        _plot_results(y, y_pred, name)

    return {"type": method, "mae": mae, "r2": r2}


def _plot_results(y_true, y_pred, title):
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].scatter(y_true, y_pred, alpha=0.5, s=20, c="#534AB7")
    lim = max(y_true.max(), y_pred.max()) * 1.1
    axes[0].plot([0, lim], [0, lim], 'r--', lw=1)
    axes[0].set_xlabel("Reference PM2.5 (µg/m³)")
    axes[0].set_ylabel("Predicted PM2.5 (µg/m³)")
    axes[0].set_title(f"{title}: Predicted vs Reference")

    residuals = y_pred - y_true
    axes[1].hist(residuals, bins=30, edgecolor='black', alpha=0.7,
                 color="#1D9E75")
    axes[1].axvline(0, color='r', linestyle='--')
    axes[1].set_xlabel("Residual (µg/m³)")
    axes[1].set_ylabel("Count")
    axes[1].set_title(f"MAE = {np.mean(np.abs(residuals)):.2f} µg/m³")

    plt.tight_layout()
    plt.savefig("calibration_results.png", dpi=150)
    plt.show()
    print("  Plot saved to calibration_results.png")


# =============================================================
#  Export
# =============================================================
def export_model(input_path, fmt="serial"):
    with open(input_path) as f:
        model = json.load(f)

    if model["type"] != "polynomial":
        print("Only polynomial models can be exported to ESP32.")
        sys.exit(1)

    coeffs = model["channel_coeffs"]
    order = model["order"]

    print(f"\n{'='*60}")
    print(f"  Exporting Calibration (order={order})")
    print(f"  Trained: {model.get('trained_at', 'unknown')}")
    print(f"  Samples: {model.get('n_samples', '?')}")
    print(f"  MAE: {model.get('full_model_mae', '?'):.2f} µg/m³")
    print(f"{'='*60}\n")

    if fmt == "header":
        _export_header(coeffs, order)
    elif fmt == "serial":
        _export_serial_commands(coeffs, order)


def _export_header(coeffs, order):
    lines = [
        "/**",
        " * calibration_coeffs.h — Auto-generated by calibrate.py",
        f" * Location: {LOCATION_NAME}",
        f" * Polynomial order: {order}",
        f" * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        " */",
        "#ifndef CALIBRATION_COEFFS_H",
        "#define CALIBRATION_COEFFS_H",
        "",
        f"#define CAL_ORDER {order}",
        "",
        f"static const float CAL_COEFFS[{NUM_CHANNELS}][{order + 1}] = {{",
    ]
    for ch in range(NUM_CHANNELS):
        ch_coeffs = coeffs[str(ch)]
        vals = ", ".join(f"{c:12.6f}f" for c in ch_coeffs)
        comma = "," if ch < NUM_CHANNELS - 1 else ""
        lines.append(f"    {{ {vals} }}{comma}  // CH{ch}")
    lines.append("};")
    lines.append("")
    lines.append("#endif")

    out = "calibration_coeffs.h"
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"  Saved: {out}")
    print(f"  Copy to src/ and rebuild firmware.\n")


def _export_serial_commands(coeffs, order):
    print("  Paste these into Serial Monitor:\n")
    for ch in range(NUM_CHANNELS):
        ch_coeffs = coeffs[str(ch)]
        vals = ",".join(f"{c:.6f}" for c in ch_coeffs)
        print(f"    L,{ch},{vals}")
    print(f"\n  Takes effect immediately (lost on reboot).\n")


# =============================================================
#  Synthetic
# =============================================================
def generate_synthetic(n_samples=200, output="synthetic_data.csv"):
    np.random.seed(42)

    pm25 = np.random.uniform(5, 200, n_samples)
    temp = np.random.uniform(5, 45, n_samples)
    hum = np.random.uniform(20, 95, n_samples)

    filt0 = (0.008 * pm25 + 0.0001 * pm25**2 * (1 + 0.005 * hum)
             + np.random.normal(0, 0.02, n_samples))
    filt1 = (0.006 * pm25 + 0.00008 * pm25**2
             + np.random.normal(0, 0.015, n_samples))

    filt0 = np.clip(filt0, 0, 5.0)
    filt1 = np.clip(filt1, 0, 5.0)

    raw0 = np.clip((filt0 / 5.0 * 255).astype(int), 0, 255)
    raw1 = np.clip((filt1 / 5.0 * 255).astype(int), 0, 255)

    df = pd.DataFrame({
        "timestamp": time.time(),
        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "raw0": raw0, "raw1": raw1,
        "filt0": filt0, "filt1": filt1,
        "temperature": temp, "humidity": hum,
        "pressure": 950.0,
        "bme_connected": 0,
        "ref_pm25": pm25,
    })
    df.to_csv(output, index=False)
    print(f"  Generated {n_samples} synthetic samples → {output}")


# =============================================================
#  Status
# =============================================================
def check_status(port, baud, api_key):
    print(f"\n{'='*60}")
    print(f"  System Status Check")
    print(f"{'='*60}\n")

    print("[1] OpenWeatherMap API...")
    weather = fetch_weather(api_key)
    if weather:
        print(f"Weather: {weather['temperature']:.1f}°C, "
              f"RH={weather['humidity']}%")
    else:
        print(f"Weather API failed")

    pm25 = fetch_pm25(api_key)
    if pm25 is not None:
        print(f"PM2.5 reference: {pm25:.1f} µg/m³")
    else:
        print(f"PM2.5 API failed")

    print(f"\n[2] ESP32 on {port}...")
    if HAS_SERIAL:
        try:
            ser = serial.Serial(port, baud, timeout=3)
            time.sleep(2)
            ser.write(b'D')
            time.sleep(1.5)
            lines = []
            while ser.in_waiting:
                lines.append(
                    ser.readline().decode('utf-8', errors='ignore').strip())
            ser.close()

            if any("CH0" in l for l in lines):
                print(f"ESP32 responding")
                for l in lines:
                    if "CH0:" in l or "BME:" in l:
                        print(f"      {l.strip()}")
            else:
                print(f"No sensor data received")
        except Exception as e:
            print(f"Serial error: {e}")
    else:
        print(f"pyserial not installed")

    print()


# =============================================================
#  CLI
# =============================================================
def main():
    parser = argparse.ArgumentParser(
        description="Mini-LIDAR Calibration Pipeline v2.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Location: {LOCATION_NAME} ({LATITUDE}°N, {LONGITUDE}°E)

Examples:
  python calibrate.py status  --port COM7 --api-key YOUR_KEY
  python calibrate.py collect --port COM7 --api-key YOUR_KEY
  python calibrate.py synthetic
  python calibrate.py train   -i cal_data.csv
  python calibrate.py train   -i cal_data.csv -m rf
  python calibrate.py export  -i model.json -f serial
        """
    )

    parser.add_argument("--api-key", "-k", default=None)
    parser.add_argument("--port", "-p", default="COM7")
    parser.add_argument("--baud", "-b", type=int, default=115200)

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="Check API + sensor connectivity")

    p_collect = sub.add_parser("collect", help="Auto-collect data")
    p_collect.add_argument("--output", "-o", default="cal_data.csv")
    p_collect.add_argument("--duration", "-d", type=int, default=3600)
    p_collect.add_argument("--interval", type=int, default=10)

    p_synth = sub.add_parser("synthetic", help="Generate test data")
    p_synth.add_argument("--samples", "-n", type=int, default=200)
    p_synth.add_argument("--output", "-o", default="synthetic_data.csv")

    p_train = sub.add_parser("train", help="Train model")
    p_train.add_argument("--input", "-i", required=True)
    p_train.add_argument("--order", "-o", type=int, default=2)
    p_train.add_argument("--model", "-m", default="polynomial",
                         choices=["polynomial", "rf", "gb"])

    p_export = sub.add_parser("export", help="Export to ESP32")
    p_export.add_argument("--input", "-i", default="model.json")
    p_export.add_argument("--format", "-f", default="serial",
                          choices=["header", "serial"])

    args = parser.parse_args()

    need_api = args.command in ("status", "collect")
    api_key = None
    if need_api:
        api_key = get_api_key(args.api_key)

    if args.command == "status":
        check_status(args.port, args.baud, api_key)
    elif args.command == "collect":
        collect_data(args.port, args.baud, args.output,
                     args.duration, api_key, args.interval)
    elif args.command == "synthetic":
        generate_synthetic(args.samples, args.output)
    elif args.command == "train":
        train_model(args.input, args.order, args.model)
    elif args.command == "export":
        export_model(args.input, args.format)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()