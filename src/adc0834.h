/**
 * adc0834.h — ADC0834 4-channel 8-bit ADC driver
 *
 * The ADC0834 uses a synchronous serial (SPI-like) protocol:
 *   1. Pull CS low
 *   2. Clock out start bit + MUX address (channel select)
 *   3. Clock in 8-bit result (MSB first)
 *   4. Pull CS high
 *
 * MUX configuration for single-ended mode:
 *   CH0: start=1, SGL=1, ODD=0  → bits: 1,1,0
 *   CH1: start=1, SGL=1, ODD=1  → bits: 1,1,1
 *   CH2: start=1, SGL=0, ODD=0  → bits: 1,0,0  (actually CH2 single-ended
 *         uses a different encoding — see datasheet Table 1)
 *   CH3: start=1, SGL=0, ODD=1  → bits: 1,0,1
 *
 *   Corrected for ADC0834 (differs from ADC0838):
 *     Single-ended channels:
 *       CH0: MUX bits = 0,0  (SGL/DIF=1 implied by start)
 *       CH1: MUX bits = 0,1
 *       CH2: MUX bits = 1,0
 *       CH3: MUX bits = 1,1
 */
#ifndef ADC0834_H
#define ADC0834_H

#include <Arduino.h>

class ADC0834 {
public:
    /**
     * Initialise GPIO pins for the ADC0834 bit-banged interface.
     */
    void begin(uint8_t csPin, uint8_t clkPin, uint8_t diPin, uint8_t doPin);

    /**
     * Read a single channel (0–3) and return the 8-bit result (0–255).
     * Returns 0 on invalid channel.
     */
    uint8_t readChannel(uint8_t channel);

    /**
     * Read a channel and average N samples for noise reduction.
     */
    uint8_t readChannelAvg(uint8_t channel, uint8_t nSamples = 4);

private:
    uint8_t _cs, _clk, _di, _do;

    void clockPulse();
    void sendBit(uint8_t bit);
    uint8_t receiveBit();
};

#endif // ADC0834_H