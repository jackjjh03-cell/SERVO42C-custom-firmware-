#include "factory_limits.h"

static uint8_t inside(const FactoryLimits *l,uint32_t position){
    return position-l->lower<=l->upper-l->lower;
}

/* Commands: 5 capture lower, 6 capture upper, 7 arm, 8 clear.
 * The caller enforces inhibit, idle motion, and valid calibration. */
uint8_t factory_limits_capture(FactoryLimits *l,uint8_t action,uint32_t position){
    if(action==8){l->flags=0;return 1;}
    if(l->flags&(FACTORY_LIMIT_ARMED|FACTORY_LIMIT_FAULT))return 0;
    if(action==5){
        l->lower=position;l->flags=FACTORY_LIMIT_LOW;
        return 1;
    }
    if(action==6 && (l->flags&FACTORY_LIMIT_LOW)){
        uint32_t span=position-l->lower;
        if(!span || span>0x40000000u)return 0;
        l->upper=position;l->flags=FACTORY_LIMIT_LOW|FACTORY_LIMIT_HIGH;
        return 1;
    }
    if(action==7 && l->flags==(FACTORY_LIMIT_LOW|FACTORY_LIMIT_HIGH) && inside(l,position)){
        l->flags|=FACTORY_LIMIT_ARMED;return 1;
    }
    return 0;
}

uint8_t factory_limits_rebase(FactoryLimits *l,uint32_t accumulator,uint16_t fresh_angle){
    if(l->flags&FACTORY_LIMIT_FAULT)return 0;
    if(!(l->flags&FACTORY_LIMIT_ARMED))return 1;
    /* Factory reset_position_state rebases encoder position to one turn.
     * Reconcile the immediately sampled angle with the disabled multi-turn
     * accumulator, rejecting the ambiguous half-turn difference. */
    uint32_t delta=(uint16_t)(fresh_angle-(uint16_t)accumulator);
    if(delta!=32768u){
        uint32_t position=accumulator+(delta<32768u?delta:delta-65536u);
        if(inside(l,position)){
            l->offset=position-fresh_angle;return 1;
        }
    }
    l->flags|=FACTORY_LIMIT_FAULT;return 0;
}

uint8_t factory_limits_check(FactoryLimits *l,uint32_t measured,uint32_t commanded){
    if(l->flags&FACTORY_LIMIT_FAULT)return 0;
    if(!(l->flags&FACTORY_LIMIT_ARMED))return 1;
    if(inside(l,l->offset+measured)&&inside(l,l->offset+commanded))return 1;
    l->flags|=FACTORY_LIMIT_FAULT;return 0;
}
