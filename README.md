# Laser-Based Low-Cost Aerosol / PM Sensor (Mini-LIDAR)

**NIT Hamirpur — Department of Physics | B.Tech Major Project 2025–26**

A multi-angle optical scattering system with ML calibration for PM2.5/PM10 measurement. Includes ESP32 firmware, Python ML pipeline, and a Streamlit web dashboard.

---

## Project Structure

```
LaserBasedPMSensor/
├── platformio.ini                 ← ESP32 build config
│
├── src/                           ← ESP32 Firmware (C++)
│   ├── config.h                   ← Pin definitions, constants
│   ├── main.cpp                   ← Main firmware, all modes
│   ├── adc0834.h / .cpp           ← ADC0834 bit-banged SPI driver
│   ├── photodiode.h / .cpp        ← Voltage conversion, filtering
│   ├── bme280_handler.h / .cpp    ← BME280 I2C sensor
│   └── calibration.h / .cpp       ← Polynomial calibration engine
│
├── python/                        ← ML Pipeline + Dashboard
│   ├── app.py                     ← Streamlit web dashboard
│   ├── calibrate.py               ← CLI pipeline (collect/train/export)
│   ├── requirements.txt           ← Python dependencies
│   └── core/                      ← Shared modules
│       ├── __init__.py
│       ├── api.py                 ← OpenWeatherMap weather + PM2.5
│       ├── serial_handler.py      ← Threaded ESP32 serial reader
│       └── trainer.py             ← ML training logic
│
├── include/                       ← PlatformIO headers
├── lib/                           ← PlatformIO libraries
├── test/                          ← Unit tests
├── .gitignore
└── README.md
```

---

## Hardware

| Component | Specification | Qty |
|-----------|--------------|-----|
| ESP32-WROOM-32 | Dual-core 240 MHz, WiFi | 1 |
| Red laser diodes | 650 nm, 5 mW | 2 |
| BPW34 photodiodes | Silicon, ~7 mm² | 2 |
| LM358 dual op-amp | TIA, Rf = 100 kΩ | 1 |
| ADC0834 | 4-channel, 8-bit ADC | 1 |
| BME280 | Temp/humidity/pressure (I2C) | 1 |
| 9V battery | + buck converter (5V) + AMS1117 (3.3V) | 1 |

### Wiring

```
LM358 (single IC, dual op-amp):
  Amp A (pins 1,2,3) → Photodiode 1 → ADC0834 CH0
  Amp B (pins 5,6,7) → Photodiode 2 → ADC0834 CH1
  Pin 8 = VCC (5V),  Pin 4 = GND

ADC0834 → ESP32:
  CS → GPIO5    CLK → GPIO18    DI → GPIO23    DO → GPIO19

BME280 → ESP32 (I2C):
  SDA → GPIO21    SCL → GPIO22    VCC → 3.3V
  4.7kΩ pull-ups on SDA and SCL to 3.3V

Power:
  9V → Buck Converter → 5V (ESP32, LM358, ADC0834)
                       → AMS1117 → 3.3V (BME280)
```

---

## Quick Start

### 1. Flash ESP32 Firmware

```powershell
pip install platformio
pio run --target upload
pio device monitor
```

### 2. Test Hardware (in Serial Monitor)

Press these keys to switch modes:

| Key | Mode | What it does |
|-----|------|-------------|
| `T` | Test ADC | Raw readings at 10 Hz — verify wiring |
| `B` | Baseline | Measure dark current (lasers OFF) |
| `D` | Debug | Full diagnostics + BME280 + ratio |
| `N` | Normal | Production JSON at 1 Hz |
| `C` | Calibrate | CSV output for Python pipeline |
| `R` | Reset | Reload default calibration |
| `L` | Load | Load coefficients: `L,ch,c0,c1,...` |

Testing order: **T → B → D → N**

### 3. Launch Dashboard

```powershell
cd python
pip install -r requirements.txt
streamlit run app.py
```

Opens at `http://localhost:8501`

---

## Streamlit Dashboard

### 📊 Dashboard
System status at a glance — weather API, PM2.5 for Hamirpur, ESP32 connection, data file status.

### 📥 Collect Data
Click Start → connects to ESP32 → streams live sensor data → fetches weather + reference PM2.5 from OpenWeatherMap → auto-saves to CSV. Live table and chart update in real time.

### 🧠 Train Model
Load collected CSV, upload your own, or generate synthetic data. Choose Polynomial / Random Forest / Gradient Boosting. See MAE, R², scatter plots, residuals, and feature importances.

### 📤 Export
Download serial commands (paste into `pio device monitor`), C header file, or model.json. Copy buttons built in.

---

## CLI (Alternative to Dashboard)

The CLI still works for scripted automation:

```powershell
cd python

# Check system status
python calibrate.py status --port COM7 --api-key YOUR_KEY

# Collect calibration data (auto-saves to CSV)
python calibrate.py collect --port COM7 --api-key YOUR_KEY --duration 3600

# Generate synthetic test data
python calibrate.py synthetic

# Train model
python calibrate.py train -i cal_data.csv              # Polynomial
python calibrate.py train -i cal_data.csv -m rf         # Random Forest
python calibrate.py train -i cal_data.csv -m gb         # Gradient Boosting

# Export to ESP32
python calibrate.py export -i model.json -f serial      # Serial commands
python calibrate.py export -i model.json -f header      # C header file
```

---

## Signal Processing Pipeline

```
Laser → Scattering → BPW34 → LM358 TIA (V = I × 100kΩ)
  → ADC0834 (8-bit, 0–255) → raw
  → × (5V / 255) → voltage (mV)
  → 8-sample moving average → filtered (mV)
  → polynomial (c₀ + c₁x + c₂x²) → calibrated (µg/m³)
  → + BME280 / API weather → JSON output
```

---

## API Setup (OpenWeatherMap)

Free tier — 1000 calls/day. Used for:
- Weather fallback when BME280 not connected
- Reference PM2.5 for calibration training

```powershell
# 1. Sign up: https://openweathermap.org/api
# 2. Set key:
set OWM_API_KEY=your_key_here          # Windows
export OWM_API_KEY=your_key_here       # Linux
# Or enter in Streamlit sidebar
```

Location: NIT Hamirpur (31.7082°N, 76.5271°E)

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| CH0=0, CH1=255 (stuck) | DI/DO wires swapped | Swap GPIO23 ↔ GPIO19 |
| Both channels = 0 | ADC not powered | Check VCC = 5V |
| Channel = 255 | TIA gain too high | Lower Rf to 100kΩ |
| CH0 flickering wildly | Loose LM358 pin 1 wire | Reseat/resolder |
| Baseline > 500 mV | Stray light | Shield photodiodes |
| BME280 not found | Wrong I2C address | Firmware tries 0x76 and 0x77 |
| BME280 still not found | Missing pull-ups | Add 4.7kΩ SDA/SCL to 3.3V |
| Streamlit won't start | Wrong directory | `cd python` first |

---

## Team

| Name | Role |
|------|------|
| Dishant Gupta | Lead Developer |
| Akanksha Verma | Hardware Design |
| Devashish | Testing & Validation |
| Ajay Mokta | Documentation |

**Supervisor:** Dr. Arvind K. Gathania, Department of Physics, NIT Hamirpur

---

## References

1. Ouimette et al., "Fundamentals of low-cost aerosol sensor design and operation," *Aerosol Sci. Technol.*, 2023.
2. Bohren & Huffman, *Absorption and Scattering of Light by Small Particles*, Wiley-VCH, 1998.
3. Zimmerman et al., "ML calibration using random forests," *Atmos. Meas. Tech.*, 2018.
4. Barkjohn et al., "US-wide correction for PurpleAir PM2.5," *Atmos. Meas. Tech.*, 2021.