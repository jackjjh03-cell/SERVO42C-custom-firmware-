#!/usr/bin/env python3
"""Expand the exact factory sine table once before hardware startup.

The ADC code uses the same contiguous 1280-entry table and the same offsets;
only its storage location changes. Keep a separate NOLOAD region above the
legacy stack and move the small C globals below the stack with a hard budget.
"""
from pathlib import Path
import hashlib,re,struct,sys

def replace(root,path,old,new):
    p=root/path;s=p.read_text();assert s.count(old)==1,(path,old);p.write_text(s.replace(old,new))

def apply(root):
    file=root/'factory/src/layout_assets.c';s=file.read_text()
    m=re.search(r'_Alignas\(4\) const int16_t sine_q14\[1280\] = \{([^}]+)\};',s)
    assert m
    original=[int(v) for v in m[1].split(',') if v.strip()]
    q=original[:257]
    expected=[(-1 if i&512 else 1)*q[256-(i&255) if i&256 else i&255] for i in range(1280)]
    assert expected==original
    digest=hashlib.sha256(struct.pack('<1280h',*original)).hexdigest()
    print('Exact factory sine table SHA256:',digest)
    # Exact first differences fit in one byte, so retain the complete
    # factory waveform with 258 fewer bytes of constant storage.
    delta=[b-a for a,b in zip(q,q[1:])]
    assert q[0]==0 and len(delta)==256 and all(0<=d<=255 for d in delta)
    rows=',\n'.join('    '+','.join(str(x) for x in delta[i:i+16]) for i in range(0,256,16))
    file.write_text(s[:m.start()]+'''static const uint8_t sine_delta[256] = {\n'''+rows+'''\n};
_Alignas(4) __attribute__((section(".sine_ram"))) int16_t sine_q14[1280];
__attribute__((used,noinline)) void initialize_sine_table(void){
    sine_q14[0]=0;
    for(unsigned i=1;i<=256;i++)
        sine_q14[i]=sine_q14[i-1]+sine_delta[i-1];
    for(unsigned i=257;i<1280;i++){
        unsigned index=i&255u;
        int16_t v=sine_q14[(i&256u)?256u-index:index];
        sine_q14[i]=(i&512u)?-v:v;
    }
}
'''+s[m.end():])
    replace(root,'factory/include/layout_assets.h','extern const int16_t sine_q14[1280];','extern int16_t sine_q14[1280];')
    replace(root,'factory/src/reset.c','    initialize_factory_data();\n    application_main();','    initialize_factory_data();\n    extern void initialize_sine_table(void);\n    initialize_sine_table();\n    application_main();')
    ld='factory/layout.ld'
    replace(root,ld,'.data : { __data_start = .; *(.data .data.*) __data_end = .; } > EXTRA_RAM AT>FLASH','.data : { __data_start = .; *(.data .data.*) __data_end = .; } > RAM AT>FLASH')
    replace(root,ld,'.bss (NOLOAD) : { __bss_start = .; *(.bss .bss.*) *(COMMON) __bss_end = .; } > EXTRA_RAM','.bss (NOLOAD) : { __bss_start = .; *(.bss .bss.*) *(COMMON) __bss_end = .; } > RAM\n .sine_ram ORIGIN(EXTRA_RAM) (NOLOAD) : { KEEP(*(.sine_ram)) } > EXTRA_RAM')
    replace(root,ld,'__stack_floor = ADDR(.work_ram)+SIZEOF(.work_ram);','__stack_floor = __bss_end;')
    replace(root,ld,'ASSERT(__bss_end <= ORIGIN(EXTRA_RAM)+LENGTH(EXTRA_RAM), "Globals exceed RAM")','ASSERT(__bss_end <= __stack_top, "Globals overlap stack")\n ASSERT(SIZEOF(.sine_ram)==0xa00, "Wrong native sine table size")')
    test='tools/test_sysinfo.py'
    replace(root,test,'  def reached(v):\n   assert v.ram[12]==1','  def reached(v):\n   assert v.ram[12]==1\n   import hashlib\n   a0=syms[\'sine_q14\']-BASE\n   assert hashlib.sha256(v.ram[a0:a0+2560]).hexdigest()==\''+digest+'\'\n   assert v.low_sp>=syms[\'__stack_floor\']')
    # VM tests for the control functions which bypass reset must populate
    # the table via the real compiled initializer, not a new mathematical model.
    return digest

if __name__=='__main__':apply(Path(sys.argv[1]))
