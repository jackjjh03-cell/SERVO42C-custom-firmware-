#include "calibration_sweep.h"
#include <assert.h>
#include <stdio.h>
static const uint32_t addresses[]={0x40000c30u,0x40000d30u,0x40000c3cu,0x40000c40u,0x40000d3cu,0x40000d40u};
typedef struct {uint32_t regs[6];} mock;
static unsigned idx(uint32_t a){for(unsigned i=0;i<6;i++)if(addresses[i]==a)return i;assert(0);return 0;}
static uint32_t rd(void *ctx,uint32_t a){return ((mock*)ctx)->regs[idx(a)];}
static void wr(void *ctx,uint32_t a,uint32_t v){((mock*)ctx)->regs[idx(a)]=v;}
static uint8_t cmd(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t tick,uint8_t op,uint16_t current){
    uint8_t n=op==OS_CAL_START?2:0,in[OS_FRAME_MAX]={0xa5,0x5a,1,0,op,n},out[OS_FRAME_MAX];
    if(n)os_wire_put16(in+6,current);
    os_wire_put16(in+6+n,os_crc16(in+2,4u+n));
    assert(os_cal_dispatch(s,r,io,tick,true,16380,in,8u+n,out)>=9u);
    assert(os_frame_valid(out,8u+out[5]));
    if(op==OS_CAL_READINESS){assert(os_wire_get16(out+7)==os_cal_blockers(s,r,true)&&os_wire_get16(out+9)==500);}
    if(op==OS_CAL_STATUS){assert(os_wire_get16(out+7)==s->index&&os_wire_get16(out+9)==s->raw&&out[11]==s->flags);}
    return out[6];
}
static void init(os_cal_sweep *s,os_run *r,const os_board_io *io,uint8_t geometry){
    os_drive_config cfg={16,1000,500,2048,300,geometry,false,600};os_offsets off={2048,2048};
    assert(os_run_init(r,io,&cfg,&off));*s=(os_cal_sweep){0};r->enable=true;r->adc_good=true;r->tick_seen=true;
    r->drive.control.calibration_wait=true;r->drive.control.position_lost=true;
}
static void settle(os_cal_sweep *s,os_run *r,const os_board_io *io,uint32_t *tick,uint16_t raw){
    for(unsigned i=0;i<2100u&&(s->flags&OS_CAL_ACTIVE)&&!(s->flags&OS_CAL_READY);i++){
        for(unsigned sample=0;sample<20u;sample++)os_cal_adc(s,r,io,true,true,true,2000,2048,2048);
        ++*tick;if(*tick%100u==0)assert(cmd(s,r,io,*tick,OS_CAL_STATUS,0)==OS_OK);os_cal_tick(s,r,io,*tick,os_cal_window_fresh(s,20),true,raw);
    }
    assert(s->flags&OS_CAL_READY);
}
int main(void){mock m={0};os_board_io io={&m,rd,wr,0,0};os_run r;os_cal_sweep s;
    for(uint8_t geom=25;geom<=50;geom+=25){
        init(&s,&r,&io,geom);uint32_t t=UINT32_MAX-50u;
        assert(os_cal_blockers(&s,&r,true)==0);
        r.adc_good=false;r.drive.control.hal_validated=false;assert(os_cal_blockers(&s,&r,true)==16u);
        assert(cmd(&s,&r,&io,t,OS_CAL_READINESS,0)==OS_OK);assert(cmd(&s,&r,&io,t,OS_CAL_START,200)==OS_REJECTED);
        r.adc_good=true;assert(!r.drive.control.hal_validated&&os_cal_blockers(&s,&r,true)==0);
        assert(cmd(&s,&r,&io,t,OS_CAL_START,501)==OS_REJECTED);
        r.drive.control.limits.enabled=true;assert(cmd(&s,&r,&io,t,OS_CAL_START,200)==OS_REJECTED);r.drive.control.limits.enabled=false;
        r.drive.control.faults=OS_F_ELECTRICAL;assert(cmd(&s,&r,&io,t,OS_CAL_START,200)==OS_REJECTED);
        r.drive.control.faults=OS_F_ENCODER;assert(cmd(&s,&r,&io,t,OS_CAL_START,200)==OS_REJECTED);r.drive.control.faults=0;
        assert(cmd(&s,&r,&io,t,OS_CAL_START,200)==OS_OK&&!r.gate.enabled);
        assert(s.wait==OS_CAL_START_WAIT);
        /* Actual target's first partial window has zero DMA completions.
         * Exercise its shared admission rule, not a constant true. */
        assert(os_cal_window_fresh(&s,0));
        ++t;os_cal_tick(&s,&r,&io,t,os_cal_window_fresh(&s,0),true,16380);
        assert(s.flags&OS_CAL_ACTIVE);
        assert(!os_cal_window_fresh(&s,0)&&!os_cal_window_fresh(&s,1)&&os_cal_window_fresh(&s,2));
        for(unsigned i=1;i<OS_CAL_PRIME_MS;i++){
            assert(!r.gate.enabled);
            for(unsigned sample=0;sample<20u;sample++)os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);
            assert(!r.gate.enabled);
            for(unsigned j=2;j<6;j++)assert(m.regs[j]==1200u);
            ++t;if(i%100u==99u)assert(cmd(&s,&r,&io,t,OS_CAL_STATUS,0)==OS_OK);os_cal_tick(&s,&r,&io,t,os_cal_window_fresh(&s,20),true,16380);
        }
        assert(r.gate.enabled);
        for(unsigned i=0;i<OS_CAL_GATE_SETTLE_MS;i++){
            for(unsigned j=0;j<20;j++){os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);for(unsigned k=2;k<6;k++)assert(m.regs[k]==1200u);}
            ++t;assert(cmd(&s,&r,&io,t,OS_CAL_STATUS,0)==OS_OK);os_cal_tick(&s,&r,&io,t,true,true,16380);
        }
        os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);
        assert(m.regs[2]<1200u&&m.regs[3]==1200u&&m.regs[4]==1200u&&m.regs[5]==1200u);
        assert(cmd(&s,&r,&io,t,OS_CAL_STEP,0)==OS_REJECTED);
        settle(&s,&r,&io,&t,16380);assert(s.index==0&&s.raw==16380);
        for(unsigned i=1;i<=400;i++){
            assert(cmd(&s,&r,&io,t,OS_CAL_STEP,0)==OS_OK);
            unsigned knot=i<=200?i:400-i;
            uint16_t raw=(uint16_t)((16380u+knot*16384u/200u)&16383u);
            settle(&s,&r,&io,&t,raw);assert(s.index==i&&s.raw==raw);
            assert((s.phase&1023u)==(knot*(geom==25?256u:512u)&1023u));
        }
        assert(s.flags==(OS_CAL_DONE|OS_CAL_READY)&&!r.gate.enabled&&r.drive.control.position_lost&&r.software_hold&&!r.enable);
        assert(!r.drive.control.hal_validated&&!os_run_arm(&r,&io));
        assert(cmd(&s,&r,&io,t,OS_CAL_STATUS,0)==OS_OK);
    }
    /* A completed knot is an immutable published observation. A recovered
     * shallow dip must not mutate its sample window or advance the phase. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    {uint32_t t0=0;settle(&s,&r,&io,&t0,16380);
    assert(s.flags==(OS_CAL_ACTIVE|OS_CAL_READY)&&s.samples==102u);
    os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(s.flags==(OS_CAL_ACTIVE|OS_CAL_READY)&&s.raw==16380u&&s.samples==102u&&!r.drive.pending_fault);
    os_cal_adc(&s,&r,&io,true,true,true,745,2048,2048);
    assert(cmd(&s,&r,&io,t0,OS_CAL_STEP,0)==OS_OK&&s.index==1u&&s.samples==0u);
    settle(&s,&r,&io,&t0,78);assert(s.index==1u&&s.raw==78u);
    os_cal_stop(&s,&r,&io,false);}
    /* Circular trimmed mean removes one high and one low outlier. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    {uint32_t t0=0;for(unsigned i=0;i<OS_CAL_START_WAIT;i++){os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);os_cal_tick(&s,&r,&io,++t0,true,true,16380);if(t0%100u==0)assert(cmd(&s,&r,&io,t0,OS_CAL_STATUS,0)==OS_OK);}
    for(unsigned i=0;i<102u;i++){uint16_t v=i==1u?4u:i==2u?16372u:16380u;os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);os_cal_tick(&s,&r,&io,++t0,true,true,v);if(t0%100u==0)assert(cmd(&s,&r,&io,t0,OS_CAL_STATUS,0)==OS_OK);}
    assert(s.flags==(OS_CAL_ACTIVE|OS_CAL_READY)&&s.raw==16380u);os_cal_stop(&s,&r,&io,false);}
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    assert(!r.gate.enabled);os_cal_adc(&s,&r,&io,true,true,true,2000,1400,2048);assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&(r.drive.pending_fault&OS_F_ELECTRICAL));
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    for(unsigned i=1;i<=500u;i++){os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);if(i%100u==0)assert(cmd(&s,&r,&io,i,OS_CAL_STATUS,0)==OS_OK);os_cal_tick(&s,&r,&io,i,true,true,16380);}
    assert(r.gate.enabled);os_run_enable_edge(&r,&io,true);os_cal_adc(&s,&r,&io,true,true,true,2000,2048,2048);assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled);
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    assert(!r.gate.enabled);os_cal_tick(&s,&r,&io,1,false,true,16380);assert(s.flags==OS_CAL_ABORTED&&(r.drive.pending_fault&OS_F_TIMING));
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    os_cal_tick(&s,&r,&io,1,true,false,16380);assert(s.flags==OS_CAL_ABORTED&&(r.drive.pending_fault&OS_F_ENCODER));
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    uint32_t t=0;settle(&s,&r,&io,&t,16380);while(t<5000){++t;if(t%100u==0)assert(cmd(&s,&r,&io,t,OS_CAL_STATUS,0)==OS_OK);os_cal_tick(&s,&r,&io,t,true,true,16380);}
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled);
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,200)==OS_OK);
    assert(cmd(&s,&r,&io,1,OS_CAL_STOP,0)==OS_OK&&!r.gate.enabled&&s.flags==OS_CAL_ABORTED);
    /* A shallow supply dip before excitation restarts qualification rather
     * than failing calibration. Deep loss cancels without a hardware latch. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    for(unsigned i=1;i<=10;i++){
        os_cal_adc(&s,&r,&io,true,true,true,745,2048,2048);
        os_cal_tick(&s,&r,&io,i,true,true,16380);
    }
    assert(s.wait==OS_CAL_START_WAIT-10u);
    os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(s.flags==OS_CAL_ACTIVE&&!r.gate.enabled&&!r.drive.pending_fault&&!r.adc_good&&s.wait==OS_CAL_START_WAIT);
    os_cal_tick(&s,&r,&io,11,true,true,16380);
    /* Restarting the wait cannot renew the first-partial-window exception. */
    assert(!os_cal_window_fresh(&s,0));
    os_cal_adc(&s,&r,&io,true,true,true,745,2048,2048);
    os_cal_tick(&s,&r,&io,12,true,true,16380);
    assert(s.flags==OS_CAL_ACTIVE&&s.wait==OS_CAL_START_WAIT-1u&&!r.gate.enabled);
    os_cal_adc(&s,&r,&io,true,true,true,728,2048,2048);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&!r.drive.pending_fault&&!r.adc_good);
    /* No ADC after the initial partial tick is a real timing failure. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(os_cal_window_fresh(&s,0));
    os_cal_tick(&s,&r,&io,1,os_cal_window_fresh(&s,0),true,16380);
    assert(!os_cal_window_fresh(&s,0));
    os_cal_tick(&s,&r,&io,2,os_cal_window_fresh(&s,0),true,16380);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_TIMING);
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    os_cal_adc(&s,&r,&io,true,true,true,744,4095,4095);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_ELECTRICAL);
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    for(unsigned i=1;i<=500;i++){
        os_cal_adc(&s,&r,&io,true,true,true,745,2048,2048);
        if(i%100u==0)assert(cmd(&s,&r,&io,i,OS_CAL_STATUS,0)==OS_OK);
        os_cal_tick(&s,&r,&io,i,true,true,16380);
    }
    assert(r.gate.enabled);
    os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(s.flags==OS_CAL_ACTIVE&&r.gate.enabled&&!r.adc_good&&!r.drive.pending_fault);
    for(unsigned j=2;j<6;j++)assert(m.regs[j]==1200u);
    os_cal_adc(&s,&r,&io,true,true,true,745,2048,2048);
    assert(r.gate.enabled&&r.adc_good);
    for(unsigned i=0;i<3;i++)os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_ELECTRICAL);
    /* Gate-on qualification: the historical rail sample cannot be ignored,
     * including when the gate has opened but no nonzero PWM was commanded. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    for(unsigned i=1;i<=OS_CAL_PRIME_MS;i++){
        for(unsigned j=0;j<20;j++)os_cal_adc(&s,&r,&io,true,true,true,1321,2048,2048);
        if(i%100u==0)assert(cmd(&s,&r,&io,i,OS_CAL_STATUS,0)==OS_OK);
        os_cal_tick(&s,&r,&io,i,true,true,16380);
    }
    assert(r.gate.enabled&&s.wait==OS_CAL_GATE_OPEN_WAIT);
    for(unsigned j=2;j<6;j++)assert(m.regs[j]==1200u);
    os_cal_adc(&s,&r,&io,true,true,true,1321,4095,4095);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_ELECTRICAL);
    /* A recovered shallow dip while collecting a knot must discard the
     * partial sample window, not contaminate the calibration table. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    for(unsigned i=1;i<=OS_CAL_START_WAIT+5;i++){
        for(unsigned j=0;j<20;j++)os_cal_adc(&s,&r,&io,true,true,true,1321,2048,2048);
        if(i%100u==0)assert(cmd(&s,&r,&io,i,OS_CAL_STATUS,0)==OS_OK);
        os_cal_tick(&s,&r,&io,i,true,true,16380);
    }
    assert(r.gate.enabled&&s.samples==5u&&s.wait==0u);
    os_cal_adc(&s,&r,&io,true,true,true,744,2048,2048);
    assert(s.samples==0&&s.sum==0&&s.wait==49u&&!r.drive.pending_fault);
    os_cal_adc(&s,&r,&io,true,true,true,1321,2048,2048);
    assert(r.gate.enabled&&r.adc_good);
    /* Replay reported powered rail incident, not an undervoltage event. */
    os_cal_adc(&s,&r,&io,true,true,true,1321,4095,4095);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_ELECTRICAL);
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    os_cal_adc(&s,&r,&io,true,false,true,744,2048,2048);
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.drive.pending_fault==OS_F_ENCODER);
    /* Incident replay: accepted START, then host stops communicating.
     * Stop at 500ms even though the initial alignment is not finished.
     * Rail samples are still faults, never ignored after gate closure. */
    init(&s,&r,&io,25);assert(cmd(&s,&r,&io,0,OS_CAL_START,100)==OS_OK);
    for(unsigned i=1;i<=500u;i++){
        os_cal_adc(&s,&r,&io,true,true,true,1321,2048,2048);
        os_cal_tick(&s,&r,&io,i,true,true,16380);
        assert(!r.gate.enabled);
        for(unsigned j=2;j<6;j++)assert(m.regs[j]==1200u);
    }
    assert(s.flags==OS_CAL_ABORTED&&!r.gate.enabled&&r.software_hold);
    os_run_adc(&r,&io,false,false,0,true,1321,4095,4095);
    os_run_tick(&r,&io,501,0,false,0,false,false,false);
    assert(r.drive.control.faults==OS_F_ELECTRICAL&&!r.gate.enabled);
    puts("calibration sweep tests passed");return 0;
}
