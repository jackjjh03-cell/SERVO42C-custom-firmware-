#include "factory_limits.h"
#include <assert.h>
#include <stdio.h>
int main(void){
    FactoryLimits l={0};
    assert(factory_limits_check(&l,0,0));
    assert(!factory_limits_capture(&l,6,0));
    assert(factory_limits_capture(&l,5,0xffff0000u));
    assert(!factory_limits_capture(&l,6,0xffff0000u));
    assert(!factory_limits_capture(&l,6,0xfffeffffu));
    assert(factory_limits_capture(&l,6,0x10000u));
    assert(!factory_limits_capture(&l,7,0x20000u));
    assert(factory_limits_capture(&l,7,0xfffffff0u));
    assert(factory_limits_rebase(&l,0xfffffff0u,16u)); /* positive wrap */
    assert(l.offset==0);
    assert(factory_limits_check(&l,16u,0xffff0000u));
    assert(factory_limits_check(&l,0x10000u,0x10000u));
    assert(!factory_limits_check(&l,16u,0x10001u));
    assert(l.flags&FACTORY_LIMIT_FAULT);
    assert(!factory_limits_check(&l,16u,16u));
    assert(!factory_limits_capture(&l,5,0));
    assert(!factory_limits_rebase(&l,16,16));
    assert(factory_limits_capture(&l,8,0));
    assert(l.flags==0);
    assert(factory_limits_capture(&l,5,0));
    assert(factory_limits_capture(&l,6,0x40000000u));
    assert(factory_limits_capture(&l,7,0x10000u));
    assert(factory_limits_rebase(&l,0x10004u,65532u)); /* reverse wrap */
    assert(l.offset==0u);
    assert(!factory_limits_rebase(&l,0x10000u,32768u)); /* ambiguous */
    assert(factory_limits_capture(&l,8,0));
    assert(factory_limits_capture(&l,5,100));
    assert(factory_limits_capture(&l,6,200));
    assert(factory_limits_capture(&l,7,150));
    assert(!factory_limits_rebase(&l,150,201));
    assert(factory_limits_capture(&l,8,0));
    assert(factory_limits_capture(&l,5,0x10010));
    assert(factory_limits_capture(&l,6,0x20020));
    assert(factory_limits_capture(&l,7,0x18000));
    assert(factory_limits_rebase(&l,0x18000,0x8000));
    assert(l.offset==0x10000);
    assert(factory_limits_check(&l,0x8000,0x10020));
    assert(!factory_limits_check(&l,0x0f,0x8000));
    puts("PASS: calibrated travel window, capture ordering, wrap, enable rebase and latched faults.");
}
