/**
 * =============================================================
 *  Mini-LIDAR Air Quality Sensor — Main Firmware
 *  2× Red Laser (650 nm) + 2× Photodiode + 1× LM358 (dual TIA)
 *  ADC0834 + BME280 + ESP32
 * =============================================================
 *
 *  Signal chain per channel:
 *    Laser (650nm) → Scattering → BPW34 → LM358 TIA → ADC0834
 *
 *  Modes:
 *    N = Normal    — JSON output at 1 Hz
 *    C = Calibrate — raw CSV for Python training
 *    D = Debug     — verbose channel diagnostics
 *    T = Test ADC  — rapid raw readout for hardware testing
 *    B = Baseline  — measure dark current (lasers off)
 */

#include <Arduino.h>
#include <Wire.h>
#include <ArduinoJson.h>

#include "adc0834.h"
#include "photodiode.h"
#include "bme280_handler.h"
#include "calibration.h"
#include "pm_estimator.h"
#include "config.h"

// ── Operating Mode ──────────────────────────────────────────
enum Mode { NORMAL, CALIBRATE, DEBUG_MODE, TEST_ADC, BASELINE };
static Mode currentMode = DEBUG_MODE;

// ── Peripherals ─────────────────────────────────────────────
static ADC0834       adc;
static Photodiode    pd[NUM_CHANNELS];
static BME280Handler bme;
static Calibration   cal;
static PMEstimator   pm;

// ── Timing ──────────────────────────────────────────────────
static unsigned long lastSampleMs = 0;
static unsigned long sampleCount  = 0;

// ── Forward declarations ────────────────────────────────────
void handleSerialCommand();
void outputJSON(float *calibrated, float pm25, float pm10, int aqi,
                const char* aqiCat, float temp, float hum, float pres);
void printDiagnostics(uint8_t *raw, float *voltages, float *filtered,
                      float *calibrated, float pm25, float pm10,
                      int aqi, const char* aqiCat);
void testADC();
void measureBaseline();

// =============================================================
void setup() {
    Serial.begin(115200);
    while (!Serial) delay(10);

    Serial.println();
    Serial.println("================================================");
    Serial.println("  Mini-LIDAR Aerosol Sensor v2.0");
    Serial.println("  2x Red Laser (650nm) + 2x Photodiode");
    Serial.println("  1x LM358 dual TIA (AmpA→CH0, AmpB→CH1)");
    Serial.println("  NIT Hamirpur — Physics Dept.");
    Serial.println("================================================");

    // ── I2C for BME280 ─────────────────────────────────────
    Wire.begin(PIN_SDA, PIN_SCL);
    Wire.setClock(400000);

    // ── I2C Scanner (find all connected devices) ────────────
    Serial.println("\n[I2C] Scanning bus (SDA=21, SCL=22)...");
    int devicesFound = 0;
    for (uint8_t addr = 1; addr < 127; addr++) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("[I2C] Device found at 0x%02X", addr);
            if (addr == 0x76) Serial.print(" ← BME280 (SDO=GND)");
            if (addr == 0x77) Serial.print(" ← BME280 (SDO=VCC) ** CHANGE config.h! **");
            Serial.println();
            devicesFound++;
        }
    }
    if (devicesFound == 0) {
        Serial.println("[I2C] No devices found! Check:");
        Serial.println("      - SDA wire to GPIO21");
        Serial.println("      - SCL wire to GPIO22");
        Serial.println("      - 4.7k pull-ups on SDA and SCL to 3.3V");
        Serial.println("      - BME280 VCC is 3.3V (NOT 5V)");
        Serial.println("      - Common GND between ESP32 and BME280");
    }

    // ── ADC0834 init ────────────────────────────────────────
    adc.begin(PIN_ADC_CS, PIN_ADC_CLK, PIN_ADC_DI, PIN_ADC_DO);
    Serial.println("[OK] ADC0834 initialised (CS=5, CLK=18, DI=23, DO=19)");

    // ── Photodiode channels ─────────────────────────────────
    for (int i = 0; i < NUM_CHANNELS; i++) {
        pd[i].begin(i, ADC_VREF, ADC_BITS);
        Serial.printf("[OK] Photodiode CH%d ready (ADC0834 channel %d)\n", i, i);
    }

    // ── BME280 ──────────────────────────────────────────────
    if (!bme.begin(0x76)) {
        Serial.println("[BME] Not at 0x76, trying 0x77...");
        if (!bme.begin(0x77)) {
            Serial.println("[ERR] BME280 not found at 0x76 or 0x77!");
        } else {
            float t = bme.readTemperature();
            float h = bme.readHumidity();
            Serial.printf("[OK] BME280 at 0x77: T=%.1f°C, RH=%.1f%%\n", t, h);
        }
    } else {
        float t = bme.readTemperature();
        float h = bme.readHumidity();
        Serial.printf("[OK] BME280 at 0x76: T=%.1f°C, RH=%.1f%%\n", t, h);
    }

    // ── Calibration ─────────────────────────────────────────
    cal.loadDefaults();
    Serial.println("[OK] Calibration: identity (y = x)");

    // ── PM Estimator ────────────────────────────────────────
    pm.begin();
    Serial.println("[OK] PM estimator: physics-based (pre-calibration)");

    // ── Print help ──────────────────────────────────────────
    Serial.println();
    Serial.println("Commands:");
    Serial.println("  N = Normal mode (JSON output)");
    Serial.println("  D = Debug mode (verbose diagnostics)");
    Serial.println("  T = Test ADC (rapid raw readings)");
    Serial.println("  B = Baseline (dark current, lasers OFF)");
    Serial.println("  C = Calibrate mode (CSV for Python)");
    Serial.println("  R = Reset calibration");
    Serial.println("  L = Load calibration (L,ch,c0,c1,...)");
    Serial.println("================================================");
    Serial.println();
    Serial.println("[MODE] Debug — send 'T' to test ADC first\n");
}

// =============================================================
void loop() {
    handleSerialCommand();

    unsigned long now = millis();

    // In TEST_ADC mode, sample fast (10 Hz)
    unsigned long interval = (currentMode == TEST_ADC) ? 100 : SAMPLE_INTERVAL_MS;
    if (now - lastSampleMs < interval) return;
    lastSampleMs = now;
    sampleCount++;

    // ── Special modes ───────────────────────────────────────
    if (currentMode == TEST_ADC) {
        testADC();
        return;
    }
    if (currentMode == BASELINE) {
        measureBaseline();
        return;
    }

    // ── 1. Read raw ADC ─────────────────────────────────────
    uint8_t raw[NUM_CHANNELS];
    for (int i = 0; i < NUM_CHANNELS; i++) {
        raw[i] = adc.readChannelAvg(i, 4);  // 4-sample average
    }

    // ── 2. Convert + filter ─────────────────────────────────
    float voltages[NUM_CHANNELS];
    float filtered[NUM_CHANNELS];
    for (int i = 0; i < NUM_CHANNELS; i++) {
        voltages[i] = pd[i].rawToVoltage(raw[i]);
        filtered[i] = pd[i].filter(voltages[i]);
    }

    // ── 3. Calibrate ────────────────────────────────────────
    float calibrated[NUM_CHANNELS];
    for (int i = 0; i < NUM_CHANNELS; i++) {
        calibrated[i] = cal.apply(i, filtered[i]);
    }

    // ── 4. Environment ──────────────────────────────────────
    float temp = bme.readTemperature();
    float hum  = bme.readHumidity();
    float pres = bme.readPressure();

    // ── 5. Estimate PM2.5 ───────────────────────────────────
    // Physics-based: uses total scattering + angular ratio + RH
    float rh_for_pm = bme.isConnected() ? hum : 0.0f;
    float pm25 = pm.estimate(filtered[0], filtered[1], rh_for_pm, temp);
    float pm10 = pm.estimatePM10(pm25,
                    filtered[1] > 0.001f ? filtered[0] / filtered[1] : 1.0f);
    int aqi = PMEstimator::getAQI(pm25);
    const char* aqiCat = PMEstimator::getAQICategory(pm25);

    // ── 6. Output ───────────────────────────────────────────
    int bmeOk = bme.isConnected() ? 1 : 0;

    switch (currentMode) {
        case NORMAL:
            outputJSON(calibrated, pm25, pm10, aqi, aqiCat, temp, hum, pres);
            break;

        case CALIBRATE:
            Serial.printf("CAL,%u,%u,%.4f,%.4f,%.2f,%.2f,%.2f,%d\n",
                          raw[0], raw[1],
                          filtered[0], filtered[1],
                          bmeOk ? temp : 0.0f,
                          bmeOk ? hum : 0.0f,
                          bmeOk ? pres : 0.0f,
                          bmeOk);
            break;

        case DEBUG_MODE:
            printDiagnostics(raw, voltages, filtered, calibrated,
                             pm25, pm10, aqi, aqiCat);
            break;

        default:
            break;
    }
}

// =============================================================
//  Serial command handler
// =============================================================
void handleSerialCommand() {
    if (!Serial.available()) return;

    char cmd = Serial.read();
    // Flush remaining newline/carriage return
    while (Serial.available() && (Serial.peek() == '\n' || Serial.peek() == '\r')) {
        Serial.read();
    }

    switch (toupper(cmd)) {
        case 'N':
            currentMode = NORMAL;
            Serial.println("\n[MODE] Normal — JSON output at 1 Hz");
            break;
        case 'C':
            currentMode = CALIBRATE;
            Serial.println("\n[MODE] Calibrate — CSV output for Python");
            break;
        case 'D':
            currentMode = DEBUG_MODE;
            Serial.println("\n[MODE] Debug — verbose diagnostics");
            break;
        case 'T':
            currentMode = TEST_ADC;
            sampleCount = 0;
            Serial.println("\n[MODE] Test ADC — raw readings at 10 Hz");
            Serial.println("  CH0    CH1    V0(mV)  V1(mV)");
            Serial.println("  ────   ────   ──────  ──────");
            break;
        case 'B':
            currentMode = BASELINE;
            sampleCount = 0;
            Serial.println("\n[MODE] Baseline — turn LASERS OFF, measuring dark current...");
            break;
        case 'R':
            cal.loadDefaults();
            Serial.println("\n[CAL] Reset to identity (y = x)");
            break;
        case 'L': {
            String line = Serial.readStringUntil('\n');
            cal.parseAndLoad(line);
            break;
        }
    }
}

// =============================================================
//  JSON output
// =============================================================
void outputJSON(float *calibrated, float pm25, float pm10, int aqi,
                const char* aqiCat, float temp, float hum, float pres) {
    StaticJsonDocument<384> doc;

    doc["pm25"]         = round(pm25 * 10.0) / 10.0;
    doc["pm10"]         = round(pm10 * 10.0) / 10.0;
    doc["aqi"]          = aqi;
    doc["aqi_category"] = aqiCat;
    doc["laser1"]       = round(calibrated[0] * 1000.0) / 1000.0;
    doc["laser2"]       = round(calibrated[1] * 1000.0) / 1000.0;
    doc["temperature"]  = round(temp * 10.0) / 10.0;
    doc["humidity"]     = round(hum * 10.0) / 10.0;
    doc["pressure"]     = round(pres * 10.0) / 10.0;
    doc["timestamp_ms"] = millis();

    char buf[384];
    serializeJson(doc, buf, sizeof(buf));
    Serial.println(buf);
}

// =============================================================
//  Debug diagnostics
// =============================================================
void printDiagnostics(uint8_t *raw, float *voltages, float *filtered,
                      float *calibrated, float pm25, float pm10,
                      int aqi, const char* aqiCat) {
    Serial.printf("──── Sample #%lu ─────────────────────────\n", sampleCount);
    for (int i = 0; i < NUM_CHANNELS; i++) {
        Serial.printf("  CH%d: raw=%3u  V=%6.1f mV  filt=%6.1f mV  cal=%.4f\n",
                      i, raw[i],
                      voltages[i] * 1000.0f,
                      filtered[i] * 1000.0f,
                      calibrated[i]);
    }

    // Angular ratio
    if (filtered[0] > 0.001 && filtered[1] > 0.001) {
        float ratio = filtered[0] / filtered[1];
        Serial.printf("  Ratio: %.2f", ratio);
        if (ratio > 3.0) Serial.print(" (strong forward → coarse)");
        else if (ratio < 1.5) Serial.print(" (symmetric → fine)");
        Serial.println();
    }

    // PM2.5 estimate
    Serial.printf("  ▸ PM2.5 = %.1f µg/m³  |  PM10 = %.1f µg/m³\n", pm25, pm10);
    Serial.printf("  ▸ AQI = %d (%s)\n", aqi, aqiCat);

    // Environment
    if (bme.isConnected()) {
        Serial.printf("  BME: T=%.1f°C  RH=%.1f%%  P=%.1f hPa  Td=%.1f°C\n",
                      bme.readTemperature(),
                      bme.readHumidity(),
                      bme.readPressure(),
                      bme.readDewPoint());
    } else {
        Serial.println("  BME: NOT CONNECTED (no humidity correction)");
    }
    Serial.println();
}

// =============================================================
//  Test ADC — rapid raw readout for hardware validation
// =============================================================
void testADC() {
    uint8_t r0 = adc.readChannel(0);
    uint8_t r1 = adc.readChannel(1);

    float v0 = (float)r0 * ADC_VREF / 255.0f * 1000.0f;  // mV
    float v1 = (float)r1 * ADC_VREF / 255.0f * 1000.0f;

    Serial.printf("  %3u    %3u    %6.1f  %6.1f\n", r0, r1, v0, v1);

    // After 50 samples, print summary
    if (sampleCount >= 50) {
        Serial.println("\n  50 samples done. Observations:");
        if (r0 == 0 && r1 == 0)
            Serial.println("  ⚠ Both channels read 0 — check ADC wiring!");
        else if (r0 == 255 || r1 == 255)
            Serial.println("  ⚠ Channel saturated at 255 — reduce TIA gain (lower Rf)");
        else
            Serial.println("  ✓ ADC responding. Send 'D' for full diagnostics.");
        Serial.println();
        currentMode = DEBUG_MODE;
    }
}

// =============================================================
//  Baseline — measure dark current with lasers off
// =============================================================
void measureBaseline() {
    static float sum0 = 0, sum1 = 0;

    uint8_t r0 = adc.readChannelAvg(0, 8);
    uint8_t r1 = adc.readChannelAvg(1, 8);

    float v0 = (float)r0 * ADC_VREF / 255.0f;
    float v1 = (float)r1 * ADC_VREF / 255.0f;

    sum0 += v0;
    sum1 += v1;

    Serial.printf("  [%2lu/20] CH0=%3u (%.1f mV)  CH1=%3u (%.1f mV)\n",
                  sampleCount, r0, v0 * 1000, r1, v1 * 1000);

    if (sampleCount >= 20) {
        float baseline0 = sum0 / 20.0f;
        float baseline1 = sum1 / 20.0f;

        pd[0].setBaseline(baseline0);
        pd[1].setBaseline(baseline1);

        Serial.printf("\n  Baseline set: CH0=%.1f mV, CH1=%.1f mV\n",
                      baseline0 * 1000, baseline1 * 1000);
        Serial.println("  Turn lasers ON and send 'D' for diagnostics.\n");

        sum0 = 0; sum1 = 0;
        currentMode = DEBUG_MODE;
    }
}