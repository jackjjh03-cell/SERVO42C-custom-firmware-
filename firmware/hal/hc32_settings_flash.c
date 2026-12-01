#include "settings_flash.h"
static uint32_t read_reg(void *ctx,uint32_t a){(void)ctx;return *(volatile uint32_t *)(uintptr_t)a;}
static void write_reg(void *ctx,uint32_t a,uint32_t v){(void)ctx;*(volatile uint32_t *)(uintptr_t)a=v;}
static uint8_t read_byte(void *ctx,uint32_t a){(void)ctx;return *(volatile uint8_t *)(uintptr_t)a;}
/* Execute the initiating store from SRAM rather than an arbitrary
 * application flash sector. No calls; the caller owns PRIMASK and gates. */
#define RAMFUNC __attribute__((section(".ramfunc"),noinline,used))
static RAMFUNC void erase_trigger(void *ctx,uint32_t a){
    (void)ctx;*(volatile uint8_t *)(uintptr_t)a=0;
    __asm volatile("dsb":::"memory");
    for(unsigned n=0;n<1000000u;n++)if(!(*(volatile uint32_t *)(uintptr_t)0x40020020u&16u))return;
}
static RAMFUNC void program_halfword(void *ctx,uint32_t a,uint16_t v){
    (void)ctx;*(volatile uint16_t *)(uintptr_t)a=v;
    __asm volatile("dsb":::"memory");
    for(unsigned n=0;n<1000000u;n++)if(!(*(volatile uint32_t *)(uintptr_t)0x40020020u&16u))return;
}
os_flash os_hc32_settings_flash(void){return (os_flash){0,read_reg,write_reg,read_byte,erase_trigger,program_halfword,false,0,0,0,0,0,0};}
