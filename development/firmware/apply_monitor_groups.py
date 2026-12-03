#!/usr/bin/env python3
"""Read-only grouped monitor replies, preserving existing scalar UART selectors."""
from pathlib import Path
import sys
from apply_trajectory_research import replace


def apply(root):
    src="factory/src/"
    # Reuse the exact field-width settings loader for the blank-record defaults.
    # This keeps original defaults, padding and storage format, and reclaims
    # sufficient application flash without changing any motor-control loop.
    p=root/(src+"settings.c")
    text=p.read_text()
    a=text.index("        GAINS->kp=DEFAULT_KP;")
    b=text.index("        RAM16(WORK_RAM(0x0650u))=1;",a)
    assert "        MOTOR->current_raw=DEFAULT_CURRENT_RAW;" in text[a:b]
    text=text[:a]+"""        static const SettingsRecord defaults={
            .runtime={.microsteps=DEFAULT_MICROSTEPS,.alternate_microsteps=DEFAULT_ALTERNATE_MICROSTEPS,.direction=DEFAULT_DIRECTION,.error_limit=DEFAULT_ERROR_LIMIT_RAW,.enable_mode=DEFAULT_ENABLE_MODE,.control_mode=DEFAULT_CONTROL_MODE,.autosdd=DEFAULT_AUTOSDD,.protection=DEFAULT_PROTECTION,.interpolation=DEFAULT_INTERPOLATION,.uart_baud=DEFAULT_UART_BAUD_RAW,.uart_address=DEFAULT_UART_ADDRESS,.motion_saved_raw=DEFAULT_MOTION_SAVED_RAW,.acceleration_index=DEFAULT_ACCELERATION_INDEX,.torque_raw=DEFAULT_TORQUE_RAW},
            .motor={.current_raw=DEFAULT_CURRENT_RAW,.half_current_raw=DEFAULT_HALF_CURRENT_RAW,.motor_geometry=DEFAULT_MOTOR_GEOMETRY},
            .origin={.mode=DEFAULT_ORIGIN_MODE,.position=DEFAULT_ORIGIN_POSITION,.speed=DEFAULT_ORIGIN_SPEED_INDEX,.direction=DEFAULT_ORIGIN_DIRECTION},
            .gains={DEFAULT_KP,DEFAULT_KI,DEFAULT_KD},
            .extra={DEFAULT_ACCELERATION_RAW,2,1},
        };
        transfer_settings((uint32_t)(uintptr_t)&defaults,1);
"""+text[b:]
    p.write_text(text)
    replace(root,src+"sysinfo.c","uint32_t sysinfo_read(uint32_t index){",
        "static __attribute__((noinline)) uint32_t sysinfo_single(uint32_t index){")
    anchor="/* Keep each page three rows."
    replace(root,src+"sysinfo.c",anchor,"""/* Read-only monitor groups; each group carries full native field values. */
static const uint8_t monitor_groups[][4]={
 {0,5,6,7},{24,25,26,31},{34,35,36,37},{0xfc,0xfb,0xf2,0xf3},{39,0xf1,0xf6,9},
};
static const uint8_t monitor_pairs[][2]={{3,11},{4,13},{42,43}};
uint32_t sysinfo_read(uint32_t index){
 if(index==0xcfu)return 0x4d4f4e31u;
 if(index>=0xd0u && index<0xd0u+sizeof(monitor_groups)/4){
  const uint8_t *g=monitor_groups[index-0xd0u];uint32_t word=0;
  for(unsigned i=4;i;i--){uint32_t v=sysinfo_single(g[i-1]);if(v>255)return 0xffffffffu;word=(word<<8)|v;}
  return word;
 }
 if(index>=0xd5u && index<0xd5u+sizeof(monitor_pairs)/2){
  const uint8_t *g=monitor_pairs[index-0xd5u];uint32_t a=sysinfo_single(g[0]),b=sysinfo_single(g[1]);
  if((a|b)>65535)return 0xffffffffu;
  return a|(b<<16);
 }
 return sysinfo_single(index);
}
"""+anchor)
    # Extend the exhaustive actual 0x8D UART dispatcher verification, with
    # expected values from native RAM offsets rather than calling the code
    # under test. Existing selectors and all address/checksum cases still run.
    anchor="  assert value==want,(idx,payload.hex(),hex(want))"
    replace(root,"tools/test_sysinfo.py",anchor,"""  if idx==0xcf:want=0x4d4f4e31
  byte_groups=((0,5,6,7),(24,25,26,31),(34,35,36,37),(0xfc,0xfb,0xf2,0xf3),(39,0xf1,0xf6,9))
  half_groups=((3,11),(4,13),(42,43))
  if 0xd0<=idx<=0xd7:
   fields=byte_groups[idx-0xd0] if idx<0xd5 else half_groups[idx-0xd5]
   width=8 if idx<0xd5 else 16
   def field_value(sel):
    if sel<45:
     o,n=offsets[sel];return int.from_bytes(w.ram[o:o+n],'little')
    if sel==0xf6:return 0
    return w.ram[syms[{0xfc:'studio_inhibit',0xfb:'studio_owned',0xf2:'studio_storage_fault',0xf3:'studio_cal_fault',0xf1:'studio_cal_state'}[sel]]-BASE]
   values=[field_value(sel) for sel in fields]
   want=sum(v<<(width*i) for i,v in enumerate(values)) if max(values)<1<<width else 0xffffffff
"""+anchor)
    anchor=" print('PASS: 256 custom diagnostic selector/response cases, checksum and read-only state.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Explicitly exercise valid packed widths as well as overflow sentinels.
 # Live gates are actual modeled timer register bits; each group must
 # equal the scalar readout and leave legacy workspace/peripherals intact.
 packed=VM(flash,ins,bytearray(8192),{0x40000c30:0x1000,0x40000d30:0x1000})
 packed.execute(addr('initialize_factory_data'))
 for sel,(offset,n) in enumerate(offsets):
  put(packed.ram,offset,(sel*7+3)%251,n)
 def scalar(sel):
  packed.r[0]=sel;packed.execute(addr('sysinfo_read'));return packed.r[0]
 before=bytes(packed.ram[:0xa54]);mmio=dict(packed.mmio)
 for group,fields in enumerate(byte_groups+half_groups):
  width=8 if group<5 else 16
  values=[scalar(sel) for sel in fields]
  assert max(values)<1<<width
  assert scalar(0xd0+group)==sum(v<<(width*i) for i,v in enumerate(values))
 assert bytes(packed.ram[:0xa54])==before and packed.mmio==mmio
 put(packed.ram,0x8dc,0x100,2)
 assert scalar(0xd2)==0xffffffff and scalar(36)==0x100
 put(packed.ram,0x8e4,0x10000,4)
 assert scalar(0xd7)==0xffffffff and scalar(42)==0x10000
 print('PASS: grouped diagnostic values, physical gate bits, read-only access and exact overflow fallback.')
""")
    anchor=" print('PASS: compact settings transfer preserves reserved bytes and trial gains.')"
    replace(root,"tools/test_sysinfo.py",anchor,anchor+"""
 # Compare every legacy workspace byte after blank-settings initialization.
 # The original defaults are the pinned values, with original padding left
 # alone. No new defaults, calibration, or persistent flash writes.
 values=(16,0,0,3276,0,1,0,0,1,0,0xe0,65535,0,1080,1200,600,25,0,65535,2,0,1638,1,1638,286,2,1)
 image=bytearray(flash);image[0x7c00:0x7e00]=bytes([255])*512
 for _ in range(5):
  ram=bytearray(rng.getrandbits(8) for _ in range(8192));ram[syms['studio_trial_active']-BASE]=0
  expected=bytearray(ram)
  put(expected,4,0x7c00,4);put(expected,0x650,1,2)
  for (offset,record,n),value in zip(fmap,values):
   put(expected,offset,value,n);put(expected,0x6f4+record,value,n)
  put(expected,0x6f4+54,1,2)
  v=VM(image,ins,ram,{});v.execute(addr('load_or_initialize_settings'))
  assert v.ram[:0xa54]==expected[:0xa54] and bytes(v.flash)==bytes(image)
 print('PASS: compact blank-record defaults retain every original field and untouched reserved byte.')
""")


if __name__=="__main__":
    apply(Path(sys.argv[1]))
