#ifndef FACTORY_LIMITS_H
#define FACTORY_LIMITS_H
#include <stdint.h>

/* Volatile, calibrated position window, in native 65536 counts/rev.
 * Position arithmetic is modulo 2^32. Span <=2^30 rejects ambiguous
 * endpoint order; a power cycle always discards the captured reference. */
enum { FACTORY_LIMIT_LOW=1, FACTORY_LIMIT_HIGH=2, FACTORY_LIMIT_ARMED=4, FACTORY_LIMIT_FAULT=8 };
typedef struct { uint32_t lower,upper,offset; uint8_t flags; } FactoryLimits;
uint8_t factory_limits_capture(FactoryLimits *l,uint8_t action,uint32_t position);
uint8_t factory_limits_rebase(FactoryLimits *l,uint32_t accumulator,uint16_t fresh_angle);
uint8_t factory_limits_check(FactoryLimits *l,uint32_t measured,uint32_t commanded);
#endif
