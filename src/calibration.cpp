/**
 * calibration.cpp — Polynomial calibration engine
 *
 * Default: identity mapping (c0=0, c1=1, rest=0).
 * After Python training, load optimised coefficients via
 * Serial command 'L' or hardcode in loadDefaults().
 *
 * Evaluation uses Horner's method for numerical stability:
 *   y = c0 + x·(c1 + x·(c2 + x·c3))
 */

#include "calibration.h"


void Calibration::loadDefaults() {
    _order = CAL_DEFAULT_ORDER;

    for (int ch = 0; ch < NUM_CHANNELS; ch++) {
        // Identity: y = 0 + 1·x
        _coeffs[ch][0] = 0.0f;  // c0 (offset)
        _coeffs[ch][1] = 1.0f;  // c1 (gain)
        for (int k = 2; k <= CAL_MAX_ORDER; k++) {
            _coeffs[ch][k] = 0.0f;
        }
    }

    // ─────────────────────────────────────────────────────────
    // After running the Python calibration script, paste the
    // trained coefficients here. Example:
    //
    //   _coeffs[0][0] = -0.0123f;   // CH0 offset
    //   _coeffs[0][1] =  1.0456f;   // CH0 gain
    //   _coeffs[0][2] =  0.0021f;   // CH0 quadratic
    //   _order = 2;
    //
    // Or load dynamically via the 'L' serial command.
    // ─────────────────────────────────────────────────────────
}


void Calibration::setCoeffs(uint8_t channel, const float *coeffs, uint8_t order) {
    if (channel >= NUM_CHANNELS) return;
    if (order > CAL_MAX_ORDER) order = CAL_MAX_ORDER;

    _order = order;
    for (int k = 0; k <= order; k++) {
        _coeffs[channel][k] = coeffs[k];
    }
    // Zero out higher-order terms
    for (int k = order + 1; k <= CAL_MAX_ORDER; k++) {
        _coeffs[channel][k] = 0.0f;
    }
}


float Calibration::apply(uint8_t channel, float voltage) {
    if (channel >= NUM_CHANNELS) return voltage;

    // Horner's method: evaluate polynomial from highest order down
    float result = _coeffs[channel][_order];
    for (int k = _order - 1; k >= 0; k--) {
        result = result * voltage + _coeffs[channel][k];
    }

    // Clamp to non-negative (physical constraint)
    return (result > 0.0f) ? result : 0.0f;
}


void Calibration::parseAndLoad(const String &line) {
    // Expected format: "ch,c0,c1,c2,c3"
    // Example: "0,-0.012,1.045,0.002,0.0"

    int commaIdx = 0;
    int prevIdx  = 0;

    // Parse channel number (first field after the 'L' command char)
    commaIdx = line.indexOf(',', prevIdx);
    if (commaIdx < 0) return;
    // Skip leading comma if present
    String chStr = line.substring(0, commaIdx);
    chStr.trim();
    // If chStr starts with ',', skip it
    if (chStr.length() == 0) {
        chStr = line.substring(1, line.indexOf(',', 1));
        commaIdx = line.indexOf(',', 1);
    }

    int ch = chStr.toInt();
    if (ch < 0 || ch >= NUM_CHANNELS) return;

    // Parse coefficients
    float coeffs[CAL_MAX_ORDER + 1] = {0};
    uint8_t order = 0;
    prevIdx = commaIdx + 1;

    for (int k = 0; k <= CAL_MAX_ORDER; k++) {
        commaIdx = line.indexOf(',', prevIdx);
        String val;
        if (commaIdx < 0) {
            val = line.substring(prevIdx);
            val.trim();
            if (val.length() > 0) {
                coeffs[k] = val.toFloat();
                order = k;
            }
            break;
        } else {
            val = line.substring(prevIdx, commaIdx);
            val.trim();
            coeffs[k] = val.toFloat();
            order = k;
            prevIdx = commaIdx + 1;
        }
    }

    setCoeffs(ch, coeffs, order);

    Serial.printf("[CAL] CH%d: c0=%.4f c1=%.4f c2=%.6f c3=%.6f (order=%d)\n",
                  ch, coeffs[0], coeffs[1], coeffs[2], coeffs[3], order);
}