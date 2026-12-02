#include "research_asymmetric_profile.h"
#include "factory_profile.h"
#include <assert.h>
#include <stdio.h>
#include <stdint.h>

static void check(uint32_t count,uint8_t rate,uint8_t curve,uint8_t up,uint8_t down) {
    AsymmetricProfile p;
    FactoryProfile old;
    assert(asymmetric_begin(&p,count,rate,curve,up,down));
    if(up==down)assert(factory_profile_begin(&old,count,rate,curve,up));
    uint32_t total=0,ticks=0;
    while(!asymmetric_done(&p)){
        uint8_t n=asymmetric_step(&p);
        assert(n<=rate);
        total+=n;assert(total<=count);
        assert(++ticks<=110592u);
        if(up==down){
            assert(!factory_profile_done(&old));
            assert(n==factory_profile_step(&old));
        }
    }
    assert(total==count&&p.remainder==0&&ticks==p.end);
    assert(asymmetric_step(&p)==0);
    if(up==down)assert(factory_profile_done(&old));
}

int main(void){
    const uint32_t counts[]={1,17,800,102400};
    const uint8_t rates[]={1,5,127};
    for(unsigned c=1;c<=2;c++)
        for(unsigned u=0;u<=12;u++)
            for(unsigned d=0;d<=12;d++)
                for(unsigned n=0;n<sizeof(counts)/sizeof(*counts);n++)
                    for(unsigned r=0;r<sizeof(rates)/sizeof(*rates);r++)
                        check(counts[n],rates[r],c,u,d);
    AsymmetricProfile p;
    assert(!asymmetric_begin(&p,0,1,1,0,0));
    assert(!asymmetric_begin(&p,102401,1,1,0,0));
    assert(!asymmetric_begin(&p,10,128,1,0,0));
    assert(!asymmetric_begin(&p,10,1,0,0,0));
    assert(!asymmetric_begin(&p,10,1,1,13,0));
    assert(!asymmetric_begin(&p,10,1,1,0,13));
    assert(asymmetric_done(&p));
    puts("PASS: asymmetric exact totals, bounded rates and symmetric per-tick parity.");
}
