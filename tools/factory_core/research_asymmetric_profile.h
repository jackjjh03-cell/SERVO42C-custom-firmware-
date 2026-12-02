#ifndef RESEARCH_ASYMMETRIC_PROFILE_H
#define RESEARCH_ASYMMETRIC_PROFILE_H
#include <stdint.h>

/* Offline candidate only. Not included in the released controller build.
 * A separate implementation keeps the proven symmetric scheduler intact. */
typedef struct {
    uint32_t count, denominator, remainder, tick, cruise_end, end;
    uint16_t up, down;
    uint8_t up_shift, down_shift, curve;
} AsymmetricProfile;
uint8_t asymmetric_begin(AsymmetricProfile *,uint32_t,uint8_t,uint8_t,uint8_t,uint8_t);
uint8_t asymmetric_step(AsymmetricProfile *);
uint8_t asymmetric_done(const AsymmetricProfile *);
#endif
