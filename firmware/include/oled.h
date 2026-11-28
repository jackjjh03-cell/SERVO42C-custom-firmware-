#ifndef OS_OLED_H
#define OS_OLED_H
#include "board.h"
#include "bringup.h"
/* Stock display: 72 x 40 pixels, five pages, column offset 28. */
typedef struct {
    int32_t position;
    uint32_t faults,adc_errors,encoder_errors;
    uint16_t load,raw_angle;
    uint8_t state,mode,board_status,flags;
} os_oled_view;
/* flags: bit0 reference, bit1 PWM gate, bit2 interpreted enable. */
bool os_oled_init(const os_board_io *io,uint32_t peripheral_hz);
bool os_oled_page(const os_board_io *io,unsigned page,const uint8_t pixels[72]);
void os_oled_render(const os_oled_view *v,uint8_t screen,unsigned page,uint8_t pixels[72]);
/* Menu opens/closes list; Next scrolls; Enter selects the highlighted top item. */
enum {OS_OLED_STATUS,OS_OLED_DIAG,OS_OLED_SETUP};
enum {OS_OLED_NONE,OS_OLED_MODE,OS_OLED_ACK};
typedef struct {uint8_t previous,stable,screen,selected,return_screen;} os_oled_buttons;
uint8_t os_oled_button_sample(os_oled_buttons *b,uint8_t pressed);
/* Acquisition-only pages: no setup or motion actions. */
enum {OS_BENCH_OVERVIEW,OS_BENCH_ENCODER,OS_BENCH_POWER,OS_BENCH_INPUT,OS_BENCH_PAGE_COUNT,OS_BENCH_MENU=OS_BENCH_PAGE_COUNT};
bool os_oled_bench_buttons(os_oled_buttons *b,uint8_t pressed);
void os_oled_bench_render(const os_bench *b,uint8_t calibration_flags,uint32_t faults,uint8_t screen,unsigned page,uint8_t pixels[72]);
void os_oled_menu_render(uint8_t selected,bool diagnostic,unsigned page,uint8_t pixels[72]);
void os_board_oled_pins(const os_board_io *io);
#endif
