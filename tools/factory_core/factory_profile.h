#ifndef FACTORY_PROFILE_H
#define FACTORY_PROFILE_H
#include <stdint.h>

/* Deterministic finite pulse scheduler for the native auxiliary timer.
 * Profile velocities use 8-bit normalized weights; all output pulses
 * are integer, with an exact total and maximum 127 pulses per tick.
 * The acceleration ramp length is 2^ramp_shift native timer ticks.
 * Curve 1: trapezoidal / triangular. Curve 2: quadratic S-shaped speed
 * ramp (discrete, not a claim of a continuous physical jerk limit).
 * No heap allocation, floating point, 64-bit math or hardware division. */
typedef struct {
    uint32_t count, denominator, remainder, tick, effective;
    uint16_t ramp;
    uint8_t shift, curve;
} FactoryProfile;

uint8_t factory_profile_begin(FactoryProfile *p, uint32_t count,
                              uint8_t rate, uint8_t curve, uint8_t ramp_shift);
uint8_t factory_profile_step(FactoryProfile *p);
uint8_t factory_profile_done(const FactoryProfile *p);
#endif
