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
static int32_t angle_tenths(int32_t counts){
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
        if(LIVE->control_mode && RAM8(WORK_RAM(WS_ENCODER_LUT_READY)))
            display_number(rows[1],"P ",angle_tenths(bounded_pair(WS_FEEDBACK_POSITION_LOW)),1);
        else copy_literal(rows[1],TEXT_ADDR("P --"));
        rpm_line(rows[2]);
    }else{
        rpm_reset();
        display_number(rows[0],"E ",angle_tenths((int32_t)RAM32(WORK_RAM(WS_POSITION_ERROR))),1);
        display_number(rows[1],"S ",bounded_pair(WS_MOTION_POSITION),0);
        display_number(rows[2],"U ",(int32_t)RAM32(WORK_RAM(WS_CONTROL_OUTPUT)),0);
    }
    display_three_lines(TEXT_ADDR(rows[0]),TEXT_ADDR(rows[1]),TEXT_ADDR(rows[2]));
}
"""
    file.write_text(s)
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
 put(oled.ram,0x690,16384,8);put(oled.ram,0x66c,-182,4);put(oled.ram,0x680,1234,8)
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['FOC OFF','P 90.0','RPM --'],screen[-1]
 oled.ram[syms['show_pulse']-BASE]=1
 oled.execute(addr('render_telemetry'))
 assert screen[-1]==['E -1.0','S 1234','U 0'],screen[-1]
 print('PASS: compact native OLED mode/enable, position, following error, pulse and demand display.')
""")
    # The static show_pulse object must remain addressable for the model.
    replace(root,"factory/src/telemetry.c","static uint8_t rpm_owned,rpm_valid,show_pulse;","static uint8_t rpm_owned,rpm_valid;\\n__attribute__((used)) static uint8_t show_pulse;".replace("\\n","\n"))

if __name__=="__main__":apply(Path(sys.argv[1]))
