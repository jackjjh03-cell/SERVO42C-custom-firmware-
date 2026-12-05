"""Differential compiled control-loop checks without private board data.

Compare unoptimized ABI 3 and optimized trajectory candidates using a synthetic calibrated
LUT and identical scripted encoder/MMIO state. The interpreter instruction
counts are NOT hardware cycle counts or proof of interrupt deadlines.
"""
import argparse
import hashlib
import tempfile
import pathlib
import random
import sys

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("factory_source",type=pathlib.Path)
    p.add_argument("reference",type=pathlib.Path)
    p.add_argument("candidate",type=pathlib.Path)
    p.add_argument("--stock-prefix",type=pathlib.Path,help="Exact reassembled stock prefix; only application bytes are used")
    a=p.parse_args()
    sys.path.insert(0,str(a.factory_source/"tools"))
    from audit_factory import nm,wrap_original
    from inspect_elf import read_application
    from integration import VM,put
    from thumb_model import load_ins
    images=[]
    # Synthetic, deterministic LUT; no private board identity/settings.
    reserved=bytearray(b"\xff"*(65536-0x7a00))
    for i in range(16384):put(reserved,0x600+2*i,(i*4+1234)&65535,2)
    for path in (a.reference,a.candidate):
        syms=nm(path);app,_=read_application(path)
        images.append((syms,load_ins(path,0xc0,syms["__flash_code_end"]),app+bytes(reserved),False))
    temp=None
    if a.stock_prefix:
        prefix=a.stock_prefix.read_bytes()
        if len(prefix)!=0x7a44 or hashlib.sha256(prefix).hexdigest()!="6538f476ee297aac4bc265b53e21392f6fd56ccb4f52339f2f112aaebfb22e56":
            raise ValueError("Stock prefix does not match the exact reference")
        stock=prefix[:0x7a00]+bytes(reserved)
        temp=tempfile.TemporaryDirectory()
        oldelf=wrap_original(stock,pathlib.Path(temp.name))
        oldsyms={"motion_timer_irq":0x6d14,"current_adc_irq":0x464,"factory_read_encoder":0x51dc,"factory_irq_config":0xfec}
        images.insert(0,(oldsyms,load_ins(oldelf,0xc0,0x7a00),stock,True))
    sine_tables={}
    for syms,ins,flash,legacy in images:
        if syms.get("sine_q14",0)>=0x20000000:
            vm=VM(flash,ins,bytearray(8192),{})
            vm.stack_floor=syms["__stack_floor"]
            vm.execute(syms["initialize_sine_table"]&~1,limit=100000)
            offset=syms["sine_q14"]-0x20000000
            table=bytes(vm.ram[offset:offset+2560])
            assert hashlib.sha256(table).hexdigest()=="25032e0006c0a329b5ee543d8321aeeef7da88cbb585ccd8f265397cbc87c04e"
            sine_tables[id(syms)]=(offset,table)
    rng=random.Random(0x42c2026)
    peaks={}
    def compare(name,ram,mmio,encoder,k,carry=False):
        results=[]
        for syms,ins,flash,legacy in images:
            callbacks={}
            for n,fn in (("factory_read_encoder",lambda v:v.r.__setitem__(0,encoder)),
                         ("factory_irq_config",lambda v:None)):
                if n not in syms:raise RuntimeError("Missing model boundary: "+n)
                callbacks[syms[n]&~1]=(n,fn)
            memory=bytearray(ram)
            if id(syms) in sine_tables:
                offset,table=sine_tables[id(syms)];memory[offset:offset+len(table)]=table
            vm=VM(flash,ins,memory,mmio,callbacks=callbacks,legacy=legacy)
            if not legacy:
                vm.stack_floor=syms["__stack_floor"]
            vm.execute(syms[name]&~1,limit=200000)
            results.append((bytes(vm.ram[:0xa54]),vm.mmio,vm.calls,vm.steps))
        if len(results)==3:
            stock,reference,candidate=results
            assert stock[:3]==reference[:3],('stock vs reference',name,k,[(hex(i),x,y) for i,(x,y) in enumerate(zip(stock[0],reference[0])) if x!=y][:12],stock[2],reference[2])
        a,b=results[-2:]
        assert a[:3]==b[:3],(name,k,[(hex(i),x,y) for i,(x,y) in enumerate(zip(a[0],b[0])) if x!=y][:12],a[2],b[2])
        old,new,delta=peaks.get(name,(0,0,0))
        peaks[name]=(max(old,a[3]),max(new,b[3]),max(delta,b[3]-a[3]))
        if carry:
            # Carry only the factory workspace into the next invocation.
            # New features are off and the RAM sine table is reinstalled.
            next_ram=bytearray(8192)
            next_ram[:0xa54]=results[-1][0]
            return next_ram,dict(results[-1][1])
        return results[-1][0]
    def fixture():
        # Zero the C global area so new optional travel guards are inactive; randomize
        # the legacy workspace only, as an independent control regression.
        ram=bytearray(8192)
        ram[:0xa54]=rng.getrandbits(0xa54*8).to_bytes(0xa54,"little")
        mmio={addr:rng.getrandbits(32) for base in
              (0x40002000,0x40020000,0x40021000,0x40002400,0x40002480,0x40000c00,
               0x40000d00,0x40020d00,0x40020e00,0x40003000,0x40005800,0x40021800)
              for addr in range(base,base+256,4)}
        return ram,mmio
    for k in range(96):
        ram,mmio=fixture()
        ram[0x735]=k%3;ram[0x13]=(k//3)%4;ram[0x738]=(k//12)%2;ram[0x737]=(k//24)%2;ram[0xb]=1
        for o,values,n in [(0x72c,[16,32,128,166,167,256],2),(0x732,[0,3276,65535],2),
                (0x5e8,[25,50],2),(0x654,[8192,4096,65536,1],4),
                (0x660,[0,1,2000,65535],4),(0x674,[0,998,999,1000,1001],4),
                (0x6dc,[0,4000,4001,8000,-8000],4)]:
            put(ram,o,values[k%len(values)],n)
        # Include the complete legal OPEN Ma range, including the upper
        # endpoint, in stock/reference/candidate machine-code parity.
        ma=200*((k//3)%13)
        for o,v,n in [(0x5e4,ma,2),(0x658,3000,4),(0x65c,-3000,4),
                      (0x5ea,1638,2),(0x5ec,1,2),(0x5ee,1638,2)]:
            put(ram,o,v,n)
        for o in (0x680,0x688,0x690,0x698,0x6a0):put(ram,o,rng.randrange(-100000,100001),8)
        encoder=rng.randrange(16384)
        if k%7==0:
            put(ram,0x674,999,4);put(ram,0x6dc,5000,4)
            ram[0x737]=1;ram[0x735]=1
            angle=(encoder*4+1234)&65535;put(ram,0x690,angle,8);put(ram,0x698,angle,8)
        result=compare("motion_timer_irq",ram,mmio,encoder,k)
        if ram[0x735]==0:
            # This is a factory raw command, not a calibrated mA reading.
            assert int.from_bytes(result[0x6d8:0x6dc],"little")== (ma+600 if ma else 0),("OPEN Ma command",k,ma)
    for k in range(96):
        ram,mmio=fixture()
        put(ram,0x8e0,[0,744,745,2048,4095][k%5],4)
        ram[0xb]=k%2;ram[0x6c0]=(k//2)%2
        put(ram,0x5e8,[25,50][k%2],2);put(ram,0x746,[0,600,1080,1200][k%4],2);put(ram,0xc,k%2,4)
        mmio[0x40021014]=0x50000 if k%2 else 0
        mmio[0x40021814]=[1,2,3][k%3];mmio[0x40021808]=rng.randrange(2000);mmio[0x4002180c]=rng.getrandbits(32)
        compare("current_adc_irq",ram,mmio,rng.randrange(16384),k)
    for name,(ref,new,delta) in peaks.items():
        print("PASS: 96 "+name+" comparisons; legacy workspace, MMIO and modeled calls identical. Peak modeled instructions: reference={}, candidate={}, max paired increase={}.".format(ref,new,delta))
    # Exercise complete, valid factory-scale configurations rather than
    # independently randomized scale and microstep fields. Cover the exact
    # interpolation cutoff and positive/negative 16-bit pulse counter wrap.
    configured=0
    for geometry in (25,50):
        for micro in (1,3,16,37,127,166,167,255,256):
            for mode in (0,1,2):
                for interpolation in (0,1):
                    for direction in (-1,1):
                        ram,mmio=fixture()
                        old=0xffff if direction>0 else 0
                        new=(old+2*direction)&0xffff
                        pulses=direction*(geometry*8*micro//4)
                        scale=(8192+micro//2)//micro
                        encoder=16383 if direction>0 else 0
                        angle=(encoder*4+1234)&65535
                        for o,v,n in ((0xb,1,1),(0x13,2,1),(0x10,new,2),
                                      (0x5e2,1,1),(0x5e4,1200,2),(0x5e8,geometry,2),
                                      (0x5ea,1638,2),(0x5ec,1,2),(0x5ee,1638,2),
                                      (0x648,0,1),(0x649,0,1),(0x64a,old,2),
                                      (0x654,scale,4),(0x658,3000,4),(0x65c,-3000,4),
                                      (0x660,2000,4),(0x66c,0,4),(0x670,0,4),
                                      (0x674,0,4),(0x678,0,4),(0x680,pulses,8),
                                      (0x688,0,8),(0x690,angle,8),(0x698,angle,8),
                                      (0x6a0,0,8),(0x6dc,0,4),(0x72c,micro,2),
                                      (0x732,3276,2),(0x735,mode,1),(0x737,1,1),
                                      (0x738,interpolation,1)):
                            put(ram,o,v,n)
                        mmio[0x40003000]=new
                        result=compare("motion_timer_irq",ram,mmio,encoder,
                                       ("configured",geometry,micro,mode,interpolation,direction))
                        assert int.from_bytes(result[0x680:0x688],"little",signed=True)==pulses+2*direction
                        assert int.from_bytes(result[0x64a:0x64c],"little")==new
                        configured+=1
    assert configured==216
    print("PASS: 216 valid factory geometry/microstep/mode/interpolation configurations and signed pulse-counter wraps; stock/reference/candidate state identical.")
    # Stateful paired motion/current IRQ qualification. In contrast to the
    # isolated randomized cases, carry forward the entire legacy workspace
    # and peripheral registers so PID integrals, interpolation, encoder
    # rollover, signed pulse accumulation and PWM feedback evolve together.
    # Encoder and ADC samples are scripted, not a physical motor model.
    sequence_ticks=0
    for geometry in (25,50):
        for micro in (16,167):
            for mode in (0,1,2):
                ram=bytearray(8192)
                mmio={}
                encoder=16380
                angle=(encoder*4+1234)&65535
                for o,v,n in ((0xb,1,1),(0x13,2,1),(0x10,65534,2),
                              (0x5e2,1,1),(0x607,1,1),(0x5e4,1200,2),
                              (0x5e8,geometry,2),(0x5ea,1638,2),
                              (0x5ec,1,2),(0x5ee,1638,2),(0x64a,65534,2),
                              (0x654,(8192+micro//2)//micro,4),
                              (0x658,8192//geometry,4),(0x65c,-(8192//geometry),4),
                              (0x660,(0x200000+geometry*micro//2)//(geometry*micro),4),
                              (0x690,angle,8),(0x698,angle,8),
                              (0x6e4,2048,4),(0x6e8,2048,4),
                              (0x72c,micro,2),(0x732,3276,2),(0x735,mode,1),
                              (0x737,1,1),(0x738,1,1),(0x746,1080,2)):
                    put(ram,o,v,n)
                # Use the real software-divider fallback and legal PWM
                # compare values. Model only the input samples and IRQ flags.
                mmio[0x40021814]=2
                for addr in (0x40000c30,0x40000d30):mmio[addr]=0x1000
                for addr in (0x40000c3c,0x40000c40,0x40000d3c,0x40000d40):
                    mmio[addr]=1200
                counter=65534
                for tick in range(32):
                    step=2 if tick<12 else -2 if tick<24 else 0
                    counter=(counter+step)&65535
                    encoder=(encoder+step)&16383
                    put(ram,0x10,counter,2)
                    mmio[0x40003000]=counter
                    key=("sequence",geometry,micro,mode,tick)
                    ram,mmio=compare("motion_timer_irq",ram,mmio,encoder,key,carry=True)
                    # Include a low-supply sample and exact recovery threshold.
                    supply=744 if tick==12 else 745 if tick==13 else 2048
                    put(ram,0x8e0,supply,4)
                    mmio[0x40021014]=(mmio.get(0x40021014,0)&~0x70000)|0x50000
                    ram,mmio=compare("current_adc_irq",ram,mmio,encoder,key,carry=True)
                    sequence_ticks+=1
    assert sequence_ticks==384
    print("PASS: 384 consecutive paired motion/current interrupts across all native modes, two geometries, interpolation boundaries, signed wrap and supply threshold recovery; stock/reference/candidate state identical.")
    # A stationary UART hold must generate signed restoring demand when
    # the encoder is displaced without any incoming motion pulses. Check
    # the compiled native PID in both directions, not just gate flags.
    for direction in (-1,1):
        ram=bytearray(8192)
        encoder=1000
        angle=(encoder*4+1234)&65535
        for o,v,n in ((0xb,1,1),(0x13,0,1),(0x5e2,1,1),(0x607,1,1),
                      (0x5e8,25,2),(0x5ea,1638,2),(0x5ec,1,2),(0x5ee,1638,2),
                      (0x654,512,4),(0x658,327,4),(0x65c,-327,4),
                      (0x680,(angle*25+256)//512,8),(0x690,angle,8),(0x698,angle,8),
                      (0x6a0,angle,8),(0x72c,16,2),(0x732,3276,2),
                      (0x735,2,1),(0x737,1,1),(0x738,0,1)):
            put(ram,o,v,n)
        mmio={}
        ram,mmio=compare("motion_timer_irq",ram,mmio,encoder,("hold baseline",direction),carry=True)
        pulses=bytes(ram[0x680:0x688])
        ram,mmio=compare("motion_timer_irq",ram,mmio,encoder+64*direction,("hold displacement",direction),carry=True)
        error=int.from_bytes(ram[0x66c:0x670],"little",signed=True)
        demand=int.from_bytes(ram[0x6dc:0x6e0],"little",signed=True)
        assert direction*error<0 and direction*demand<0,(direction,error,demand)
        assert bytes(ram[0x680:0x688])==pulses and ram[0x13]==0
    print("PASS: compiled idle UART loop generates restoring PID demand after encoder displacement in both directions without motion pulses.")
    # Run active torque separately from the disabled-feature parity vectors.
    syms,ins,flash,legacy=images[-1]
    if "studio_torque_command" in syms:
        base=0x20000000
        def off(name):return syms[name]-base
        def addr(name):return syms[name]&~1
        def torque_case(demand,delta=0,protection=1,stall=False):
            ram=bytearray(8192)
            encoder=123
            angle=encoder*4+1234
            for o,v,n in ((0xb,1,1),(0x13,1,1),(0x5e2,1,1),
                          (0x607,1,1),(0x5e8,50,2),(0x654,1638,4),
                          (0x658,3000,4),(0x65c,-3000,4),(0x72c,16,2),
                          (0x732,3276,2),(0x735,2,1),(0x737,protection,1),
                          (0x690,angle,8),(0x698,angle-delta,8),
                          (0x678,123456,4),(0x674,999 if stall else 0,4),
                          (0x6dc,5000 if stall else 0,4)):
                put(ram,o,v,n)
            put(ram,off("studio_owned"),1,1)
            put(ram,off("studio_lease_ticks"),20,2)
            put(ram,off("studio_lease_left"),20,2)
            put(ram,off("studio_torque_command"),demand,2)
            if id(syms) in sine_tables:
                offset,table=sine_tables[id(syms)]
                ram[offset:offset+len(table)]=table
            gates=(0x40000c30,0x40000d30)
            compares=(0x40000c3c,0x40000c40,0x40000d3c,0x40000d40)
            mmio={a:0x1000 for a in gates}
            mmio.update({a:100 for a in compares})
            mmio[0x40021014]=0x80000
            cb={addr("factory_read_encoder"):("encoder",lambda v:v.r.__setitem__(0,encoder)),
                addr("factory_irq_config"):("irq",lambda v:None)}
            vm=VM(flash,ins,ram,mmio,callbacks=cb)
            vm.execute(addr("motion_timer_irq"),limit=200000)
            def read(o,n=4,signed=False):return int.from_bytes(vm.ram[o:o+n],"little",signed=signed)
            assert vm.mmio.get(0x40005814)==0xfe,("torque IRQ acknowledge",demand,delta,protection,stall)
            if abs(delta)>512 or not protection or stall:
                assert vm.ram[off("studio_inhibit")]==1 and vm.ram[0x13]==vm.ram[0x607]==vm.ram[0x5e2]==0
                assert not read(off("studio_torque_command"),2) and not read(off("studio_lease_left"),2)
                assert read(0x6dc)==0 and all(not(vm.mmio.get(a,0)&0x1000) for a in gates)
                assert all((vm.mmio.get(a,0)&65535)==1200 for a in compares)
            else:
                assert read(0x6dc,signed=True)==demand and read(0x678)==0
                assert read(0x670)==read(0x66c)
                assert not vm.ram[off("studio_inhibit")] and vm.ram[0x13]==1
                assert all(vm.mmio.get(a,0)&0x1000 for a in gates)
                assert vm.mmio.get(0x40021014,0)&0x80000
        for demand in (-1000,-1,1,1000):
            torque_case(demand)
        for delta in (-513,513):
            torque_case(100,delta=delta)
        torque_case(100,protection=0)
        torque_case(100,stall=True)
        print("PASS: active compiled torque demand in both directions; excessive movement, protection loss and native stall close gates and clear demand.")
    if temp is not None:
        print("PASS: 192 exact stock-machine-code comparisons against both factory-derived images using synthetic calibrated LUT; legacy RAM, MMIO and modeled calls identical.")
        temp.cleanup()
    print("Physical ADC timing, hardware divider latency, IRQ preemption and motor response are not modeled.")
if __name__=="__main__":main()
