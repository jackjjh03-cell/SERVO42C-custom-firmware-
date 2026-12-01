#include "settings_flash.h"
#define CTRL 0x40020020u
#define SLOCK 0x40020030u
#define IFR 0x40020024u
#define ICLR 0x40020028u
#define R(a) f->read_reg(f->ctx,(a))
#define W(a,v) f->write_reg(f->ctx,(a),(v))
static uint32_t base(unsigned slot){return OS_SETTINGS_SLOT0+slot*OS_SETTINGS_PAGE;}
static bool idle(os_flash *f){for(unsigned i=0;i<100000u;i++)if(!(R(CTRL)&16u))return true;return false;}
/* Each rejected protected register write needs a fresh key sequence.
 * The vendor retry/readback rule applies to SLOCK as well as OP. */
static __attribute__((noinline)) bool set_protected(os_flash *f,uint32_t a,uint32_t mask,uint32_t value){
    for(unsigned i=0;i<255u;i++){
        uint32_t old=R(a);
        if((old&mask)==value)return true;
        W(a,(old&~mask)|value);
    }
    return (R(a)&mask)==value;
}
#define mode(f,m) set_protected((f),CTRL,3u,(m))
#define lock_mask(f,m) set_protected((f),SLOCK,UINT32_MAX,(m))
static bool permitted(os_flash *f){return f->write_permitted&&!(R(0x40000c30u)&0x1000u)&&!(R(0x40000d30u)&0x1000u);}
static bool read_page(void *ctx,unsigned slot,uint8_t *out,unsigned n){
    os_flash *f=ctx;if(slot>1u||n>OS_SETTINGS_PAGE||!out||!idle(f))return false;
    for(unsigned i=0;i<n;i++)out[i]=f->read_byte(f->ctx,base(slot)+i);
    return true;
}
static bool fail(os_flash *f,uint32_t stage,uint32_t address,uint32_t expected,uint32_t actual){
    f->stage=stage;f->address=address;f->expected=expected;f->actual=actual;
    f->ifr=R(IFR);f->slock=R(SLOCK);return false;
}
/* HC32L13x DDL: one SLOCK bit covers four 512-byte sectors.
 * Verify the actual unlock before any erase/program trigger. ICLR is W0C.
 * The target write callback owns the indivisible BYPASS/write sequence. */
static bool begin(os_flash *f,uint32_t m,uint32_t a){
    if(!permitted(f)||!idle(f))return fail(f,2,a,0,R(CTRL));
    if(m==1&&!mode(f,m))return fail(f,3,a,m,R(CTRL));
    uint32_t mask=1u<<(a>>11);
    if(!lock_mask(f,mask)){
        (void)fail(f,11,a,mask,R(SLOCK));(void)lock_mask(f,0);(void)mode(f,0);return false;
    }
    if(m==2&&!mode(f,m)){
        (void)fail(f,3,a,m,R(CTRL));(void)lock_mask(f,0);(void)mode(f,0);return false;
    }
    W(ICLR,~3u);
    if(permitted(f))return true;
    (void)fail(f,2,a,0,R(CTRL));(void)lock_mask(f,0);(void)mode(f,0);return false;
}
static bool finish(os_flash *f,uint32_t a){
    if(!idle(f))return fail(f,4,a,0,R(CTRL));
    /* Snapshot flags before the next transaction can clear them. */
    f->ifr=R(IFR);f->slock=R(SLOCK);
    bool locked=lock_mask(f,0);
    if(!mode(f,0)||!locked)return fail(f,5,a,0,R(CTRL));
    /* IF0: PC-address protection alarm; IF1: sector protection alarm.
     * A blank/unchanged target is not proof that the operation succeeded. */
    if(f->ifr&3u){f->stage=12;f->address=a;f->expected=0;f->actual=f->ifr;return false;}
    return true;
}
static bool erase_addr(os_flash *f,uint32_t a){
    if(!begin(f,2,a))return false;
    f->erase_trigger(f->ctx,a);if(!finish(f,a))return false;
    for(unsigned i=0;i<OS_SETTINGS_PAGE;i++)if(f->read_byte(f->ctx,a+i)!=255u){f->stage=6;f->address=a+i;f->expected=255u;f->actual=f->read_byte(f->ctx,a+i);return false;}
    return true;
}
static bool program_addr(os_flash *f,uint32_t a,uint16_t v){
    if(!permitted(f)||!idle(f))return fail(f,2,a,0,R(CTRL));
    uint16_t old=(uint16_t)(f->read_byte(f->ctx,a)|((uint16_t)f->read_byte(f->ctx,a+1u)<<8));
    if((old&v)!=v)return fail(f,7,a,v,old);
    if(old==v)return true;
    if(!begin(f,1,a))return false;
    f->program_halfword(f->ctx,a,v);if(!finish(f,a))return false;
    uint16_t actual=(uint16_t)(f->read_byte(f->ctx,a)|((uint16_t)f->read_byte(f->ctx,a+1u)<<8));
    if(actual!=v){f->stage=8;f->address=a;f->expected=v;f->actual=actual;return false;}
    return true;
}
static bool erase(void *ctx,unsigned slot){return slot<2u&&erase_addr(ctx,base(slot));}
static bool program(void *ctx,unsigned slot,unsigned off,uint16_t v){
    return slot<2u&&off<OS_SETTINGS_PAGE-1u&&!(off&1u)&&program_addr(ctx,base(slot)+off,v);
}
bool os_flash_lut_write(os_flash *f,uint16_t offset,const uint8_t *data){
    /* Offset in halfwords, one sequential 32-byte chunk. No other address is accepted. */
    if(offset>=16384u||(offset&15u)||!data||!permitted(f))return false;
    uint32_t a=0x8000u+2u*offset;
    if(!(offset&255u)&&!erase_addr(f,a))return false;
    for(unsigned i=0;i<16u;i++){
        uint16_t v=(uint16_t)(data[2u*i]|((uint16_t)data[2u*i+1u]<<8));
        if(!program_addr(f,a+2u*i,v))return false;
    }
    return true;
}
os_settings_io os_flash_settings_io(os_flash *f){return (os_settings_io){f,read_page,erase,program};}

bool os_flash_idle(os_flash *f){
    if(!idle(f))return false;
    if((R(CTRL)&3u)==0u&&R(SLOCK)==0u)return true;
    /* Retry cleanup only, never an erase/program trigger. Retain the
     * original failure snapshot. A locked read-mode failure still panics. */
    if((R(0x40000c30u)|R(0x40000d30u))&0x1000u)return false;
    bool locked=lock_mask(f,0);
    return mode(f,0)&&locked;
}
bool os_flash_prepare_timing(os_flash *f,uint32_t core_hz){
    /* Recovered factory scale 12 at 48 MHz; do not extrapolate other clocks. */
    static const uint32_t coefficients[]={32,23,27,18000,140000,24,240,1000};
    if(core_hz!=48000000u||!permitted(f)||!idle(f)||!mode(f,0))return fail(f,1,CTRL,48000000u,core_hz);
    /* Match factory flash_timing_setup(12,0): leave deep standby before
     * programming. Do not invent a separate readback admission criterion;
     * OP, group unlock, busy, alarms and erased/programmed data are verified. */
    W(CTRL,R(CTRL)&~0x200u);
    for(unsigned i=0;i<8;i++){
        uint32_t a=0x40020000u+4u*i,v=i==1u?255u:12u*coefficients[i];
        if(!set_protected(f,a,UINT32_MAX,v))return fail(f,1,a,v,R(a));
    }
    return true;
}
