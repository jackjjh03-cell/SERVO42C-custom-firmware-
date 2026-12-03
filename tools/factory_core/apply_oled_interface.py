#!/usr/bin/env python3
"""Compact the main OLED presentation, not the native motor core.
Preserve the calibrated position, following error, pulse count and RPM views;
add readable mode/output state and control demand. Display-only arithmetic.
"""
from pathlib import Path
import sys
from apply_trajectory_research import replace

def apply(root):
    file=root/"factory/src/telemetry.c"
    s=file.read_text()
    start=s.index("/* numeric OLED fields.")
    end=s.index("extern void display_three_lines(",start)
    s=s[:start]+s[end:]
    start=s.index("/* Divide by a small positive constant")
    end=s.index("/* Main-screen RPM",start)
    s=s[:start]+"""extern uint32_t factory_divide(uint32_t,uint32_t);
static void copy_literal(char *out,uint32_t a){
    uint8_t c;
    do{c=RAM8(a++);*out++=(char)c;}while(c);
}
/* Ten glyphs per row. Signed values and tenths of a degree are explicit;
 * overflow is displayed as HI/LO rather than truncating or wrapping. */
static __attribute__((noinline)) void display_number(char *out,const char *prefix,int32_t value,unsigned tenth){
    char *begin=out,tmp[10];
    while(*prefix)*out++=*prefix++;
    char *digits=out;
    unsigned neg=(uint32_t)value>>31;
    uint32_t mag=neg?0u-(uint32_t)value:(uint32_t)value;
    unsigned n=0;
    do{
        uint32_t q=factory_divide(mag,10);
        tmp[n++]=(char)('0'+mag-q*10u);mag=q;
    }while(mag || (tenth && n<2));
    if((unsigned)(out-begin)+neg+n+tenth>10u){
        copy_literal(digits,TEXT_ADDR(neg?"LO":"HI"));return;
    }
    if(neg)*out++='-';
    while(n){
        *out++=tmp[--n];
        if(tenth && n==1)*out++='.';
    }
    *out=0;
}
static int32_t bounded_pair(uint32_t offset){
    int64_t value=(int64_t)read_pair(WORK_RAM(offset));
    if(value>2147483647)return 2147483647;
    if(value< -2147483647-1)return -2147483647-1;
    return (int32_t)value;
}
/* Display origin only. The native calibrated accumulator and all motor
 * coordinates remain untouched. Capture after a fresh foreground sample. */
volatile uint32_t studio_display_origin;
volatile uint8_t studio_display_origin_ready;
__attribute__((used,noinline)) void studio_display_position_sample(void){
    if(!studio_display_origin_ready && LIVE->control_mode &&
       RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) && !RAM8(WORK_RAM(WS_ENCODER_STATUS))){
        studio_display_origin=RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_LOW));
        studio_display_origin_ready=1;
    }
}
static int32_t angle_tenths(int32_t counts){
    if(LIVE->direction)counts=(int32_t)(0u-(uint32_t)counts);
    unsigned neg=(uint32_t)counts>>31;
    uint32_t u=neg?0u-(uint32_t)counts:(uint32_t)counts;
    uint32_t d=(u>>16)*3600u+(((u&65535u)*3600u+32768u)>>16);
    return (int32_t)(neg?0u-d:d);
}
"""+s[end:]
    old="if(rpm_valid){out[4]=0;out[5]=0;format_telemetry_field((int32_t)rpm_value,0,4,3,out+4);}"
    if old not in s:raise RuntimeError("RPM format anchor")
    s=s.replace(old,'if(rpm_valid)display_number(out,"RPM ",(int32_t)rpm_value,0);')
    start=s.index("/* preserve original 32/64-bit wrap")
    s=s[:start]+"""/* Two dashboard views, selected by the existing Next button.
 * Native protection warnings still take precedence in foreground UI. */
void render_telemetry(void){
    if(magnet_lock){display_three_lines(TEXT_ADDR("Motor lock"),TEXT_ADDR("RPM --"),TEXT_ADDR("Menu"));return;}
    char rows[3][11]={{0}};
    if(!show_pulse){
        copy_literal(rows[0],TEXT_ADDR(LIVE->control_mode==0?"OPEN ":LIVE->control_mode==1?"FOC ":"UART "));
        char *p=rows[0];while(*p)p++;
        copy_literal(p,TEXT_ADDR(RAM8(WORK_RAM(WS_DRIVE_ENABLE_STATE))?"ON":"OFF"));
        if(studio_display_origin_ready && LIVE->control_mode && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)) && !RAM8(WORK_RAM(WS_ENCODER_STATUS)))
            display_number(rows[1],"Pd ",angle_tenths((int32_t)(RAM32(WORK_RAM(WS_ENCODER_ACCUMULATOR_LOW))-studio_display_origin)),1);
        else copy_literal(rows[1],TEXT_ADDR("Pd --"));
        rpm_line(rows[2]);
    }else{
        rpm_reset();
        display_number(rows[0],"Ed ",angle_tenths((int32_t)RAM32(WORK_RAM(WS_POSITION_ERROR))),1);
        display_number(rows[1],"S ",bounded_pair(WS_MOTION_POSITION),0);
        display_number(rows[2],"U ",(int32_t)RAM32(WORK_RAM(WS_CONTROL_OUTPUT)),0);
    }
    display_three_lines(TEXT_ADDR(rows[0]),TEXT_ADDR(rows[1]),TEXT_ADDR(rows[2]));
}
"""
    file.write_text(s)
    # Preserve the factory foreground update ordering, then establish a
    # display reference from its fresh calibrated accumulator.
    replace(root,"factory/src/application_flow.c","        update_multiturn_angle();",
        "        update_multiturn_angle();\n        extern void studio_display_position_sample(void);\n        studio_display_position_sample();".replace("\\n","\n"))
    # Only a successful sweep invalidates the origin. The next valid
    # foreground sample establishes zero without changing calibration.
    replace(root,"factory/src/calibration_work.c","    if(v && (RAM32(0x4000580cu)&1u))factory_resume_control();",
        """    extern volatile uint8_t studio_display_origin_ready;
    if(v && studio_cal_state!=3)studio_display_origin_ready=0;
    if(v && (RAM32(0x4000580cu)&1u))factory_resume_control();""")
    # Expose the display-only origin over the existing diagnostic protocol.
    # A zero request never changes calibration, PID or flash. The origin is
    # captured in foreground, not from inside the UART interrupt.
    replace(root,"factory/src/sysinfo.c","uint32_t sysinfo_read(uint32_t index){",
        """uint32_t sysinfo_read(uint32_t index){
    extern volatile uint32_t studio_display_origin;
    extern volatile uint8_t studio_display_origin_ready;
    if(index==0xe4u)return 0x5a455232u|studio_display_origin_ready;
    if(index==0xe5u)return studio_display_origin;
    if(index==0xe3u){extern volatile uint16_t studio_raw_encoder_sample;return 0x10000u|studio_raw_encoder_sample;}""")
    replace(root,"factory/src/commands.c","        }else if(v<=3 && studio_inhibit",
        """        }else if(v==6 && studio_owned && LIVE->control_mode && !MOTION_MODE &&
                 !studio_hard_fault() && !studio_trial_active){
            extern volatile uint8_t studio_display_origin_ready;
            studio_display_origin_ready=0;result=1;
        }else if(v<=3 && studio_inhibit""")
    replace(root,"tools/test_sysinfo.py","  assert value==want,(idx,payload.hex(),hex(want))",
        """  if idx==0xe3:want=0x10000|int.from_bytes(w.ram[syms['studio_raw_encoder_sample']-BASE:syms['studio_raw_encoder_sample']-BASE+2],'little')
  if idx==0xe4:want=0x5a455233 if w.ram[syms['studio_display_origin_ready']-BASE] else 0x5a455232
  if idx==0xe5:want=int.from_bytes(w.ram[syms['studio_display_origin']-BASE:syms['studio_display_origin']-BASE+4],'little')
  assert value==want,(idx,payload.hex(),hex(want))""")
    # Record only the existing encoder read, never initiate an extra SPI
    # transaction from UART diagnostics. Zero means no valid raw sample.
    replace(root,"factory/src/encoder_io.c","uint32_t factory_read_encoder(void) {",
        "volatile uint16_t studio_raw_encoder_sample;\nuint32_t factory_read_encoder(void) {")
    replace(root,"factory/src/encoder_io.c","    if (!read_pair(&hi, &lo)){\n        if(LIVE->control_mode){",
        "    if (!read_pair(&hi, &lo)){\n        studio_raw_encoder_sample=0;\n        if(LIVE->control_mode){")
    replace(root,"factory/src/encoder_io.c","    return (uint16_t)(((hi&1023u)<<6)+((lo&65535u)>>2));",
        """    uint16_t raw=(uint16_t)(((hi&1023u)<<6)+((lo&65535u)>>2));
    studio_raw_encoder_sample=raw<16384u?raw+1u:0;
    return raw;""")
    # The factory main and first-calibration menus already dispatch to
    # factory_calibrate. Keep their exact descriptor tables and callbacks.
    # Display the full nine-letter label and give every 10-glyph row its
    # own NUL byte; the old ten-byte stride could concatenate adjacent rows.
    path=root/"factory/src/remaining_helpers.c"
    body=path.read_text()
    at=body.index("void render_menu_rows(void) {")
    menu=body[at:]
    assert menu.count("char rows[32];")==1
    menu=menu.replace("char rows[32];","char rows[33];")
    menu=menu.replace("rows, 32, 0","rows, 33, 0")
    menu=menu.replace("i*10","i*11").replace("selected*10","selected*11")
    menu=menu.replace("rows[20]","rows[22]").replace("rows+10","rows+11").replace("rows+20","rows+22")
    old="string_copy((uint32_t)(uintptr_t)(rows+i*11+1), entry);"
    assert menu.count(old)==1
    menu=menu.replace(old,'''string_copy((uint32_t)(uintptr_t)(rows+i*11+1),
                (entry==WORK_RAM(0x358u)||entry==WORK_RAM(0x4fcu))?TEXT_ADDR("Calibrate"):entry);''')
    path.write_text(body[:at]+menu)
    # Exercise the actual menu renderer and Enter dispatcher on both native
    # tables. Stub only the lengthy, physical calibration routine itself.
    replace(root,"tools/test_sysinfo.py"," press(0);assert vm.ram[0x628]==20",
        """ saved_menu_callbacks=vm.callbacks.copy()
 cal_menu_calls=[]
 def native_cal_menu(v):
  cal_menu_calls.append(v.r[0]);v.r[0]=1
 vm.callbacks[addr('factory_calibrate')]=('native calibration',native_cal_menu)
 for table,index in ((0x358,1),(0x4fc,0)):
  put(vm.ram,0x62c,BASE+table,4);put(vm.ram,0x628,index,1)
  put(vm.ram,0x630,0,4);poll()
  assert display[-1]==(['*Calibrate',' UartBaud',' UartAddr'] if table==0x358 else ['*Calibrate',' MotType',' Mode']),display[-1]
  press(1)
  assert cal_menu_calls[-1]==255
  assert vm.ram[0x628]==index
 assert len(cal_menu_calls)==2
 # All native rows must have a separate NUL and fit the original display.
 for index in range(6):
  put(vm.ram,0x62c,BASE+0x358,4);put(vm.ram,0x628,index,1);poll()
  assert len(display[-1])==3 and all(len(row)<=10 for row in display[-1])
 vm.callbacks=saved_menu_callbacks
 # Verify exact visible menu and wrap at Exit, with native callback identity.
 labels=('Mode','Calibrate','UartBaud','UartAddr','En','Exit')
 for index,label in enumerate(labels):
  put(vm.ram,0x62c,BASE+0x358,4);put(vm.ram,0x628,index,1);put(vm.ram,0x630,0,4);poll()
  assert display[-1][0]=='*'+label,(index,display[-1])
 press(0);assert vm.ram[0x628]==0
 # Retain the upstream diagnostic-path test via its internal entry;
 # ordinary menu navigation no longer exposes the virtual SysInfo row.
 put(vm.ram,0x628,20,1);poll()
 print('PASS: six-item controller menu, full Calibrate label, native Enter dispatch and bounded OLED rows.')""")
    # The normal factory menu already has UART items. The restricted
    # calibration/encoder-error tables do not. Map extra rows to the existing
    # factory descriptors; never enlarge or relocate the native RAM tables.
    replace(root,"factory/src/remaining_helpers.c","void render_menu_rows(void) {",
        """__attribute__((used,noinline)) uint32_t studio_menu_row(uint32_t table,unsigned index){
    if(table==WORK_RAM(0x358u)){
        /* Keep the original callback descriptors; expose only essentials. */
        static const uint8_t rows[]={2,0,10,11,5,19};
        if(index>=sizeof(rows))return 0;
        return table+20u*rows[index];
    }
    if(table==WORK_RAM(0x4fcu) && index>=3){
        if(index<5)return WORK_RAM(0x358u)+20u*(index+7u);
        if(index==5)return WORK_RAM(0x358u)+380u;
        return 0;
    }
    if(table==WORK_RAM(0x560u) && index>=2){
        if(index<4)return WORK_RAM(0x358u)+20u*(index+8u);
        if(index==4)return WORK_RAM(0x358u)+380u;
        return 0;
    }
    return table+20u*index;
}
void render_menu_rows(void) {""")
    replace(root,"factory/src/remaining_helpers.c","uint32_t entry=table+20u*index;\n            if (!RAM32(entry+12))break;",
        "uint32_t entry=studio_menu_row(table,index);\n            if (!entry || !RAM32(entry+12))break;")
    replace(root,"factory/src/menu_navigation.c","#define MENU_BASE WORK_RAM(WS_MENU_STATE)",
        "extern uint32_t studio_menu_row(uint32_t,unsigned);\n#define MENU_BASE WORK_RAM(WS_MENU_STATE)")
    replace(root,"factory/src/menu_navigation.c","else if (!RAM8(RAM32(MENU_BASE+4)+20u*i))RAM8(MENU_BASE)=0;",
        "else {uint32_t row=studio_menu_row(RAM32(MENU_BASE+4),i);if(!row || !RAM8(row))RAM8(MENU_BASE)=0;}")
    replace(root,"factory/src/menu_navigation.c","uint32_t row=RAM32(MENU_BASE+4)+20u*RAM8(MENU_BASE);",
        "uint32_t row=studio_menu_row(RAM32(MENU_BASE+4),RAM8(MENU_BASE));\n        if(!row)return;")
    replace(root,"factory/src/menu_navigation.c","if(i>20)RAM8(MENU_BASE)=0;","if(i>=6)RAM8(MENU_BASE)=0;")
    # Keep the diagnostic self-test reachable only through its internal
    # index; the physical Next button wraps at the six visible entries.
    # Zero baud is the original factory default. Make the development
    # controller reachable after startup, retaining all nonzero saved baud
    # and address choices and the magnet lockout.
    replace(root,"factory/src/application_ui.c","    factory_apply_uart();\n    initialize_motion_tick();",
        "    studio_uart_defaults();\n    factory_apply_uart();\n    initialize_motion_tick();")
    # Setting a baud in the restricted startup menu stores it normally.
    # Do not bring up UART early while the native startup state is nonzero.
    replace(root,"factory/src/settings.c","    if (CHANGE_REASON==3)factory_apply_uart();",
        "    if (CHANGE_REASON==3 && !RAM32(WORK_RAM(WS_STARTUP_FLAG)))factory_apply_uart();")
    # Keep the existing native menu rendering and Enter callback tests.
    replace(root,"tools/test_sysinfo.py"," assert len(cal_menu_calls)==2",
        """ assert len(cal_menu_calls)==2
 uart_calls=[]
 for name in ('menu_uart_baud','menu_uart_address'):
  vm.callbacks[addr(name)]=(name,lambda v,n=name:(uart_calls.append((n,v.r[0])),v.r.__setitem__(0,0)))
 for table,first in ((0x358,2),(0x4fc,3),(0x560,2)):
  for idx,name,label in ((first,'menu_uart_baud','*UartBaud'),(first+1,'menu_uart_address','*UartAddr')):
   put(vm.ram,0x62c,BASE+table,4);put(vm.ram,0x628,idx,1);put(vm.ram,0x630,0,4)
   poll();assert display[-1][0]==label,display[-1]
   press(1);assert uart_calls[-1]==(name,255),uart_calls
   put(vm.ram,0x630,0,4)
 print('PASS: UART baud/address visible and native callback selected in normal and restricted menus.')""")
    # Actual compiled display text through the existing native rendering
    # boundary. No writes to configuration/drive state.
    anchor=" print('PASS: remote calibration queues the native foreground sweep, blocks conflicting commands, cancels before start and never releases ordinary output inhibit.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Real main screen and alternate view. A 90 degree measured position,
 # negative following error, and pulse count are not confused with modes.
 screen=[]
 def screen_capture(v):
  screen.append(tuple(v.string(v.r[i]) for i in range(3)))
 # Use the same native VM display reader as the navigation tests.
 def capture(v):
  rows=[]
  for a0 in v.r[:3]:
   row=[]
   for i in range(11):
    x=v.read(a0+i,1)
    if not x:break
    row.append(x)
   rows.append(bytes(row).decode('ascii'))
  screen.append(rows)
 oled=FaultVM(flash,ins,bytearray(8192),{},callbacks={addr('display_three_lines'):('screen',capture)})
 oled.ram[0x735]=1;oled.ram[0xb]=1;oled.ram[0x5e2]=0
 put(oled.ram,0x638,65518,8);put(oled.ram,0x690,16384,8);put(oled.ram,0x66c,-182,4);put(oled.ram,0x680,1234,8)
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd --','RPM --'],screen[-1]
 oled.execute(addr('studio_display_position_sample'))
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd 0.0','RPM --'],screen[-1]
 oled.r[0]=0xe4;oled.execute(addr('sysinfo_read'));assert oled.r[0]==0x5a455233
 oled.r[0]=0xe5;oled.execute(addr('sysinfo_read'));assert oled.r[0]==65518
 put(oled.ram,0x638,65518+16384,8)
 oled.execute(addr('studio_display_position_sample'))
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd 90.0','RPM --'],screen[-1]
 # RuntimeSettings direction is byte 4 at 0x72c. Changing the sign
 # convention changes only OLED arithmetic, not calibrated position.
 oled.ram[0x730]=1
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd -90.0','RPM --'],screen[-1]
 oled.ram[0x730]=0
 assert int.from_bytes(oled.ram[0x638:0x640],'little')==65518+16384
 # Simulate successful calibration invalidation; preserve the native
 # accumulator and rebase only the display on the next valid sample.
 oled.ram[syms['studio_display_origin_ready']-BASE]=0
 oled.execute(addr('studio_display_position_sample'))
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd 0.0','RPM --'],screen[-1]
 put(oled.ram,0x638,65518,8)
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd -90.0','RPM --'],screen[-1]
 # Real UART manual-zero dispatch: ownership required, motion rejected,
 # and successful request only changes the presentation latch.
 oled.callbacks[addr('factory_start_reply')]=('reply',lambda v:None)
 put(oled.ram,0x740,0xe0,2)
 def zero_request():
  oled.ram[0x6a8:0x6bc]=bytes(20)
  frame=bytes((0xe0,0x8e,6))
  oled.ram[0x6ab:0x6af]=frame+bytes((sum(frame)&255,))
  oled.execute(addr('uart_dispatch'))
  return oled.ram[0x6b5]
 assert zero_request()==0
 oled.ram[syms['studio_owned']-BASE]=1
 oled.ram[0x13]=2;assert zero_request()==0
 oled.ram[0x13]=0;assert zero_request()==1
 oled.r[0]=0xe4;oled.execute(addr('sysinfo_read'));assert oled.r[0]==0x5a455232
 assert int.from_bytes(oled.ram[0x638:0x640],'little')==65518
 oled.execute(addr('studio_display_position_sample'))
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','Pd 0.0','RPM --'],screen[-1]
 oled.ram[syms['show_pulse']-BASE]=1
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['Ed -1.0','S 1234','U 0'],screen[-1]
 print('PASS: compact native OLED mode/enable, position, following error, pulse and demand display.')
""")
    # The static show_pulse object must remain addressable for the model.
    replace(root,"factory/src/telemetry.c","static uint8_t rpm_owned,rpm_valid,show_pulse;","static uint8_t rpm_owned,rpm_valid;\\n__attribute__((used)) static uint8_t show_pulse;".replace("\\n","\n"))

if __name__=="__main__":apply(Path(sys.argv[1]))
