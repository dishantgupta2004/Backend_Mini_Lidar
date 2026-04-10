/**
 * adc0834.cpp — ADC0834 bit-banged serial driver
 *
 * Protocol (from National Semiconductor datasheet):
 *   CS low → Start bit (1) → MUX addr (2 bits) → null bit →
 *   8 data bits MSB-first → CS high
 *
 * Timing: CLK period ≥ 2 µs (fCLK ≤ 400 kHz for ADC0834 at 5V).
 * We use ~4 µs per clock cycle for margin.
 */

#include "adc0834.h"

// MUX address encoding for single-ended inputs (ADC0834)
// Format: {bit1, bit0} clocked into DI after start bit
//   CH0 → SGL=1, ODD/SIGN=0 → DI sequence: start(1), 1, 0
//   CH1 → SGL=1, ODD/SIGN=1 → DI sequence: start(1), 1, 1
//   CH2 → SGL=0, ODD/SIGN=0 → DI sequence: start(1), 0, 0  (differential pair reused as CH2)
//   CH3 → SGL=0, ODD/SIGN=1 → DI sequence: start(1), 0, 1
//
// Note: For the ADC0834, channels 0–3 in single-ended mode
// require the SGL/DIF bit = 1 for CH0/CH1 and specific encoding
// for CH2/CH3. Consult your specific wiring.

static const uint8_t MUX_TABLE[4][2] = {
    {1, 0},  // CH0: SGL=1, ODD=0
    {1, 1},  // CH1: SGL=1, ODD=1
    {0, 0},  // CH2: SGL=0, ODD=0  (single-ended on MUX pair 2)
    {0, 1},  // CH3: SGL=0, ODD=1
};


void ADC0834::begin(uint8_t csPin, uint8_t clkPin, uint8_t diPin, uint8_t doPin) {
    _cs  = csPin;
    _clk = clkPin;
    _di  = diPin;
    _do  = doPin;

    pinMode(_cs,  OUTPUT);
    pinMode(_clk, OUTPUT);
    pinMode(_di,  OUTPUT);
    pinMode(_do,  INPUT);

    // Idle state: CS high, CLK low
    digitalWrite(_cs,  HIGH);
    digitalWrite(_clk, LOW);
    digitalWrite(_di,  LOW);
}


uint8_t ADC0834::readChannel(uint8_t channel) {
    if (channel > 3) return 0;

    // ── 1. Assert CS (active low) ───────────────────────────
    digitalWrite(_cs, LOW);
    delayMicroseconds(2);

    // ── 2. Send start bit (always 1) ────────────────────────
    sendBit(1);

    // ── 3. Send MUX address (2 bits: SGL/DIF, ODD/SIGN) ────
    sendBit(MUX_TABLE[channel][0]);
    sendBit(MUX_TABLE[channel][1]);

    // ── 4. One clock cycle for null bit (conversion starts) ─
    delayMicroseconds(2);
    clockPulse();

    // ── 5. Read 8 data bits, MSB first ──────────────────────
    uint8_t result = 0;
    for (int i = 7; i >= 0; i--) {
        result |= (receiveBit() << i);
    }

    // ── 6. Deassert CS ──────────────────────────────────────
    digitalWrite(_cs, HIGH);
    delayMicroseconds(2);

    return result;
}


uint8_t ADC0834::readChannelAvg(uint8_t channel, uint8_t nSamples) {
    if (nSamples == 0) nSamples = 1;

    uint16_t sum = 0;
    for (uint8_t i = 0; i < nSamples; i++) {
        sum += readChannel(channel);
        delayMicroseconds(10);  // Small delay between samples
    }
    return (uint8_t)(sum / nSamples);
}


// ── Private helpers ─────────────────────────────────────────

void ADC0834::clockPulse() {
    digitalWrite(_clk, HIGH);
    delayMicroseconds(2);
    digitalWrite(_clk, LOW);
    delayMicroseconds(2);
}

void ADC0834::sendBit(uint8_t bit) {
    digitalWrite(_di, bit ? HIGH : LOW);
    clockPulse();
}

uint8_t ADC0834::receiveBit() {
    // Data is valid on falling edge of CLK
    digitalWrite(_clk, HIGH);
    delayMicroseconds(2);
    uint8_t bit = digitalRead(_do);
    digitalWrite(_clk, LOW);
    delayMicroseconds(2);
    return bit;
}