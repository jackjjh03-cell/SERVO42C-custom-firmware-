#ifndef OS_CALIBRATION_SWEEP_H
#define OS_CALIBRATION_SWEEP_H
#include "run.h"
#include "protocol.h"
enum {OS_CAL_START=40,OS_CAL_STEP=41,OS_CAL_STATUS=42,OS_CAL_STOP=43,OS_CAL_READINESS=49};
enum {OS_CAL_ACTIVE=1,OS_CAL_READY=2,OS_CAL_DONE=4,OS_CAL_ABORTED=8};
typedef struct {
    uint32_t last_tick,deadline,contact;
    int32_t sum;
    int16_t min_delta,max_delta;
    uint16_t index,raw,base,previous,phase,current,wait;
    uint8_t flags,remaining,samples;
} os_cal_sweep;
/* Single definition shared by sweep and target acquisition admission. */
enum {OS_CAL_ALIGN_MS=1200,OS_CAL_PRIME_MS=500,OS_CAL_GATE_SETTLE_MS=20,OS_CAL_GATE_OPEN_WAIT=OS_CAL_ALIGN_MS+OS_CAL_GATE_SETTLE_MS,OS_CAL_START_WAIT=OS_CAL_GATE_OPEN_WAIT+OS_CAL_PRIME_MS};
static inline bool os_cal_window_fresh(const os_cal_sweep *s,uint32_t completed){
    /* START can arrive immediately before the first position tick. Only
     * that partial window is exempt; subsequent priming must see DMA. */
    return (!s->index&&s->deadline-s->last_tick==5000u) || completed>=(s->wait>OS_CAL_ALIGN_MS?2u:1u);
}
uint16_t os_cal_blockers(const os_cal_sweep *s,const os_run *r,bool raw_valid);
void os_cal_stop(os_cal_sweep *s,os_run *r,const os_board_io *io,bool completed);
void os_cal_tick(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool fresh,bool raw_valid,uint16_t raw);
void os_cal_adc(os_cal_sweep *s,os_run *r,const os_board_io *io,bool enable,bool raw_valid,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1);
/* Only call for a CRC-validated frame. Returns payload length; framing/CRC
 * and transport are deliberately outside the serialized motor-state section. */
uint8_t os_cal_payload(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool raw_valid,uint16_t raw,const uint8_t *in,uint8_t *out);
size_t os_cal_dispatch(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool raw_valid,uint16_t raw,const uint8_t *in,size_t n,uint8_t *out);
#endif
