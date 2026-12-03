#include "factory_profile.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

static void check(uint32_t count, uint8_t rate, uint8_t curve, uint8_t shift) {
    FactoryProfile p;
    assert(factory_profile_begin(&p,count,rate,curve,shift));
    uint32_t total=0,n=0,up=0,down=0;
    while(!factory_profile_done(&p)) {
        uint8_t step=factory_profile_step(&p);
        assert(step<=rate);
        total+=step;
        assert(total<=count);
        if(n<p.ramp)up+=step;
        else if(n>=p.effective)down+=step;
        assert(++n<=106496u);
    }
    assert(n==p.effective+p.ramp);
    assert(total==count && p.remainder==0);
    assert(up<=count && down<=count);
    assert(factory_profile_step(&p)==0);
}
int main(void) {
    const uint32_t counts[]={1,2,3,17,89,127,128,3200,6400,65535,102400};
    const uint8_t rates[]={1,2,3,7,31,63,127};
    for(unsigned c=1;c<=2;c++)
        for(unsigned e=0;e<=12;e++)
            for(unsigned i=0;i<sizeof(counts)/sizeof(*counts);i++)
                for(unsigned j=0;j<sizeof(rates)/sizeof(*rates);j++)
                    check(counts[i],rates[j],c,e);
    uint32_t seed=1234567;
    for(unsigned i=0;i<1000;i++){
        seed=1664525u*seed+1013904223u;
        uint32_t count=1+seed%102400u;
        uint8_t rate=(uint8_t)(1+(seed>>10)%127u);
        check(count,rate,(uint8_t)(1+(seed&1u)),(uint8_t)((seed>>17)%13u));
    }
    FactoryProfile p;
    assert(!factory_profile_begin(&p,0,1,1,1));
    assert(!factory_profile_begin(&p,102401,1,1,1));
    assert(!factory_profile_begin(&p,10,0,1,1));
    assert(!factory_profile_begin(&p,10,128,1,1));
    assert(!factory_profile_begin(&p,10,1,0,1));
    assert(!factory_profile_begin(&p,10,1,3,1));
    assert(!factory_profile_begin(&p,10,1,1,13));
    assert(factory_profile_done(&p));
    puts("PASS: factory finite profile exact pulse totals, rate bounds, finite duration and invalid arguments.");
    return 0;
}
