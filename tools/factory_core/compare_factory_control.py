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
            vm.execute(syms["initialize_sine_table"]&~1,limit=100000)
            offset=syms["sine_q14"]-0x20000000
            table=bytes(vm.ram[offset:offset+2560])
            assert hashlib.sha256(table).hexdigest()=="25032e0006c0a329b5ee543d8321aeeef7da88cbb585ccd8f265397cbc87c04e"
            sine_tables[id(syms)]=(offset,table)
    rng=random.Random(0x42c2026)
    peaks={}
    def compare(name,ram,mmio,encoder,k):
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
            vm.execute(syms[name]&~1,limit=200000)
            results.append((bytes(vm.ram[:0xa54]),vm.mmio,vm.calls,vm.steps))
        if len(results)==3:
            stock,reference,candidate=results
            assert stock[:3]==reference[:3],('stock vs reference',name,k,[(hex(i),x,y) for i,(x,y) in enumerate(zip(stock[0],reference[0])) if x!=y][:12],stock[2],reference[2])
        a,b=results[-2:]
        assert a[:3]==b[:3],(name,k,[(hex(i),x,y) for i,(x,y) in enumerate(zip(a[0],b[0])) if x!=y][:12],a[2],b[2])
        old,new,delta=peaks.get(name,(0,0,0))
        peaks[name]=(max(old,a[3]),max(new,b[3]),max(delta,b[3]-a[3]))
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
        for o,v,n in [(0x5e4,k*8,2),(0x658,3000,4),(0x65c,-3000,4),
                      (0x5ea,1638,2),(0x5ec,1,2),(0x5ee,1638,2)]:
            put(ram,o,v,n)
        for o in (0x680,0x688,0x690,0x698,0x6a0):put(ram,o,rng.randrange(-100000,100001),8)
        encoder=rng.randrange(16384)
        if k%7==0:
            put(ram,0x674,999,4);put(ram,0x6dc,5000,4)
            ram[0x737]=1;ram[0x735]=1
            angle=(encoder*4+1234)&65535;put(ram,0x690,angle,8);put(ram,0x698,angle,8)
        compare("motion_timer_irq",ram,mmio,encoder,k)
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
    # Verify calibration acceptance using the compiled native flash loader
    # with freshly built, factory-shaped tables in both rotation directions.
    if "studio_torque_command" in syms:
        def cal_image(direction,offset):
            image=bytearray(flash)
            knots=[(offset+direction*(i*16384//200))%16384 for i in range(200)]
            lut=[None]*16384
            for i,x0 in enumerate(knots):
                x1=knots[(i+1)%200]
                span=((x1-x0+8192)%16384)-8192
                y0=(i*8192+12)//25;y1=((i+1)*8192+12)//25
                for j in range(abs(span)):
                    raw=(x0+direction*j)%16384
                    lut[raw]=(y0+((y1-y0)*j+abs(span)//2)//abs(span))%65536
            assert all(v is not None for v in lut)
            for i,k in enumerate(knots):put(image,0x7e00+2*i,k,2)
            for o,v in ((0x7f90,max(knots)),(0x7f92,min(knots)),(0x7f94,1),(0x7f96,1)):
                put(image,o,v,2)
            for i,v in enumerate(lut):put(image,0x8000+2*i,v,2)
            return image
        def load_cal(image,expected):
            ram=bytearray(8192)
            ram[0xb]=1;put(ram,0x8dc,1,2);put(ram,0x8de,1,2)
            vm=VM(bytes(image),ins,ram,{})
            vm.execute(addr("load_calibration_knots"),limit=2000000)
            assert vm.r[0]==expected,(vm.r[0],expected)
            assert vm.ram[0xb]==expected
            assert int.from_bytes(vm.ram[0x8dc:0x8de],"little")==expected
            assert int.from_bytes(vm.ram[0x8de:0x8e0],"little")==expected
            assert vm.flash==bytes(image) or bytes(vm.flash)==bytes(image)
        for direction in (-1,1):
            for offset in (0,1234,16380):
                image=cal_image(direction,offset)
                load_cal(image,1)
            bad=bytearray(image);put(bad,0x7f96,65535,2);load_cal(bad,0)
            bad=bytearray(image);bad[0x7e02:0x7e04]=bad[0x7e00:0x7e02];load_cal(bad,0)
            bad=bytearray(image);put(bad,0x7f92,16383,2);load_cal(bad,0)
            bad=bytearray(image);put(bad,0x8000+2*12345,32768,2);load_cal(bad,0)
            bad=bytearray(image)
            for i in range(16384):
                o=0x8000+2*i;put(bad,o,(int.from_bytes(bad[o:o+2],"little")+128)&65535,2)
            load_cal(bad,0)
        print("PASS: native stored calibration accepts complete forward/reverse tables and rejects bad flags, duplicate knots, metadata mismatch, corrupted LUT and mismatched phase.")
    if temp is not None:
        print("PASS: 192 exact stock-machine-code comparisons against both factory-derived images using synthetic calibrated LUT; legacy RAM, MMIO and modeled calls identical.")
        temp.cleanup()
    print("Physical ADC timing, hardware divider latency, IRQ preemption and motor response are not modeled.")
if __name__=="__main__":main()
