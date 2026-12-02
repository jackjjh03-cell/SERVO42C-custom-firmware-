#include "current.h"
#include "phase.h"
#define ADC_MAX 4095u
/* The factory current loop uses HC32's hardware unsigned divider. The
 * target has one serialized current/position owner. Bound the peripheral
 * wait and retain exact software arithmetic on host or hardware timeout. */
__attribute__((noinline)) uint32_t os_current_divide(uint32_t n,uint16_t d){
    if(!d)return 0;
#if defined(__arm__)
#define DIV_REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
    DIV_REG(0x40021810u)&=~1u;
    DIV_REG(0x40021800u)=n;DIV_REG(0x40021804u)=d;
    for(unsigned i=0;i<32u;i++){
        uint32_t status=DIV_REG(0x40021814u);
        if(status&2u)break;
        if(status&1u)return DIV_REG(0x40021808u);
    }
#undef DIV_REG
#endif
    return n/d;
}
static bool valid_offset(uint16_t v){return v>=1861u && v<=2234u;}
void os_offset_begin(os_offset_cal *c){*c=(os_offset_cal){.min={ADC_MAX,ADC_MAX}};}
bool os_offset_add(os_offset_cal *c,uint16_t slot2,uint16_t slot1){
    if(c->count>=OS_CURRENT_OFFSET_SAMPLES || slot2>ADC_MAX || slot1>ADC_MAX){c->invalid=true;return false;}
    uint16_t v[2]={slot2,slot1};
    for(unsigned i=0;i<2;i++){
        c->sum[i]+=v[i];if(v[i]<c->min[i])c->min[i]=v[i];if(v[i]>c->max[i])c->max[i]=v[i];
    }
    c->count++;return true;
}
bool os_offset_finish(const os_offset_cal *c,os_offsets *out){
    if(c->invalid || c->count!=OS_CURRENT_OFFSET_SAMPLES)return false;
    uint16_t a=(uint16_t)((c->sum[0]-c->min[0]-c->max[0]+8u)>>4);
    uint16_t b=(uint16_t)((c->sum[1]-c->min[1]-c->max[1]+8u)>>4);
    if(!valid_offset(a)||!valid_offset(b))return false;
    *out=(os_offsets){a,b};return true;
}
bool os_current_feedback(const os_offsets *o,uint16_t slot2,uint16_t slot1,os_pair *out){
    if(!valid_offset(o->slot2)||!valid_offset(o->slot1)||slot2>ADC_MAX||slot1>ADC_MAX)return false;
    *out=(os_pair){(int32_t)o->slot2-slot2,(int32_t)slot1-o->slot1};return true;
}
/* Native factory rounding, with well-defined unsigned magnitude. */
static int32_t rounded(int32_t n,unsigned bits){
    uint32_t raw=(uint32_t)n,neg=0u-(raw>>31),mag=(raw^neg)-neg;
    uint32_t q=(mag+(1u<<(bits-1u)))>>bits;
    return (int32_t)((q^neg)-neg);
}
static int32_t clamp(int32_t x,int32_t lim){return x>lim?lim:x< -lim?-lim:x;}
void os_pwm_inactive(os_pwm_compare *out){*out=(os_pwm_compare){1200,1200,1200,1200};}
static uint16_t compare_value(int32_t v,uint32_t q,uint16_t limit){
    uint32_t mag=(uint32_t)(v<0?-v:v);
    uint32_t x=((q*mag+512u)&0x3ffffffu)>>10;
    if(x>limit)x=limit;
    return (uint16_t)(OS_PWM_PERIOD-x);
}
/* Native factory rotate -> Q11 gain -> inverse rotate -> compare path.
 * The compact phase table is bit-exact with the original 1280 entries.
 * This kernel is shared by FOC, OPEN, UART/torque, and the calibration sweep.
 * The validated phase entry avoids rechecking sine/cosine and writing a
 * neutral compare structure before overwriting it on every ADC interrupt. */
static void current_kernel(os_pair feedback,os_pair target,int32_t s,int32_t c,
                           uint16_t gain_q11,uint16_t scale_raw,uint16_t compare_limit,
                           os_pwm_compare *out){
    int32_t d=rounded(c*feedback.a+s*feedback.b,14);
    int32_t q=rounded(c*feedback.b-s*feedback.a,14);
    int32_t lim=(int32_t)(((uint32_t)scale_raw*972u+512u)>>10);
    d=clamp(rounded((target.a-d)*gain_q11,11),lim);
    q=clamp(rounded((target.b-q)*gain_q11,11),lim);
    int32_t a=rounded(c*d-s*q,14),b=rounded(s*d+c*q,14);
    /* Exact cache for the serialized target current loop. Never reuse a
     * factor for a different supply reading. Host tests exercise the same
     * arithmetic without global state. */
#if defined(__arm__)
    static uint16_t last_scale;
    static uint32_t last_factor;
    if(last_scale!=scale_raw){
        last_factor=os_current_divide(0x12c000u+scale_raw/2u,scale_raw);
        last_scale=scale_raw;
    }
    uint32_t factor=last_factor;
#else
    uint32_t factor=os_current_divide(0x12c000u+scale_raw/2u,scale_raw);
#endif
    uint16_t x=compare_value(a,factor,compare_limit),y=compare_value(b,factor,compare_limit);
    *out=(os_pwm_compare){a<0?1200u:x,a<0?x:1200u,b<0?y:1200u,b<0?1200u:y};
}
static bool valid_command(os_pair feedback,os_pair target,uint16_t scale_raw,uint16_t compare_limit){
    return scale_raw>=745u&&scale_raw<=ADC_MAX&&compare_limit<=OS_PWM_PERIOD&&
           feedback.a>=-4095&&feedback.a<=4095&&feedback.b>=-4095&&feedback.b<=4095&&
           target.a>=-8000&&target.a<=8000&&target.b>=-8000&&target.b<=8000;
}
bool os_current_step(os_pair feedback,os_pair target,int16_t sin_q14,int16_t cos_q14,
                     uint16_t gain_q11,uint16_t scale_raw,uint16_t compare_limit,os_pwm_compare *out){
    if(!valid_command(feedback,target,scale_raw,compare_limit)||sin_q14< -16384||sin_q14>16384||cos_q14< -16384||cos_q14>16384){
        os_pwm_inactive(out);return false;
    }
    current_kernel(feedback,target,sin_q14,cos_q14,gain_q11,scale_raw,compare_limit,out);return true;
}
bool os_current_phase_step(os_pair feedback,os_pair target,uint16_t phase,
                           uint16_t gain_q11,uint16_t scale_raw,uint16_t compare_limit,os_pwm_compare *out){
    if(!valid_command(feedback,target,scale_raw,compare_limit)){os_pwm_inactive(out);return false;}
    current_kernel(feedback,target,os_sine_q14(phase),os_sine_q14((uint16_t)(phase+256u)),gain_q11,scale_raw,compare_limit,out);return true;
}
