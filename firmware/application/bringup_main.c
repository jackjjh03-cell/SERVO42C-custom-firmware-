/* Shared acquisition and motor-runtime application. Motor runtime is a
 * separate, unvalidated bench build. Identity and factory metadata are read only. */
#include "board.h"
#include "bringup.h"
#include "encoder.h"
#include "phase.h"
#include "feedback_dma.h"
#include "hc32_inhibit.h"
#include "uart_transport.h"
#include "settings_session.h"
#include "settings_flash.h"
#include "run_protocol.h"
#include "timing.h"
#include "calibration_check.h"
#include "trace.h"
#include "oled.h"
#include "calibration_sweep.h"
#include "calibration_upload.h"
#ifndef OS_MOTOR_RUNTIME
#define OS_MOTOR_RUNTIME 0
#endif
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
static os_board_io io;
static os_uart uart;
static os_run run;
static os_settings_session session;
static os_flash flash;
static os_settings_io store;
static volatile os_adc_words dma_words;
static volatile os_adc_words sample;
static volatile uint32_t adc_samples,adc_errors,ticks;
static volatile bool adc_valid,board_ready;
static os_bench bench;
#if !OS_MOTOR_RUNTIME
static volatile os_adc_stats adc_stats;
static volatile os_bench_event bench_event;
static os_adc_capture adc_history;
static uint32_t capture_regs[22];
static const uint32_t capture_addresses[]={
    0x40002400u,0x40002404u,0x40002408u,0x4000244cu,0x400024b0u,0x400024b4u,
    0x400024bcu,0x400024c8u,0x40021000u,0x40021010u,0x40021014u,
    0x40021018u,0x4002101cu,0x40002000u,0x40002020u,0x40000c0cu,0x40000d0cu,
    0x40000c20u,0x40000c04u,0x40000d04u,0x40000c30u,0x40000d30u};
static void capture_configuration(void){
    for(unsigned i=0;i<22u;i++)capture_regs[i]=REG(capture_addresses[i]);
}
static void capture_adc(unsigned status,uint32_t start,uint32_t s,uint32_t b,uint32_t a){
    if(adc_history.frozen)return;
    os_adc_record r={ticks,start,REG(0x40021014u),0,0,0,
        REG(0x40002490u),REG(0x40002494u),REG(0x40002498u),
        (REG(0x40000c3cu)&65535u)|(REG(0x40000c40u)<<16),
        (REG(0x40000d3cu)&65535u)|(REG(0x40000d40u)<<16)};
    /* Preserve status observed at IRQ entry, not a later status transition. */
    r.dma_control=(r.dma_control&~0x70000u)|(status<<16);
    if(status==5u){r.scale=s;r.slot1=b;r.slot2=a;}
    os_adc_capture_add(&adc_history,&r);
    if(adc_history.frozen)capture_configuration();
}
/* One-second passive full-rate startup benchmark; never opens the gate. */
static uint32_t fast_reads,fast_encoder_ok,fast_math_ok,fast_backlogs,fast_checksum;
static uint16_t fast_previous;
static os_timing_stat fast_timing;
static bool fast_window(void){return ticks>=100u&&ticks<1100u&&fast_reads<50000u;}
#endif
static os_calibration_check calibration;
/* Read-only acquisition registers, for diagnosis without opening the power stage. */
static size_t acquisition_reply(const uint8_t *in,size_t n,uint8_t *out){
    static const uint32_t addr[]={0x40000c00u,0x40000c0cu,0x40000c20u,0x40002408u,0x400024bcu,0x400024b0u,0x40021000u,0x40021010u,0x40021014u};
    if(!os_frame_valid(in,n))return 0;
    out[6]=OS_OK;if(in[5]){out[6]=OS_BAD_LENGTH;return os_frame_reply(in,out,1);}
    for(unsigned i=0;i<sizeof addr/sizeof addr[0];i++)os_wire_put32(out+7+4*i,REG(addr[i]));
    return os_frame_reply(in,out,37);
}
/* Fixed-size read-only records share the framing/admission path. */
static __attribute__((noinline)) size_t snapshot_reply(const uint8_t *in,size_t n,uint8_t *out,const void *data,uint8_t bytes){
    if(!os_frame_valid(in,n))return 0;
    if(in[5]){out[6]=OS_BAD_LENGTH;return os_frame_reply(in,out,1);}
    out[6]=OS_OK;os_wire_copy(out+7,data,bytes);return os_frame_reply(in,out,(uint8_t)(bytes+1u));
}
static size_t calibration_reply(const uint8_t *in,size_t n,uint8_t *out){
    _Static_assert(offsetof(os_calibration_check,flags)==12,"calibration wire layout");
    return snapshot_reply(in,n,out,&calibration,13u);
}
static uint32_t fast_budget;
static uint8_t timing_shift;
static uint32_t timing_start(void){return REG(0x40000e08u);}
static bool input_enabled(void){return os_effective_enable(&run,os_enable_permission(session.enable_high,(REG(0x40020d44u)&128u)!=0u));}
static void publish_encoder(uint16_t raw,os_encoder_result er){
    uint16_t angle=0;
    bench.flags=(uint8_t)(bench.flags&~3u);bench.encoder_status=(uint8_t)er;
    if(er==OS_ENC_OK){bench.raw_angle=raw;bench.flags|=2u;
        if(calibration.flags==(OS_CAL_MARKERS|OS_CAL_WINDING)&&os_hc32_calibrated_angle(raw,&angle)){bench.cal_angle=angle;bench.flags|=1u;}
    }else if(bench.encoder_errors!=UINT32_MAX)bench.encoder_errors++;
    run.drive.control.calibration_wait=er==OS_ENC_OK&&calibration.flags!=(OS_CAL_MARKERS|OS_CAL_WINDING);
}
static void read_encoder(void){uint16_t raw=0;os_encoder_result er=os_hc32_encoder_read(&raw);publish_encoder(raw,er);}
#if OS_MOTOR_RUNTIME
static uint32_t position_adc;
static uint8_t current_backlog;
/* Latched first failure, not a later idle sample. Cleared only on reset or
 * a newly accepted arm/sweep. Captured after the power stage is inhibited. */
static uint32_t failure[11];
static uint32_t failure_electrical[8];
static os_trace trace;
static os_cal_sweep sweep;
static os_lut_upload upload;
static os_timing_stat timing[3]; /* current, position, foreground commands */
static bool timing_end(unsigned index,uint32_t start){
    return os_timing_record_limit(&timing[index],index?REG(0xe000e014u)+1u:fast_budget,
                                  start,timing_start(),timing_shift);
}
static size_t timing_reply(const uint8_t *in,size_t n,uint8_t *out){
    _Static_assert(sizeof(os_timing_stat)==8 && offsetof(os_timing_stat,overruns)==4,"timing wire layout");
    return snapshot_reply(in,n,out,timing,24u);
}
static void service_enable_edge(void){
    if(os_board_enable_irq_take(&io)&&session.enable_high!=OS_EN_HOLD){
        os_trace_invalidate(&trace);
        os_run_enable_edge(&run,&io,input_enabled());
        if(sweep.flags&OS_CAL_ACTIVE)run.drive.inhibit_requested=true;
    }
}
void enable_irq(void){service_enable_edge();}
/* MOTOR gives ADC/EN and the serialized normal position owner priority 0.
 * UART is priority 1, matching the factory ordering relative to current IRQ.
 * During a calibration SPI transaction SysTick is priority 2; its shared
 * state publication is locked. BRINGUP retains its passive timing fixture. */
static void sweep_irq_priority(bool active){REG(0xe000ed20u)=(REG(0xe000ed20u)&0x00ffffffu)|(active?0x80000000u:0u);}
static void capture_failure(uint32_t reason,uint32_t dma_status){
    if(failure[0])return;
    failure[0]=reason;failure[1]=ticks;failure[2]=run.drive.pending_fault;
    failure[3]=dma_status;failure[4]=sample.scale;failure[5]=sample.slot1;failure[6]=sample.slot2;
    failure[7]=bench.raw_angle;failure[8]=((uint32_t)sweep.index<<16)|sweep.wait;
    failure[9]=run.adc_count-position_adc;failure[10]=timing[0].peak;
    /* Direct ADC registers at capture, not guaranteed same conversion as DMA. */
    failure_electrical[0]=REG(0x40002490u);failure_electrical[1]=REG(0x40002494u);failure_electrical[2]=REG(0x40002498u);
    os_pwm_compare saved=run.gate.last_before_close;
    if(reason==13u||reason==14u||reason==16u||(!saved.a0&&!saved.a1&&!saved.b0&&!saved.b1))
        saved=(os_pwm_compare){(uint16_t)REG(0x40000c3cu),(uint16_t)REG(0x40000c40u),(uint16_t)REG(0x40000d3cu),(uint16_t)REG(0x40000d40u)};
    failure_electrical[3]=saved.a0;failure_electrical[4]=saved.a1;
    failure_electrical[5]=saved.b0;failure_electrical[6]=saved.b1;
    failure_electrical[7]=REG(0x400024b0u);
}
static size_t failure_reply(const uint8_t *in,size_t n,uint8_t *out){
    return snapshot_reply(in,n,out,failure,44u);
}
static size_t electrical_reply(const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n))return 0;
    out[6]=OS_OK;if(in[5]){out[6]=OS_BAD_LENGTH;return os_frame_reply(in,out,1);}
    if(failure[0])os_wire_copy(out+7,failure_electrical,32u);
    else for(unsigned i=0;i<32u;i++)out[7u+i]=0;
    return os_frame_reply(in,out,33);
}
static void timing_trip(uint32_t reason){
    os_gate_close(&run.gate,&io);run.drive.pending_fault|=OS_F_TIMING;
    capture_failure(reason,(REG(0x40021014u)>>16)&7u);
}
#endif
static uint32_t lock(void){uint32_t m;__asm volatile("mrs %0, primask\ncpsid i":"=r"(m)::"memory");return m;}
static void unlock(uint32_t m){__asm volatile("msr primask, %0"::"r"(m):"memory");}
static void count(volatile uint32_t *p){if(*p!=UINT32_MAX)++*p;}
static void irq_enable(unsigned n,unsigned priority){
    uint32_t shift=(n&3u)*8u,a=0xe000e400u+(n&~3u);
    REG(0xe000e280u)=1u<<n;REG(a)=(REG(a)&~(255u<<shift))|((priority&3u)<<(shift+6));REG(0xe000e100u)=1u<<n;
}
/* Factory trim lookup and PLL configuration, not a measured frequency. */
static uint32_t clock_hz(void){
    static const uint32_t hz[]={24000000u,22120000u,16000000u,8000000u};
    uint32_t sys=REG(0x40002000u),pll=REG(0x4000203cu),trim=REG(0x4000200cu)&2047u;
    if(((sys>>5)&7u)!=4u||(pll&3u)!=3u)return 0;
    for(unsigned i=0;i<4;i++)if(trim==*(volatile uint16_t *)(uintptr_t)(0x00100c00u+2u*i)){
        uint32_t f=hz[i]*((pll>>5)&15u);return f>>((sys>>8)&7u);
    }
    return 0;
}
void current_irq(void){
    uint32_t start=timing_start();
    /* An NVIC request can remain pending after a completion was cleared.
     * STAT=0 means no new DMA completion, not an electrical failure.
     * Real DMA errors still fail feedback; missing samples trip freshness. */
    unsigned status=(REG(0x40021014u)>>16)&7u;
    if(!status)return;
#if OS_MOTOR_RUNTIME
    bool gate_before=run.gate.enabled;
    bool fast=gate_before||(sweep.flags&OS_CAL_ACTIVE);
#else
    bool fast=fast_window();
    if(!fast)os_feedback_dma_pause(&io);
#endif
    /* Read the completed DMA words before acknowledging completion. */
    if(status==5u){
        __asm volatile("dmb":::"memory");
        uint32_t s=dma_words.scale,a=dma_words.slot2,b=dma_words.slot1;
#if !OS_MOTOR_RUNTIME
        os_bench_event_add(&bench_event,ticks,status,s,b,a,adc_samples);
        capture_adc(status,start,s,b,a);
#endif
        if(s<=4095u&&a<=4095u&&b<=4095u){
            sample=(os_adc_words){s,b,a};adc_valid=true;count(&adc_samples);
#if !OS_MOTOR_RUNTIME
            os_adc_stats_add(&adc_stats,(uint16_t)s,(uint16_t)b,(uint16_t)a);
#endif
        }
        else{adc_valid=false;count(&adc_errors);}
    }else{
        adc_valid=false;count(&adc_errors);
#if !OS_MOTOR_RUNTIME
        os_bench_event_add(&bench_event,ticks,status,0,0,0,adc_samples);
        capture_adc(status,start,0,0,0);
#endif
    }
    /* If status changed while the three DMA words were being copied, the
     * snapshot is not admissible. Do not regulate from a disputed sample. */
    if(!os_feedback_dma_complete(&io)&&adc_valid){adc_valid=false;count(&adc_errors);}
#if OS_MOTOR_RUNTIME
    service_enable_edge();
    /* Validate measured current and supply before any SPI wait. Reuse that
     * exact feedback for commutation; do not read or regulate a bad sample. */
    if(sweep.flags&OS_CAL_ACTIVE)os_cal_adc(&sweep,&run,&io,input_enabled(),(bench.flags&2u)!=0u,adc_valid,(uint16_t)sample.scale,(uint16_t)sample.slot2,(uint16_t)sample.slot1);
    else{
        os_pair fb;
        if(os_run_feedback(&run,&io,input_enabled(),adc_valid,(uint16_t)sample.scale,(uint16_t)sample.slot2,(uint16_t)sample.slot1,&fb)){
            if(run.gate.enabled&&run.drive.control.mode!=OS_OPEN_LOOP){read_encoder();service_enable_edge();os_run_enable(&run,&io,input_enabled());}
            os_run_commutate(&run,&io,(bench.flags&1u)!=0u,bench.cal_angle,(uint16_t)sample.scale,fb);
        }
    }
    /* A single pending sample may be due to foreground/position latency.
     * Process it immediately; repeated backlog means no sustainable margin.
     * Genuine DMA error states are handled by the next IRQ, not mislabelled
     * as timing. Full-rate protection is maintained throughout. */
    bool late=fast&&timing_end(0,start);
    if(run.drive.pending_fault&OS_F_ELECTRICAL){
        /* Preserve the triggering sample; do not mistake a later normal
         * idle reading for the cause of the original electrical fault. */
        uint32_t reason=status!=5u?1u:!adc_valid?2u:
            (!sample.slot1||!sample.slot2||sample.slot1==4095u||sample.slot2==4095u)?(gate_before?12u:16u):
            sample.scale<745u?3u:gate_before?15u:fast?14u:13u;
        capture_failure(reason,status);
    }else if(run.drive.pending_fault&OS_F_ENCODER)capture_failure(5u,status);
    if(run.gate.enabled||(sweep.flags&OS_CAL_ACTIVE)){
        if(((REG(0x40021014u)>>16)&7u)==5u){if(current_backlog<3u)current_backlog++;}
        else current_backlog=0;
        if(late||current_backlog>=3u){timing_trip(late?6u:7u);os_cal_stop(&sweep,&run,&io,false);}
    }else current_backlog=0;
    if(trace.running&&(!run.gate.enabled||run.drive.pending_fault))trace.unqualified=true;
#else
    if(fast){
        ++fast_reads;
        read_encoder();
        if(bench.flags&2u){
            ++fast_encoder_ok;
            /* Missing LUT is expected on erased units. Raw angle scaled to
             * 16 bits is ONLY a timing workload, never motor authorization. */
            uint16_t angle=(bench.flags&1u)?bench.cal_angle:(uint16_t)(bench.raw_angle<<2);
            uint16_t phase=os_electrical_phase(angle,fast_previous,fast_encoder_ok>1u,100,run.drive.cfg.geometry);
            fast_previous=angle;
            os_pair fb;os_pwm_compare pwm;
            if(os_drive_feedback(&run.drive,adc_valid,(uint16_t)sample.scale,(uint16_t)sample.slot2,(uint16_t)sample.slot1,&fb)&&
               os_current_phase_step(fb,(os_pair){0,100},phase,
                   run.drive.cfg.current_gain_q11,(uint16_t)sample.scale,run.drive.cfg.compare_limit,&pwm)){
                ++fast_math_ok;
                /* Consume calculated values without writing any PWM register. */
                fast_checksum+=(uint32_t)pwm.a0+pwm.a1+pwm.b0+pwm.b1;
            }
        }
        if(((REG(0x40021014u)>>16)&7u)!=0u)++fast_backlogs;
        (void)os_timing_record_limit(&fast_timing,fast_budget,start,timing_start(),timing_shift);
    }
    if(!fast){os_feedback_dma_pause(&io);REG(0xe000e280u)=1u<<4;}
#endif
}
void systick_irq(void){
    ticks++;
#if !OS_MOTOR_RUNTIME
    /* Single interrupt-owned 1 kHz acquisition/position snapshot. OLED and
     * serial foreground transfers cannot skip encoder ticks. DMA IRQ and
     * SysTick share priority: sample is stable until this handler returns. */
    if(!run.drive.configured)return;
    static uint32_t last_adc,last_error;
    bool fresh=adc_samples!=last_adc&&adc_errors==last_error&&adc_valid;
    bool failed=adc_errors!=last_error;
    last_adc=adc_samples;last_error=adc_errors;
    bench.ms=ticks;bench.adc_samples=adc_samples;bench.adc_errors=adc_errors;
    bench.uart_dropped=uart.dropped;bench.scale=(uint16_t)sample.scale;
    bench.slot1=(uint16_t)sample.slot1;bench.slot2=(uint16_t)sample.slot2;
    bench.flags=(uint8_t)((bench.flags&3u)|(fresh?8u:0u));
    if(!fast_window())read_encoder();
    bench.pulse=(uint16_t)REG(0x40003000u);
    if(REG(0x40020d44u)&128u)bench.flags|=4u;
    bool en=input_enabled();
    if(fresh||failed)os_run_adc(&run,&io,en,(bench.flags&1u)!=0u,bench.cal_angle,!failed&&adc_valid,bench.scale,bench.slot2,bench.slot1);
    os_run_tick(&run,&io,ticks,bench.cal_angle,(bench.flags&1u)!=0u,bench.pulse,en,false,false);
    /* A missing conversion or a pending next tick indicates a lost
     * acquisition window; never silently clear the diagnostic counter. */
    if(!fresh||(REG(0xe000ed04u)&(1u<<26)))count(&bench.missed_ticks);
    os_hc32_indicator((bench.flags&11u)!=11u);
    os_feedback_dma_rearm(&io);
#else
    if(!run.drive.configured)return;
    /* Sweep SPI reads do not contend with ADC: the fast loop uses the
     * commanded electrical phase, not the encoder bus. ADC can stop the
     * sweep while SPI is in progress; never commit a stale active decision. */
    uint32_t start=timing_start();
    bool separate=(REG(0xe000ed20u)&0x80000000u)!=0u;
    uint32_t m=0;
    if(separate){
        uint16_t raw=0;os_encoder_result er=os_hc32_encoder_read(&raw);
        m=lock();publish_encoder(raw,er);
    }
    service_enable_edge();
    uint32_t completed=run.adc_count-position_adc;position_adc=run.adc_count;
    bool fresh=completed!=0u;
    if(sweep.flags&OS_CAL_ACTIVE){
        fresh=os_cal_window_fresh(&sweep,completed);
    }
    /* A calibration sweep commands a known electrical phase and checks
     * raw motion on this tick; only normal energized commutation needs
     * a full-rate SPI angle. Idle and sweep reads stay at 1 kHz. */
    if(!separate&&(!run.gate.enabled||run.drive.control.mode==OS_OPEN_LOOP||(sweep.flags&OS_CAL_ACTIVE)))read_encoder();
    bench.ms=ticks;bench.adc_samples=adc_samples;bench.adc_errors=adc_errors;
    bench.scale=(uint16_t)sample.scale;bench.slot1=(uint16_t)sample.slot1;bench.slot2=(uint16_t)sample.slot2;
    bench.pulse=(uint16_t)REG(0x40003000u);bench.uart_dropped=uart.dropped;
    bench.flags=(uint8_t)((bench.flags&3u)|((REG(0x40020d44u)&128u)?4u:0u)|(fresh&&adc_valid?8u:0u));
    if(sweep.flags&OS_CAL_ACTIVE){
        os_cal_tick(&sweep,&run,&io,ticks,fresh,(bench.flags&2u)!=0u,bench.raw_angle);
        if(run.drive.pending_fault)capture_failure(fresh?9u:8u,(REG(0x40021014u)>>16)&7u);
    }
    else {
        /* ADC freshness is checked independently by os_run_tick. */
        os_run_tick(&run,&io,ticks,bench.cal_angle,(bench.flags&1u)!=0u,bench.pulse,input_enabled(),false,false);
        (void)os_run_boot_hold(&run,&io);
    }
    bench.missed_ticks=run.missed_ticks;
    bool recording=trace.running;
    if(!run.gate.enabled||run.drive.pending_fault)os_trace_invalidate(&trace);
    os_trace_tick(&trace,&run.drive.control,ticks);
    os_hc32_indicator(run.drive.control.state==OS_FAULT);
    if((timing_end(1,start)||(REG(0xe000ed04u)&(1u<<26)))&&(run.gate.enabled||(sweep.flags&OS_CAL_ACTIVE))){
        timing_trip(10u);os_cal_stop(&sweep,&run,&io,false);
        if(recording)trace.unqualified=true;
    }
    if(separate){if(!(sweep.flags&OS_CAL_ACTIVE))sweep_irq_priority(false);unlock(m);}
#endif
}
void uart_irq(void){os_uart_irq(&uart,&io,ticks);}
void os_target_panic(void){
    __asm volatile("cpsid i":::"memory");
    if(board_ready){os_hc32_inhibit();os_hc32_indicator(true);}
    for(;;)__asm volatile("wfi");
}
/* Runs only with output disabled. Pause IRQs and
 * DMA during flash activity; the session invalidates the mechanical reference. */
#if OS_MOTOR_RUNTIME
/* Foreground-only: plan with native ADC and EN interrupts running.
 * The motion configuration is foreground-owned; only ISR state may change.
 * Return with the caller's lock held. Recheck the live state before publishing. */
static __attribute__((noinline)) bool move_request(int32_t end,uint32_t saved){
    os_controller *c=&run.drive.control;
    if(!run.gate.enabled||c->mode!=OS_POSITION||c->moving)return false;
    os_motion plan;int32_t origin=c->command;
    unlock(saved);
    bool ok=os_motion_plan(&plan,origin,end,&c->motion_cfg);
    (void)lock();service_enable_edge();
    if(!ok||!input_enabled()||!run.enable||!run.gate.enabled||!run.adc_good||run.drive.pending_fault||c->command!=origin||!os_move_ready(c,end))return false;
    c->motion=plan;c->moving=plan.total_ms!=0;return true;
}
static size_t storage_request(const uint8_t *in,size_t n,uint8_t *out){
    bool lut=false;
#if OS_MOTOR_RUNTIME
    lut=in[4]>=OS_LUT_BEGIN&&in[4]<=OS_LUT_FINISH;
#endif
    if(!os_frame_valid(in,n))return 0;
    if(!lut&&(in[4]!=OS_SAVE_SETTINGS||n!=8u)){
        uint8_t geometry=run.drive.cfg.geometry;
        size_t len=os_storage_dispatch(&session,&run,&store,false,in,n,out);
        if(len&&in[4]==OS_SET_DRIVE&&out[6]==OS_OK&&geometry!=run.drive.cfg.geometry){
            calibration=(os_calibration_check){0};
            bench.flags&=(uint8_t)~1u;
            run.drive.phase_valid=false;
        }
        return len;
    }
    uint32_t m=lock();
    bool en=input_enabled();
    bool allowed=!en&&!run.enable&&!run.teaching&&!run.gate.enabled&&!run.drive.pending_fault&&!uart.tx_len;
    if(lut)allowed=allowed&&run.drive.control.state!=OS_ACTIVE&&!(run.drive.control.faults&~(uint32_t)(OS_F_ENCODER|OS_F_REFERENCE));
    else allowed=allowed&&os_setup_allowed(&run.drive.control);
    flash.stage=0;flash.address=0;flash.expected=0;flash.actual=0;flash.ifr=0;flash.slock=0;
    if(!allowed){flash.stage=9;flash.actual=(en?1u:0u)|(run.enable?2u:0u)|(run.teaching?4u:0u)|(run.gate.enabled?8u:0u)|(run.drive.pending_fault?16u:0u)|(uart.tx_len?32u:0u)|(!os_setup_allowed(&run.drive.control)?64u:0u);unlock(m);out[6]=OS_REJECTED;return os_frame_reply(in,out,1);}

    os_gate_close(&run.gate,&io);os_run_acquisition_reset(&run);flash.write_permitted=true;
    #if OS_MOTOR_RUNTIME
    trace.running=false;
    #endif
    REG(0xe000e010u)=0;REG(0xe000e180u)=1u<<4;
    os_feedback_dma_stop(&io);
    size_t len;
    if(!os_flash_prepare_timing(&flash,bench.core_hz)){
        out[6]=OS_REJECTED;len=os_frame_reply(in,out,1);
    }else
#if OS_MOTOR_RUNTIME
    if(lut){
        len=os_lut_dispatch(&upload,&session,&flash,&store,&calibration,(const uint16_t *)(uintptr_t)0x8000u,true,in,n,out);
    }else
#endif
    len=os_storage_dispatch(&session,&run,&store,true,in,n,out);
    if(out[6]!=OS_OK&&!flash.stage)flash.stage=10;
    flash.write_permitted=false;
    if(!os_flash_idle(&flash))os_target_panic();
    adc_valid=false;REG(0xe000e280u)=1u<<4;
    os_feedback_dma_start(&io,(uint32_t)(uintptr_t)&dma_words);irq_enable(4,OS_MOTOR_RUNTIME?0u:1u);
    REG(0xe000ed04u)=1u<<25;REG(0xe000e018u)=0;REG(0xe000e010u)=7u;
    unlock(m);return len;
}
#endif
#if !OS_MOTOR_RUNTIME
/* Keep the diagnostic dispatcher separate from the large entry function.
 * This also avoids a Cortex-M0+ Thumb backend constant-island size failure. */
__attribute__((noinline)) static size_t diagnostic_request(os_board_result status,const uint8_t *in,size_t n,uint8_t *out){
    size_t len;uint32_t m;
            /* Acquisition image is read-only, even over a raw serial client. */
            len=0;
            if(os_frame_valid(in,n)){
                if(in[4]==OS_ADC_HISTORY||in[4]==OS_ADC_HISTORY_READ){
                    if(status==OS_BOARD_OK){
                        if(in[4]==OS_ADC_HISTORY&&!in[5]&&!adc_history.frozen)capture_configuration();
                        return os_adc_capture_reply(&adc_history,in,n,out);
                    }
                    out[6]=OS_UNSUPPORTED;return os_frame_reply(in,out,1);
                }
                if(in[5]){out[6]=OS_BAD_LENGTH;len=os_frame_reply(in,out,1);}
                else switch(in[4]){
                case OS_ADC_CAPTURE_REGS0: case OS_ADC_CAPTURE_REGS1:
                    if(status==OS_BOARD_OK&&adc_history.frozen)
                        len=snapshot_reply(in,n,out,capture_regs+(in[4]==OS_ADC_CAPTURE_REGS1?11:0),44u);
                    break;
                case OS_HELLO:
                    out[6]=OS_OK;out[7]=0;out[8]=1;out[9]=32;out[10]=1;
                    len=os_frame_reply(in,out,5);break;
                case OS_GET_BENCH: case OS_STATUS:
                    len=os_bench_dispatch(&run.drive.control,&bench,in,n,out);break;
                case 50u:
                    if(status==OS_BOARD_OK)len=acquisition_reply(in,n,out);
                    break;
                case OS_GET_ADC_STATS: {
                    m=lock();os_adc_stats snapshot=adc_stats;unlock(m);
                    len=os_adc_stats_reply(&snapshot,in,n,out);break;
                }
                case OS_GET_FAST_BENCH: {
                    out[6]=OS_OK;
                    const uint32_t values[]={ticks>=1100u?1000u:ticks>100u?ticks-100u:0u,
                        fast_budget,fast_reads,fast_encoder_ok,fast_math_ok,fast_timing.peak,
                        fast_timing.overruns,fast_backlogs,fast_checksum};
                    for(unsigned i=0;i<sizeof values/sizeof values[0];i++)os_wire_put32(out+7u+i*4u,values[i]);
                    len=os_frame_reply(in,out,37);break;
                }
                case OS_GET_BENCH_EVENT: {
                    m=lock();os_bench_event snapshot=bench_event;unlock(m);
                    len=os_bench_event_reply(&snapshot,in,n,out);break;
                }
                case OS_GET_INHIBIT_REGS: {
                    /* Fixed, read-only register list; no arbitrary memory access. */
                    static const uint32_t regs[]={0x40000c30u,0x40000d30u,
                        0x40000c3cu,0x40000c40u,0x40000d3cu,0x40000d40u,
                        0x4000244cu,0x40021018u};
                    if(status==OS_BOARD_OK){
                        m=lock();out[6]=OS_OK;
                        for(unsigned i=0;i<sizeof regs/sizeof regs[0];i++)
                            os_wire_put32(out+7+4u*i,REG(regs[i]));
                        unlock(m);len=os_frame_reply(in,out,33);
                    }
                    break;
                }
                case 35u:
                    len=calibration_reply(in,n,out);break;
                case OS_GET_STORAGE: case OS_GET_DRIVE:
                    if(status==OS_BOARD_OK)len=os_storage_dispatch(&session,&run,&store,false,in,n,out);
                    break;
                case OS_GET_RUN: case OS_GET_CONFIG: case OS_GET_PID: case OS_GET_MOTION:
                case OS_GET_CONTROL: case OS_GET_LIMITS: case OS_GET_LIVE_PID: case OS_GET_RATE: case OS_GET_TORQUE:
                    if(status==OS_BOARD_OK)len=os_run_dispatch(&run,&io,in,n,out);
                    break;
                case OS_DISABLE:
                    os_run_disable(&run,&io);out[6]=OS_OK;len=os_frame_reply(in,out,1);break;
                default:break;
                }
                if(!len){out[6]=OS_UNSUPPORTED;len=os_frame_reply(in,out,1);}
            }
    return len;
}
#endif
void os_target_main(void){
    io=os_hc32_board_io();os_init(&run.drive.control);
    os_offsets offsets;os_board_result status=os_board_prepare(&io,&offsets);
    bench.board_status=(uint8_t)status;
    if(status==OS_BOARD_CLOCK)os_target_panic();
    board_ready=true;os_hc32_inhibit();
    uint32_t hz=clock_hz();bench.core_hz=hz;
    if(hz<1000000u||hz>48000000u)os_target_panic();
    timing_shift=(uint8_t)((REG(0x40002000u)>>11)&3u);
    uint32_t peripheral_hz=hz>>timing_shift;
    if(!os_uart_init(&uart,&io,peripheral_hz,115200u))os_target_panic();
    fast_budget=hz/20000u;
    bool oled=os_oled_init(&io,peripheral_hz);
    os_oled_buttons buttons={0};unsigned page=0;uint32_t display_tick=0,button_tick=0;
#if OS_MOTOR_RUNTIME
    os_oled_view view={0};
#else
    os_bench display_bench={0};uint32_t display_faults=0;
#endif
    if(status==OS_BOARD_OK){
        bench.offset1=offsets.slot1;bench.offset2=offsets.slot2;
        flash=os_hc32_settings_flash();store=os_flash_settings_io(&flash);
        const os_controller *c=&run.drive.control;
        const os_settings fallback={c->cfg,c->pid_cfg,c->motion_cfg,c->limits,{16,1000,1200,286,300,25,false,600},0,0,0,OS_STEP_DIR};
        if(!os_settings_boot(&session,&run,&io,&store,&fallback,&offsets,OS_MOTOR_RUNTIME!=0))os_target_panic();
        calibration=os_hc32_check_calibration(session.calibration_state,session.calibration_crc);
        os_board_step_init(&io,false);REG(0x40003050u)|=1u; /* counter only */
        if(OS_MOTOR_RUNTIME){os_board_enable_irq_init(&io);irq_enable(1,0);}
        irq_enable(4,OS_MOTOR_RUNTIME?0u:1u);os_feedback_dma_start(&io,(uint32_t)(uintptr_t)&dma_words);
    }
    irq_enable(6,OS_MOTOR_RUNTIME?1u:0u);REG(0xe000ed20u)=(REG(0xe000ed20u)&0x00ffffffu)|(OS_MOTOR_RUNTIME?0u:0x40000000u);
    REG(0xe000e014u)=hz/1000u-1u;REG(0xe000e018u)=0;REG(0xe000e010u)=7u;
    __asm volatile("cpsie i":::"memory");
    uint8_t in[OS_FRAME_MAX],out[OS_FRAME_MAX];
    for(;;){
        uint32_t m;
        m=lock();size_t n=os_uart_take(&uart,in);unlock(m);
        if(n){size_t len;
#if OS_MOTOR_RUNTIME
            /* The request is private to foreground. Never checksum it with
             * DMA and motor IRQs masked. Calibration replies likewise frame
             * outside the motor owner lock. */
            bool cal_command=!upload.active&&((in[4]>=OS_CAL_START&&in[4]<=OS_CAL_STOP)||in[4]==OS_CAL_READINESS);
            if(!os_frame_valid(in,n))continue;
            bool payload=cal_command;
            m=lock();
            uint32_t start=timing_start();
            if(status==OS_BOARD_OK){service_enable_edge();os_run_enable(&run,&io,input_enabled());}
#endif
#if OS_MOTOR_RUNTIME
            if(cal_command)len=os_cal_payload(&sweep,&run,&io,ticks,(bench.flags&2u)!=0u,bench.raw_angle,in,out);
            else if((sweep.flags&OS_CAL_ACTIVE)&&in[4]!=OS_GET_BENCH){
                if(in[4]==OS_DISABLE&&!in[5]){os_cal_stop(&sweep,&run,&io,false);out[6]=OS_OK;}
                else out[6]=OS_REJECTED;
                payload=true;len=1;
            }
            else if(in[4]>=OS_LUT_BEGIN&&in[4]<=OS_LUT_ABORT){
                if(in[4]>=OS_LUT_STATUS)len=os_lut_dispatch(&upload,&session,&flash,&store,&calibration,0,false,in,n,out);
                else if(status==OS_BOARD_OK)len=storage_request(in,n,out);
                else{out[6]=OS_REJECTED;payload=true;len=1;}
            }
            else if(upload.active&&in[4]!=OS_GET_BENCH){
                if(in[4]==OS_DISABLE&&!in[5]){upload.active=false;os_run_disable(&run,&io);out[6]=OS_OK;}
                else out[6]=OS_REJECTED;
                payload=true;len=1;
            }
            else if(in[4]==OS_MOVE_ABS){
                payload=true;len=1;out[6]=in[5]!=4u?OS_BAD_LENGTH:
                    move_request((int32_t)os_wire_get32(in+6),m)?OS_OK:OS_REJECTED;
                start=timing_start();
            }
            else if(in[4]>=OS_TRACE_START&&in[4]<=OS_TRACE_READ)len=os_trace_dispatch(&trace,in,n,out);
            else if(in[4]==30u)len=timing_reply(in,n,out);
            else if(in[4]==50u&&status==OS_BOARD_OK)len=acquisition_reply(in,n,out);
            else if(in[4]==52u&&status==OS_BOARD_OK)len=failure_reply(in,n,out);
            else if(in[4]==53u&&status==OS_BOARD_OK)len=electrical_reply(in,n,out);
            else if(in[4]==58u&&os_frame_valid(in,n)&&!in[5]){
                _Static_assert(offsetof(os_flash,slock)-offsetof(os_flash,stage)==20,"flash diagnostic wire layout");
                out[6]=OS_OK;os_wire_copy(out+7,&flash.stage,24u);
                os_wire_put32(out+31,REG(0x40020020u));len=os_frame_reply(in,out,29);
            }
            else
#endif
#if OS_MOTOR_RUNTIME
            if(in[4]==OS_HELLO){
                payload=true;len=1;out[6]=OS_BAD_LENGTH;
                if(!in[5]){out[6]=OS_OK;out[7]=0;out[8]=1;out[9]=32;out[10]=0;len=5;}
            }else if(in[4]==35u)len=calibration_reply(in,n,out);
            else if(status==OS_BOARD_OK && in[4]>=OS_GET_STORAGE && in[4]<=OS_SET_DRIVE)len=storage_request(in,n,out);
            else{
                payload=true;
                if(in[4]==OS_GET_BENCH||in[4]==OS_STATUS)len=os_bench_payload(&run.drive.control,&bench,in,out);
                else if(status==OS_BOARD_OK)len=os_run_payload(&run,&io,in,out);
                else{out[6]=OS_UNSUPPORTED;len=1;}
            }
#else
            m=lock();len=diagnostic_request(status,in,n,out);unlock(m);
#endif
#if OS_MOTOR_RUNTIME
            if(status==OS_BOARD_OK){service_enable_edge();os_run_enable(&run,&io,input_enabled());}
            /* ARM/CAL_START starts with inactive compares. Feedback remains
             * full-rate at all times outside flash maintenance, as on stock. */
            if(len&&out[6]==OS_OK&&(in[4]==OS_CAL_START||in[4]==OS_ARM)){failure[0]=0;current_backlog=0;timing[0]=(os_timing_stat){0};sweep_irq_priority(in[4]==OS_CAL_START);}
            /* Save pauses SysTick, so do not mix flash maintenance with command timing. */
            if(in[4]!=OS_SAVE_SETTINGS&&!(in[4]>=OS_LUT_BEGIN&&in[4]<=OS_LUT_FINISH)&&timing_end(2,start)&&(run.gate.enabled||(sweep.flags&OS_CAL_ACTIVE))){timing_trip(11u);os_cal_stop(&sweep,&run,&io,false);}
            if(trace.running&&(!run.gate.enabled||run.drive.pending_fault||run.drive.control.live_pid))trace.unqualified=true;
            unlock(m);
            if(payload)len=os_frame_reply(in,out,(uint8_t)len);
            if(len){m=lock();(void)os_uart_send(&uart,&io,out,len);unlock(m);}
#else
            if(len){m=lock();(void)os_uart_send(&uart,&io,out,len);unlock(m);}
#endif
        }
        /* Display I/O runs only in the foreground, with IRQs enabled. */
        uint32_t now_display=ticks;
        /* Poll keys independently of the slower display transfer. */
        if(oled&&(uint32_t)(now_display-button_tick)>=10u){
            button_tick=now_display;
            uint8_t pressed=(uint8_t)(((REG(0x40020d04u)&512u)?0u:1u)|((REG(0x40020d04u)&1024u)?0u:2u)|((REG(0x40020d44u)&16u)?0u:4u));
#if OS_MOTOR_RUNTIME
            uint8_t old=buttons.screen,selected=buttons.selected,action=os_oled_button_sample(&buttons,pressed);
            if(old!=buttons.screen||selected!=buttons.selected||action){page=0;display_tick=now_display-40u;}
            if(action&&status==OS_BOARD_OK&&!(sweep.flags&OS_CAL_ACTIVE)&&!upload.active){
                m=lock();service_enable_edge();os_run_enable(&run,&io,input_enabled());
                if(action==OS_OLED_ACK)(void)os_run_ack(&run);
                unlock(m);
            }
#else
            if(os_oled_bench_buttons(&buttons,pressed)){page=0;display_tick=now_display-40u;}
#endif
        }
        if(oled&&(uint32_t)(now_display-display_tick)>=40u){
            display_tick=now_display;
#if OS_MOTOR_RUNTIME
            if(!page){
                m=lock();const os_controller *c=&run.drive.control;
                view=(os_oled_view){c->latest.actual,c->faults,adc_errors,bench.encoder_errors,c->latest.load_permille,bench.raw_angle,
                    (uint8_t)(run.gate.enabled?OS_ACTIVE:c->state),(uint8_t)c->mode,(uint8_t)status,(uint8_t)((run.reference_confirmed?1u:0u)|(run.gate.enabled?2u:0u)|(run.enable?4u:0u)|((bench.flags&3u)==2u?8u:0u))};
                unlock(m);
            }
            uint8_t pixels[72];
            if(buttons.screen==OS_OLED_SETUP)os_oled_menu_render(buttons.selected,false,page,pixels);
            else os_oled_render(&view,buttons.screen,page,pixels);
#else
            if(!page){m=lock();display_bench=bench;display_faults=run.drive.control.faults;unlock(m);}
            uint8_t pixels[72];
            if(buttons.screen==OS_BENCH_MENU)os_oled_menu_render(buttons.selected,true,page,pixels);
            else os_oled_bench_render(&display_bench,calibration.flags,display_faults,buttons.screen,page,pixels);
#endif
            oled=os_oled_page(&io,page,pixels);page=(page+1u)%5u;
        }
        /* The regular SysTick also wakes an interrupt arriving before WFI. */
        __asm volatile("wfi");
    }
}
