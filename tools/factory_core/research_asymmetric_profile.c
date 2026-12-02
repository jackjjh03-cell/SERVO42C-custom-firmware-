#include "research_asymmetric_profile.h"

static uint32_t divide(uint32_t a,uint32_t b) {
    uint32_t q=0;
    for(unsigned i=32;i--;)if((a>>i)>=b){a-=b<<i;q|=1u<<i;}
    return q;
}

/* The same midpoint-quantized weights as the deployed symmetric scheduler.
 * For shifts >=8 the floor-quantized 0..255 values occur equally often.
 * Both curves obey f(u)+f(256-u)=256, so their weight sums coincide. */
static uint32_t ascending_sum(uint32_t n,uint8_t shift) {
    return (n<<7)-(shift>=8?n>>1:0);
}
uint8_t asymmetric_begin(AsymmetricProfile *p,uint32_t count,uint8_t rate,
                         uint8_t curve,uint8_t up_shift,uint8_t down_shift) {
    p->denominator=0;
    if(!count||count>102400u||!rate||rate>127u||
       curve<1||curve>2||up_shift>12||down_shift>12)return 0;
    uint32_t up=1u<<up_shift,down=1u<<down_shift;
    uint32_t ramps=ascending_sum(up,up_shift)+(down<<8)-ascending_sum(down,down_shift);
    uint32_t needed=divide(count+rate-1u,rate)<<8;
    uint32_t cruise=needed>ramps?(needed-ramps+255u)>>8:0;
    p->count=count;p->up=(uint16_t)up;p->down=(uint16_t)down;
    p->up_shift=up_shift;p->down_shift=down_shift;p->curve=curve;
    p->cruise_end=up+cruise;p->end=p->cruise_end+down;
    p->denominator=ramps+(cruise<<8);
    p->remainder=0;p->tick=0;
    return 1;
}
uint8_t asymmetric_done(const AsymmetricProfile *p) {
    return !p->denominator||p->tick>=p->end;
}
uint8_t asymmetric_step(AsymmetricProfile *p) {
    if(asymmetric_done(p))return 0;
    uint32_t t=p->tick++,w=256u;
    if(t<p->up||t>=p->cruise_end){
        unsigned rising=t<p->up;
        uint32_t i=rising?t:t-p->cruise_end;
        uint8_t shift=rising?p->up_shift:p->down_shift;
        uint32_t u=((2u*i+1u)<<7)>>shift;
        if(p->curve==2){
            uint32_t x=u<=128u?u:256u-u;
            uint32_t y=(x*x)>>7;
            u=u<=128u?y:256u-y;
        }
        w=rising?u:256u-u;
    }
    uint32_t a=p->remainder+p->count*w,d=p->denominator;
    unsigned q=0;
    /* No heap, floating point, hardware divider, or 64-bit math in ISR.
     * d <= 102400*256+255; d<<6 and a fit uint32_t. */
    for(unsigned i=7;i--;){
        uint32_t v=d<<i;
        if(a>=v){a-=v;q|=1u<<i;}
    }
    p->remainder=a;
    return (uint8_t)q;
}
