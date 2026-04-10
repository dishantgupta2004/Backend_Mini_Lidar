"""
=============================================================
 Mini-LIDAR Dashboard — Streamlit Interface
 ─────────────────────────────────────────────
 Run:  streamlit run app.py
=============================================================
"""

import time
import json
from datetime import datetime
from pathlib import Path

import streamlit as st
import numpy as np
import pandas as pd

from core import (
    fetch_weather, fetch_pm25, get_api_key,
    list_serial_ports, SensorReader, parse_cal_line,
    train_polynomial, train_ensemble,
    generate_serial_commands, generate_header_file,
    LOCATION_NAME, LATITUDE, LONGITUDE,
)

# ── Page config ──────────────────────────────────────────────
st.set_page_config(
    page_title="Mini-LIDAR Dashboard",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ── Session state defaults ───────────────────────────────────
def init_state():
    defaults = {
        "api_key": "",
        "port": "",
        "collecting": False,
        "collected_data": [],
        "reader": None,
        "model_data": None,
        "trained_results": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


init_state()


# ── Sidebar ──────────────────────────────────────────────────
with st.sidebar:
    st.title("Mini-LIDAR")
    st.caption(f"{LOCATION_NAME}")

    st.divider()

    # API Key
    st.subheader("Settings")
    api_key = st.text_input(
        "OpenWeatherMap API Key",
        value=st.session_state.api_key,
        type="password",
        help="Get free key at openweathermap.org/api"
    )
    st.session_state.api_key = api_key

    # Serial port
    ports = list_serial_ports()
    if ports:
        port = st.selectbox("ESP32 Port", ports,
                            index=0 if not st.session_state.port else
                            (ports.index(st.session_state.port)
                             if st.session_state.port in ports else 0))
    else:
        port = st.text_input("ESP32 Port (manual)", value="COM7")
    st.session_state.port = port

    st.divider()

    # Navigation
    page = st.radio(
        "Navigation",
        ["Dashboard", "Collect Data", "Train Model", "Export"],
        label_visibility="collapsed",
    )

#  PAGE: Dashboard
if page == "Dashboard":
    st.title("System Dashboard")

    # ── Status cards 
    col1, col2, col3 = st.columns(3)

    with col1:
        st.subheader("Physics Core API")
        if st.session_state.api_key:
            with st.spinner("Fetching..."):
                weather = fetch_weather(st.session_state.api_key)
            if weather:
                st.metric("Temperature", f"{weather['temperature']:.1f} °C")
                st.metric("Humidity", f"{weather['humidity']:.0f} %")
                st.metric("Pressure", f"{weather['pressure']:.0f} hPa")
            else:
                st.error("API connection failed")
        else:
            st.warning("Enter API key in sidebar")

    with col2:
        st.subheader("🌫️ Air Quality")
        if st.session_state.api_key:
            with st.spinner("Fetching..."):
                pm25 = fetch_pm25(st.session_state.api_key)
            if pm25 is not None:
                st.metric("PM2.5", f"{pm25:.1f} µg/m³")
                if pm25 < 12:
                    st.success("Good")
                elif pm25 < 35:
                    st.info("Moderate")
                elif pm25 < 55:
                    st.warning("Unhealthy (sensitive)")
                else:
                    st.error("Unhealthy")
            else:
                st.error("API connection failed")
        else:
            st.warning("Enter API key in sidebar")

    with col3:
        st.subheader("🔌 ESP32 Sensor")
        if st.session_state.port:
            st.info(f"Port: {st.session_state.port}")
            available = st.session_state.port in list_serial_ports()
            if available:
                st.success("Connected")
            else:
                st.error("Port not found")
        else:
            st.warning("Select port in sidebar")

    st.divider()

    # ── Data files status ────────────────────────────────────
    st.subheader("Data Files")

    files_info = {
        "cal_data.csv": "Calibration data",
        "model.json": "Trained polynomial model",
        "model_ensemble.pkl": "Trained ensemble model",
        "calibration_results.png": "Training plots",
    }

    cols = st.columns(4)
    for i, (fname, desc) in enumerate(files_info.items()):
        with cols[i]:
            exists = Path(fname).exists()
            if exists:
                if fname.endswith(".csv"):
                    df = pd.read_csv(fname)
                    st.metric(desc, f"{len(df)} samples")
                elif fname == "model.json":
                    with open(fname) as f:
                        m = json.load(f)
                    st.metric(desc, f"R² = {m.get('full_model_r2', 0):.3f}")
                else:
                    st.metric(desc, "✓ Ready")
            else:
                st.metric(desc, "—")


#  PAGE: Collect Dat
elif page == "Collect Data":
    st.title("Collect Calibration Data")

    st.info(
        "Put ESP32 in **Calibrate mode** (send `C` in Serial Monitor), "
        "then click Start below. Data auto-saves to CSV."
    )

    # ── Controls ─────────────────────────────────────────────
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        output_file = st.text_input("Output CSV", value="cal_data.csv")
    with col2:
        duration = st.number_input("Duration (seconds)", value=600,
                                   min_value=10, step=60)
    with col3:
        api_interval = st.number_input("API interval (s)", value=30,
                                       min_value=5, step=5)


    col_start, col_stop, _ = st.columns([1, 1, 3])

    with col_start:
        start_btn = st.button("Start Collection", type="primary",
                              disabled=st.session_state.collecting)
    with col_stop:
        stop_btn = st.button("Stop",
                             disabled=not st.session_state.collecting)

    if start_btn and not st.session_state.collecting:
        if not st.session_state.api_key:
            st.error("Set API key in sidebar first.")
        elif not st.session_state.port:
            st.error("Select ESP32 port in sidebar first.")
        else:
            st.session_state.collecting = True
            st.session_state.collected_data = []
            st.rerun()

    if stop_btn:
        st.session_state.collecting = False
        st.rerun()

    # ── Collection loop ──────────────────────────────────────
    if st.session_state.collecting:
        st.warning("Collecting data... Click Stop when done.")

        progress_bar = st.progress(0)
        status_text = st.empty()
        data_table = st.empty()
        chart_placeholder = st.empty()

        try:
            import serial as pyserial
            ser = pyserial.Serial(st.session_state.port, 115200, timeout=2)
            time.sleep(2)
            ser.write(b'C')
            time.sleep(0.5)
            ser.flushInput()
        except Exception as e:
            st.error(f"Serial error: {e}")
            st.session_state.collecting = False
            st.rerun()

        records = st.session_state.collected_data
        cached_weather = None
        cached_pm25 = None
        last_api_call = 0
        start_time = time.time()

        try:
            while st.session_state.collecting:
                elapsed = time.time() - start_time
                if elapsed >= duration:
                    break

                progress_bar.progress(min(elapsed / duration, 1.0))

                line = ser.readline().decode('utf-8', errors='ignore').strip()
                parsed = parse_cal_line(line)
                if not parsed:
                    continue

                now = time.time()

                # Weather fallback
                if parsed["bme_ok"]:
                    temp = parsed["temperature"]
                    hum = parsed["humidity"]
                    pres = parsed["pressure"]
                else:
                    if now - last_api_call >= api_interval or cached_weather is None:
                        cached_weather = fetch_weather(st.session_state.api_key)
                        last_api_call = now
                    if cached_weather:
                        temp = cached_weather["temperature"]
                        hum = cached_weather["humidity"]
                        pres = cached_weather["pressure"]
                    else:
                        temp, hum, pres = 0, 0, 0

                # Reference PM2.5
                if now - last_api_call >= api_interval or cached_pm25 is None:
                    new_pm25 = fetch_pm25(st.session_state.api_key)
                    if new_pm25 is not None:
                        cached_pm25 = new_pm25
                    last_api_call = now

                ref_pm25 = cached_pm25 if cached_pm25 is not None else 0.0

                record = {
                    "timestamp": now,
                    "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "raw0": parsed["raw0"],
                    "raw1": parsed["raw1"],
                    "filt0": parsed["filt0"],
                    "filt1": parsed["filt1"],
                    "temperature": temp,
                    "humidity": hum,
                    "pressure": pres,
                    "bme_connected": parsed["bme_ok"],
                    "ref_pm25": ref_pm25,
                }
                records.append(record)

                # Update display every 5 samples
                if len(records) % 5 == 0:
                    df = pd.DataFrame(records)

                    status_text.text(
                        f"Samples: {len(records)} | "
                        f"Elapsed: {int(elapsed)}s / {duration}s | "
                        f"PM2.5: {ref_pm25:.1f} µg/m³"
                    )

                    # Show last 20 rows
                    display_cols = ["datetime", "raw0", "raw1", "filt0",
                                    "filt1", "temperature", "humidity",
                                    "ref_pm25"]
                    data_table.dataframe(
                        df[display_cols].tail(20),
                        use_container_width=True,
                        hide_index=True,
                    )

                    # Live chart
                    if len(df) > 2:
                        chart_data = df[["filt0", "filt1"]].tail(100)
                        chart_data.columns = ["CH0 (V)", "CH1 (V)"]
                        chart_placeholder.line_chart(chart_data)

                    # Auto-save
                    df.to_csv(output_file, index=False)

        except Exception as e:
            st.error(f"Error during collection: {e}")
        finally:
            try:
                ser.write(b'N')
                ser.close()
            except Exception:
                pass
            st.session_state.collecting = False

        # Final save
        if records:
            df = pd.DataFrame(records)
            df.to_csv(output_file, index=False)
            st.success(f"Saved {len(records)} samples to {output_file}")

    # ── Show existing data ───────────────────────────────────
    elif Path(output_file).exists():
        st.subheader("Existing Data")
        df = pd.read_csv(output_file)
        st.metric("Total samples", len(df))

        col1, col2 = st.columns(2)
        with col1:
            st.line_chart(df[["filt0", "filt1"]].rename(
                columns={"filt0": "CH0 (V)", "filt1": "CH1 (V)"}))
        with col2:
            if "ref_pm25" in df.columns:
                st.line_chart(df[["ref_pm25"]].rename(
                    columns={"ref_pm25": "Reference PM2.5 (µg/m³)"}))

        with st.expander("View raw data"):
            st.dataframe(df, use_container_width=True, hide_index=True)


#  PAGE: Train Model
elif page == "Train Model":
    st.title("Train Calibration Model")

    # ── Data source ──────────────────────────────────────────
    st.subheader("1. Select Data")

    data_source = st.radio(
        "Data source",
        ["Use cal_data.csv", "Upload CSV", "Generate synthetic"],
        horizontal=True,
    )

    df = None

    if data_source == "Use cal_data.csv":
        if Path("cal_data.csv").exists():
            df = pd.read_csv("cal_data.csv")
            st.success(f"Loaded {len(df)} samples from cal_data.csv")
        else:
            st.warning("cal_data.csv not found. Collect data first.")

    elif data_source == "Upload CSV":
        uploaded = st.file_uploader("Upload calibration CSV", type="csv")
        if uploaded:
            df = pd.read_csv(uploaded)
            st.success(f"Loaded {len(df)} samples")

    elif data_source == "Generate synthetic":
        n_samples = st.slider("Number of samples", 50, 1000, 200)
        if st.button("Generate"):
            np.random.seed(42)
            pm25 = np.random.uniform(5, 200, n_samples)
            temp = np.random.uniform(5, 45, n_samples)
            hum = np.random.uniform(20, 95, n_samples)

            filt0 = np.clip(0.008 * pm25 + 0.0001 * pm25**2 *
                            (1 + 0.005 * hum) +
                            np.random.normal(0, 0.02, n_samples), 0, 5)
            filt1 = np.clip(0.006 * pm25 + 0.00008 * pm25**2 +
                            np.random.normal(0, 0.015, n_samples), 0, 5)

            df = pd.DataFrame({
                "filt0": filt0, "filt1": filt1,
                "temperature": temp, "humidity": hum,
                "ref_pm25": pm25,
            })
            df.to_csv("synthetic_data.csv", index=False)
            st.success(f"Generated {n_samples} synthetic samples")

    if df is not None and len(df) > 0:
        valid = df[df.get("ref_pm25", pd.Series([0])) > 0]
        st.metric("Valid samples (PM2.5 > 0)", len(valid))

        if len(valid) < 10:
            st.error("Need at least 10 valid samples to train.")
        else:
            st.subheader("2. Configure Model")

            col1, col2 = st.columns(2)
            with col1:
                model_type = st.selectbox(
                    "Model type",
                    ["Polynomial", "Random Forest", "Gradient Boosting"]
                )
            with col2:
                if model_type == "Polynomial":
                    order = st.selectbox("Polynomial order", [1, 2, 3],
                                        index=1)

            # ── Train ────────────────────────────────────────
            if st.button("Train Model", type="primary"):
                with st.spinner("Training..."):
                    if model_type == "Polynomial":
                        results = train_polynomial(df, order)

                        st.session_state.model_data = results["model_data"]
                        st.session_state.trained_results = results

                        # Save
                        with open("model.json", "w") as f:
                            json.dump(results["model_data"], f, indent=2)

                    else:
                        method = "rf" if model_type == "Random Forest" else "gb"
                        results = train_ensemble(df, method)
                        st.session_state.trained_results = results

                st.success("Training complete!")

                # ── Results 
                st.subheader("3. Results")

                col1, col2, col3 = st.columns(3)
                col1.metric("MAE", f"{results['mae']:.2f} µg/m³")
                col2.metric("R²", f"{results['r2']:.4f}")
                col3.metric("CV MAE",
                            f"{results['cv_mae']:.2f} ± {results['cv_std']:.2f}")

                # Scatter plot
                col_plot1, col_plot2 = st.columns(2)

                with col_plot1:
                    st.subheader("Predicted vs Reference")
                    scatter_df = pd.DataFrame({
                        "Reference PM2.5": results["y_true"],
                        "Predicted PM2.5": results["y_pred"],
                    })
                    st.scatter_chart(scatter_df,
                                    x="Reference PM2.5",
                                    y="Predicted PM2.5")

                with col_plot2:
                    st.subheader("Residuals")
                    residuals = results["y_pred"] - results["y_true"]
                    res_df = pd.DataFrame({"Residual (µg/m³)": residuals})
                    st.bar_chart(
                        res_df["Residual (µg/m³)"].value_counts(
                            bins=20).sort_index()
                    )

                # Feature importances (ensemble only)
                if "feature_importances" in results:
                    st.subheader("Feature Importances")
                    imp_df = pd.DataFrame({
                        "Feature": list(results["feature_importances"].keys()),
                        "Importance": list(
                            results["feature_importances"].values()),
                    }).sort_values("Importance", ascending=True)
                    st.bar_chart(imp_df.set_index("Feature"))

                # Channel coefficients (polynomial only)
                if "channel_coeffs" in results:
                    st.subheader("Per-Channel Coefficients")
                    for ch, coeffs in results["channel_coeffs"].items():
                        terms = [f"c{i}={c:.6f}" for i, c in enumerate(coeffs)]
                        st.code(f"CH{ch}: {', '.join(terms)}")

#  PAGE: Export
elif page == "Export":
    st.title("Export to ESP32")

    # Load model
    model_data = st.session_state.model_data

    if model_data is None and Path("model.json").exists():
        with open("model.json") as f:
            model_data = json.load(f)
            st.session_state.model_data = model_data

    if model_data is None:
        st.warning("No trained model found. Train a model first.")
    else:
        st.success(
            f"Model loaded — Order: {model_data['order']}, "
            f"R²: {model_data['full_model_r2']:.4f}, "
            f"MAE: {model_data['full_model_mae']:.2f} µg/m³, "
            f"Samples: {model_data['n_samples']}"
        )

        # ── Serial commands ──────────────────────────────────
        st.subheader("Option 1: Serial Commands (runtime)")
        st.caption("Paste these into `pio device monitor` — takes effect "
                   "immediately, lost on reboot.")

        commands = generate_serial_commands(model_data)
        cmd_text = "\n".join(commands)
        st.code(cmd_text, language="text")

        st.download_button(
            "Download as .txt",
            cmd_text,
            file_name="serial_commands.txt",
            mime="text/plain",
        )

        st.divider()

        # ── C header ─────────────────────────────────────────
        st.subheader("Option 2: C Header File (permanent)")
        st.caption("Copy to `src/` folder, update `calibration.cpp`, "
                   "rebuild firmware.")

        header = generate_header_file(model_data)
        st.code(header, language="c")

        st.download_button(
            "📥 Download calibration_coeffs.h",
            header,
            file_name="calibration_coeffs.h",
            mime="text/plain",
        )

        st.divider()

        # ── model.json download ──────────────────────────────
        st.subheader("Option 3: Download model.json")
        st.download_button(
            "Download model.json",
            json.dumps(model_data, indent=2),
            file_name="model.json",
            mime="application/json",
        )


# ── Footer ───────────────────────────────────────────────────
st.divider()
st.caption(
    f"Mini-LIDAR v2.0 — NIT Hamirpur, Physics Dept. — "
    f"{datetime.now().strftime('%Y-%m-%d %H:%M')}"
)