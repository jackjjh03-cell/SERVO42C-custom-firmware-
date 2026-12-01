#include "run.h"
static uint32_t mag(int32_t x){return x<0?0u-(uint32_t)x:(uint32_t)x;}
static void close_gate(os_run *r,const os_board_io *io){if(r->gate.enabled)os_gate_close(&r->gate,io);}
static void trip(os_run *r,const os_board_io *io,uint8_t bits){
    r->drive.pending_fault|=bits;close_gate(r,io);
}
bool os_run_init(os_run *r,const os_board_io *io,const os_drive_config *cfg,const os_offsets *offsets){
    *r=(os_run){0};os_gate_close(&r->gate,io);return os_drive_init(&r->drive,cfg,offsets);
}
void os_run_disable(os_run *r,const os_board_io *io){
    r->boot_hold_pending=false;r->supply_dips=0;
    /* An immediate re-arm must not reuse the last active pulse target.
     * Require a fresh ADC completion and an output-disabled position tick. */
    if(r->drive.control.state==OS_ACTIVE){r->tick_seen=false;r->adc_good=false;}
    os_gate_close(&r->gate,io);os_drive_disable(&r->drive);
}
/* Acquisition stopped for storage, irrespective of the transaction result.
 * Do not carry a position reference, previous sample, or boot auto-arm across
 * an unobserved interval. The caller must have inhibited the output first. */
void os_run_acquisition_reset(os_run *r){
    r->reference_confirmed=false;r->drive.control.latest.reference_valid=false;
    r->drive.control.position_lost=true;r->drive.control.healthy_ms=0;
    r->adc_good=false;r->adc_seen=false;r->tick_seen=false;r->drive.phase_valid=false;
    r->drive.fast_phase_valid=false;r->boot_hold_pending=false;r->captured=0;
    r->last_count=r->adc_count;
    os_encoder_reset(&r->drive.encoder);
}
void os_run_enable(os_run *r,const os_board_io *io,bool enable){
    r->enable=enable;
    if(!enable){
        if(r->gate.enabled||r->drive.control.state==OS_ACTIVE)r->drive.inhibit_requested=true;
        close_gate(r,io);
    }
}
void os_run_enable_edge(os_run *r,const os_board_io *io,bool enable){
    /* A latched edge may represent a disable/re-enable pair. Do not resume
     * motion until a fresh explicit arm, even if the input is high now. */
    os_run_enable(r,io,false);r->enable=enable;
}
void os_run_tick(os_run *r,const os_board_io *io,uint32_t now,uint16_t angle,bool valid,uint16_t pulse,bool enable,bool reference,bool travel){
    if(r->tick_seen && now==r->last_tick)return;
    bool active=r->drive.control.state==OS_ACTIVE;
    uint32_t delta=now-r->last_tick;
    if(r->tick_seen&&delta>1u){
        uint32_t missed=delta-1u;
        r->missed_ticks=UINT32_MAX-r->missed_ticks<missed?UINT32_MAX:r->missed_ticks+missed;
        if(active||r->teaching||r->reference_confirmed||r->drive.control.latest.reference_valid)trip(r,io,OS_F_TIMING);
        r->drive.control.healthy_ms=0;
    }
    if(r->adc_count==r->last_count){
        r->adc_good=false;
        if(active||r->teaching||r->reference_confirmed||r->drive.control.latest.reference_valid)trip(r,io,OS_F_TIMING);
    }
    r->last_count=r->adc_count;r->last_tick=now;r->tick_seen=true;
    os_run_enable(r,io,enable);
    os_drive_position(&r->drive,angle,valid,pulse,enable,(reference||r->reference_confirmed)&&!r->drive.control.position_lost,travel);
    if(r->drive.control.position_lost){r->reference_confirmed=false;r->captured=0;r->drive.control.latest.reference_valid=false;}
    /* Recovery/arming require fresh healthy electrical feedback, even when off. */
    if(!r->adc_good)r->drive.control.healthy_ms=0;
    if(r->drive.control.state!=OS_ACTIVE)close_gate(r,io);
}
/* Factory threshold remains 745. Never drive from an out-of-range supply
 * sample. Only 16 codes below it may be a narrow transient; after three
 * consecutive samples (150 us nominal) latch the fault. Deep undervoltage,
 * invalid acquisition, rail and overcurrent are immediate trips. */
__attribute__((noinline)) bool os_run_feedback(os_run *r,const os_board_io *io,bool enable,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1,os_pair *fb){
    r->adc_count++;r->adc_seen=true;os_run_enable(r,io,enable);
    bool supply=scale>=745u;
    bool feedback=os_drive_feedback(&r->drive,valid,supply?scale:745u,slot2,slot1,fb);
    r->adc_good=feedback&&supply;
    if(r->adc_good){r->supply_dips=0;return true;}
    r->drive.control.healthy_ms=0;
    if(!feedback){trip(r,io,OS_F_ELECTRICAL);return false;}
    if(r->gate.enabled){
        os_pwm_compare off;os_pwm_inactive(&off);
        if(scale<729u||++r->supply_dips>=3u||!os_gate_update(&r->gate,io,true,&off))trip(r,io,OS_F_ELECTRICAL);
    }else r->supply_dips=0;
    return false;
}
void os_run_commutate(os_run *r,const os_board_io *io,bool angle_valid,uint16_t angle,uint16_t scale,os_pair fb){
    if(r->drive.pending_fault){close_gate(r,io);return;}
    if(!r->adc_good)return;
    if(!angle_valid&&!os_open_uncalibrated(&r->drive.control)&&(r->gate.enabled||r->teaching||r->reference_confirmed)){trip(r,io,OS_F_ENCODER);return;}
    if(r->drive.control.state!=OS_ACTIVE||!r->gate.enabled)return;
    os_pwm_compare p;
    if(!os_drive_current_checked(&r->drive,r->enable,angle_valid,angle,scale,fb,&p)){close_gate(r,io);return;}
    if(!os_gate_update(&r->gate,io,r->enable,&p))trip(r,io,OS_F_ELECTRICAL);
}
void os_run_adc(os_run *r,const os_board_io *io,bool enable,bool angle_valid,uint16_t angle,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1){
    os_pair fb;
    if(os_run_feedback(r,io,enable,valid,scale,slot2,slot1,&fb))os_run_commutate(r,io,angle_valid,angle,scale,fb);
}
bool os_run_confirm_reference(os_run *r,int32_t position){
    const os_limits *l=&r->drive.control.limits;
    if(r->teaching||r->enable||r->gate.enabled||!r->adc_good||!r->drive.phase_valid||
       (l->enabled&&(position<l->minimum||position>l->maximum))||
       !os_drive_confirm_reference(&r->drive,position,r->drive.encoder.previous,r->drive.previous_pulse))return false;
    r->reference_confirmed=true;return true;
}
__attribute__((noinline)) bool os_run_select_mode(os_run *r,os_mode mode){
    if(r->teaching||r->enable||r->gate.enabled||r->drive.pending_fault||!os_select_mode(&r->drive.control,mode))return false;
    r->boot_hold_pending=false;return true;
}
__attribute__((noinline)) bool os_run_ack(os_run *r){
    os_controller *c=&r->drive.control;
    if(r->enable||r->gate.enabled||!r->adc_good||r->drive.pending_fault)return false;
    /* No partial acknowledgement with a live encoder failure. With healthy
     * raw feedback and missing calibration the ordinary recovery dwell works;
     * arm still independently requires a calibrated angle and reference. */
    return os_acknowledge(c);
}
bool os_run_arm(os_run *r,const os_board_io *io){
    if(r->software_hold||r->teaching||!r->enable||!r->tick_seen||!r->adc_seen||!r->adc_good||r->gate.enabled||!os_drive_arm(&r->drive))return false;
    r->boot_hold_pending=false;
    if(!os_gate_open(&r->gate,io,true)){trip(r,io,OS_F_ELECTRICAL);os_drive_disable(&r->drive);return false;}
    return true;
}

bool os_run_boot_hold(os_run *r,const os_board_io *io){
    if(!r->boot_hold_pending)return false;
    os_controller *c=&r->drive.control;
    /* Never invent an absolute reference or re-arm a faulted drive. */
    if(!c->hal_validated||c->mode!=OS_STEP_DIR||c->limits.enabled||c->faults||c->position_lost||
       r->drive.pending_fault||r->software_hold||r->teaching||c->state!=OS_OFF){
        r->boot_hold_pending=false;return false;
    }
    if(!r->enable||!r->adc_good||!r->tick_seen||!r->adc_seen||!r->drive.phase_valid||
       c->healthy_ms<c->cfg.clear_ms||c->latest.speed_counts_s!=0||r->drive.inhibit_requested)return false;
    r->boot_hold_pending=false;return os_run_arm(r,io);
}

static bool teach_ready(const os_run *r){
    const os_controller *c=&r->drive.control;
    return r->tick_seen&&r->adc_good&&r->drive.phase_valid&&!r->gate.enabled&&
        c->state==OS_OFF&&!c->faults&&!r->drive.pending_fault&&!c->position_lost&&
        c->latest.feedback_valid&&c->latest.reference_valid;
}
bool os_run_teach_begin(os_run *r,const os_board_io *io){
    if(r->teaching||!teach_ready(r))return false;
    os_run_disable(r,io);r->captured=0;r->teaching=true;return true;
}
bool os_run_teach_capture(os_run *r,bool maximum,int32_t *position){
    if(!r->teaching||!teach_ready(r)||!position||
       mag(r->drive.control.latest.speed_counts_s)>r->drive.control.cfg.stall_speed_counts_s)return false;
    *position=r->drive.control.latest.actual;
    if(maximum){r->taught_max=*position;r->captured|=2u;}
    else{r->taught_min=*position;r->captured|=1u;}
    return true;
}
bool os_run_teach_apply(os_run *r,uint32_t lower_margin,uint32_t upper_margin){
    if(!r->teaching||r->captured!=3u||!teach_ready(r))return false;
    int64_t lo=(int64_t)r->taught_min+lower_margin,hi=(int64_t)r->taught_max-upper_margin;
    if(lo>=hi||lo<INT32_MIN||hi>INT32_MAX)return false;
    /* Only this locked, output-disabled setup session can change limits with EN high. */
    r->drive.control.limits=(os_limits){(int32_t)lo,(int32_t)hi,true};
    r->drive.control.healthy_ms=0;r->teaching=false;r->captured=0;return true;
}
void os_run_teach_cancel(os_run *r){r->teaching=false;r->captured=0;}
