#include "controller.h"
#include "protocol.h"
#include <assert.h>
#include <string.h>
static os_sample healthy(void){return (os_sample){.enable_input=true,.feedback_valid=true};}
static void tick(os_controller *c,os_sample *s,unsigned n){while(n--)os_tick_1ms(c,s);}
static void setup(os_controller *c,os_sample *s){
    os_init(c);
    assert(!os_arm(c));
    c->hal_validated=true; /* simulation ONLY */
    *s=healthy();tick(c,s,100);assert(os_arm(c));
}
int main(void){
    os_controller c;os_sample s;
    setup(&c,&s);s.target=5000;s.load_permille=950;
    tick(&c,&s,100);assert(c.observed&OS_F_STALL);assert(c.state==OS_ACTIVE);assert(!c.warnings);
    os_disable(&c);os_config v=c.cfg;v.policy=OS_PROTECT;assert(os_configure(&c,&v));
    s=healthy();tick(&c,&s,100);assert(os_arm(&c));
    s.target=5000;s.load_permille=950;tick(&c,&s,99);assert(c.state==OS_ACTIVE);
    s.actual=s.target;tick(&c,&s,1);assert(c.state==OS_ACTIVE);
    s.actual=0;tick(&c,&s,100);assert(c.state==OS_FAULT);assert(c.faults&OS_F_FOLLOW);
    assert(!os_acknowledge(&c));s=healthy();s.enable_input=false;tick(&c,&s,100);
    assert(os_acknowledge(&c));assert(c.position_lost);assert(!os_arm(&c));
    setup(&c,&s);s.critical=OS_F_ELECTRICAL;tick(&c,&s,1);assert(c.state==OS_FAULT);
    assert(c.faults&OS_F_ELECTRICAL);os_disable(&c);assert(c.state==OS_FAULT);
    /* All protection policies: stall and following are independent, and
     * travel violation remains a hard trip when limits are enabled. */
    for(unsigned policy=OS_MONITOR;policy<=OS_PROTECT;policy++){
        for(unsigned kind=0;kind<2;kind++){
            setup(&c,&s);c.cfg.policy=(uint8_t)policy;
            s.target=kind?5000:3000;s.load_permille=kind?0:950;
            const uint32_t expected=kind?OS_F_FOLLOW:OS_F_STALL;
            tick(&c,&s,c.cfg.dwell_ms-1);assert(!c.observed&&!c.faults&&c.state==OS_ACTIVE);
            tick(&c,&s,1);assert(c.observed==expected);
            assert(c.warnings==(policy==OS_MONITOR?0:expected));
            assert(c.faults==(policy==OS_PROTECT?expected:0));
            assert(c.state==(policy==OS_PROTECT?OS_FAULT:OS_ACTIVE));
            if(policy==OS_PROTECT){
                s=healthy();tick(&c,&s,100);assert(c.state==OS_FAULT&&!os_acknowledge(&c));
                s.enable_input=false;tick(&c,&s,100);assert(os_acknowledge(&c));
                assert(c.position_lost&&!os_arm(&c));
            }
        }
        setup(&c,&s);c.cfg.policy=(uint8_t)policy;
        c.limits=(os_limits){-100,100,true};s.reference_valid=true;s.actual=101;
        tick(&c,&s,1);assert(c.faults==OS_F_TRAVEL&&c.state==OS_FAULT);
        s=healthy();s.enable_input=false;tick(&c,&s,100);assert(os_acknowledge(&c));
        assert(c.position_lost&&!os_arm(&c));
    }
    /* Critical bits trip regardless of monitor policy. Reference loss
     * blocks position, velocity, jog, torque and open-loop motion. */
    for(unsigned mode=OS_POSITION;mode<=OS_OPEN_LOOP;mode++){
        os_init(&c);c.hal_validated=true;c.mode=(os_mode)mode;
        s=healthy();s.reference_valid=true;tick(&c,&s,100);assert(os_arm(&c));
        s.reference_valid=false;tick(&c,&s,1);assert(c.faults==OS_F_REFERENCE&&c.state==OS_FAULT);
    }
    for(unsigned bit=OS_F_ENCODER;bit<=OS_F_REFERENCE;bit<<=1){
        setup(&c,&s);s.critical=(uint8_t)bit;tick(&c,&s,1);
        assert(c.faults==bit&&c.state==OS_FAULT&&c.position_lost);
        s.enable_input=false;tick(&c,&s,100);assert(!os_acknowledge(&c));
        s.critical=0;tick(&c,&s,99);assert(!os_acknowledge(&c));
        tick(&c,&s,1);assert(os_acknowledge(&c)&&!os_arm(&c));
    }
    setup(&c,&s);s.feedback_valid=false;s.critical=OS_F_ELECTRICAL|OS_F_TIMING;
    tick(&c,&s,1);assert(c.faults==(OS_F_ENCODER|OS_F_ELECTRICAL|OS_F_TIMING));
    assert(os_crc16((const uint8_t*)"123456789",9)==0x29b1);
    uint8_t req[8]={0xa5,0x5a,1,42,OS_HELLO,0,0,0},out[OS_FRAME_MAX];
    uint16_t crc=os_crc16(req+2,4);req[6]=(uint8_t)crc;req[7]=(uint8_t)(crc>>8);
    assert(os_dispatch(&c,req,sizeof req,out)==13);assert(out[3]==42&&out[4]==0x81&&out[6]==0&&out[10]==0);
    assert(os_crc16(out+2,9)==(uint16_t)(out[11]|out[12]<<8));
    req[6]^=1;assert(os_dispatch(&c,req,sizeof req,out)==0);
    assert(os_dispatch(&c,req,7,out)==0);
    os_init(&c);v=c.cfg;v.dwell_ms=0;assert(!os_configure(&c,&v));
    /* The full signed-position span is UINT32_MAX, not a signed overflow. */
    for(unsigned i=0;i<2u;i++){
        setup(&c,&s);c.cfg.following_counts=UINT32_MAX;c.cfg.dwell_ms=1;
        s.actual=i?INT32_MIN:INT32_MAX;s.target=i?INT32_MAX:INT32_MIN;
        tick(&c,&s,1);assert(c.observed&OS_F_FOLLOW);
        s.target+=i?-1:1;tick(&c,&s,1);assert(!(c.observed&OS_F_FOLLOW));
    }
    /* One armed UART Position session supports finite moves and leased jog.
     * Follow commanded position to isolate the command generator. */
    os_init(&c);c.hal_validated=true;c.mode=OS_POSITION;
    s=healthy();s.reference_valid=true;tick(&c,&s,100);assert(os_arm(&c));
    assert(!os_set_rate(&c,1000,0));assert(!os_set_rate(&c,1000,501));
    assert(os_set_rate(&c,1000,50));assert(!os_start_move(&c,100));
    for(unsigned i=0;i<250;i++){s.actual=c.command;tick(&c,&s,1);}
    assert(c.command>0&&!c.moving&&!c.requested_rate&&!c.rate_milli);
    s.actual=c.command;tick(&c,&s,1);
    assert(os_start_move(&c,c.command+100));assert(!os_set_rate(&c,1000,50));
    for(unsigned i=0;i<1000;i++){s.actual=c.command;tick(&c,&s,1);}
    assert(!c.moving);s.actual=c.command;tick(&c,&s,1);
    assert(os_set_rate(&c,-1000,100));tick(&c,&s,5);
    assert(os_set_rate(&c,0,0));for(unsigned i=0;i<250;i++){s.actual=c.command;tick(&c,&s,1);}
    assert(!c.moving&&!c.requested_rate&&!c.rate_milli);
    assert(os_set_rate(&c,1000,100));s.critical=OS_F_ELECTRICAL;tick(&c,&s,1);
    assert(c.state==OS_FAULT&&(c.faults&OS_F_ELECTRICAL)&&!c.requested_rate&&!c.jog_ms);
    return 0;
}
