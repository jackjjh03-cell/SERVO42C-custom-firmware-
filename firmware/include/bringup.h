#ifndef OS_BRINGUP_H
#define OS_BRINGUP_H
#include "protocol.h"
/* Wire opcode 0x0c: read-only hardware bring-up snapshot. All currents raw. */
#define OS_GET_BENCH 12u
typedef struct {
    uint32_t ms,core_hz,adc_samples,adc_errors,encoder_errors,missed_ticks,uart_dropped;
    uint16_t scale,slot1,slot2,raw_angle,cal_angle,pulse,offset1,offset2;
    uint8_t board_status,encoder_status,flags;
} os_bench;
/* flags: bit0 calibrated angle valid, bit1 raw angle valid,
 * bit2 electrical enable input level (not interpreted), bit3 ADC sample valid. */
uint8_t os_bench_payload(os_controller *c,const os_bench *b,const uint8_t *in,uint8_t *out);
size_t os_bench_dispatch(os_controller *c,const os_bench *b,const uint8_t *in,size_t n,uint8_t *out);
/* Lifetime statistics from valid-width DMA completions. */
#define OS_GET_ADC_STATS 54u
#define OS_GET_INHIBIT_REGS 55u
typedef struct {
    uint32_t samples,low_scale,slot1_rail,slot2_rail;
    uint16_t scale_min,scale_max,slot1_min,slot1_max,slot2_min,slot2_max;
} os_adc_stats;
void os_adc_stats_add(volatile os_adc_stats *s,uint16_t scale,uint16_t slot1,uint16_t slot2);
size_t os_adc_stats_reply(const os_adc_stats *s,const uint8_t *in,size_t n,uint8_t *out);
/* First anomalous completed or failed acquisition, retained until reset.
 * Raw words are meaningful only when DMA status is 5. */
#define OS_GET_BENCH_EVENT 56u
#define OS_GET_FAST_BENCH 57u
typedef struct {uint32_t reason,tick,dma_status,scale,slot1,slot2,prior_samples;} os_bench_event;
void os_bench_event_add(volatile os_bench_event *e,uint32_t tick,uint32_t status,uint32_t scale,uint32_t slot1,uint32_t slot2,uint32_t prior_samples);
size_t os_bench_event_reply(const os_bench_event *e,const uint8_t *in,size_t n,uint8_t *out);
/* Inhibited BRINGUP only. Last 16 observations, frozen on first rail/error
 * or by a report request. No ADC history hooks are linked into MOTOR. */
#define OS_ADC_HISTORY 59u
#define OS_ADC_HISTORY_READ 60u
#define OS_ADC_CAPTURE_REGS0 61u
#define OS_ADC_CAPTURE_REGS1 62u
#define OS_ADC_HISTORY_COUNT 16u
typedef struct {uint32_t tick,cycle,dma_control,scale,slot1,slot2,direct0,direct1,direct2,compare_a,compare_b;} os_adc_record;
typedef struct {os_adc_record rows[OS_ADC_HISTORY_COUNT];uint32_t total,reason;uint8_t next,count;bool frozen;} os_adc_capture;
void os_adc_capture_add(os_adc_capture *c,const os_adc_record *r);
size_t os_adc_capture_reply(os_adc_capture *c,const uint8_t *in,size_t n,uint8_t *out);
#endif
