#include "calibration_check.h"
#include "phase.h"
#include "settings.h"
#include <assert.h>
#include <stdio.h>
static uint16_t lut[OS_LUT_ENTRIES];
int main(void){
    for(unsigned i=0;i<OS_LUT_ENTRIES;i++)lut[i]=(uint16_t)(i*4u+12345u);
    os_calibration_check c=os_check_calibration(lut,1,1);
    assert(c.flags==3&&c.winding==65536&&c.max_delta==4&&c.forward==16384);
    assert(!os_check_calibration(lut,1,0).flags);
    uint32_t crc=os_calibration_crc(lut);
    assert(crc==0x05b6de1bu);
    assert(os_check_managed_calibration(lut,OS_CAL_VERIFIED,crc,0,0).flags==3);
    assert(!os_check_managed_calibration(lut,OS_CAL_DIRTY,crc,1,1).flags);
    lut[42]++;assert(!os_check_managed_calibration(lut,OS_CAL_VERIFIED,crc,1,1).flags);lut[42]--;
    assert(os_check_managed_calibration(lut,OS_CAL_LEGACY,0,1,1).flags==3);
    /* A local reversal can preserve the net winding of a corrupt legacy
     * LUT. Reject it at boot rather than faulting only after shaft motion. */
    uint16_t saved=lut[10];lut[10]=(uint16_t)(lut[9]-1u);
    c=os_check_calibration(lut,1,1);
    assert(c.winding==65536&&c.reverse==1u&&c.flags==OS_CAL_MARKERS);
    assert(os_check_managed_calibration(lut,OS_CAL_VERIFIED,os_calibration_crc(lut),0,0).flags==OS_CAL_MARKERS);
    lut[10]=saved;
    for(unsigned i=0;i<OS_LUT_ENTRIES;i++)lut[i]=(uint16_t)(12345u-i*4u);
    c=os_check_calibration(lut,1,1);assert(c.flags==3&&c.winding==-65536&&c.reverse==16384);
    lut[10]=(uint16_t)(lut[9]+32768u);c=os_check_calibration(lut,1,1);assert(c.flags&OS_CAL_AMBIGUOUS);
    for(unsigned i=0;i<OS_LUT_ENTRIES;i++)lut[i]=65535u;
    c=os_check_calibration(lut,1,1);assert(c.flags==1&&c.flat==16384&&c.winding==0);
    puts("calibration check passed");return 0;
}
