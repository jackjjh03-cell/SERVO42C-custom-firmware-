#!/usr/bin/env python3
"""Fit and integrate same-assembly calibration restoration.

Only settings serialization and inhibited calibration/transport boundaries
change. Keep native motor loops, record layout, flash limit and LUT math.
"""
from pathlib import Path
import sys
from apply_trajectory_research import replace

def apply(root):
    src="factory/src/"
    # Table-driven transfer of exactly the original fields, in the original
    # order and access widths. In particular, never copy padding/reserved bytes.
    p=root/(src+"settings.c")
    s=p.read_text()
    a=s.index("__attribute__((noinline)) void copy_runtime_settings")
    b=s.index("/* scan backward",a)
    assert "RECORD->gains.kp=studio_trial_active?" in s[a:b]
    s=s[:a]+"""/* Explicit field map: preserve access width, field order and padding in
 * both directions; no struct memcpy or writes to reserved bytes. */
typedef struct { uint16_t ram; uint8_t record,width; } SettingField;
#define R(field,bytes) {WS_RUNTIME_SETTINGS+offsetof(RuntimeSettings,field),offsetof(SettingsRecord,runtime.field),bytes}
#define M(field) {WS_MOTOR_SETTINGS+offsetof(MotorSettings,field),offsetof(SettingsRecord,motor.field),2}
#define O(field,bytes) {WS_ORIGIN_SETTINGS+offsetof(OriginSettings,field),offsetof(SettingsRecord,origin.field),bytes}
#define G(field) {WS_PID_GAINS+offsetof(Gains,field),offsetof(SettingsRecord,gains.field),2}
#define E(field) {WS_EXTRA_SETTINGS+offsetof(ExtraSettings,field),offsetof(SettingsRecord,extra.field),2}
static const SettingField setting_fields[]={
 R(microsteps,2),R(alternate_microsteps,2),R(direction,1),R(error_limit,2),
 R(enable_mode,1),R(control_mode,1),R(autosdd,1),R(protection,1),R(interpolation,1),
 R(uart_baud,4),R(uart_address,2),R(motion_saved_raw,2),R(acceleration_index,2),R(torque_raw,2),
 M(current_raw),M(half_current_raw),M(motor_geometry),O(mode,1),O(position,2),O(speed,2),O(direction,1),
 G(kp),G(ki),G(kd),E(acceleration),E(unknown32),E(unknown34)
};
__attribute__((noinline)) static void transfer_settings(uint32_t record,unsigned load){
 for(unsigned i=0;i<sizeof(setting_fields)/sizeof(setting_fields[0]);i++){
    const SettingField *f=setting_fields+i;
    uint32_t ram=WORK_RAM(f->ram),other=record+f->record;
    if(load){uint32_t t=ram;ram=other;other=t;}
    else if(f->ram>=WS_PID_GAINS && f->ram<WS_PID_GAINS+6 && studio_trial_active)
        ram=(uint32_t)(uintptr_t)studio_trial_saved+f->ram-WS_PID_GAINS;
    if(f->width==1)RAM8(other)=RAM8(ram);
    else if(f->width==2)RAM16(other)=RAM16(ram);
    else RAM32(other)=RAM32(ram);
 }
}
__attribute__((used,noinline)) void copy_runtime_settings(void){
 transfer_settings(WORK_RAM(WS_PENDING_SETTINGS_RECORD),0);
 RECORD->valid=1;
}
__attribute__((used,noinline)) void read_active_settings_record(void){
 transfer_settings(RAM32(WORK_RAM(WS_ACTIVE_SETTINGS_ADDRESS)),1);
}
"""+s[b:]
    p.write_text(s)
    def r(file,old,new):replace(root,src+file,old,new)
    # State 6 = staged RAM transfer, 7 = commit queued, 8 = flash
    # commit (not rollbackable), 9 = abort before commit. Existing states
    # 0..5 retain their sweep semantics. No extra RAM array is allocated.
    r("commands.c","op==0x3e || (op==0x8e && !v))){\n        reply(0,1);",
      "op==0x3e || (op==0x8e && !v) ||\n       (studio_cal_state==6 && (op==0xac || op==0xab || (op==0x8e && v==9))))){\n        reply(0,1);")
    r("commands.c","if(studio_cal_state==1 || studio_cal_state==2)studio_cal_state=3;",
      "if(studio_cal_state==1 || studio_cal_state==2)studio_cal_state=3;\n            else if(studio_cal_state==6 || studio_cal_state==7)studio_cal_state=9;")
    r("commands.c","}else if(v==5 && studio_owned && studio_inhibit && LIVE->control_mode &&",
      """}else if((v==5 || ((v==7 || v==8) && MOTOR->motor_geometry==(v==7?25:50) &&
                    !sysinfo_read(0xf6u))) && studio_owned && studio_inhibit && LIVE->control_mode &&""")
    r("commands.c","studio_local_busy=1;studio_cal_progress=0;studio_cal_state=1;result=1;",
      """studio_local_busy=1;studio_cal_progress=0;studio_cal_state=v==5?1:6;result=1;
        }else if(v==9 && studio_cal_state==6 && studio_cal_progress==200){
            studio_cal_state=7;result=1;""")
    r("commands.c","    case 0xAB:\n        n=4;result=0xffffffffu;\n        if(!MOTION_MODE",
      """    case 0xAC:
        if(studio_cal_state==6 && studio_cal_progress<200 && be16()<16384){
            RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*studio_cal_progress)=be16();
            result=++studio_cal_progress;
        }
        break;
    case 0xAB:
        n=4;result=0xffffffffu;
        if(studio_cal_state==6 && be16()>=0x8000u && be16()<0x8000u+studio_cal_progress){
            result=RAM16(WORK_RAM(WS_CALIBRATION_KNOTS)+2u*(be16()-0x8000u));
        }else if(!MOTION_MODE""")
    r("application_flow.c","if(studio_cal_state && studio_cal_state<4)studio_cal_poll();",
      "if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=7)studio_cal_poll();")
    r("menu_navigation.c","if(studio_cal_state && studio_cal_state<4)return;",
      "if((studio_cal_state && studio_cal_state<4) || studio_cal_state>=6)return;")
    r("sysinfo.c","    if(index==0xe7u)return 0x55415231u;",
      "    if(index==0xe6u)return 0x43414c31u; /* CAL1 */\n    if(index==0xe7u)return 0x55415231u;")
    r("calibration_work.c","    if(!studio_cal_state || studio_cal_state>=4)return;",
      """    extern uint32_t load_calibration_knots(void);
    extern volatile uint8_t studio_display_origin_ready;
    if(studio_cal_state>=7){
        uint32_t valid=studio_cal_state==7 && studio_inhibit && !magnet_lock &&
            !studio_storage_fault && !RAM8(WORK_RAM(WS_STALL_FLAG)) &&
            RAM8(WORK_RAM(WS_ENCODER_STATUS))!=4 && studio_calibration_valid();
        __asm__ volatile("cpsid i" ::: "memory");
        if(valid && studio_cal_state==7)studio_cal_state=8;
        __asm__ volatile("cpsie i" ::: "memory");
        if(studio_cal_state==8){
            /* Invalidate the old LUT marker before replacing its knots.
             * The original commit writes the new LUT-valid marker last. */
            RAM8(WORK_RAM(WS_ENCODER_LUT_READY))=0;
            RAM16(WORK_RAM(WS_CALIBRATION_LUT_VALID))=0;
            factory_flash_write(CALIBRATION_LUT_VALID,WORK_RAM(WS_CALIBRATION_LUT_VALID),1);
            if(!studio_storage_fault)calibration_record_bounds();
            studio_cal_fault=studio_storage_fault;
            studio_display_origin_ready=0;
            studio_cal_state=studio_storage_fault?5:4;
        }else{
            load_calibration_knots();
            studio_cal_state=0;
        }
        studio_local_busy=0;
        return;
    }
    if(!studio_cal_state || studio_cal_state>=4)return;""")
    # A compiler-only boundary allows full NOR writer tests with a scripted
    # inverse lookup. Preserve the native inverse implementation itself.
    r("encoder.c","uint32_t encoder_inverse_lookup(","__attribute__((used,noinline)) uint32_t encoder_inverse_lookup(")
    replace(root,"tools/test_sysinfo.py","  if idx==0xe7:want=0x55415231","  if idx==0xe6:want=0x43414c31\n  if idx==0xe7:want=0x55415231")
    tests=Path(__file__).with_name("calibration_restore_regression.py.inc").read_text()
    anchor=" print('PASS: actual serial mode transitions execute factory mode initialization and persistence in OPEN/FOC/UART, with PWM inhibited.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"\n"+tests)

if __name__=="__main__":
    apply(Path(sys.argv[1]))
