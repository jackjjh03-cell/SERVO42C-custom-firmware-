#include "settings_session.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef struct {uint8_t pages[2][512];uint32_t regs[6];unsigned erases;} mock;
static const uint32_t addresses[]={0x40000c30u,0x40000d30u,0x40000c3cu,0x40000c40u,0x40000d3cu,0x40000d40u};
static unsigned idx(uint32_t a){for(unsigned i=0;i<6;i++)if(a==addresses[i])return i;assert(0);return 0;}
static uint32_t rr(void *p,uint32_t a){return ((mock *)p)->regs[idx(a)];}
static void wr(void *p,uint32_t a,uint32_t v){((mock *)p)->regs[idx(a)]=v;}
static bool rd(void *p,unsigned s,uint8_t *o,unsigned n){memcpy(o,((mock *)p)->pages[s],n);return true;}
static bool er(void *p,unsigned s){mock *m=p;memset(m->pages[s],255,512);m->erases++;return true;}
static bool pg(void *p,unsigned s,unsigned off,uint16_t v){mock *m=p;m->pages[s][off]&=(uint8_t)v;m->pages[s][off+1]&=(uint8_t)(v>>8);return true;}
int main(void){mock m={0};memset(m.pages,255,sizeof m.pages);os_board_io b={&m,rr,wr,0,0};os_settings_io io={&m,rd,er,pg};os_controller c;os_init(&c);os_settings f={c.cfg,c.pid_cfg,c.motion_cfg,c.limits,{16,1000,500,2048,300,25,false,600},0,0,0};os_offsets o={2048,2048};os_run r;os_settings_session s;
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));assert(!s.loaded&&!r.drive.control.hal_validated&&!r.gate.enabled);
    r.drive.control.limits=(os_limits){-400,600,true};r.reference_confirmed=true;
    assert(!os_settings_commit(&s,&r,&io,false)&&m.erases==0);r.enable=true;assert(!os_settings_commit(&s,&r,&io,true)&&m.erases==0);r.enable=false;
    assert(os_settings_commit(&s,&r,&io,true)&&s.loaded&&s.generation==1&&m.erases==1);assert(!r.reference_confirmed&&r.drive.control.position_lost&&r.drive.control.hal_validated&&!r.gate.enabled&&!os_run_arm(&r,&b));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,false));assert(s.loaded&&!r.drive.control.hal_validated&&r.drive.control.limits.maximum==600);assert(os_settings_commit(&s,&r,&io,true)&&!r.drive.control.hal_validated);
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));assert(r.drive.control.hal_validated&&!r.reference_confirmed&&!r.gate.enabled&&!os_run_arm(&r,&b));
    r.teaching=true;assert(!os_settings_commit(&s,&r,&io,true));r.teaching=false;assert(os_settings_commit(&s,&r,&io,true)&&m.erases==1);
    uint8_t req[8]={0xa5,0x5a,1,9,OS_GET_STORAGE,0,0,0},reply[56];uint16_t crc=os_crc16(req+2,4);req[6]=(uint8_t)crc;req[7]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,req,8,reply)==15&&reply[6]==OS_OK&&reply[7]==1&&reply[9]==1);
    req[4]=OS_SAVE_SETTINGS;crc=os_crc16(req+2,4);req[6]=(uint8_t)crc;req[7]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,req,8,reply)==9&&reply[6]==OS_REJECTED);
    assert(os_storage_dispatch(&s,&r,&io,true,req,8,reply)==9&&reply[6]==OS_OK&&m.erases==1);
    req[4]=OS_GET_DRIVE;crc=os_crc16(req+2,4);req[6]=(uint8_t)crc;req[7]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,req,8,reply)==24&&reply[6]==OS_OK&&reply[7]==16);
    uint8_t set[23]={0xa5,0x5a,1,10,OS_SET_DRIVE,15,32,0,232,3,244,1,0,8,44,1,25,0,88,2,1,0,0};
    crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    r.enable=true;assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_REJECTED);r.enable=false;
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_OK&&r.drive.cfg.microsteps==32&&s.enable_high==1&&!r.drive.control.hal_validated);
    set[17]=2;crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_BAD_LENGTH);
    /* Missing factory LUT must not deadlock the initial setup. No fault is cleared. */
    r.drive.control.state=OS_FAULT;r.drive.control.faults=OS_F_ENCODER;r.drive.control.latest.enable_input=false;
    assert(os_setup_allowed(&r.drive.control));assert(os_settings_commit(&s,&r,&io,true));
    assert(r.drive.control.state==OS_FAULT&&r.drive.control.faults==OS_F_ENCODER&&!os_run_arm(&r,&b));
    r.drive.control.faults|=OS_F_ELECTRICAL;assert(!os_setup_allowed(&r.drive.control));assert(!os_settings_commit(&s,&r,&io,true));
    /* Missing calibration permits mode assignment but never arming. */
    r.drive.control.faults=OS_F_ENCODER;r.drive.pending_fault=0;r.enable=false;
    assert(os_run_select_mode(&r,OS_OPEN_LOOP));assert(os_settings_commit(&s,&r,&io,true));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));assert(r.drive.control.mode==OS_OPEN_LOOP&&!r.gate.enabled);
    assert(os_run_select_mode(&r,OS_POSITION));assert(os_settings_commit(&s,&r,&io,true));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));assert(r.drive.control.mode==OS_POSITION&&!r.gate.enabled);
    s.calibration_state=OS_CAL_VERIFIED;s.calibration_crc=0x12345678u;
    set[16]=50;set[17]=0;crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_OK);
    assert(s.calibration_state==OS_CAL_DIRTY&&s.calibration_crc==0&&!r.drive.control.hal_validated);
    assert(os_enable_permission(OS_EN_LOW,false)&&!os_enable_permission(OS_EN_LOW,true));
    assert(os_enable_permission(OS_EN_HIGH,true)&&!os_enable_permission(OS_EN_HIGH,false));
    assert(os_enable_permission(OS_EN_HOLD,true)&&os_enable_permission(OS_EN_HOLD,false));
    assert(!os_enable_permission(3u,true)&&!os_enable_permission(3u,false));
    set[20]=OS_EN_HOLD;crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_OK);
    assert(s.enable_high==OS_EN_HOLD&&r.software_hold&&!r.gate.enabled&&!os_effective_enable(&r,true));
    assert(os_settings_commit(&s,&r,&io,true));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));
    assert(s.enable_high==OS_EN_HOLD&&r.software_hold&&!r.gate.enabled&&!os_run_arm(&r,&b));
    set[20]=3;crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_BAD_LENGTH);
    /* Full persisted STEP/DIR commissioning path, independent command and
     * feedback limits. Verify real boot eligibility, not a manually set flag. */
    memset(m.pages,255,sizeof m.pages);
    f.drive.phase_limit=1200;f.drive.current_gain_q11=286;f.drive.trip_limit=600;
    f.mode=OS_STEP_DIR;f.limits.enabled=false;f.enable_high=OS_EN_LOW;
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true)&&!s.loaded&&!r.boot_hold_pending);
    assert(os_settings_commit(&s,&r,&io,true));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true)&&s.loaded&&r.boot_hold_pending);
    for(unsigned i=1;i<=100;i++){
        os_run_adc(&r,&b,true,true,0,true,1351,2048,2048);
        os_run_tick(&r,&b,i,0,true,0,true,false,false);
        assert(os_run_boot_hold(&r,&b)==(i==100));
    }
    assert(r.gate.enabled&&r.drive.control.state==OS_ACTIVE);
    os_run_adc(&r,&b,true,true,100,true,1351,2048,2048);
    os_run_tick(&r,&b,101,100,true,0,true,false,false);
    assert(r.drive.control.demand<0);
    os_run_adc(&r,&b,true,true,100,true,1351,2048,2048);
    assert(r.gate.enabled&&(m.regs[2]!=1200||m.regs[3]!=1200||m.regs[4]!=1200||m.regs[5]!=1200));
    os_run_adc(&r,&b,true,true,100,true,1351,1447,2048);
    assert(!r.gate.enabled&&(r.drive.pending_fault&OS_F_ELECTRICAL));
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true)&&r.boot_hold_pending);
    os_run_adc(&r,&b,true,false,0,true,1351,2048,2048);
    os_run_tick(&r,&b,1,0,false,0,true,false,false);
    assert(!os_run_boot_hold(&r,&b)&&!r.gate.enabled&&!r.boot_hold_pending);
    /* Failed timing preparation can happen before the settings dispatcher.
     * The target resets acquisition state before attempting either operation.
     * No old reference or old ADC count can cause a secondary timing trip. */
    assert(os_settings_boot(&s,&r,&b,&io,&f,&o,true));
    r.boot_hold_pending=false;
    for(unsigned i=1;i<=100;i++){
        os_run_adc(&r,&b,false,true,0,true,1351,2048,2048);
        os_run_tick(&r,&b,i,0,true,0,false,false,false);
    }
    assert(os_run_confirm_reference(&r,0));
    os_run_adc(&r,&b,false,true,0,true,1351,2048,2048);
    os_run_acquisition_reset(&r);
    assert(!r.reference_confirmed&&!r.drive.phase_valid&&!r.adc_good&&!r.tick_seen&&r.drive.control.position_lost);
    os_run_tick(&r,&b,101,30000,true,0,false,false,false);
    assert(!r.drive.control.faults&&!r.adc_good&&!os_run_arm(&r,&b));
    for(unsigned i=102;i<=201;i++){
        os_run_adc(&r,&b,false,true,30000,true,1351,2048,2048);
        os_run_tick(&r,&b,i,30000,true,0,false,false,false);
    }
    assert(!r.drive.control.faults&&os_run_confirm_reference(&r,0));
    /* Reapplying exactly the current drive configuration must not revoke
     * a validated reference, phase, settings or healthy dwell. */
    os_run_adc(&r,&b,false,true,30000,true,1351,2048,2048);
    os_run_tick(&r,&b,202,30000,true,0,false,false,false);
    assert(r.drive.control.hal_validated&&r.reference_confirmed&&r.drive.phase_valid);
    os_wire_copy(set+6,&r.drive.cfg,sizeof r.drive.cfg);set[20]=s.enable_high;
    crc=os_crc16(set+2,19);set[21]=(uint8_t)crc;set[22]=(uint8_t)(crc>>8);
    assert(os_storage_dispatch(&s,&r,&io,false,set,23,reply)==9&&reply[6]==OS_OK);
    assert(r.drive.control.hal_validated&&r.reference_confirmed&&!r.drive.control.position_lost&&r.adc_good);
    puts("settings session passed");return 0;}
