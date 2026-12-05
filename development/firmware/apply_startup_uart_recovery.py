#!/usr/bin/env python3
"""Keep motor resume, UART transport, and encoder acquisition independent."""
from pathlib import Path
import re
import sys
from apply_trajectory_research import replace

# Check the factory interpolation quotient by its remainder, walking each
# knot interval once. At shared endpoints the factory's signed rounding
# can add one count when the raw interval is exactly -1.
CALIBRATION_LOAD_CHECK='''    if(!studio_calibration_valid())return 0;
    extern uint32_t factory_divide(uint32_t,uint32_t);
    uint32_t raw=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+398u);
    uint32_t phase=(199u*8192u+12u)/25u;
    for(unsigned i=0;i<200;i++){
        uint32_t knot=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*i);
        uint32_t angle=factory_divide(i*8192u+12u,25u);
        if((uint16_t)(RAM16(CALIBRATION_LUT_BASE+2u*knot)-angle)>1u)return 0;
        int32_t delta=(int16_t)((knot-raw)<<2)>>2;
        uint32_t length=(uint32_t)(delta<0?-delta:delta);
        uint32_t numerator=(length+(delta<0))>>1;
        uint32_t span=(uint16_t)(angle-phase);
        for(unsigned j=1;j<length;j++){
            raw+=(delta<0?-1u:1u);
            numerator+=span;
            int32_t quotient=(int16_t)(RAM16(CALIBRATION_LUT_BASE+2u*(raw&16383u))-phase);
            if(numerator-(uint32_t)(quotient*(int32_t)length)>=length)return 0;
        }
        raw=knot;
        phase=angle;
    }
'''

def apply_initial_setup_confirmation(root):
    path = "factory/src/boot_validation.c"
    comment = "/* Wait for startup power and feedback thresholds."
    replace(root, path, comment, '''extern uint32_t gpio_read_input_bit(uint32_t, uint32_t);
static __attribute__((noinline)) void wait_setup_button(unsigned released) {
    do {
        while (gpio_read_input_bit(0, 10)!=released) {}
        factory_delay_ms(20);
    } while (gpio_read_input_bit(0, 10)!=released);
}
/* An erased OPEN journal without calibration cannot be distinguished from
 * first commissioning. Require a fresh onboard confirmation before PWM. */
static __attribute__((noinline)) void confirm_initial_setup(void) {
    RAM8(WORK_RAM(WS_MOTION_FEEDBACK))=6;
    display_three_lines(TEXT_ADDR("No config"), TEXT_ADDR("Press ENT"), TEXT_ADDR("To set up"));
    wait_setup_button(1);
    wait_setup_button(0);
    wait_setup_button(1);
    RAM8(WORK_RAM(WS_MOTION_FEEDBACK))=5;
}
'''+comment)
    replace(root, path, "    start_feedback_capture();",
            "    if (RAM8(WORK_RAM(WS_MOTION_FEEDBACK))==5)confirm_initial_setup();\n    start_feedback_capture();")

    # Retain every display name and string, including its terminator, while
    # using one flash object for each byte-identical message.
    assets = root/"factory/src/layout_assets.c"
    bodies = {}

    def share_message(match):
        name, literal = match.groups()
        target = bodies.setdefault(literal, name)
        if target == name:
            return match[0]
        return 'extern const char {}[sizeof {}] __attribute__((alias("{}")));'.format(name, target, target)

    pattern = r'^const char (msg_\w+)\[\] = ("[^"\n]*");$'
    original = assets.read_text(encoding="utf-8")
    assets.write_text(re.sub(pattern, share_message, original, flags=re.M), encoding="utf-8")

def apply_model_stack_guard(root):
    model = "factory/tests/integration.py"
    replace(root, model, "class VM(M3Thumb):\n", "class VM(M3Thumb):\n stack_floor=0x20000a54\n")
    replace(root, model, '''   if p==0xfffffffc:return
   self.r[15]=p;self.low_sp=min(self.low_sp,self.r[13]);assert self.r[13]>=0x20000a54,'stack overlaps legacy workspace';self.steps+=1;p=self.step(p)
''', '''   sp=self.r[13]
   self.low_sp=min(self.low_sp,sp)
   assert sp>=self.stack_floor,f'modeled SP 0x{sp:08x} below linked stack floor 0x{self.stack_floor:08x}'
   if p==0xfffffffc:return
   self.r[15]=p;self.steps+=1;p=self.step(p)
''')
    suite = "tools/test_sysinfo.py"
    replace(root, suite, "from integration import VM,put", "from integration import VM as ThumbVM,put")
    replace(root, suite, " ram=bytearray(8192);keys=[0,0];display=[]", ''' class VM(ThumbVM):
  stack_floor=syms['__stack_floor']

 # The model must allow the first stack address and reject one word
 # below it, even when that word is still above the legacy workspace.
 guard=VM(flash,{0xc0:(2,'mov','sp, r0'),0xc2:(2,'bx','lr')},bytearray(8192),{})
 guard.r[0]=VM.stack_floor
 guard.execute(0xc0)
 guard.r[0]=VM.stack_floor-4
 try:guard.execute(0xc0)
 except AssertionError as exc:
  assert 'below linked stack floor' in str(exc),exc
 else:raise AssertionError('model accepted an SP below the linked stack floor')
 print('PASS: compiled-path model stack guard uses the linked floor and rejects a one-word overlap.')
 ram=bytearray(8192);keys=[0,0];display=[]''')

def apply_restore_transaction(root):
    def rep(path, old, new):
        replace(root, "factory/"+path, old, new)

    # Reuse the exact blank-boot defaults and preserve the selected journal
    # slot during an explicit Restore. The ordinary commit appends when it can.
    settings = "src/settings.c"
    body = (root/"factory"/settings).read_text(encoding="utf-8")
    first = body.index("        static const SettingsRecord defaults=")
    last = body.index("    }\n    LIVE->motion_saved_raw", first)
    defaults = body[first:last]
    rep(settings, defaults, "        factory_stage_defaults();\n        return;\n")
    declaration = "/* defaults from the binary, NOT necessarily the live user configuration. */"
    stage = "\n".join(line[4:] for line in defaults.splitlines())
    rep(settings, declaration, """/* Stage factory defaults without reading or modifying flash. */
__attribute__((noinline)) void factory_stage_defaults(void) {
"""+stage+"\n    copy_runtime_settings();\n}\n"+declaration)

    # Commit callers that need a result use it. Existing callers still run
    # the same write, re-read and output sequence.
    rep("include/factory_layout.h", "void factory_commit(void);", "uint32_t factory_commit(void);")
    rep("src/control_flow.c", ", factory_commit(void),", ",")
    rep(settings, "void factory_commit(void) {", "uint32_t factory_commit(void) {")
    rep(settings, "    if(studio_storage_fault)return;", "    if(studio_storage_fault)return 0;")
    rep(settings, "        fault_indicator_write(1);\n        return;", "        fault_indicator_write(1);\n        return 0;")
    rep(settings, " #undef CONTROL_STATE\n}", " #undef CONTROL_STATE\n    return 1;\n}")
    rep("src/startup_prepare.c", "        factory_commit();", "        if(!factory_commit())return 0;")

    rep("src/interface.c", """void factory_restore(void) {
    factory_pause_control();
    factory_flash_erase(SETTINGS_PAGE);
    load_or_initialize_settings();
    factory_commit();
    display_three_lines(TEXT_ADDR(msg_restore_reload), TEXT_ADDR(msg_restore_ok), TEXT_ADDR(msg_restore_blank));
    factory_delay_ms(1200);
}""", """__attribute__((noinline)) uint32_t factory_restore(void) {
    extern void factory_stage_defaults(void);
    factory_pause_control();
    factory_stage_defaults();
    if(!factory_commit())return 0;
    display_three_lines(TEXT_ADDR(msg_restore_reload), TEXT_ADDR(msg_restore_ok), TEXT_ADDR(msg_restore_blank));
    factory_delay_ms(1200);
    return 1;
}""")
    rep("src/layout_startup_data.c", "extern void factory_restore(void);", "extern uint32_t factory_restore(void);")
    rep("src/commands.c", "extern void factory_start_reply(void), factory_restore(void), factory_stop(void);",
        "extern void factory_start_reply(void), factory_stop(void);\nextern uint32_t factory_restore(void);")
    rep("src/commands.c", "    case 0x3F: factory_restore();\n        result=1;", "    case 0x3F: result=factory_restore();")

def apply(root):
    apply_model_stack_guard(root)
    def rep(p,a,b):replace(root,p,a,b)
    src="factory/src/"
    rep(src+"board_io.c","    uint32_t cfg[4];","    uart_disable();\n    uint32_t cfg[4];")
    rep(src+"board_io.c","    uart_disable();\n    uint32_t cfg[4];",'''    extern void uart_start_rx_timer(void);
    uart_disable();
    uart_start_rx_timer();
    uint32_t cfg[4];''')
    rep(src+"board_io.c","if (magnet_lock || studio_uart_disabled || !LIVE->uart_baud)",
        "if (studio_uart_disabled || !LIVE->uart_baud)")
    rep(src+"menu.c","    }else if(was_disabled)factory_apply_uart();",
        "    }else if(was_disabled || (studio_local_busy && !RAM8(WORK_RAM(WS_UART_MOTION_STATE))))factory_apply_uart();")
    rep(src+"settings.c","    if (CHANGE_REASON==3 && !RAM32(WORK_RAM(WS_STARTUP_FLAG)))factory_apply_uart();",
        "    if (CHANGE_REASON==3)factory_apply_uart();")
    # Stop the native loop before touching temporary calibration settings,
    # even when a local FOC drive is already holding. Move the existing
    # UART-only pause earlier and make it unconditional; no new storage.
    rep(src+"calibration_work.c","    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));",
        "    factory_pause_control();\n    uint16_t m=RAM16(WORK_RAM(WS_RUNTIME_SETTINGS)), c=RAM16(WORK_RAM(WS_EXTRA_SETTINGS));")
    rep(src+"calibration_work.c","        factory_stop();\n        factory_pause_control();\n        display_three_lines","        factory_stop();\n        display_three_lines")
    rep(src+"control_flow.c","    restart_auxiliary_timer();\n    factory_uart_tx_end();","    restart_auxiliary_timer();")
    rep(src+"control_flow.c", "        reset_position_state();\n        /* A serial inhibit",
        "        timer2_pause_irq();\n        clock_adc_stop();\n        clear_timer_output_field();\n        reset_position_state();\n        /* A serial inhibit")
    rep(src+"control_flow.c","        if (LIVE->enable_mode!=2 && read_enable_state()!=RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE)))factory_refresh_mode();",'''        if (LIVE->enable_mode!=2 && read_enable_state()!=RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))) {
            if(read_enable_state())RAM8(WORK_RAM(WS_MODE_REFRESH_PENDING))=1;
            else factory_refresh_mode();
        }''')
    rep(src+"application_flow.c","    RAM32(0x4000580cu)&=~0x400u;\n    RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;",'''    uint32_t gate=RAM32(0x4000580cu)&0x400u;
    RAM32(0x4000580cu)&=~0x400u;
    RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;''')
    rep(src+"application_flow.c","    RAM32(0x4000580cu)|=0x400u;\n    RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))","    RAM32(0x4000580cu)|=gate;\n    RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))")
    rep(src+"menu_navigation.c","        studio_local_busy=1;\n        if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=6)return;",
        "        if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=6)return;\n        studio_local_busy=1;")
    rep(src+"encoder.c","    if (RAM16(CALIBRATION_KNOT_VALID)!=1||RAM16(CALIBRATION_LUT_VALID)!=1)return 0;",'''    extern uint32_t studio_calibration_valid(void);
    RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=0;
    RAM32(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=0;
    if (RAM16(CALIBRATION_KNOT_VALID)!=1||RAM16(CALIBRATION_LUT_VALID)!=1)return 0;''')
    rep(src+"encoder.c","    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;",CALIBRATION_LOAD_CHECK+"    RAM16(WORK_RAM(WS_CALIBRATION_KNOT_VALID))=1;")
    rep(src+"encoder_io.c",'static __attribute__((noinline)) int read_pair(uint32_t *hi, uint32_t *lo) {\n    SPI_SELECT=0;',r'''static __attribute__((noinline)) int read_pair(uint32_t *hi, uint32_t *lo) {
    uint32_t irq_mask;
    __asm__ volatile("mrs %0, primask\n\tcpsid i" : "=r"(irq_mask) :: "memory");
    SPI_SELECT=0;''')
    rep(src+"encoder_io.c",'    SPI_SELECT=1;\n    return 1;\nfailed:\n    SPI_SELECT=1;\n    return 0;',r'''    SPI_SELECT=1;
    __asm__ volatile("msr primask, %0" :: "r"(irq_mask) : "memory");
    return 1;
failed:
    SPI_SELECT=1;
    __asm__ volatile("msr primask, %0" :: "r"(irq_mask) : "memory");
    return 0;''')
    rep("factory/tests/thumb_model.py","  if op in ('sxth','sxtb'):",'''  if op=='mrs' and a[1].lower()=='primask':self.r[r]=getattr(self,'primask',0)
  elif op=='msr' and a[0].lower()=='primask':self.primask=self.val(a[1],p)&1
  elif op=='cpsid' and arg=='i':self.primask=1
  elif op=='cpsie' and arg=='i':self.primask=0
  elif op in ('sxth','sxtb'):''')
    # A cold restart must hold the present position, never restore a
    # previously saved continuous run or initiate automatic origin travel.
    # Keep manual Goto Origin and normal L/H/Hold controls intact.
    rep(src+"startup_prepare.c",'''    if (LIVE->control_mode==2&&LIVE->motion_saved_raw!=65535) {
        RAM32(WORK_RAM(0x061cu))=0;
        RAM8(WORK_RAM(WS_UART_MOTION_STATE))=1;
        RAM32(WORK_RAM(WS_UART_TARGET_LOW))=0;
        RAM32(WORK_RAM(WS_UART_TARGET_HIGH))=0;
        RAM8(WORK_RAM(WS_UART_MOTION_DIRECTION))=(uint8_t)(LIVE->motion_saved_raw>>15);
        RAM16(WORK_RAM(WS_UART_MOTION_SPEED))=LIVE->motion_saved_raw&32767u;
        RAM16(WORK_RAM(0x061au))=(uint16_t)factory_divide(RAM16(WORK_RAM(WS_UART_MOTION_SPEED)), LIVE->microsteps);
        RAM16(WORK_RAM(WS_UART_PULSE_COUNTER))=RAM16(state+2);
        factory_timer_reload(2, 0xfe89);
        factory_timer_start(2);
    }
''',"")
    rep(src+"settings.c","    copy_runtime_settings();\n}\n\n/* Persistent settings transaction.",
        "    LIVE->motion_saved_raw=65535u; /* never restore a previous run at power-on */\n    copy_runtime_settings();\n}\n\n/* Persistent settings transaction.")
    rep(src+"application_ui.c","    if(LIVE->control_mode!=2)origin_return(1);\n","")
    rep(src+"settings.c",'''/* scan backward, testing the first halfword (not the valid flag). */
__attribute__((used,noinline)) void select_settings_record(void) {
    RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))=SETTINGS_PAGE;
    for (unsigned i=7;i>0;i--) {
        uint32_t a=SETTINGS_PAGE+64*i;
        if (RAM16(a+54)==1 && RAM16(a)!=0xffffu) {
            RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))=a;
            return;
        }
    }
}''','''/* Select the newest committed record with supported motor settings. */
__attribute__((used,noinline)) void select_settings_record(void) {
    RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))=0;
    for (unsigned i=SETTINGS_RECORD_COUNT;i--;) {
        uint32_t a=SETTINGS_PAGE+SETTINGS_RECORD_BYTES*i;
        volatile const SettingsRecord *r=PTR(SettingsRecord,a);
        if (r->valid==1 && (uint32_t)(r->runtime.microsteps-1)<256u &&
            r->runtime.alternate_microsteps<=256 && r->runtime.enable_mode<=2 &&
            r->runtime.control_mode<=2 &&
            (r->runtime.direction|r->runtime.autosdd|r->runtime.protection|r->runtime.interpolation)<=1 &&
            (r->motor.motor_geometry==25 || r->motor.motor_geometry==50) &&
            r->motor.current_raw<=2400 && r->motor.half_current_raw<=1200 &&
            r->runtime.torque_raw<=1200) {
            RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))=a;
            return;
        }
    }
}''')
    rep(src+"settings.c",'''    if (RAM16(RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))+54)==1) {
        read_active_settings_record();
    }
    else {
        static const SettingsRecord defaults={''','''    if (RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))) {
        read_active_settings_record();
    }
    else {
        extern volatile uint8_t studio_storage_fault;
        for(uint32_t a=SETTINGS_PAGE;a<CALIBRATION_KNOT_PAGE;a+=2) {
            if(RAM16(a)!=65535u){studio_storage_fault=1;break;}
        }
        /* Calibration markers distinguish a previously commissioned unit
         * from a new board after the settings-page erase completed. */
        if(RAM16(CALIBRATION_KNOT_VALID)==1 || RAM16(CALIBRATION_LUT_VALID)==1)studio_storage_fault=1;
        RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))=SETTINGS_PAGE;
        static const SettingsRecord defaults={''')
    rep(src+"startup_prepare.c","        load_or_initialize_settings();\n",'''        load_or_initialize_settings();
        extern volatile uint8_t studio_storage_fault;
        extern void studio_uart_defaults(void), factory_apply_uart(void);
        /* Initialize UART before the original ADC and encoder waits.
         * Leave the factory default baud in the first settings record. */
        uint32_t baud=LIVE->uart_baud;
        studio_uart_defaults();
        if(!(RAM32(0x40000004u)&3u))factory_apply_uart();
        if(studio_storage_fault)return 0;
        if(RAM16(RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS))+54)!=1)LIVE->uart_baud=baud;
''')
    rep(src+"application_ui.c",'''    /* Disable motor, step-input, ADC and UART interrupt paths before UI access. */
    RAM32(0xe000e180u)=0x01000072u;
    RAM32(0xe000e280u)=0x01000072u;''','''    /* Disable motor, step-input and ADC IRQs. Keep diagnostic UART RX/TX. */
    RAM32(0xe000e180u)=0x01000032u;
    RAM32(0xe000e280u)=0x01000032u;''')
    rep(src+"application_ui.c","    factory_refresh_mode();\n    uart_disable();","    factory_refresh_mode();")
    rep(src+"application_ui.c","    RAM8(STATE)=2;\n    while (RAM8(STATE))","    RAM8(STATE)=5;\n    while (RAM8(STATE))")
    rep(src+"sysinfo.c","    if(index>=sizeof(fields)/sizeof(fields[0]))return 0xffffffffu;",'''    if(index==0xceu)return 0x42555331u; /* BUS1: foreign-frame isolation and RX recovery */
    if(index==39u)return RAM8(WORK_RAM(WS_MOTION_FEEDBACK))|(RAM8(WORK_RAM(WS_STARTUP_FLAG))<<7);
    if(index==1u && RAM8(WORK_RAM(WS_STARTUP_FLAG)) && !LIVE->uart_baud)return 115200u;
    if(index>=sizeof(fields)/sizeof(fields[0]))return 0xffffffffu;''')
    rep(src+"uart.c",'''                if (!studio_owned && RAM8(WORK_RAM(WS_UART_MOTION_STATE))==2 && (UART->rx[1]==0xFD || UART->rx[1]==0xF6))RAM8(WORK_RAM(WS_UART_MOTION_STATE))=0;
''',"")
    rep(src+"uart.c","extern volatile uint8_t studio_owned;",'''/* HC32L13x Rev2.50 sections 3.5.9 and 14.4. The factory enables
 * the shared basic-timer clock; physical TIM2 is otherwise unused.
 * Reload mode at PCLK/256 expires in at least 32 ms with no IRQ or pin output.
 * UIF latches across overflow so very long pauses cannot alias a new frame. */
#define RX_TIMER 0x40000e00u
#define RX_TIMER_RELOAD (65536u-6000u)
void uart_start_rx_timer(void) {
    uint32_t control=RAM32(RX_TIMER+0x0cu)&~0x377fu;
    RAM32(RX_TIMER+0x0cu)=control;
    RAM32(RX_TIMER+0x00u)=RX_TIMER_RELOAD;
    RAM32(RX_TIMER+0x04u)=RX_TIMER_RELOAD;
    RAM32(RX_TIMER+0x14u)=~1u;
    RAM32(RX_TIMER+0x0cu)=control|0x73u;
}''')
    rep(src+"uart.c","    if (RAM32(0x40000010)&2u) {","    uint32_t status=RAM32(0x40000010);\n    if (status&2u) {")
    rep(src+"uart.c",'''    } else if (RAM32(0x40000010)&1u) {
        uint8_t b=(uint8_t)RAM32(0x40000000);
        if (!UART->ready) {
            uart_receive_byte(UART, LIVE->uart_address, b);
            if (UART->ready) {
                factory_dispatch();
            }
        }
        RAM32(0x40000014)&=~1u;
    }''','''    } else if (status&21u) {
        /* UART FE and PE invalidate the received byte, even when its
         * data bits would complete a checksum (Rev2.50 sections 21.4.5–6). */
        uint8_t b=(uint8_t)RAM32(0x40000000);
        if (!UART->ready) {
            if(status&20u)uart_reset_rx();
            else{
                if(RAM32(RX_TIMER+0x10u)&1u)UART->count=0;
                RAM32(RX_TIMER+0x04u)=RX_TIMER_RELOAD;
                RAM32(RX_TIMER+0x14u)=~1u;
                uart_receive_byte(UART, LIVE->uart_address, b);
                if(UART->ready)factory_dispatch();
            }
        }
        RAM32(0x40000014)&=~(1u|(status&20u));
    }''')
    rep(src+"commands.c",'''    extern volatile uint8_t studio_local_busy;
    if(studio_local_busy && !(op==0x8d || (op>=0x30 && op<=0x3a) ||
       op==0x3e || (op==0x8e && !v) ||''','''    extern volatile uint8_t studio_local_busy, studio_storage_fault;
    unsigned read_only=op==0x8d || (op>=0x30 && op<=0x3a) || op==0x3e;
    if(!read_only && (RAM32(WORK_RAM(WS_STARTUP_FLAG)) ||
       (studio_storage_fault && op!=0xab && (op!=0x8e || v)))){reply(0,1);return;}
    if(!studio_owned && MOTION_MODE==2 && (op==0xfd || op==0xf6))MOTION_MODE=0;
    if(studio_local_busy && !(read_only || (op==0x8e && !v) ||''')
    rep(src+"commands.c",'''    if(studio_owned && MOTION_MODE==1 && !(op==0x8d || (op>=0x30 && op<=0x3a) ||
       op==0x3e || op==0xf6''','''    if(studio_owned && MOTION_MODE==1 && !(read_only || op==0xf6''')
    rep(src+"application_ui.c",'''    factory_apply_uart();
    initialize_motion_tick();
    initialize_step_inputs();''','''    extern volatile uint8_t studio_storage_fault;
    if(studio_storage_fault){
        extern void factory_pause_control(void);
        factory_pause_control();
        fault_indicator_write(1);
    }
    factory_apply_uart();
    if(!studio_storage_fault){
        initialize_motion_tick();
        initialize_step_inputs();
    }''')
    t="tools/test_sysinfo.py"
    rep(t,"  if idx==0xe7:want=0x55415231","  if idx==0xce:want=0x42555331\n  if idx==0xe7:want=0x55415231")
    rep(t,"(0xfe,0x4f533432),(0xe7,0x55415231)):",
          "(0xfe,0x4f533432),(0xe7,0x55415231),(0xce,0x42555331)):")
    rep(t,''' put(ff,0x7c00,16,2);put(ff,0x7c36,1,2)
 put(ff,0x7c40,32,2);put(ff,0x7c76,1,2)''',''' # Supply a complete settings payload in both committed slots.
 for record,steps in ((0x7c00,16),(0x7c40,32)):
  ff[record:record+56]=bytes(56)
  put(ff,record,steps,2);put(ff,record+32,25,2);put(ff,record+54,1,2)''')
    anchor=" print('PASS: native serial settings persist and reload in every mode, both standalone and Studio-owned; alternate microsteps and derived scale verified.')"
    rep(t,anchor,anchor+'''
 # Cold reload cancels persisted motion without changing flash.
 board=settings_board(2,0)
 assert setting_packet(board,0x85,[2])==1
 saved=bytearray(board.flash);record=board.read(BASE+4,4)
 for raw in (0,1,127,0x8001,0xfffe):
  put(saved,record+22,raw,2)
  boot=FlashVM(saved,ins,bytearray(8192),{})
  boot.execute(addr('load_or_initialize_settings'))
  assert boot.read(BASE+0x742,2)==65535 and boot.read(BASE+0x6f4+22,2)==65535
  assert boot.ram[0x735]==2 and boot.ram[0x734]==2
  assert not boot.ram[0x13] and not boot.ram[0x5e2] and not boot.operations
  assert bytes(boot.flash)==bytes(saved)
 print('PASS: persisted legacy motion is cancelled at cold reload without modifying flash or EN/mode settings.')''')
    anchor=" print('PASS: persisted legacy motion is cancelled at cold reload without modifying flash or EN/mode settings.')"
    rep(t,anchor,anchor+'''
 # Use a real committed settings record. A valid marker alone must not
 # select malformed data, and an invalid page must not commission a motor.
 good=bytes(saved[record:record+64])
 for offset,width,value in ((0,2,0),(0,2,257),(2,2,65535),(4,1,2),(8,1,255),
                            (9,1,3),(10,1,2),(11,1,2),(12,1,2),(26,2,1201),
                            (28,2,2401),(30,2,1201),(32,2,0),(32,2,26)):
  page=bytearray(saved)
  page[0x7c00:0x7e00]=b'\\xff'*512
  page[0x7c00:0x7c40]=page[0x7dc0:0x7e00]=good
  put(page,0x7dc0+offset,value,width)
  boot=FlashVM(page,ins,bytearray(8192),{})
  boot.execute(addr('load_or_initialize_settings'))
  assert boot.read(BASE+4,4)==0x7c00 and not boot.ram[sf],(offset,value)
  assert boot.ram[0x734]==2 and boot.ram[0x735]==2
  page[0x7c00:0x7c40]=b'\\xff'*64
  boot=FlashVM(page,ins,bytearray(8192),{})
  boot.execute(addr('load_or_initialize_settings'))
  assert boot.ram[sf] and boot.read(BASE+0x72c,2)==16
  boot.execute(addr('read_enable_state'))
  assert not boot.r[0] and not boot.operations and bytes(boot.flash)==bytes(page)
 # A partially programmed page with no marker also boots into fault status.
 page[0x7dc0:0x7e00]=b'\\xff'*64
 put(page,0x7dc0,16,2)
 boot=FlashVM(page,ins,bytearray(8192),{g:0x1000 for g in gates})
 boot.callbacks.update({
  addr('boot_banner'):('banner',lambda v:None),
  addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
 boot.execute(addr('factory_startup_diagnostics'),limit=100000)
 assert boot.ram[sf] and not boot.ram[0x5e2] and not boot.operations
 assert all(not(boot.mmio.get(g,0)&0x1000) for g in gates)
 assert boot.read(BASE+0x73c,4)==115200 and boot.mmio.get(0x40000004,0)&1
 for byte in (0xe0,0x8d,0xf2,0x5f):
  boot.mmio[0x40000010]=1;boot.mmio[0x40000000]=byte
  boot.execute(addr('uart0_irq'))
 reply=[boot.mmio[0x40000000]&255]
 for _ in range(5):
  boot.mmio[0x40000010]=2;boot.execute(addr('uart0_irq'))
  reply.append(boot.mmio[0x40000000]&255)
 assert reply==[0xe0,0,0,0,1,0xe1],reply
 print('PASS: native boot selects older usable settings or reports inhibited damaged storage without writing flash.')''')
    anchor=" print('PASS: native boot selects older usable settings or reports inhibited damaged storage without writing flash.')"
    rep(t,anchor,anchor+"\n"+Path(__file__).with_name("startup_recovery_regression.py.inc").read_text())
    rep(t,"  vm2.execute(addr('enable_input_irq'),limit=100000)\n def drive(want):",'''  vm2.execute(addr('enable_input_irq'),limit=100000)
  if vm2.ram[0x12]:
   assert not vm2.ram[0x5e2], 'active EN must not energize from ISR'
   vm2.ram[0x12]=0;refresh_real()
 def drive(want):''')
    rep(t," edge(0);drive(0);assert vm2.ram[0x13]==0 and vm2.ram[0x607]==1",''' edge(0);drive(0);assert vm2.ram[0x13]==0 and vm2.ram[0x607]==1
 assert not(vm2.mmio.get(0x4000580c,0)&0x400),'finite cancellation must not re-enable motion IRQ' ''')
    anchor=" print('PASS: compiled native UART setup and complete RX/TX IRQ replies in OPEN, FOC and UART at all six baud rates.')"
    rep(t,anchor,anchor+'''
 # Verify motor resume leaves the actual UART transmit interrupt running.
 for mode in (0,1,2):
  board=VM(flash,ins,bytearray(8192),{},callbacks={
    addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
  board.ram[0x735]=mode
  board.ram[owner]=board.ram[latch]=1
  put(board.ram,0x73c,115200,4);put(board.ram,0x740,0xe0,2)
  board.execute(addr('factory_apply_uart'))
  def receive_mode_query():
   for byte in (0xe0,0x8d,0,0x6d):
    board.mmio[0x40000010]=1;board.mmio[0x40000000]=byte
    board.execute(addr('uart0_irq'))
   assert board.ram[0x6a9] and board.mmio[0x40000004]&2
  def finish_mode_reply():
   reply=[board.mmio[0x40000000]&255]
   for _ in range(5):
    assert board.mmio[0x40000004]&2
    board.mmio[0x40000010]=2;board.execute(addr('uart0_irq'))
    reply.append(board.mmio[0x40000000]&255)
   board.mmio[0x40000010]=2;board.execute(addr('uart0_irq'))
   assert reply==[0xe0,0,0,0,mode,(0xe0+mode)&255],reply
   assert not board.ram[0x6a9] and board.mmio[0x40000004]&1
  receive_mode_query()
  board.execute(addr('factory_resume_control'),limit=100000)
  assert board.mmio[0x40000004]&2,'motor resume cancelled UART TX with busy parser'
  finish_mode_reply()
  board.ram[0x6a9]=1;board.ram[0x6a8]=4
  board.ram[local_busy]=1;board.r[0]=6
  board.execute(addr('menu_uart_baud'),limit=100000)
  assert not board.ram[0x6a9] and not board.ram[0x6a8]
  receive_mode_query();finish_mode_reply()
  assert board.ram[latch]==1 and not board.ram[0x5e2]
 print('PASS: motor resume preserves in-flight UART replies; local same-baud selection recovers stuck parser in all modes.')''')
    rep(t,"    if op in ('dsb','isb','dmb','cpsid','cpsie'):\n     self.barriers.append(op);return p+size",'''    if op in ('dsb','isb','dmb','cpsid','cpsie'):
     self.barriers.append(op)
     if op=='cpsid':self.primask=1
     if op=='cpsie':self.primask=0
     return p+size''')
    rep(t,"   if a==0x4000080c:self.tx.append(v)",'''   if a==0x4000080c:
    assert self.primask==1,'unprotected SPI transfer'
    self.tx.append(v)''')
    rep(t,"  good.execute(addr('factory_read_encoder'))\n  assert good.r[0]==angle",'''  good.primask=angle&1
  good.execute(addr('factory_read_encoder'))
  assert good.primask==(angle&1),'SPI must restore previous interrupt mask'
  assert good.r[0]==angle''')

    # Reject out-of-range indices and SPI data before indexing flash.
    # Preserve the exact valid 14-bit conversion and reuse the existing
    # SPI-timeout shutdown path, including OPEN's encoder independence.
    p=root/(src+"encoder_io.c")
    s=p.read_text()
    a=s.index("__attribute__((used,noinline)) uint32_t factory_read_encoder(void) {")
    b=s.index("/* Retry a zero encoder status",a)
    s=s[:a]+'''__attribute__((used,noinline)) void studio_encoder_fault(void) {
    studio_raw_encoder_sample=0;
    if(LIVE->control_mode){
        RAM8(WORK_RAM(WS_ENCODER_STATUS))=4;
        factory_pause_control();
        fault_indicator_write(1);
    }
}
__attribute__((used,noinline)) uint32_t factory_read_encoder(void) {
    uint32_t hi, lo;
    if (read_pair(&hi, &lo)){
        uint32_t raw=((hi&1023u)<<6)+((lo&65535u)>>2);
        if(raw<CALIBRATION_LUT_ENTRIES){
            studio_raw_encoder_sample=(uint16_t)(raw+1u);
            return raw;
        }
    }
    studio_encoder_fault();
    return 0;
}
'''+s[b:]
    p.write_text(s)
    rep(src+"encoder.c","/* Caller supplies a 14-bit raw encoder reading; no mask in factory code. */",
        "/* Reject invalid encoder indices instead of accessing outside flash. */\nextern void studio_encoder_fault(void);")
    rep(src+"encoder.c","    return *PTR(uint16_t, CALIBRATION_LUT_BASE+raw*2u);",
        "    if(raw>=CALIBRATION_LUT_ENTRIES){studio_encoder_fault();return 0;}\n    return *PTR(uint16_t, CALIBRATION_LUT_BASE+raw*2u);")
    anchor=" print('PASS: compiled encoder SPI success path preserves transaction order and 14-bit angle, including zero.')"
    rep(t,anchor,anchor+'''
 # Invalid SPI register data must not escape the 14-bit encoder range,
 # including arithmetic overflow formerly hidden by a uint16_t cast.
 for mode in (0,1,2):
  for hi,lo in ((256,0),(1,65535),(1023,65535)):
   bad=EncoderVM(flash,ins,bytearray(8192),{g:0x1000 for g in gates})
   bad.ram[0x735]=mode;bad.ram[0x5e2]=1
   bad.rx=[0,hi,0,lo];bad.primask=0
   bad.execute(addr('factory_read_encoder'))
   assert bad.r[0]==0 and bad.mmio[0x40000804]==1 and not bad.primask
   assert bad.ram[0x620]==(4 if mode else 0)
   assert bad.ram[0x5e2]==int(not mode)
   assert all(bool(bad.mmio[g]&0x1000)==(not mode) for g in gates)
 # A separate caller can supply a bad index, even when the SPI transfer
 # was valid. Exercise the actual linked lookup at its boundaries.
 for raw in (16384,65535,0xffffffff):
  bad=VM(flash,ins,bytearray(8192),{g:0x1000 for g in gates})
  bad.ram[0x735]=1;bad.ram[0x5e2]=bad.ram[0xb]=1;bad.r[0]=raw
  bad.execute(addr('encoder_lut_read'))
  assert bad.r[0]==0 and bad.ram[0x620]==4 and not bad.ram[0x5e2]
  assert all(not(bad.mmio[g]&0x1000) for g in gates)
 print('PASS: invalid encoder samples and out-of-range LUT indices shut down closed loop without reading outside flash; OPEN unchanged.')''')
    apply_restore_transaction(root)
    apply_initial_setup_confirmation(root)

if __name__=="__main__":apply(Path(sys.argv[1]))
