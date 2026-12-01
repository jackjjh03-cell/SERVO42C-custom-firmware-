#ifndef OS_RUN_H
#define OS_RUN_H
#include "drive.h"
#include "output_gate.h"
/* Single control owner. The target must serialize these calls and provide a
 * monotonic 1 ms clock, fresh DMA completions and calibrated encoder samples. */
typedef struct {
    os_drive drive;
    os_output_gate gate;
    uint32_t last_tick, adc_count, last_count, missed_ticks;
    bool tick_seen, adc_seen, adc_good, enable, reference_confirmed;
    bool teaching,software_hold,boot_hold_pending;
    uint8_t captured, supply_dips;
    int32_t taught_min, taught_max;
} os_run;
/* Software may inhibit physical permission, never override a physical stop. */
static inline bool os_effective_enable(const os_run *r,bool physical){return physical&&!r->software_hold;}
bool os_run_init(os_run *r,const os_board_io *io,const os_drive_config *cfg,const os_offsets *offsets);
void os_run_tick(os_run *r,const os_board_io *io,uint32_t now,uint16_t angle,bool valid,uint16_t pulse,bool enable,bool reference,bool travel);
/* Shared acquisition admission for normal and calibration control. A narrow
 * supply dip blanks PWM immediately; only a persistent dip latches. */
bool os_run_feedback(os_run *r,const os_board_io *io,bool enable,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1,os_pair *fb);
/* Use only the feedback returned by the same successful admission. */
void os_run_commutate(os_run *r,const os_board_io *io,bool angle_valid,uint16_t angle,uint16_t scale,os_pair fb);
void os_run_adc(os_run *r,const os_board_io *io,bool enable,bool angle_valid,uint16_t angle,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1);
bool os_run_select_mode(os_run *r,os_mode mode);
bool os_run_ack(os_run *r);
bool os_run_arm(os_run *r,const os_board_io *io);
bool os_run_boot_hold(os_run *r,const os_board_io *io);
bool os_run_confirm_reference(os_run *r,int32_t position);
void os_run_disable(os_run *r,const os_board_io *io);
/* Call only with output inhibited before stopping acquisitions. */
void os_run_acquisition_reset(os_run *r);
bool os_run_teach_begin(os_run *r,const os_board_io *io);
bool os_run_teach_capture(os_run *r,bool maximum,int32_t *position);
bool os_run_teach_apply(os_run *r,uint32_t lower_margin,uint32_t upper_margin);
void os_run_teach_cancel(os_run *r);
/* Sample the level or service a latched edge (including a short pulse). */
void os_run_enable_edge(os_run *r,const os_board_io *io,bool enable);
void os_run_enable(os_run *r,const os_board_io *io,bool enable);
#endif
