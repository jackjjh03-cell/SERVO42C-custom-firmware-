#include "feedback_dma.h"
#if defined(__arm__)
#define R(a) ((void)io, *(volatile uint32_t *)(uintptr_t)(a))
#define W(a,v) ((void)io, *(volatile uint32_t *)(uintptr_t)(a)=(v))
#else
#define R(a) io->read(io->ctx,(a))
#define W(a,v) io->write(io->ctx,(a),(v))
#endif
#define F(a,m,v) W((a),(R(a)&~(uint32_t)(m))|((uint32_t)(v)&(uint32_t)(m)))
/* Original startup_prepare.c, clock_adc_config.c and current_feedback.c.
 * Destination replaces only the recovered fixed work-RAM address. The caller
 * configures IRQ 4 before starting, and leaves both power-stage gates closed. */
void os_feedback_dma_start(const os_board_io *io,uint32_t destination){
    F(0x40000c30u,0x1000u,0);F(0x40000d30u,0x1000u,0);
    F(0x40002404u,0x8000u,0);os_feedback_dma_stop(io);
    /* JQR external trigger 1: TIM0. Factory adc_interrupt_mask(1,1).
     * Without this, a startup conversion can complete but periodic PWM-triggered
     * acquisitions never arrive. Enable only after DMA is configured. */
    /* TIM1 is a trigger-start slave, not a reset-on-trigger slave. A flash
     * transaction may leave it running after TIM0 stopped. Restart both
     * counters at the original factory zero/up-count phase, with gates off. */
    F(0x40000c0cu,0x08000000u,0);F(0x40000d0cu,0x08000000u,0);
    F(0x40000c04u,0xffffu,0);F(0x40000d04u,0xffffu,0);
    /* DMA is already disabled before its destination is reconfigured. */
    F(0x40002408u,0x200u,0x200u);F(0x4000244cu,0x300000u,0x200000u);
    /* Factory timer trigger fields, before starting timer 0. */
    F(0x40000c20u,0x93u,0x81u);W(0x40000c14u,0);W(0x40000c14u,0xfffffffeu);
    W(0x40021014u,0);W(0x40021014u,0x08e00001u);
    W(0x40021010u,(R(0x40021010u)&0xe0300000u)|0x12020000u);
    W(0x40021018u,0x40002490u);W(0x4002101cu,destination);
    F(0x40021014u,0x70000u,0);F(0x40021000u,0x80000000u,0x80000000u);
    F(0x40021010u,0x80000000u,0x80000000u);
    F(0x40021014u,0x180000u,0x180000u);F(0x400024bcu,1u,1u);F(0x40000c0cu,1u,1u);
}
/* CONFB bits 19/20 are completion/error interrupt enables, not the DMA
 * channel enable. Receive transfer errors immediately instead of waiting
 * for the next position tick with stale PWM. Mask both during idle pause. */
void os_feedback_dma_pause(const os_board_io *io){F(0x400024bcu,1u,0);F(0x40021014u,0x180000u,0);}
void os_feedback_dma_rearm(const os_board_io *io){
    if((R(0x40021014u)&0x180000u)!=0x180000u){
        F(0x40021014u,0x70000u,0);F(0x400024b4u,0x20u,0);
        F(0x40021014u,0x180000u,0x180000u);F(0x400024bcu,1u,1u);
    }
}
void os_feedback_dma_stop(const os_board_io *io){
    F(0x40021014u,0x180000u,0);F(0x400024bcu,1u,0);
    F(0x40000c0cu,1u,0);F(0x40000d0cu,1u,0);
    /* DDL Adc_JQR_Stop: cancel injected conversions before stopping DMA.
     * Mask error/completion IRQs first; ENS disable can produce HALT. */
    W(0x400024c8u,0);F(0x40021010u,0x80000000u,0);
    F(0x40021014u,0x70000u,0);F(0x400024b4u,0x20u,0);
}
bool os_feedback_dma_complete(const os_board_io *io){
    bool done=((R(0x40021014u)>>16)&7u)==5u;
    F(0x40021014u,0x70000u,0);F(0x400024b4u,0x20u,0);return done;
}
