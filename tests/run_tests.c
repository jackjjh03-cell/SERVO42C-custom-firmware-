#include "run_protocol.h"
#include "timing.h"
#include <assert.h>
#include <stdio.h>
static const os_drive_config cfg={16,1000,500,2048,300,25,false,600};
static const os_offsets offsets={2048,2048};
static const uint32_t addr[]={0x40000c30u,0x40000d30u,0x40000c3cu,0x40000c40u,0x40000d3cu,0x40000d40u};
typedef struct {uint32_t v[6];} mock;
static unsigned idx(uint32_t a){for(unsigned i=0;i<6;i++)if(addr[i]==a)return i;assert(0);return 0;}
static uint32_t read(void *p,uint32_t a){return ((mock *)p)->v[idx(a)];}
static void write(void *p,uint32_t a,uint32_t v){((mock *)p)->v[idx(a)]=v;}
static void adc(os_run *r,const os_board_io *io,bool en){os_run_adc(r,io,en,true,0,true,2000,2048,2048);}
static void tick(os_run *r,const os_board_io *io,uint32_t now,bool en){adc(r,io,en);os_run_tick(r,io,now,0,true,0,en,false,false);}
static void start(os_run *r,const os_board_io *io,uint32_t base){
    assert(os_run_init(r,io,&cfg,&offsets));assert(!os_run_arm(r,io));
    for(unsigned i=0;i<100;i++)tick(r,io,base+i,true);
    assert(os_run_arm(r,io)&&r->gate.enabled);
}
static void closed(os_run *r,mock *m){assert(!r->gate.enabled&&!(m->v[0]&0x1000u)&&!(m->v[1]&0x1000u));for(unsigned i=2;i<6;i++)assert((m->v[i]&65535u)==1200);}
static uint8_t command(os_run *r,const os_board_io *io,uint8_t op,const uint8_t *payload,uint8_t size){
    uint8_t in[OS_FRAME_MAX]={0xa5,0x5a,1,23,op,size},out[OS_FRAME_MAX];
    for(unsigned i=0;i<size;i++)in[6+i]=payload[i];
    uint16_t crc=os_crc16(in+2,4u+size);in[6u+size]=(uint8_t)crc;in[7u+size]=(uint8_t)(crc>>8);
    assert(os_run_dispatch(r,io,in,8u+size,out)>=9u&&out[3]==23&&out[4]==(uint8_t)(op|0x80u));
    return out[6];
}
int main(void){mock m={0};os_board_io io={&m,read,write,0,0};os_run r;
    assert(os_run_init(&r,&io,&cfg,&offsets));r.boot_hold_pending=true;
    for(unsigned i=0;i<100;i++){tick(&r,&io,i,false);assert(!os_run_boot_hold(&r,&io));}
    assert(r.boot_hold_pending&&!r.gate.enabled);
    tick(&r,&io,100,true);assert(os_run_boot_hold(&r,&io)&&r.gate.enabled&&!r.boot_hold_pending);
    assert(r.drive.control.latest.actual==r.drive.control.latest.target);
    os_run_disable(&r,&io);closed(&r,&m);tick(&r,&io,101,true);assert(!os_run_boot_hold(&r,&io));
    assert(os_run_init(&r,&io,&cfg,&offsets));r.boot_hold_pending=true;r.drive.control.hal_validated=false;
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,true);
    assert(!os_run_boot_hold(&r,&io)&&!r.boot_hold_pending);closed(&r,&m);
    assert(os_run_init(&r,&io,&cfg,&offsets));r.boot_hold_pending=true;r.drive.control.limits.enabled=true;
    assert(!os_run_boot_hold(&r,&io));closed(&r,&m);
    assert(os_run_init(&r,&io,&cfg,&offsets));r.boot_hold_pending=true;r.drive.control.faults=OS_F_ELECTRICAL;
    assert(!os_run_boot_hold(&r,&io)&&!r.boot_hold_pending);closed(&r,&m);
    start(&r,&io,0);os_run_tick(&r,&io,100,0,true,0,true,false,false);closed(&r,&m);assert(r.drive.control.faults&OS_F_TIMING);
    start(&r,&io,0);tick(&r,&io,102,true);closed(&r,&m);assert(r.missed_ticks==2&&r.drive.control.faults&OS_F_TIMING);
    start(&r,&io,UINT32_MAX-99u);tick(&r,&io,0,true);assert(r.gate.enabled&&!r.missed_ticks);
    os_run_enable(&r,&io,false);closed(&r,&m);os_run_enable(&r,&io,true);adc(&r,&io,true);closed(&r,&m);tick(&r,&io,1,true);assert(r.drive.control.state==OS_OFF);
    /* Replay the exact 0.1.7 reported sample with a missing LUT, outputs
     * disabled, and the observed offsets. The software fault is a raw
     * current cutoff, not an encoder or PWM-compare failure. */
    {os_offsets measured={2072,2050};assert(os_run_init(&r,&io,&cfg,&measured));
    r.software_hold=true;r.drive.control.calibration_wait=true;os_run_adc(&r,&io,false,false,0,true,1351,2758,2046);
    assert(!r.adc_good&&(r.drive.pending_fault&OS_F_ELECTRICAL));closed(&r,&m);
    os_run_tick(&r,&io,1,0,false,0,false,false,false);
    assert(r.drive.control.faults==OS_F_ELECTRICAL);
    for(unsigned i=2;i<=103;i++){os_run_adc(&r,&io,false,false,0,true,1346,2078,2051);os_run_tick(&r,&io,i,0,false,0,false,false,false);}
    assert(os_run_ack(&r)&&!r.drive.control.faults&&!r.drive.phase_valid);closed(&r,&m);}
    start(&r,&io,0);os_run_adc(&r,&io,true,true,0,true,2000,1400,2048);closed(&r,&m);tick(&r,&io,100,true);assert(r.drive.control.faults&OS_F_ELECTRICAL);
    start(&r,&io,0);os_run_adc(&r,&io,true,false,0,true,2000,2048,2048);closed(&r,&m);tick(&r,&io,100,true);assert(r.drive.control.faults&OS_F_ENCODER);
    start(&r,&io,0);r.drive.pulse_target=12345;
    os_run_disable(&r,&io);closed(&r,&m);assert(r.drive.control.state==OS_OFF);
    assert(!os_run_arm(&r,&io));adc(&r,&io,true);assert(!os_run_arm(&r,&io));
    os_run_tick(&r,&io,100,0,true,42,true,false,false);
    assert(r.drive.pulse_target==0&&r.drive.previous_pulse==42&&os_run_arm(&r,&io));
    assert(os_run_init(&r,&io,&cfg,&offsets));for(unsigned i=0;i<200;i++)os_run_tick(&r,&io,i,0,true,0,true,false,false);assert(!os_run_arm(&r,&io));closed(&r,&m);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    uint8_t position=OS_POSITION,move[]={40,0,0,0};
    assert(command(&r,&io,OS_ARM,0,0)==OS_REJECTED);
    assert(command(&r,&io,OS_SELECT_MODE,&position,1)==OS_OK);
    for(unsigned i=0;i<100;i++){adc(&r,&io,true);os_run_tick(&r,&io,i,0,true,0,true,true,false);}
    assert(command(&r,&io,OS_ARM,0,0)==OS_OK&&r.gate.enabled);
    assert(command(&r,&io,OS_MOVE_ABS,move,4)==OS_OK&&r.drive.control.moving);
    assert(command(&r,&io,OS_SELECT_MODE,&position,1)==OS_REJECTED);
    assert(command(&r,&io,OS_DISABLE,0,0)==OS_OK);closed(&r,&m);assert(!r.drive.control.moving);
    assert(command(&r,&io,OS_GET_RUN,0,0)==OS_OK);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    uint8_t limits[]={156,255,255,255,100,0,0,0,1}; /* -100..100 */
    assert(command(&r,&io,OS_SET_LIMITS,limits,9)==OS_OK);
    assert(command(&r,&io,OS_SELECT_MODE,&position,1)==OS_OK);
    for(unsigned i=0;i<100;i++){adc(&r,&io,true);os_run_tick(&r,&io,i,0,true,0,true,true,false);}
    assert(command(&r,&io,OS_ARM,0,0)==OS_OK);
    assert(command(&r,&io,OS_SET_LIMITS,limits,9)==OS_REJECTED);
    uint8_t beyond[]={101,0,0,0};assert(command(&r,&io,OS_MOVE_ABS,beyond,4)==OS_REJECTED);
    uint8_t gains[]={0,8,0,0,0,0,0,0,0,0,0,0,2,0,0,0,244,1};
    assert(command(&r,&io,OS_SET_LIVE_PID,gains,18)==OS_OK&&r.drive.control.live_pid);
    assert(r.drive.control.pid_cfg.kp==4096&&r.drive.control.live_pid_cfg.kp==2048);
    assert(command(&r,&io,OS_GET_LIVE_PID,0,0)==OS_OK);
    adc(&r,&io,true);os_run_tick(&r,&io,100,101,true,0,true,true,false);
    assert(r.drive.control.faults&OS_F_TRAVEL);closed(&r,&m);assert(!r.drive.control.live_pid);
    assert(command(&r,&io,OS_CONFIRM_REFERENCE,move,4)==OS_REJECTED);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,false);
    assert(command(&r,&io,OS_CONFIRM_REFERENCE,move,4)==OS_OK&&r.drive.encoder.position==40&&r.reference_confirmed);
    assert(command(&r,&io,OS_SELECT_MODE,&position,1)==OS_OK);
    tick(&r,&io,100,true);assert(r.drive.control.latest.reference_valid);
    assert(command(&r,&io,OS_ARM,0,0)==OS_OK);
    adc(&r,&io,true);os_run_tick(&r,&io,101,10000,true,0,true,false,false);
    assert(r.drive.control.faults&OS_F_ENCODER);assert(!r.reference_confirmed);closed(&r,&m);
    for(unsigned i=102;i<202;i++){adc(&r,&io,false);os_run_tick(&r,&io,i,10000,true,0,false,false,false);}
    assert(command(&r,&io,OS_ACK,0,0)==OS_OK);
    assert(r.drive.control.position_lost&&!r.reference_confirmed);
    assert(command(&r,&io,OS_CONFIRM_REFERENCE,move,4)==OS_OK);
    assert(r.reference_confirmed&&!r.drive.control.position_lost);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,false);
    assert(!os_run_teach_begin(&r,&io));
    assert(os_run_confirm_reference(&r,0));tick(&r,&io,100,true);
    assert(command(&r,&io,OS_TEACH_BEGIN,0,0)==OS_OK);
    assert(command(&r,&io,OS_ARM,0,0)==OS_REJECTED);
    uint8_t low=0,high=1,margin[]={10,0,0,0,20,0,0,0};
    adc(&r,&io,true);os_run_tick(&r,&io,101,65000,true,0,true,false,false);
    assert(command(&r,&io,OS_TEACH_CAPTURE,&low,1)==OS_REJECTED);
    adc(&r,&io,true);os_run_tick(&r,&io,102,65000,true,0,true,false,false);
    assert(command(&r,&io,OS_TEACH_CAPTURE,&low,1)==OS_OK&&r.taught_min==-536);
    assert(command(&r,&io,OS_TEACH_APPLY,margin,8)==OS_REJECTED);
    adc(&r,&io,true);os_run_tick(&r,&io,103,400,true,0,true,false,false);
    adc(&r,&io,true);os_run_tick(&r,&io,104,400,true,0,true,false,false);
    assert(command(&r,&io,OS_TEACH_CAPTURE,&high,1)==OS_OK&&r.taught_max==400);
    assert(command(&r,&io,OS_TEACH_APPLY,margin,8)==OS_OK);
    assert(!r.teaching&&r.drive.control.limits.minimum==-526&&r.drive.control.limits.maximum==380);
    closed(&r,&m);assert(command(&r,&io,OS_ARM,0,0)==OS_REJECTED);
    assert(command(&r,&io,OS_TEACH_BEGIN,0,0)==OS_OK);
    tick(&r,&io,107,true);assert(r.drive.control.faults&OS_F_TIMING);
    assert(command(&r,&io,OS_TEACH_CAPTURE,&low,1)==OS_REJECTED);
    assert(command(&r,&io,OS_TEACH_CANCEL,0,0)==OS_OK);closed(&r,&m);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,false);
    assert(os_run_confirm_reference(&r,0));tick(&r,&io,100,false);
    assert(r.reference_confirmed&&r.drive.control.latest.reference_valid);
    tick(&r,&io,102,false);
    assert(r.drive.control.faults&OS_F_TIMING);
    assert(!r.reference_confirmed&&!r.drive.control.latest.reference_valid&&r.drive.control.position_lost);closed(&r,&m);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,false);
    adc(&r,&io,false); /* disabled fast IRQ between tick and reference command */
    assert(!r.drive.inhibit_requested&&os_run_confirm_reference(&r,0));
    tick(&r,&io,100,false);
    os_run_adc(&r,&io,false,false,0,true,2000,2048,2048);
    tick(&r,&io,101,false);
    assert(r.drive.control.faults&OS_F_ENCODER);assert(!r.reference_confirmed);closed(&r,&m);
    start(&r,&io,0);
    os_run_enable_edge(&r,&io,true); /* latched edge, input already back high */
    closed(&r,&m);assert(r.drive.inhibit_requested);
    adc(&r,&io,true);closed(&r,&m);assert(!os_run_arm(&r,&io));
    tick(&r,&io,100,true);assert(r.drive.control.state==OS_OFF);
    tick(&r,&io,101,true);assert(!r.gate.enabled);
    assert(os_run_arm(&r,&io));
    /* The OLED and serial commands share these exact admission checks. */
    assert(!os_run_select_mode(&r,OS_VELOCITY)&&!os_run_ack(&r));
    os_run_disable(&r,&io);tick(&r,&io,102,false);
    assert(os_run_select_mode(&r,OS_VELOCITY));
    assert(!os_run_select_mode(&r,(os_mode)6));
    r.teaching=true;assert(!os_run_select_mode(&r,OS_POSITION));r.teaching=false;
    r.drive.control.state=OS_FAULT;r.drive.control.faults=OS_F_ENCODER;
    r.drive.control.position_lost=true;r.drive.control.healthy_ms=r.drive.control.cfg.clear_ms;
    r.drive.control.observed=0;r.drive.control.latest.enable_input=false;
    r.adc_good=false;assert(!os_run_ack(&r));r.adc_good=true;
    r.drive.pending_fault=OS_F_TIMING;assert(!os_run_ack(&r));r.drive.pending_fault=0;
    assert(os_run_ack(&r)&&r.drive.control.position_lost);closed(&r,&m);
    /* Independent timer survives wrap and nested, out-of-order reads. */
    for(unsigned shift=0;shift<4;shift++)for(uint32_t start=UINT32_MAX-64u;start!=32u;start++)for(uint32_t elapsed=0;elapsed<80u;elapsed++){
        os_timing_stat sample={0};
        bool late=os_timing_record_limit(&sample,240,start,start+elapsed,shift);
        assert(sample.peak==(elapsed<<shift)&&late==((elapsed<<shift)>=240u));
    }
    os_timing_stat outer={0},inner={0};
    assert(!os_timing_record_limit(&inner,2400,UINT32_MAX-50u,50u,0));
    assert(os_timing_record_limit(&outer,48000,UINT32_MAX-100u,48000u,0));
    assert(inner.peak==101u&&outer.peak==48101u);
    /* Every valid raw supply code at idle and during active regulation.
     * This is not a calibrated voltage conversion or hardware test. */
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned scale=745;scale<=4095;scale++){
        os_run_adc(&r,&io,true,true,0,true,(uint16_t)scale,2048,2048);
        os_run_tick(&r,&io,scale,0,true,0,true,false,false);
        assert(r.adc_good&&!r.drive.pending_fault&&!r.drive.control.faults&&!r.gate.enabled);
    }
    /* Explicitly start at the factory minimum, not only after a ramp. */
    assert(os_run_init(&r,&io,&cfg,&offsets));
    for(unsigned i=0;i<100;i++){
        os_run_adc(&r,&io,true,true,0,true,745,2048,2048);
        os_run_tick(&r,&io,i,0,true,0,true,false,false);
    }
    assert(os_run_arm(&r,&io));
    for(unsigned scale=745;scale<=4095;scale++){
        os_run_adc(&r,&io,true,true,0,true,(uint16_t)scale,2048,2048);
        os_run_tick(&r,&io,100u+scale-745u,0,true,0,true,false,false);
        assert(r.adc_good&&r.gate.enabled&&!r.drive.pending_fault&&!r.drive.control.faults);
    }
    os_run_disable(&r,&io);closed(&r,&m);
    os_timing_stat fast_stats={0};
    assert(!os_timing_record_limit(&fast_stats,2400,4000,6399,0));
    assert(os_timing_record_limit(&fast_stats,2400,4000,6400,0));
    assert(!os_timing_record_limit(&fast_stats,2400,UINT32_MAX-100u,2298u,0));
    assert(os_timing_record_limit(&fast_stats,2400,UINT32_MAX-100u,2299u,0));
    assert(fast_stats.peak==2400&&fast_stats.overruns==2);
    os_timing_stat stats={.overruns=UINT32_MAX};
    assert(os_timing_record_limit(&stats,48000,0,UINT32_MAX,3));
    assert(stats.peak==UINT32_MAX&&stats.overruns==UINT32_MAX);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    uint8_t jog=OS_JOG,rate[]={232,3,0,0,50,0};
    assert(command(&r,&io,OS_SELECT_MODE,&jog,1)==OS_OK);
    assert(command(&r,&io,OS_SET_RATE,rate,6)==OS_REJECTED);
    for(unsigned i=0;i<100;i++){adc(&r,&io,true);os_run_tick(&r,&io,i,0,true,0,true,true,false);}
    assert(command(&r,&io,OS_ARM,0,0)==OS_OK);
    assert(command(&r,&io,OS_SET_RATE,rate,6)==OS_OK);
    assert(command(&r,&io,OS_GET_RATE,0,0)==OS_OK);
    adc(&r,&io,true);os_run_tick(&r,&io,100,0,true,0,true,true,false);
    assert(r.drive.control.rate_milli==30000&&r.drive.control.jog_ms==49);
    assert(command(&r,&io,OS_DISABLE,0,0)==OS_OK);closed(&r,&m);
    assert(!r.drive.control.requested_rate&&!r.drive.control.rate_milli);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    uint8_t torque=OS_TORQUE,effort[]={244,1,0,0,10,0},too_high[]={245,1,0,0,10,0};
    assert(command(&r,&io,OS_SELECT_MODE,&torque,1)==OS_OK);
    for(unsigned i=0;i<100;i++){adc(&r,&io,true);os_run_tick(&r,&io,i,0,true,0,true,true,false);}
    assert(command(&r,&io,OS_ARM,0,0)==OS_OK);
    assert(command(&r,&io,OS_SET_TORQUE,too_high,6)==OS_REJECTED);
    assert(command(&r,&io,OS_SET_TORQUE,effort,6)==OS_OK);
    adc(&r,&io,true);os_run_tick(&r,&io,100,0,true,0,true,true,false);
    assert(r.drive.control.demand==500&&command(&r,&io,OS_GET_TORQUE,0,0)==OS_OK);
    os_run_enable_edge(&r,&io,true);closed(&r,&m);tick(&r,&io,101,true);
    assert(!r.drive.control.demand&&!r.drive.control.torque_ms);
    assert(os_run_init(&r,&io,&cfg,&offsets));
    uint8_t hold=1,release=0,invalid=2;
    assert(os_effective_enable(&r,true)&&!os_effective_enable(&r,false));
    assert(command(&r,&io,OS_SET_ENABLE_HOLD,&hold,1)==OS_OK&&r.software_hold);
    assert(!os_effective_enable(&r,true)&&!os_effective_enable(&r,false));
    for(unsigned i=0;i<100;i++)tick(&r,&io,i,os_effective_enable(&r,true));
    assert(!r.enable&&command(&r,&io,OS_ARM,0,0)==OS_REJECTED);closed(&r,&m);
    assert(command(&r,&io,OS_SET_ENABLE_HOLD,&invalid,1)==OS_BAD_LENGTH&&r.software_hold);
    assert(command(&r,&io,OS_SET_ENABLE_HOLD,&release,1)==OS_OK&&!r.software_hold);
    assert(os_effective_enable(&r,true)&&!os_effective_enable(&r,false));closed(&r,&m);
    start(&r,&io,0);assert(command(&r,&io,OS_SET_ENABLE_HOLD,&hold,1)==OS_REJECTED&&!r.software_hold);
    /* Uncommissioned boot: same sensor/ADC values as the actual 0.1.14
     * diagnostic. It must remain OFF, not synthesize Fault 8 or arm. */
    assert(os_run_init(&r,&io,&cfg,&offsets));r.software_hold=true;
    r.drive.control.calibration_wait=true;
    for(unsigned i=1;i<=100;i++){
        os_run_adc(&r,&io,false,false,0,true,1319,2071,2048);
        os_run_tick(&r,&io,i,0,false,0,false,false,false);
    }
    assert(!r.drive.control.faults&&r.drive.control.state==OS_OFF&&r.drive.control.position_lost);
    assert(!r.drive.phase_valid&&!r.drive.control.latest.feedback_valid&&!os_run_arm(&r,&io));closed(&r,&m);
    assert(!os_run_confirm_reference(&r,0));
    /* An actual raw sensor failure is still a latched fault. No partial
     * acknowledgment while it is observed, even with healthy ADC. */
    r.drive.control.calibration_wait=false;
    for(unsigned i=101;i<=201;i++){
        os_run_adc(&r,&io,false,false,0,true,1321,2048,2048);
        os_run_tick(&r,&io,i,0,false,0,false,false,false);
    }
    assert(r.drive.control.faults==OS_F_ENCODER&&!os_run_ack(&r));closed(&r,&m);
    r.drive.control.calibration_wait=true;
    for(unsigned i=202;i<=301;i++){
        os_run_adc(&r,&io,false,false,0,true,1321,2048,2048);
        os_run_tick(&r,&io,i,0,false,0,false,false,false);
    }
    assert(os_run_ack(&r)&&!r.drive.control.faults&&!os_run_arm(&r,&io));closed(&r,&m);
    /* Timing/electrical failure remains a fault independent of the LUT. */
    r.drive.pending_fault=OS_F_TIMING;
    os_run_adc(&r,&io,false,false,0,true,2000,2048,2048);
    os_run_tick(&r,&io,302,0,false,0,false,false,false);
    assert(r.drive.control.faults==OS_F_TIMING&&!os_run_ack(&r));
    for(unsigned i=303;i<=350;i++){
        os_run_adc(&r,&io,false,false,0,true,2000,2048,2048);
        os_run_tick(&r,&io,i,0,false,0,false,false,false);
    }
    os_run_tick(&r,&io,352,0,false,0,false,false,false);
    assert(!os_run_ack(&r));
    for(unsigned i=353;i<453;i++){
        os_run_adc(&r,&io,false,false,0,true,2000,2048,2048);
        os_run_tick(&r,&io,i,0,false,0,false,false,false);
    }
    assert(os_run_ack(&r)&&!r.drive.control.faults&&!os_run_arm(&r,&io));closed(&r,&m);
    start(&r,&io,0);r.drive.control.calibration_wait=true;
    os_run_adc(&r,&io,true,false,0,true,2000,2048,2048);
    os_run_tick(&r,&io,100,0,false,0,true,false,false);
    assert(r.drive.control.faults&OS_F_ENCODER);closed(&r,&m);
    /* Logic-only supply: good ADC/encoder but below the factory motor
     * supply threshold. No electrical latch, no arm, no reference capture.
     * Restore power and require a complete healthy dwell before arming. */
    assert(os_run_init(&r,&io,&cfg,&offsets));r.software_hold=true;
    for(unsigned i=1;i<=100;i++){
        os_run_adc(&r,&io,false,true,0,true,744,2048,2048);
        os_run_tick(&r,&io,i,0,true,0,false,false,false);
        assert(!r.adc_good&&!r.drive.control.faults&&!r.drive.pending_fault);
        assert(!os_run_arm(&r,&io)&&!os_run_confirm_reference(&r,0));closed(&r,&m);
    }
    r.software_hold=false;
    tick(&r,&io,101,true);assert(!os_run_arm(&r,&io));
    for(unsigned i=102;i<=200;i++)tick(&r,&io,i,true);
    assert(os_run_arm(&r,&io));
    /* Brief shallow dips blank PWM, without a latch or invalid phase. */
    for(unsigned i=0;i<2;i++){
        os_run_adc(&r,&io,true,true,0,true,744,2048,2048);
        assert(r.gate.enabled&&!r.adc_good&&!r.drive.pending_fault);
        for(unsigned j=2;j<6;j++)assert(m.v[j]==1200u);
    }
    tick(&r,&io,201,true);assert(r.gate.enabled&&r.adc_good&&!r.drive.control.faults);
    for(unsigned i=0;i<3;i++)os_run_adc(&r,&io,true,true,0,true,729,2048,2048);
    closed(&r,&m);tick(&r,&io,202,true);assert(r.drive.control.faults==OS_F_ELECTRICAL);
    /* A series of isolated threshold crossings must not latch. Every low
     * sample still commands inactive compares, never a clamped drive scale. */
    start(&r,&io,0);
    for(unsigned i=0;i<100;i++){
        os_run_adc(&r,&io,true,true,0,true,744,2048,2048);
        assert(r.gate.enabled&&!r.adc_good&&!r.drive.pending_fault);
        for(unsigned j=2;j<6;j++)assert(m.v[j]==1200u);
        os_run_adc(&r,&io,true,true,0,true,745,2048,2048);
        assert(r.gate.enabled&&r.adc_good&&!r.drive.pending_fault);
    }
    /* Deep supply loss, rail or overcurrent never use the transient grace. */
    for(unsigned kind=0;kind<4;kind++){
        start(&r,&io,0);
        os_run_adc(&r,&io,true,true,0,kind!=3,kind==0?728:744,kind==1?4095:kind==2?1400:2048,2048);
        assert(r.drive.pending_fault==OS_F_ELECTRICAL);closed(&r,&m);
    }
    /* Missing motor supply cannot excuse rails, excessive current or DMA errors. */
    for(unsigned kind=0;kind<3;kind++){
        assert(os_run_init(&r,&io,&cfg,&offsets));r.software_hold=true;
        os_run_adc(&r,&io,false,true,0,kind!=2,0,kind==0?4095:kind==1?1400:2048,2048);
        assert(r.drive.pending_fault==OS_F_ELECTRICAL&&!r.adc_good);closed(&r,&m);
        os_run_tick(&r,&io,1,0,true,0,false,false,false);
        assert(r.drive.control.faults==OS_F_ELECTRICAL&&!os_run_arm(&r,&io));
    }
    /* A lost relative coordinate while inhibited is not sensor failure.
     * The raw/calibrated angle is healthy; no confirmed position is in use. */
    assert(os_run_init(&r,&io,&cfg,&offsets));r.software_hold=true;
    r.drive.control.position_lost=true;
    for(unsigned i=1;i<=100;i++)tick(&r,&io,i,false);
    os_run_adc(&r,&io,false,true,10000,true,2000,2048,2048);
    os_run_tick(&r,&io,101,10000,true,0,false,false,false);
    assert(!r.drive.control.faults&&r.drive.control.position_lost&&r.drive.phase_valid);
    assert(!os_run_confirm_reference(&r,0)&&!os_run_arm(&r,&io));closed(&r,&m);
    for(unsigned i=102;i<=201;i++){
        os_run_adc(&r,&io,false,true,10000,true,2000,2048,2048);
        os_run_tick(&r,&io,i,10000,true,0,false,false,false);
    }
    assert(os_run_confirm_reference(&r,0));
    os_run_adc(&r,&io,false,true,20000,true,2000,2048,2048);
    os_run_tick(&r,&io,202,20000,true,0,false,false,false);
    assert(r.drive.control.faults==OS_F_ENCODER&&!r.reference_confirmed);closed(&r,&m);
    /* Factory OPEN can command a relative field without a LUT; no fake
     * calibrated position or reference, no limits or position policy bypass. */
    for(unsigned kind=0;kind<6;kind++){
        assert(os_run_init(&r,&io,&cfg,&offsets));
        r.drive.control.mode=kind==1?OS_STEP_DIR:kind==2?OS_POSITION:OS_OPEN_LOOP;
        r.drive.control.calibration_wait=true;
        if(kind==3)r.drive.control.limits.enabled=true;
        if(kind==4)r.drive.control.cfg.policy=OS_PROTECT;
        if(kind==5)r.drive.control.hal_validated=false;
        for(unsigned i=1;i<=100;i++){
            os_run_adc(&r,&io,true,false,0,true,1321,2048,2048);
            os_run_tick(&r,&io,i,0,false,42,true,false,false);
        }
        assert(!r.drive.control.faults&&!r.drive.phase_valid&&r.drive.control.position_lost);
        assert(os_run_arm(&r,&io)==(kind==0));
        if(kind){closed(&r,&m);continue;}
        os_run_adc(&r,&io,true,false,0,true,1321,2048,2048);
        assert(r.gate.enabled&&m.v[2]<1200u);
        for(unsigned i=101;i<=300;i++){
            os_run_tick(&r,&io,i,0,false,(uint16_t)(42+(i-100)*16),true,false,false);
            os_run_adc(&r,&io,true,false,0,true,1321,2048,2048);
            assert(r.gate.enabled&&!r.drive.control.faults&&!r.drive.pending_fault&&!r.drive.control.latest.reference_valid);
        }
        assert(r.drive.pulse_target==65536&&r.drive.control.position_lost&&!r.drive.phase_valid);
        r.drive.control.calibration_wait=false; /* actual raw sensor failure */
        os_run_adc(&r,&io,true,false,0,true,1321,2048,2048);closed(&r,&m);
        os_run_tick(&r,&io,301,0,false,3242,true,false,false);
        assert(r.drive.control.faults==OS_F_ENCODER);
    }
    /* Missing current completion is not an encoder communication error. */
    assert(os_run_init(&r,&io,&cfg,&offsets));
    adc(&r,&io,false);os_run_tick(&r,&io,1,0,true,0,false,false,false);
    r.tick_seen=false;
    os_run_tick(&r,&io,2,0,true,0,false,false,false);
    assert(!r.adc_good&&r.drive.phase_valid&&!r.drive.control.faults);
    assert(!os_run_arm(&r,&io));closed(&r,&m);
    start(&r,&io,0);
    os_run_tick(&r,&io,100,0,true,0,true,false,false);
    assert(r.drive.control.faults==OS_F_TIMING);closed(&r,&m);
    puts("scheduler tests passed");return 0;
}
