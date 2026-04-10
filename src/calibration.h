/**
 * calibration.h — Polynomial calibration (2 channels)
 */
#ifndef CALIBRATION_H
#define CALIBRATION_H

#include <Arduino.h>
#include "config.h"

class Calibration {
public:
    void loadDefaults();
    void setCoeffs(uint8_t channel, const float *coeffs, uint8_t order);
    float apply(uint8_t channel, float voltage);
    void parseAndLoad(const String &line);
    uint8_t getOrder() const { return _order; }

private:
    float   _coeffs[NUM_CHANNELS][CAL_MAX_ORDER + 1];
    uint8_t _order;
};

#endif // CALIBRATION_H