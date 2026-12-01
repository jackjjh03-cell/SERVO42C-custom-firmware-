#ifndef OS_TIMING_H
#define OS_TIMING_H
#include <stdint.h>
#include <stdbool.h>
/* Independent 32-bit upward PCLK timer. Reads have no side effects; nested
 * measurements cannot consume each other's wrap flag. Unsigned subtraction
 * is exact across one counter rollover (intervals < 2^32 peripheral clocks). */
typedef struct { uint32_t peak, overruns; } os_timing_stat;
static inline bool os_timing_record_limit(os_timing_stat *s,uint32_t limit,uint32_t start,uint32_t end,unsigned shift){
    uint32_t elapsed=end-start;
    elapsed=elapsed>(UINT32_MAX>>shift)?UINT32_MAX:elapsed<<shift;
    if(elapsed>s->peak)s->peak=elapsed;
    if(elapsed<limit)return false;
    if(s->overruns!=UINT32_MAX)s->overruns++;
    return true;
}
#endif
