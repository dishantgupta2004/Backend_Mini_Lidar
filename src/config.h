/**
 * config.h — Pin definitions and constants
 * ─────────────────────────────────────────
 * Hardware: 2× red laser (650 nm), 2× BPW34 photodiode,
 *           1× LM358 dual op-amp (Amp A → CH0, Amp B → CH1),
 *           ADC0834, BME280, ESP32
 *
 * LM358 pinout:
 *   Pin 1 = Out A → ADC CH0    Pin 8 = VCC (5V)
 *   Pin 2 = In- A (PD1)        Pin 7 = Out B → ADC CH1
 *   Pin 3 = In+ A (GND)        Pin 6 = In- B (PD2)
 *   Pin 4 = GND                Pin 5 = In+ B (GND)
 */
#ifndef CONFIG_H
#define CONFIG_H

// ── ADC0834 Pin Assignments ─────────────────────────────────
#define PIN_ADC_CS   5    // Chip Select
#define PIN_ADC_CLK  18   // Clock
#define PIN_ADC_DI   23   // Data In  (MOSI → DI)
#define PIN_ADC_DO   19   // Data Out (MISO ← DO)

// ── BME280 I2C ──────────────────────────────────────────────
#define PIN_SDA      21
#define PIN_SCL      22
#define BME280_ADDR  0x76  // or 0x77 if SDO tied high

// ── ADC Parameters ──────────────────────────────────────────
#define ADC_VREF     5.0f   // ADC0834 reference voltage (V)
#define ADC_BITS     8      // ADC0834 is 8-bit (0–255)
#define NUM_CHANNELS 2      // Two photodiode channels (CH0, CH1)

// ── Channel Mapping ─────────────────────────────────────────
// CH0 = Photodiode 1 (e.g. forward angle, ~30°)
// CH1 = Photodiode 2 (e.g. side angle, ~90°)
// Both illuminated by 650 nm red lasers
#define LASER_WAVELENGTH_NM  650

// ── Sampling ────────────────────────────────────────────────
#define SAMPLE_INTERVAL_MS  1000   // 1 Hz default
#define FILTER_WINDOW       8      // Moving-average window size

// ── Calibration ─────────────────────────────────────────────
#define CAL_MAX_ORDER       3      // Max polynomial order
#define CAL_DEFAULT_ORDER   1      // Linear by default

// ── WiFi (set to 0 to disable) ──────────────────────────────
#define WIFI_ENABLED  0
#define WIFI_SSID     "YourSSID"
#define WIFI_PASS     "YourPassword"

#endif // CONFIG_H