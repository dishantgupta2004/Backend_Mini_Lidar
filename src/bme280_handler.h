/**
 * bme280_handler.h — Thin wrapper around Adafruit BME280 library
 *
 * Provides temperature (°C), relative humidity (%), and
 * barometric pressure (hPa) for environmental compensation.
 */
#ifndef BME280_HANDLER_H
#define BME280_HANDLER_H

#include <Arduino.h>
#include <Adafruit_BME280.h>
#include "config.h"

class BME280Handler {
public:
    /** Initialise sensor on I2C bus. Returns true on success. */
    bool begin(uint8_t addr = BME280_ADDR);

    float readTemperature();   // °C
    float readHumidity();      // %
    float readPressure();      // hPa

    /** Derived: dew point via Magnus formula (°C). */
    float readDewPoint();

    /** Derived: absolute humidity (g/m³). */
    float readAbsoluteHumidity();

    bool isConnected() const { return _ok; }

private:
    Adafruit_BME280 _sensor;
    bool _ok = false;

    // Cached values (updated on each read call)
    float _lastTemp = NAN;
    float _lastRH   = NAN;
};

#endif // BME280_HANDLER_H