#include "calibration_sweep.h"
#include "phase.h"
static int32_t raw_delta(uint16_t a,uint16_t b){return (int32_t)(((uint32_t)b+8192u-a)&16383u)-8192;}
void os_cal_stop(os_cal_sweep *s,os_run *r,const os_board_io *io,bool completed){
    if(!(s->flags&OS_CAL_ACTIVE))return;
    os_run_disable(r,io);s->flags=completed?(OS_CAL_DONE|OS_CAL_READY):OS_CAL_ABORTED;
    r->drive.inhibit_requested=false;r->adc_good=false;r->tick_seen=false;
    r->drive.control.healthy_ms=0;r->drive.phase_valid=false;
    /* Return to an inhibited state after completion or abort. */
    r->software_hold=true;r->enable=false;
    os_encoder_reset(&r->drive.encoder);
}
void os_cal_adc(os_cal_sweep *s,os_run *r,const os_board_io *io,bool enable,bool raw_valid,bool valid,uint16_t scale,uint16_t slot2,uint16_t slot1){
    os_pair fb;os_pwm_compare p;
    bool healthy=os_run_feedback(r,io,enable,valid,scale,slot2,slot1,&fb);
    if(!raw_valid)r->drive.pending_fault|=OS_F_ENCODER;
    if(!enable||(!r->gate.enabled&&s->wait<=OS_CAL_GATE_OPEN_WAIT)||r->drive.pending_fault||r->drive.inhibit_requested){os_cal_stop(s,r,io,false);return;}
    if(!healthy){
        if(!r->gate.enabled){
            /* Shallow dips restart the 500ms healthy gate-off qualification.
             * Deep supply loss cancels; real acquisition/rail faults were
             * already handled above. The original step deadline still bounds waiting. */
            if(scale<729u)os_cal_stop(s,r,io,false);
            else s->wait=OS_CAL_START_WAIT;
            return;
        }
        if(s->wait>OS_CAL_ALIGN_MS)s->wait=OS_CAL_GATE_OPEN_WAIT;
        /* PWM blanked by shared admission. Discard any partial knot and
         * settle again before sampling after a recovered shallow dip. */
        if(!(s->flags&OS_CAL_READY)){s->samples=0;s->sum=0;}
        if(s->wait<49u)s->wait=49u;
        return;
    }
    /* Priming is feedback-only. Do not run a nonzero command through the
     * regulator until the power stage is explicitly opened by os_cal_tick. */
    if(!r->gate.enabled||s->wait>OS_CAL_ALIGN_MS)return;
    /* Factory calibration selects Q11 gain 286. Never increase a lower
     * configured gain, current request, PWM limit or protection threshold. */
    uint16_t gain=r->drive.cfg.current_gain_q11>286u?286u:r->drive.cfg.current_gain_q11;
    if(!os_current_step(fb,(os_pair){s->current,0},os_sine_q14(s->phase),os_sine_q14((uint16_t)(s->phase+256u)),gain,scale,r->drive.cfg.compare_limit,&p)||
       !os_gate_update(&r->gate,io,true,&p)){
        r->drive.pending_fault|=OS_F_ELECTRICAL;
        os_cal_stop(s,r,io,false);
    }
}
void os_cal_tick(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool fresh,bool raw_valid,uint16_t raw){
    if(!(s->flags&OS_CAL_ACTIVE))return;
    if(!fresh||now-s->last_tick!=1u)r->drive.pending_fault|=OS_F_TIMING;
    int32_t d=raw_delta(s->previous,raw);
    if(!raw_valid||d*4>(int32_t)r->drive.cfg.max_encoder_delta||d*4<-(int32_t)r->drive.cfg.max_encoder_delta)r->drive.pending_fault|=OS_F_ENCODER;
    s->last_tick=now;s->previous=raw;
    if(!r->enable||(!r->gate.enabled&&s->wait<=OS_CAL_GATE_OPEN_WAIT)||r->drive.pending_fault||r->drive.inhibit_requested||
       (uint32_t)(now-s->deadline)<0x80000000u||now-s->contact>=500u){os_cal_stop(s,r,io,false);return;}
    if(!r->adc_good||(s->flags&OS_CAL_READY))return;
    if(s->wait){
        /* 500 healthy full-rate milliseconds with inactive compares and ongoing host contact before
         * opening the power stage. Keep inactive compares for another 20 ms
         * after gate enable, while validating every ADC acquisition. */
        if(--s->wait==OS_CAL_GATE_OPEN_WAIT&&!os_gate_open(&r->gate,io,true)){
            r->drive.pending_fault|=OS_F_ELECTRICAL;os_cal_stop(s,r,io,false);
        }
        return;
    }
    if(s->remaining){
        s->phase=(uint16_t)(s->phase+(s->index<=200u?128u:65408u));
        s->remaining--;s->wait=(uint16_t)(s->index==400u&&!s->remaining?1199u:49u);return;
    }
    /* Factory takes 102 readings and discards the highest and lowest.
     * Spread them across position ticks so ADC interrupts stay bounded.
     * Use a wrap-safe local delta rather than the stock negative-mean quirk. */
    if(!s->samples){s->base=raw;s->min_delta=0;s->max_delta=0;}
    int16_t delta=(int16_t)raw_delta(s->base,raw);
    if(delta<s->min_delta)s->min_delta=delta;
    if(delta>s->max_delta)s->max_delta=delta;
    s->sum+=delta;
    if(++s->samples==102u){
        s->raw=(uint16_t)(((int32_t)s->base+(s->sum-s->min_delta-s->max_delta)/100)&16383);
        s->flags|=OS_CAL_READY;
        if(s->index==400u)os_cal_stop(s,r,io,true);
    }
}
/* Single source of truth for both the start guard and read-only readiness. */
uint16_t os_cal_blockers(const os_cal_sweep *s,const os_run *r,bool raw_valid){
    const os_controller *c=&r->drive.control;
    return (uint16_t)(((s->flags&OS_CAL_ACTIVE)?1u:0u) |
        ((r->gate.enabled||c->state==OS_ACTIVE)?2u:0u) |
        (r->teaching?4u:0u) | ((!r->enable||r->software_hold)?8u:0u) |
        (!r->adc_good?16u:0u) | (!raw_valid?32u:0u) |
        (!r->tick_seen?64u:0u) | (!r->drive.configured?128u:0u) |
        /* Bit 8 was the saved-at-boot interlock. A sweep uses validated RAM
         * settings and independent hardware guards, not calibrated motion.
         * Normal ARM retains the boot validation requirement. */
        (c->limits.enabled?512u:0u) |
        (c->faults?1024u:0u) |
        (r->drive.pending_fault?2048u:0u) | (r->drive.inhibit_requested?4096u:0u));
}
uint8_t os_cal_payload(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool raw_valid,uint16_t raw,const uint8_t *in,uint8_t *out){
    out[6]=OS_OK;uint8_t len=1;
    os_controller *c=&r->drive.control;
    switch(in[4]){
    case OS_CAL_START:
        if(in[5]!=2u){out[6]=OS_BAD_LENGTH;break;}
        {uint16_t current=os_wire_get16(in+6);
        /* An uncoupled motor only. Never bypass enabled mechanical limits,
         * electrical/timing faults, or a live motion/teaching session. */
        if(os_cal_blockers(s,r,raw_valid)||!current||current>r->drive.cfg.phase_limit){out[6]=OS_REJECTED;break;}
        r->reference_confirmed=false;c->latest.reference_valid=false;c->position_lost=true;r->drive.phase_valid=false;
        os_run_disable(r,io);
        *s=(os_cal_sweep){.last_tick=now,.deadline=now+5000u,.contact=now,.previous=raw,.current=current,.wait=OS_CAL_START_WAIT,.flags=OS_CAL_ACTIVE};}
        break;
    case OS_CAL_STEP:
        if(in[5]){out[6]=OS_BAD_LENGTH;break;}
        if(s->flags!=(OS_CAL_ACTIVE|OS_CAL_READY)||s->index>=400u||!r->gate.enabled||!r->enable||r->drive.pending_fault){out[6]=OS_REJECTED;break;}
        s->index++;s->flags=OS_CAL_ACTIVE;s->remaining=(uint8_t)(r->drive.cfg.geometry==25u?2u:4u);
        s->samples=0;s->sum=0;s->deadline=now+5000u;s->contact=now;break;
    case OS_CAL_READINESS:
        if(in[5]){out[6]=OS_BAD_LENGTH;break;}
        os_wire_put16(out+7,os_cal_blockers(s,r,raw_valid));os_wire_put16(out+9,r->drive.cfg.phase_limit);len=5;break;
    case OS_CAL_STATUS:
        if(in[5]){out[6]=OS_BAD_LENGTH;break;}
        s->contact=now;
        os_wire_put16(out+7,s->index);os_wire_put16(out+9,s->raw);out[11]=s->flags;len=6;break;
    case OS_CAL_STOP:
        if(in[5])out[6]=OS_BAD_LENGTH;else os_cal_stop(s,r,io,false);break;
    default:out[6]=OS_UNSUPPORTED;
    }
    return len;
}
size_t os_cal_dispatch(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t now,bool raw_valid,uint16_t raw,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n))return 0;
    return os_frame_reply(in,out,os_cal_payload(s,r,io,now,raw_valid,raw,in,out));
}
