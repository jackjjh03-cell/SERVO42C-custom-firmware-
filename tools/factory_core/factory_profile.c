#include "factory_profile.h"

/* Bounded software division for initialization only. The MCU current
 * loop owns the hardware divider; do not access it from this scheduler. */
static uint32_t divide(uint32_t a, uint32_t b) {
    uint32_t q=0;
    for (unsigned i=32;i--;) {
        if ((a>>i)>=b) {
            a-=b<<i;
            q|=1u<<i;
        }
    }
    return q;
}

uint8_t factory_profile_begin(FactoryProfile *p, uint32_t count,
                              uint8_t rate, uint8_t curve, uint8_t shift) {
    p->denominator=0;
    if (!count || count>102400u || !rate || rate>127u ||
        curve<1 || curve>2 || shift>12u)return 0;
    uint32_t ramp=1u<<shift;
    uint32_t effective=divide(count+rate-1u,rate);
    if(effective<ramp)effective=ramp;
    p->count=count;
    p->ramp=(uint16_t)ramp;
    p->shift=shift;
    p->curve=curve;
    p->effective=effective;
    p->denominator=effective<<8;
    p->remainder=0;
    p->tick=0;
    return 1;
}

uint8_t factory_profile_done(const FactoryProfile *p) {
    return !p->denominator || p->tick>=p->effective+p->ramp;
}

uint8_t factory_profile_step(FactoryProfile *p) {
    if(factory_profile_done(p))return 0;
    uint32_t t=p->tick++;
    uint32_t w=256u;
    if(t<p->ramp || t>=p->effective) {
        uint32_t i=t<p->ramp?t:t-p->effective;
        uint32_t u=((2u*i+1u)<<7)>>p->shift;
        if(p->curve==2) {
            uint32_t x=u<=128u?u:256u-u;
            uint32_t y=(x*x)>>7;
            u=u<=128u?y:256u-y;
        }
        w=t<p->ramp?u:256u-u;
    }
    uint32_t a=p->remainder+p->count*w;
    uint32_t d=p->denominator;
    unsigned q=0;
    /* The quotient cannot exceed the requested rate (<=127).
     * Seven bounded shifts are substantially cheaper than generic divide.
     * With count <=102400, effective <=102400; d<<6 fits 32 bits. */
    for(unsigned i=7;i--;) {
        uint32_t v=d<<i;
        if(a>=v){a-=v;q|=1u<<i;}
    }
    p->remainder=a;
    return (uint8_t)q;
}
