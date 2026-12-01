#include "settings.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef struct {uint8_t page[2][OS_SETTINGS_PAGE];int budget;unsigned erases;unsigned read_fail_mask;} fake;
static bool read(void *p,unsigned s,uint8_t *out,unsigned n){fake *f=p;assert(s<2&&n<=OS_SETTINGS_PAGE);if(f->read_fail_mask&(1u<<s))return false;memcpy(out,f->page[s],n);return true;}
static bool erase(void *p,unsigned s){fake *f=p;assert(s<2);if(f->budget--<=0)return false;memset(f->page[s],255,OS_SETTINGS_PAGE);f->erases++;return true;}
static bool program(void *p,unsigned s,unsigned off,uint16_t v){fake *f=p;assert(s<2&&off%2==0&&off+1<OS_SETTINGS_PAGE);if(f->budget--<=0)return false;f->page[s][off]&=(uint8_t)v;f->page[s][off+1]&=(uint8_t)(v>>8);return true;}
int main(void){fake f;memset(&f,255,sizeof f);f.budget=100;f.erases=0;f.read_fail_mask=0;os_settings_io io={&f,read,erase,program};os_controller c;os_init(&c);
    os_settings s={c.cfg,c.pid_cfg,c.motion_cfg,{-100,100,true},{16,1000,500,2048,300,25,false,600},0,0,0},out;
    uint32_t gen;unsigned slot;assert(!os_settings_load(&io,&out,&gen,&slot));assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&gen==1&&out.limits.minimum==-100);
    /* Independently packed version-1 record: retain byte-for-byte compatibility. */
    static const uint8_t golden[94]={
        0x4f,0x53,0x56,0x31,0x01,0x00,0x5e,0x00,0x01,0x00,0x00,0x00,0x00,0x10,0x00,0x00,
        0x00,0x08,0x00,0x00,0x64,0x00,0x00,0x00,0x20,0x03,0x64,0x00,0x64,0x00,0x00,0x00,
        0x10,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x02,0x00,0x00,0x00,0x40,
        0x1f,0x10,0x27,0x00,0x00,0x30,0x75,0x00,0x00,0x98,0x3a,0x00,0x00,0x60,0xea,0x00,
        0x00,0x01,0x9c,0xff,0xff,0xff,0x64,0x00,0x00,0x00,0x01,0x10,0x00,0xe8,0x03,0xf4,
        0x01,0x00,0x08,0x2c,0x01,0x19,0x00,0x58,0x02,0x00,0xce,0x88,0x5a,0xa5};
    assert(!memcmp(f.page[slot],golden,sizeof golden));
    assert(os_settings_save(&io,&s)&&f.erases==1);fake original=f;s.limits.maximum=200;
    f.read_fail_mask=1u;assert(!os_settings_save(&io,&s)&&f.erases==1);f=original;
    for(int cut=0;cut<48;cut++){f=original;f.budget=cut;assert(!os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&gen==1&&out.limits.maximum==100);}
    f=original;f.budget=100;assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&gen==2&&out.limits.maximum==200);
    /* An unreadable slot is not equivalent to a corrupt or erased slot.
     * Either slot may hold newer safety settings. Failed loads leave all
     * caller outputs untouched, even when the other record is valid. */
    unsigned newest=slot;
    for(unsigned mask=1;mask<=3;mask++){
        f.read_fail_mask=mask;out.limits.maximum=1234;gen=0xdeadbeefu;slot=99;
        assert(!os_settings_load(&io,&out,&gen,&slot));
        assert(out.limits.maximum==1234&&gen==0xdeadbeefu&&slot==99);
    }
    f.read_fail_mask=0;slot=newest;
    f.page[slot][20]^=1;assert(os_settings_load(&io,&out,&gen,&slot)&&gen==1);
    /* Across every interrupted two-slot dirty transition, no successful
     * authorization leaves a legacy fallback. Final publish retains dirty fallback. */
    s.limits.maximum=100;f=original;
    for(int cut=0;cut<102;cut++){
        f=original;f.budget=cut;os_settings pending=s;
        assert(!os_settings_calibration_pending(&io,&pending));
        assert(os_settings_load(&io,&out,&gen,&slot));
        assert(out.calibration_state==(cut<51?OS_CAL_LEGACY:OS_CAL_DIRTY));
    }
    f=original;f.budget=102;assert(os_settings_calibration_pending(&io,&s));
    assert(os_settings_load(&io,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    fake dirty=f;f.page[slot][0]^=1;assert(os_settings_load(&io,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    f=dirty;s.calibration_state=OS_CAL_VERIFIED;s.calibration_crc=0x12345678u;
    for(int cut=0;cut<51;cut++){f=dirty;f.budget=cut;assert(!os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);}
    f=dirty;f.budget=51;assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.calibration_state==OS_CAL_VERIFIED&&out.calibration_crc==0x12345678u);
    f.page[slot][0]^=1;assert(os_settings_load(&io,&out,&gen,&slot)&&out.calibration_state==OS_CAL_DIRTY);
    s.calibration_state=OS_CAL_LEGACY;s.calibration_crc=0;assert(!os_settings_save(&io,&s));
    /* Save/recover a mode with a verified LUT, including interrupted writes. */
    f=dirty;f.budget=100;s.calibration_state=OS_CAL_VERIFIED;s.calibration_crc=0x12345678u;s.mode=OS_OPEN_LOOP;
    assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.mode==OS_OPEN_LOOP&&out.calibration_state==OS_CAL_VERIFIED);
    fake mode_saved=f;s.mode=OS_POSITION;
    for(int cut=0;cut<51;cut++){f=mode_saved;f.budget=cut;assert(!os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.mode==OS_OPEN_LOOP);}
    f=mode_saved;f.budget=100;assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.mode==OS_POSITION);
    s.mode=6;assert(!os_settings_save(&io,&s));s.mode=OS_STEP_DIR;
    f.budget=100;s.drive.phase_limit=3000;s.drive.trip_limit=600;assert(os_settings_save(&io,&s));assert(os_settings_load(&io,&out,&gen,&slot)&&out.drive.phase_limit==3000&&out.drive.trip_limit==600);s.drive.trip_limit=0;assert(!os_settings_save(&io,&s));puts("settings tests passed");return 0;
}
