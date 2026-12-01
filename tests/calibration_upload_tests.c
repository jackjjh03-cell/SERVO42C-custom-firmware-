#include "calibration_upload.h"
#include "phase.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
/* Model the full address space, including factory metadata that must not be written. */
typedef struct {uint16_t words[32768];uint32_t ctrl,gates,slock,ifr,compare[4],gate[2];unsigned lut_erases,lut_programs;int budget;} mock;
static bool writable(uint32_t a){return (a>=0x7600u&&a<0x7a00u)||(a>=0x8000u&&a<0x10000u);}
static uint32_t rd(void *p,uint32_t a){mock *m=p;if(a==0x40020020u)return m->ctrl;if(a==0x40020024u)return m->ifr;if(a==0x40020030u)return m->slock;if(a==0x40000c30u||a==0x40000d30u)return m->gates|m->gate[a==0x40000d30u];if(a==0x40000c3cu||a==0x40000c40u||a==0x40000d3cu||a==0x40000d40u)return m->compare[(a>=0x40000d00u?2u:0u)+((a&255u)==0x40u?1u:0u)];assert(0);return 0;}
static void wr(void *p,uint32_t a,uint32_t v){mock *m=p;if(a==0x40020020u)m->ctrl=v;else if(a==0x40020030u)m->slock=v;else if(a==0x40020028u)m->ifr&=~v;else if(a==0x40000c30u||a==0x40000d30u)m->gate[a==0x40000d30u]=v;else if(a==0x40000c3cu||a==0x40000c40u||a==0x40000d3cu||a==0x40000d40u)m->compare[(a>=0x40000d00u?2u:0u)+((a&255u)==0x40u?1u:0u)]=v;else assert(a==0x4002002cu);}
static uint8_t rb(void *p,uint32_t a){mock *m=p;assert(a<65536u);return (uint8_t)(m->words[a/2u]>>((a&1u)*8u));}
static void er(void *p,uint32_t a){mock *m=p;assert(writable(a)&&!(a&511u)&&(m->ctrl&3u)==2);if(m->budget--<=0)return;if(a>=0x8000u)m->lut_erases++;for(unsigned i=0;i<256;i++)m->words[a/2u+i]=65535u;}
static void pg(void *p,uint32_t a,uint16_t v){mock *m=p;assert(writable(a)&&!(a&1u)&&(m->ctrl&3u)==1);if(m->budget--<=0)return;if(a>=0x8000u)m->lut_programs++;m->words[a/2u]&=v;}
static uint8_t cmd(os_lut_upload *u,os_settings_session *s,os_flash *f,os_settings_io *store,os_calibration_check *c,const uint16_t *lut,bool q,uint8_t op,const uint8_t *data,uint8_t size){
    uint8_t in[OS_FRAME_MAX]={0xa5,0x5a,1,0,op,size},out[OS_FRAME_MAX];if(size)memcpy(in+6,data,size);os_wire_put16(in+6+size,os_crc16(in+2,4u+size));
    assert(os_lut_dispatch(u,s,f,store,c,lut,q,in,8u+size,out)>=9u&&os_frame_valid(out,8u+out[5]));return out[6];
}
static uint16_t desired[OS_LUT_ENTRIES];
static void chunk(uint8_t data[34],uint16_t off){os_wire_put16(data,off);for(unsigned i=0;i<16;i++)os_wire_put16(data+2+2*i,desired[off+i]);}
int main(void){
    static mock m;memset(m.words,255,sizeof m.words);m.budget=100000;
    for(unsigned i=0x7a00u/2u;i<0x8000u/2u;i++)m.words[i]=(uint16_t)i;
    os_flash f={&m,rd,wr,rb,er,pg,true,0,0,0,0,0,0};os_settings_io store=os_flash_settings_io(&f);
    os_controller c;os_init(&c);os_settings settings={c.cfg,c.pid_cfg,c.motion_cfg,c.limits,{16,1000,500,2048,300,25,false,600},0,0,0},out;
    /* Reproduce missing settings + LUT, with a healthy raw encoder. */
    os_board_io board={&m,rd,wr,0,0};os_offsets offsets={2072,2050};os_run run;os_settings_session s;
    settings.enable_high=OS_EN_HOLD;settings.drive.current_gain_q11=286;
    assert(os_settings_boot(&s,&run,&board,&store,&settings,&offsets,true));
    assert(!s.loaded&&run.software_hold&&!run.gate.enabled);
    run.drive.control.calibration_wait=true;
    for(unsigned i=1;i<=100;i++){os_run_adc(&run,&board,false,false,0,true,1350,2072,2050);os_run_tick(&run,&board,i,0,false,0,false,false,false);}
    assert(run.drive.control.state==OS_OFF&&!run.drive.control.faults&&!run.drive.phase_valid&&run.drive.control.position_lost);
    assert(os_settings_commit(&s,&run,&store,true)&&s.loaded&&s.generation==1);
    assert(!run.gate.enabled&&!os_run_arm(&run,&board));
    os_lut_upload u={0};os_calibration_check check={.flags=3};const uint16_t *lut=m.words+0x4000u;
    for(unsigned i=0;i<OS_LUT_ENTRIES;i++)desired[i]=(uint16_t)(i*4u+12345u);
    uint8_t crc[4],data[34];os_wire_put32(crc,os_calibration_crc(desired));
    assert(cmd(&u,&s,&f,&store,&check,lut,false,OS_LUT_BEGIN,crc,4)==OS_REJECTED&&check.flags==3);
    m.budget=51;assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_BEGIN,crc,4)==OS_REJECTED&&!u.active&&!check.flags&&!m.lut_erases);
    chunk(data,0);assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_WRITE,data,34)==OS_REJECTED&&!m.lut_erases);
    m.budget=100000;assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_BEGIN,crc,4)==OS_OK&&u.active);
    uint32_t gen;unsigned slot;assert(os_settings_load(&store,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    chunk(data,16);assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_WRITE,data,34)==OS_REJECTED&&!m.lut_erases);
    chunk(data,0);m.gates=0x1000u;assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_WRITE,data,34)==OS_REJECTED&&!u.active&&!m.lut_erases);m.gates=0;
    assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_BEGIN,crc,4)==OS_OK);
    m.budget=2;assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_WRITE,data,34)==OS_REJECTED&&!u.active);
    assert(os_settings_load(&store,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    m.budget=100000;assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_BEGIN,crc,4)==OS_OK);
    assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_FINISH,0,0)==OS_REJECTED);
    unsigned erases=m.lut_erases;
    for(unsigned off=0;off<OS_LUT_ENTRIES;off+=16){chunk(data,(uint16_t)off);assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_WRITE,data,34)==OS_OK);}
    assert(m.lut_erases-erases==64u&&u.next==OS_LUT_ENTRIES);
    assert(!memcmp(lut,desired,sizeof desired));
    assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_FINISH,0,0)==OS_OK&&!u.active&&!check.flags);
    assert(os_settings_load(&store,&out,&gen,&slot)&&out.calibration_state==OS_CAL_VERIFIED&&out.calibration_crc==os_calibration_crc(desired));
    assert(os_check_managed_calibration(lut,out.calibration_state,out.calibration_crc,0,0).flags==3);
    /* Reboot the exact persisted calibration; explicit arm and verify
     * corrective demand, actual compare commands and STEP input. */
    assert(os_settings_boot(&s,&run,&board,&store,&settings,&offsets,true));
    assert(s.loaded&&run.software_hold&&!run.gate.enabled&&run.drive.control.hal_validated);
    uint16_t angle=lut[0];for(unsigned i=1;i<=101;i++){os_run_adc(&run,&board,false,true,angle,true,1350,2072,2050);os_run_tick(&run,&board,i,angle,true,0,false,false,false);}
    assert(!run.drive.control.faults);
    if(run.drive.control.position_lost)assert(os_run_confirm_reference(&run,0));
    run.software_hold=false;
    os_run_adc(&run,&board,true,true,angle,true,1350,2072,2050);os_run_tick(&run,&board,102,angle,true,0,true,false,false);
    assert(os_run_arm(&run,&board)&&run.gate.enabled);
    uint16_t moved=(uint16_t)(angle+100u);
    os_run_adc(&run,&board,true,true,moved,true,1350,2072,2050);os_run_tick(&run,&board,103,moved,true,0,true,false,false);
    assert(run.drive.control.demand<0);
    os_run_adc(&run,&board,true,true,moved,true,1350,2072,2050);
    assert(run.gate.enabled&&!run.drive.pending_fault);
    assert(m.compare[0]<1200u||m.compare[1]<1200u||m.compare[2]<1200u||m.compare[3]<1200u);
    os_run_adc(&run,&board,true,true,moved,true,1350,2072,2050);os_run_tick(&run,&board,104,moved,true,16,true,false,false);
    assert(run.drive.control.demand>0);
    os_run_disable(&run,&board);assert(!run.gate.enabled);
    /* Failed publication and later corruption remain unusable. */
    m.words[0x4001u]^=1;assert(!os_check_managed_calibration(lut,out.calibration_state,out.calibration_crc,1,1).flags);
    assert(cmd(&u,&s,&f,&store,&check,lut,true,OS_LUT_BEGIN,crc,4)==OS_OK);
    assert(cmd(&u,&s,&f,&store,&check,lut,false,OS_LUT_ABORT,0,0)==OS_OK&&!u.active);
    assert(os_settings_load(&store,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    for(unsigned i=0x7a00u/2u;i<0x8000u/2u;i++)assert(m.words[i]==(uint16_t)i);
    assert(!os_flash_lut_write(&f,16384u,data)&&!os_flash_lut_write(&f,1u,data));
    puts("calibration upload tests passed");return 0;
}
