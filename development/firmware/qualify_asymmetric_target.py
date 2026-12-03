"""Integrate qualified independent ramps into the generated target tree.

Use --primary only for the pinned generated factory source after all base
overlays. Without that switch, permit only the isolated qualification tree.
The primary build must pass the ordinary verification and parity gates.
"""
import pathlib
import sys

def replace(path,old,new):
    body=path.read_text()
    if body.count(old)!=1:raise RuntimeError("Unexpected source: "+str(path)+" / "+old[:80])
    path.write_text(body.replace(old,new,1))

def qualify(root):
    here=pathlib.Path(__file__).resolve().parent
    src=root/"factory"/"src"
    inc=root/"factory"/"include"
    old=(src/"factory_profile.c").read_text()
    # Retain the existing globals and use the same recovered division helper
    # as production, only during admission (never in the per-tick ISR).
    suffix=old[old.index("volatile uint16_t studio_profile_config;"):]
    begin=suffix.index("    return factory_profile_begin(")
    suffix=suffix[:begin]+"""    uint8_t curve=(uint8_t)(config>>8), shifts=(uint8_t)config;
    uint8_t up=(curve&128u)?(shifts>>4):shifts;
    uint8_t down=(curve&128u)?(shifts&15u):shifts;
    return factory_profile_begin(&studio_profile,count,rate,curve&127u,up,down);
}
"""
    module=(here/"research_asymmetric_profile.c").read_text()
    start=module.index("static uint32_t divide(")
    end=module.index("/* The same midpoint",start)
    module=module[:start]+"extern uint32_t factory_divide(uint32_t,uint32_t);\n"+module[end:]
    module=module.replace("divide(count+rate-1u,rate)","factory_divide(count+rate-1u,rate)")
    header=(here/"research_asymmetric_profile.h").read_text()
    for before,after in (("research_asymmetric_profile.h","factory_profile.h"),
                         ("AsymmetricProfile","FactoryProfile"),("asymmetric_","factory_profile_")):
        module=module.replace(before,after);header=header.replace(before,after)
    (src/"factory_profile.c").write_text(module+"\n"+suffix)
    (inc/"factory_profile.h").write_text(header)
    # Legacy (curve, shift) format is unchanged. Independent extension:
    # high byte 0x81/0x82, low byte packs up/down exponents in nibbles.
    replace(src/"commands.c","(config>>8)<=2 && (config&255u)<=12",
        "(((config>>8)<=2 && (config&255u)<=12) || "
        "(((config>>8)==129 || (config>>8)==130) && ((config>>4)&15u)<=12 && (config&15u)<=12))")
    replace(src/"sysinfo.c","    if(index==0xf9u){",
        "    if(index==0xecu)return 0x41535931u; /* ASY1 */\n    if(index==0xf9u){")
    test=root/"tools"/"test_sysinfo.py"
    replace(test,"  if idx==0xed:want=0x52303232","  if idx==0xec:want=0x41535931\n  if idx==0xed:want=0x52303232")
    # Existing symmetric and native completion tests still run. Additional
    # cases use different exponents, both directions and both native shapes.
    replace(test," for curve in (1,2):\n  for direction in (False,True):\n   assert configure_profile(curve,3)==1",
        """ assert configure_profile(0x81,0xd3)==0
 assert configure_profile(0x82,0x3d)==0
 assert configure_profile(0x80,0x34)==0
 for curve,shift in ((1,3),(2,3),(0x81,0x24),(0x82,0x42)):
  for direction in (False,True):
   assert configure_profile(curve,shift)==1""")
    replace(test," print('PASS: experimental trapezoid/S-profile, exact finite pulses, active configuration refusal and stop-on-native-fault.')",
        " print('PASS: symmetric/asymmetric native UART dispatch, exact finite pulses, active configuration refusal and stop-on-native-fault.')")

if __name__=="__main__":
    root=pathlib.Path(sys.argv[1]).resolve()
    primary=sys.argv[2:]==["--primary"]
    if primary:
        if root.name!="SERVO42C_Custom_R02_Source" or root.parent.name!="R02":
            raise SystemExit("Expected pinned generated factory source")
    elif len(sys.argv)!=2 or root.name!="asymmetric-qualification":
        raise SystemExit("Expected disposable qualification tree or explicit --primary")
    qualify(root)
