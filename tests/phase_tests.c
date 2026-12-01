#include "phase.h"
#include <assert.h>
#include <stdio.h>
static uint16_t lut[OS_LUT_ENTRIES];
int main(void){
    uint16_t angle=123;
    lut[0]=0;lut[16383]=65535;
    assert(!os_calibrated_angle(lut,0,1,0,&angle)&&angle==123);
    assert(!os_calibrated_angle(lut,1,0,0,&angle));
    assert(!os_calibrated_angle(lut,1,1,16384,&angle));
    assert(os_calibrated_angle(lut,1,1,0,&angle)&&angle==0);
    assert(os_calibrated_angle(lut,1,1,16383,&angle)&&angle==65535);
    assert(os_electrical_phase(0,0,false,0,50)==0);
    assert(os_electrical_phase(10,65530,true,0,50)==41);
    assert(os_electrical_phase(65530,10,true,0,50)==990);
    assert(os_electrical_phase(100,100,true,INT32_MAX,50)==233);
    assert(os_electrical_phase(100,100,true,INT32_MIN,50)==80);
    assert(os_sine_q14(0)==0&&os_sine_q14(256)==16384&&os_sine_q14(512)==0&&os_sine_q14(768)==-16384);
    for(unsigned i=0;i<1024;i++){
        assert(os_sine_q14((uint16_t)(i+512))==-os_sine_q14((uint16_t)i));
        assert(os_sine_q14((uint16_t)(i+1024))==os_sine_q14((uint16_t)i));
    }
    /* Digest the exact 1280 original V1.1.3 Q14 entries (flash 0x5e16).
     * No per-board settings, calibration or identity are embedded. */
    uint32_t hash=2166136261u;
    for(unsigned i=0;i<1280u;i++){
        uint16_t sample=(uint16_t)os_sine_q14((uint16_t)i);
        hash=(hash^(sample&255u))*16777619u;hash=(hash^(sample>>8))*16777619u;
    }
    assert(hash==0x65f8c59bu);
    /* Recovered factory predict_phase equation, both geometries. */
    const int32_t demands[]={-8000,-6208,-2047,-64,-63,0,63,64,2047,6208,8000};
    const int32_t steps[]={-32768,-1000,-16,-1,0,1,16,1000,32767};
    for(unsigned g=25;g<=50;g+=25)
      for(unsigned a=0;a<65536;a+=17)
        for(unsigned i=0;i<sizeof steps/sizeof steps[0];i++)
          for(unsigned j=0;j<sizeof demands/sizeof demands[0];j++){
            int32_t q=demands[j],adv=((q<0?-q:q)+64)/128;
            if(adv>49)adv=49;
            int32_t predicted=(int32_t)a+steps[i]+(q<0?-adv:adv);
            uint16_t expected=(uint16_t)((((uint32_t)(uint16_t)predicted*g+16)/32)%1024);
            assert(os_electrical_phase((uint16_t)a,(uint16_t)(a-steps[i]),true,q,(uint8_t)g)==expected);
          }
    puts("phase tests passed");return 0;
}
