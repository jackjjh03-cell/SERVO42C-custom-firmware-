#include "bringup.h"
uint8_t os_bench_payload(os_controller *c,const os_bench *b,const uint8_t *in,uint8_t *out){
    if(in[4]!=OS_GET_BENCH)return os_dispatch_payload(c,in,out);
    uint8_t *p=out+6;p[0]=OS_OK;
    if(in[5]){p[0]=OS_BAD_LENGTH;return 1;}
    _Static_assert(offsetof(os_bench,scale)==28 && offsetof(os_bench,board_status)==44 &&
                   offsetof(os_bench,flags)==46,"bench wire layout");
    os_wire_copy(p+1,b,47u);
    return 48;
}
size_t os_bench_dispatch(os_controller *c,const os_bench *b,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n))return 0;
    return os_frame_reply(in,out,os_bench_payload(c,b,in,out));
}

static void inc(volatile uint32_t *v){if(*v!=UINT32_MAX)++*v;}
void os_adc_stats_add(volatile os_adc_stats *s,uint16_t scale,uint16_t slot1,uint16_t slot2){
    if(scale>4095u||slot1>4095u||slot2>4095u)return;
    if(!s->samples){
        s->scale_min=s->scale_max=scale;
        s->slot1_min=s->slot1_max=slot1;
        s->slot2_min=s->slot2_max=slot2;
    }else{
        if(scale<s->scale_min)s->scale_min=scale;
        if(scale>s->scale_max)s->scale_max=scale;
        if(slot1<s->slot1_min)s->slot1_min=slot1;
        if(slot1>s->slot1_max)s->slot1_max=slot1;
        if(slot2<s->slot2_min)s->slot2_min=slot2;
        if(slot2>s->slot2_max)s->slot2_max=slot2;
    }
    inc(&s->samples);
    if(scale<745u)inc(&s->low_scale);
    if(!slot1||slot1==4095u)inc(&s->slot1_rail);
    if(!slot2||slot2==4095u)inc(&s->slot2_rail);
}
size_t os_adc_stats_reply(const os_adc_stats *s,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n)||in[4]!=OS_GET_ADC_STATS)return 0;
    out[6]=OS_OK;
    if(in[5]){out[6]=OS_BAD_LENGTH;return os_frame_reply(in,out,1);}
    os_wire_put32(out+7,s->samples);os_wire_put32(out+11,s->low_scale);
    os_wire_put32(out+15,s->slot1_rail);os_wire_put32(out+19,s->slot2_rail);
    os_wire_put16(out+23,s->scale_min);os_wire_put16(out+25,s->scale_max);
    os_wire_put16(out+27,s->slot1_min);os_wire_put16(out+29,s->slot1_max);
    os_wire_put16(out+31,s->slot2_min);os_wire_put16(out+33,s->slot2_max);
    return os_frame_reply(in,out,29);
}

void os_bench_event_add(volatile os_bench_event *e,uint32_t tick,uint32_t status,uint32_t scale,uint32_t slot1,uint32_t slot2,uint32_t prior_samples){
    if(e->reason||!status)return;
    uint32_t reason=status!=5u?1u:scale>4095u||slot1>4095u||slot2>4095u?2u:
        (scale<745u?4u:0u)|((!slot1||slot1==4095u)?8u:0u)|((!slot2||slot2==4095u)?16u:0u);
    if(!reason)return;
    e->tick=tick;e->dma_status=status;e->scale=status==5u?scale:0;
    e->slot1=status==5u?slot1:0;e->slot2=status==5u?slot2:0;e->prior_samples=prior_samples;e->reason=reason;
}
size_t os_bench_event_reply(const os_bench_event *e,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n)||in[4]!=OS_GET_BENCH_EVENT)return 0;
    out[6]=OS_OK;
    if(in[5]){out[6]=OS_BAD_LENGTH;return os_frame_reply(in,out,1);}
    os_wire_put32(out+7,e->reason);os_wire_put32(out+11,e->tick);os_wire_put32(out+15,e->dma_status);
    os_wire_put32(out+19,e->scale);os_wire_put32(out+23,e->slot1);os_wire_put32(out+27,e->slot2);
    os_wire_put32(out+31,e->prior_samples);return os_frame_reply(in,out,29);
}

static bool rail(uint32_t v){return v==0u||v==4095u;}
void os_adc_capture_add(os_adc_capture *c,const os_adc_record *r){
    if(c->frozen)return;
    c->rows[c->next]=*r;c->next=(c->next+1u)&(OS_ADC_HISTORY_COUNT-1u);
    if(c->count<OS_ADC_HISTORY_COUNT)c->count++;
    if(c->total!=UINT32_MAX)c->total++;
    unsigned status=(r->dma_control>>16)&7u;
    uint32_t reason=status!=5u?1u:
        (r->scale>4095u||r->slot1>4095u||r->slot2>4095u?2u:0u)|
        (rail(r->slot1)?8u:0u)|(rail(r->slot2)?16u:0u)|
        (rail(r->direct1)||rail(r->direct2)?32u:0u)|
        (r->direct0>4095u||r->direct1>4095u||r->direct2>4095u?64u:0u);
    /* Low motor supply alone is recorded by lifetime stats, not a reason
     * to discard all future history of actual rail/error incidents. */
    if(reason){c->reason=reason;c->frozen=true;}
}
size_t os_adc_capture_reply(os_adc_capture *c,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n))return 0;
    out[6]=OS_BAD_LENGTH;
    if(in[4]==OS_ADC_HISTORY&&!in[5]){
        c->frozen=true;out[6]=OS_OK;
        os_wire_put32(out+7,c->count);os_wire_put32(out+11,c->reason);os_wire_put32(out+15,c->total);
        return os_frame_reply(in,out,13);
    }
    if(in[4]==OS_ADC_HISTORY_READ&&in[5]==1u){
        if(!c->frozen||in[6]>=c->count){out[6]=OS_REJECTED;return os_frame_reply(in,out,1);}
        unsigned index=(c->next+OS_ADC_HISTORY_COUNT-c->count+in[6])&(OS_ADC_HISTORY_COUNT-1u);
        _Static_assert(sizeof(os_adc_record)==44,"ADC capture wire layout");
        out[6]=OS_OK;os_wire_copy(out+7,&c->rows[index],44u);return os_frame_reply(in,out,45);
    }
    return os_frame_reply(in,out,1);
}
