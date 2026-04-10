/**
 * pm_estimator.h — Physics-based PM2.5 estimation
 * ─────────────────────────────────────────────────
 * Estimates PM2.5 from two scattering channels using:
 *   1. Total scattering (concentration proxy)
 *   2. Angular ratio (particle size correction)
 *   3. Humidity correction (κ-Köhler simplified)
 *
 * Accuracy: ~30–50% without ML calibration.
 * After ML calibration, the polynomial in calibration.cpp
 * replaces this entirely with ~10–15% accuracy.
 *
 * Physics:
 *   PM2.5 ∝ S_total × f(angular_ratio) × g(RH)
 *
 *   - S_total = weighted sum of both channels
 *     Scattering intensity is proportional to particle
 *     number × average scattering cross-section.
 *
 *   - f(ratio) = size correction factor
 *     Forward/side ratio encodes the phase function shape.
 *     High ratio → large particles → more mass per scatter event.
 *     Low ratio → fine particles → less mass per scatter event.
 *
 *   - g(RH) = hygroscopic correction
 *     At high humidity, particles absorb water and swell.
 *     Scattering increases but dry mass stays the same.
 *     We divide out the humidity enhancement.
 */
#ifndef PM_ESTIMATOR_H
#define PM_ESTIMATOR_H

#include <Arduino.h>
#include <math.h>

class PMEstimator {
public:
    /**
     * Initialize with calibration constants.
     * These defaults are approximate and should be refined
     * by co-location with a reference instrument.
     */
    void begin() {
        // Scattering-to-mass conversion factor (µg/m³ per volt)
        // This is the PRIMARY calibration constant.
        // Typical range: 50–200 depending on optics geometry.
        _k_scatter = 100.0f;

        // Channel weights (how much each angle contributes)
        // Side-scatter (90°) is more linear with concentration
        // Forward-scatter adds size information
        _w_forward = 0.4f;   // CH0 weight
        _w_side    = 0.6f;   // CH1 weight

        // Hygroscopicity parameter κ (typical urban aerosol)
        // Ammonium sulfate: 0.53, Organic carbon: 0.10
        // Mixed urban: ~0.3
        _kappa = 0.3f;

        // Size correction parameters
        // When ratio > 1, particles are larger → more mass per scattering event
        _size_correction_slope = 0.15f;
    }

    /**
     * Estimate PM2.5 from filtered voltages and environment.
     *
     * Parameters:
     *   v_forward  : filtered voltage from forward-angle channel (V)
     *   v_side     : filtered voltage from side-angle channel (V)
     *   rh         : relative humidity (%), 0 if unavailable
     *   temperature: temperature (°C), 0 if unavailable
     *
     * Returns:
     *   Estimated PM2.5 in µg/m³ (uncalibrated)
     */
    float estimate(float v_forward, float v_side,
                   float rh, float temperature) {

        // ── Step 1: Total scattering (concentration proxy) ──
        // Weighted sum — side scatter is more proportional to
        // number concentration, forward adds size sensitivity
        float s_total = _w_forward * v_forward + _w_side * v_side;

        if (s_total < 0.001f) return 0.0f;  // Below noise floor

        // ── Step 2: Angular ratio (particle size indicator) ──
        // ratio > 2  → coarse particles dominate (dust)
        // ratio ~ 1  → fine particles (smoke, urban)
        // ratio < 0.5 → very fine (nucleation mode)
        float ratio = 1.0f;
        if (v_side > 0.001f) {
            ratio = v_forward / v_side;
        }

        // Size correction: large particles scatter more per unit mass
        // than small ones in the Mie regime, so we need to correct
        // the mass estimate based on the angular ratio
        //
        // f(R) = 1 + slope × (R - 1)
        //   R = 1 → f = 1.0 (fine particles, no correction)
        //   R = 3 → f = 1.3 (coarse particles, 30% more mass per scatter)
        float size_factor = 1.0f + _size_correction_slope * (ratio - 1.0f);
        size_factor = constrain(size_factor, 0.5f, 2.0f);

        // ── Step 3: Raw PM estimate ─────────────────────────
        float pm_raw = _k_scatter * s_total * size_factor;

        // ── Step 4: Humidity correction ─────────────────────
        // At high RH, hygroscopic particles absorb water and swell.
        // The sensor "sees" the wet particle, but PM2.5 regulation
        // measures DRY mass. So we divide out the enhancement.
        //
        // g(RH)³ = 1 + κ × aw/(1-aw),  where aw ≈ RH/100
        // Enhancement ≈ g(RH)^2 for scattering (cross-section ∝ D²)
        float pm_corrected = pm_raw;
        if (rh > 30.0f && rh < 99.0f) {
            float aw = rh / 100.0f;
            float g_cubed = 1.0f + _kappa * aw / (1.0f - aw);
            float g = powf(g_cubed, 1.0f / 3.0f);
            // Scattering enhancement ≈ g² (cross section scales as D²)
            float enhancement = g * g;
            pm_corrected = pm_raw / enhancement;
        }

        return max(pm_corrected, 0.0f);
    }

    /**
     * Estimate PM10 from PM2.5 and angular ratio.
     * PM10/PM2.5 ratio depends on coarse particle fraction.
     * High angular ratio → more coarse particles → higher PM10/PM2.5
     */
    float estimatePM10(float pm25, float angular_ratio) {
        // Typical PM10/PM2.5 ratios:
        //   Clean/smoke: 1.2–1.5  (mostly fine)
        //   Urban:       1.5–2.5  (mixed)
        //   Dust:        3.0–5.0  (coarse-dominated)
        float pm10_ratio = 1.5f + 0.5f * (angular_ratio - 1.0f);
        pm10_ratio = constrain(pm10_ratio, 1.1f, 5.0f);
        return pm25 * pm10_ratio;
    }

    /**
     * Get AQI category string from PM2.5 value.
     * Uses Indian NAAQS breakpoints.
     */
    static const char* getAQICategory(float pm25) {
        if (pm25 <= 30)  return "Good";
        if (pm25 <= 60)  return "Satisfactory";
        if (pm25 <= 90)  return "Moderate";
        if (pm25 <= 120) return "Poor";
        if (pm25 <= 250) return "Very Poor";
        return "Severe";
    }

    /**
     * Get AQI index (Indian standard) from PM2.5.
     */
    static int getAQI(float pm25) {
        // Simplified Indian AQI for PM2.5
        // Breakpoints: 0-30 (Good), 30-60 (Sat), 60-90 (Mod),
        //              90-120 (Poor), 120-250 (VP), 250+ (Severe)
        if (pm25 <= 30)  return (int)(pm25 * 50.0f / 30.0f);
        if (pm25 <= 60)  return 50 + (int)((pm25 - 30) * 50.0f / 30.0f);
        if (pm25 <= 90)  return 100 + (int)((pm25 - 60) * 100.0f / 30.0f);
        if (pm25 <= 120) return 200 + (int)((pm25 - 90) * 100.0f / 30.0f);
        if (pm25 <= 250) return 300 + (int)((pm25 - 120) * 100.0f / 130.0f);
        return 400 + (int)((pm25 - 250) * 100.0f / 130.0f);
    }

    // ── Setters for calibration constants ───────────────────
    void setScatterFactor(float k) { _k_scatter = k; }
    void setKappa(float k) { _kappa = k; }
    void setChannelWeights(float wf, float ws) {
        _w_forward = wf; _w_side = ws;
    }

    // ── Getters for debug ───────────────────────────────────
    float getScatterFactor() const { return _k_scatter; }
    float getKappa() const { return _kappa; }

private:
    float _k_scatter;
    float _w_forward;
    float _w_side;
    float _kappa;
    float _size_correction_slope;
};

#endif // PM_ESTIMATOR_H