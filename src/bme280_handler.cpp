/**
 * bme280_handler.cpp — BME280 environmental sensor driver
 *
 * Magnus formula constants: a = 17.27, b = 237.7 °C
 * Dew point: T_d = b·γ / (a−γ)  where γ = aT/(b+T) + ln(RH/100)
 * Abs. humidity: AH = (6.112·e^(aT/(b+T))·RH·2.1674) / (273.15+T)
 */

#include "bme280_handler.h"
#include <math.h>

// Magnus formula constants
static const float MAGNUS_A = 17.27f;
static const float MAGNUS_B = 237.7f;


bool BME280Handler::begin(uint8_t addr) {
    _ok = _sensor.begin(addr, &Wire);
    if (_ok) {
        // Configure for weather monitoring (low power, low noise)
        _sensor.setSampling(
            Adafruit_BME280::MODE_NORMAL,
            Adafruit_BME280::SAMPLING_X2,   // temperature
            Adafruit_BME280::SAMPLING_X16,  // pressure
            Adafruit_BME280::SAMPLING_X1,   // humidity
            Adafruit_BME280::FILTER_X16,
            Adafruit_BME280::STANDBY_MS_500
        );
    }
    return _ok;
}


float BME280Handler::readTemperature() {
    if (!_ok) return NAN;
    _lastTemp = _sensor.readTemperature();
    return _lastTemp;
}


float BME280Handler::readHumidity() {
    if (!_ok) return NAN;
    _lastRH = _sensor.readHumidity();
    return _lastRH;
}


float BME280Handler::readPressure() {
    if (!_ok) return NAN;
    return _sensor.readPressure() / 100.0f;  // Pa → hPa
}


float BME280Handler::readDewPoint() {
    if (!_ok || isnan(_lastTemp) || isnan(_lastRH)) return NAN;

    float rh_clamped = max(_lastRH, 1.0f);
    float gamma = (MAGNUS_A * _lastTemp / (MAGNUS_B + _lastTemp))
                  + logf(rh_clamped / 100.0f);
    return (MAGNUS_B * gamma) / (MAGNUS_A - gamma);
}


float BME280Handler::readAbsoluteHumidity() {
    if (!_ok || isnan(_lastTemp) || isnan(_lastRH)) return NAN;

    return (6.112f * expf(MAGNUS_A * _lastTemp / (MAGNUS_B + _lastTemp))
            * _lastRH * 2.1674f)
           / (273.15f + _lastTemp);
}