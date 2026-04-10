/**
 * photodiode.cpp — Signal conditioning for each photodiode channel
 *
 * The LM358 TIA converts photocurrent to voltage:
 *   V_out = I_photo × R_f
 * where R_f is the feedback resistor (100 kΩ – 1 MΩ).
 *
 * The ADC0834 digitises this with 8-bit resolution:
 *   V = raw × (V_ref / 255)
 *
 * Moving-average filter smooths noise while preserving
 * the slowly-varying scattering signal (~1 Hz sample rate).
 */

#include "photodiode.h"


void Photodiode::begin(uint8_t channelId, float vref, uint8_t bits) {
    _id       = channelId;
    _vref     = vref;
    _bits     = bits;
    _lsb      = vref / (float)((1 << bits) - 1);
    _baseline = 0.0f;

    // Clear filter buffer
    _bufIdx   = 0;
    _bufCount = 0;
    _bufSum   = 0.0f;
    for (int i = 0; i < FILTER_WINDOW; i++) {
        _buf[i] = 0.0f;
    }
}


float Photodiode::rawToVoltage(uint8_t raw) {
    return (float)raw * _lsb;
}


float Photodiode::filter(float voltage) {
    // Circular buffer moving average
    _bufSum -= _buf[_bufIdx];
    _buf[_bufIdx] = voltage;
    _bufSum += voltage;
    _bufIdx = (_bufIdx + 1) % FILTER_WINDOW;

    if (_bufCount < FILTER_WINDOW) _bufCount++;

    return _bufSum / (float)_bufCount;
}


float Photodiode::normalise(float voltage) {
    if (_vref <= 0.0f) return 0.0f;
    float norm = voltage / _vref;
    if (norm < 0.0f) norm = 0.0f;
    if (norm > 1.0f) norm = 1.0f;
    return norm;
}


void Photodiode::setBaseline(float baselineV) {
    _baseline = baselineV;
}


float Photodiode::subtractBaseline(float voltage) {
    float corrected = voltage - _baseline;
    return (corrected > 0.0f) ? corrected : 0.0f;
}