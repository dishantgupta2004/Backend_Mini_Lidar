/**
 * photodiode.h — Photodiode signal conditioning
 *
 * Handles:
 *   - Raw ADC → voltage conversion
 *   - Moving-average noise filtering
 *   - Normalisation to 0–1 range
 *   - Dark-current baseline subtraction
 */
#ifndef PHOTODIODE_H
#define PHOTODIODE_H

#include <Arduino.h>
#include "config.h"

class Photodiode {
public:
    void begin(uint8_t channelId, float vref, uint8_t bits);

    /** Convert raw ADC count to voltage (V). */
    float rawToVoltage(uint8_t raw);

    /** Apply moving-average filter. Returns filtered voltage. */
    float filter(float voltage);

    /** Normalise voltage to 0.0–1.0 based on vref. */
    float normalise(float voltage);

    /** Set dark-current baseline (call with laser off). */
    void setBaseline(float baselineV);

    /** Subtract baseline from reading. */
    float subtractBaseline(float voltage);

    uint8_t getId() const { return _id; }

private:
    uint8_t _id;
    float   _vref;
    uint8_t _bits;
    float   _lsb;          // Volts per count
    float   _baseline;      // Dark-current voltage

    // Moving-average filter state
    float   _buf[FILTER_WINDOW];
    uint8_t _bufIdx;
    uint8_t _bufCount;
    float   _bufSum;
};

#endif // PHOTODIODE_H