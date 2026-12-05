 # Keep reserved settings bytes and trial-gain semantics in both directions.
 import random
 fmap=[(0x72c+i,i,n) for i,n in ((0,2),(2,2),(4,1),(6,2),(8,1),(9,1),(10,1),(11,1),(12,1),(16,4),(20,2),(22,2),(24,2),(26,2))]
 fmap += [(0x5e4+i,28+i,2) for i in (0,2,4)] + [(0x5f6+i,34+i,n) for i,n in ((0,1),(2,2),(4,2),(6,1))]
 fmap += [(0x5ea+i,42+i,2) for i in (0,2,4)] + [(0x5f0+i,48+i,2) for i in (0,2,4)]
 rng=random.Random(425)
 for trial in (0,1):
  ram=bytearray(rng.getrandbits(8) for _ in range(8192));ram[syms['studio_trial_active']-BASE]=trial
  expected=bytearray(ram)
  for offset,record,n in fmap:
   source=syms['studio_trial_saved']-BASE+offset-0x5ea if trial and 0x5ea<=offset<0x5f0 else offset
   expected[0x6f4+record:0x6f4+record+n]=ram[source:source+n]
  put(expected,0x6f4+54,1,2)
  v=VM(flash,ins,ram,{});v.execute(addr('copy_runtime_settings'));assert v.ram[:0xa54]==expected[:0xa54]
  image=bytearray(flash);image[0x7c00:0x7c40]=bytes(rng.getrandbits(8) for _ in range(64))
  put(v.ram,4,0x7c00,4);expected=bytearray(v.ram)
  for offset,record,n in fmap:expected[offset:offset+n]=image[0x7c00+record:0x7c00+record+n]
  v.flash=bytes(image);v.execute(addr('read_active_settings_record'));assert v.ram[:0xa54]==expected[:0xa54]
 print('PASS: compact settings transfer preserves reserved bytes and trial gains.')
 # Native UART, real NOR flash primitives and complete LUT writer; only
 # inverse lookup is scripted. Record flash images at power-loss boundaries.
 class RestoreVM(FlashVM,FaultVM):
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs);self.cutpoints=[]
  def write(self,a,n,v):
   super().write(a,n,v)
   if 0x7e00<=a<0x10000 and (len(self.operations) in (1,2) or a==0x8000 and n==1):self.cutpoints.append(bytes(self.flash))
 configured=settings_board(2,0)
 assert setting_packet(configured,0x85,[2])==1
 image=bytearray(configured.flash)
 calibration_fixture(image,[i*16384//200 for i in range(200)])
 # Staged knots below are offset by 123 raw counts. Model one complete
 # encoder turn and check every byte that the real writer persisted.
 knots=[(123+i*16384//200)&16383 for i in range(200)]
 restored_angles=factory_calibration_values(knots)
 restore=RestoreVM(image,ins,bytearray(8192),{0x40000004:1},callbacks={addr('encoder_inverse_lookup'):('lookup',lambda v:v.r.__setitem__(0,restored_angles[v.r[0]]))})
 restore.execute(addr('initialize_factory_data'));restore.execute(addr('load_or_initialize_settings'));restore.execute(addr('studio_uart_defaults'))
 restore.ram[0x735]=2;restore.ram[owner]=restore.ram[latch]=1
 put(restore.ram,0x5e8,25,2);put(restore.ram,0x742,65535,2);put(restore.ram,0x740,0xe0,2)
 restore.execute(addr('load_calibration_knots'),limit=500000);assert restore.r[0]==1
 def transfer(op,args,n=1):
  body=bytes((0xe0,op,*args))
  for byte in body+bytes((sum(body)&255,)):
   restore.mmio[0x40000010]=1;restore.mmio[0x40000000]=byte;restore.execute(addr('uart0_irq'),limit=500000)
  reply=[restore.mmio[0x40000000]&255]
  for _ in range(n+1):
   restore.mmio[0x40000010]=2;restore.execute(addr('uart0_irq'));reply.append(restore.mmio[0x40000000]&255)
  restore.mmio[0x40000010]=2;restore.execute(addr('uart0_irq'))
  assert reply[0]==0xe0 and reply[-1]==(sum(reply[:-1])&255),reply
  return int.from_bytes(bytes(reply[1:-1]),'big')
 def stage(values):
  for i,x in enumerate(values):assert transfer(0xac,list(x.to_bytes(2,'big')))==i+1
  for i,x in enumerate(values):assert transfer(0xab,list((0x8000+i).to_bytes(2,'big')),4)==x
 before=bytes(restore.flash)
 restore.ram[latch]=0;assert transfer(0x8e,[7])==0;restore.ram[latch]=1
 assert transfer(0x8e,[8])==0
 restore.mmio[0x40000c30]=0x1000;assert transfer(0x8e,[7])==0;restore.mmio[0x40000c30]=0
 assert transfer(0x8e,[7])==1 and restore.ram[cs]==6
 assert transfer(0x8e,[9])==0 and transfer(0xac,[0x40,0])==0
 assert transfer(0x85,[0])==0 and transfer(0x8e,[4])==0
 stage([1,2,3]);assert bytes(restore.flash)==before and not restore.operations
 assert transfer(0x8e,[0])==1 and restore.ram[cs]==9
 restore.execute(addr('studio_cal_poll'),limit=500000);assert restore.ram[cs]==0 and restore.ram[busy]==0
 assert restore.ram[0x748:0x8d8]==before[0x7e00:0x7f90] and bytes(restore.flash)==before
 assert transfer(0x8e,[7])==1;stage([1]*200)
 assert transfer(0x8e,[9])==1;restore.execute(addr('studio_cal_poll'),limit=500000)
 assert restore.ram[cs]==0 and not restore.operations and bytes(restore.flash)==before
 assert transfer(0x8e,[7])==1
 stage(knots)
 assert transfer(0xac,[0,0])==0 and not restore.operations
 assert transfer(0x8e,[9])==1 and restore.ram[cs]==7
 restore.execute(addr('studio_cal_poll'),limit=10000000)
 assert restore.ram[cs]==4 and restore.ram[busy]==0 and restore.ram[latch]==1
 assert restore.operations[0]==('program',0x7f96,0) and restore.operations[1]==('erase',0x7e00)
 assert restore.operations[-1]==('program',0x7f96,1)
 assert restore.flash[:0x7e00]==before[:0x7e00] and restore.ram[0x5e2]==0
 assert all(not(restore.mmio.get(a,0)&0x1000) for a in gates)
 assert [restore.read(0x7e00+2*i,2) for i in range(200)]==knots
 assert restore.flash[0x8000:]==b''.join(angle.to_bytes(2,'little') for angle in restored_angles)
 reboot=FlashVM(restore.flash,ins,bytearray(8192),{});reboot.execute(addr('load_calibration_knots'),limit=500000);assert reboot.r[0]==1
 assert len(restore.cutpoints)>=3
 for partial in restore.cutpoints:
  reboot=FlashVM(partial,ins,bytearray(8192),{});reboot.execute(addr('load_calibration_knots'));assert reboot.r[0]==0 and reboot.ram[0xb]==0
 print('PASS: calibration restore transfer, geometry/gate admission, cancellation, invalid knots, complete flash writer and power-loss marker order (NOR model, scripted inverse).')
 # Valid flash markers and knots alone do not authorize a damaged table.
 # An erased LUT, a single erased page, and a discontinuity across the
 # raw encoder wrap must all clear previously latched RAM readiness.
 for address,length in ((0x8000,32768),(0xc000,512),(0xfffe,2)):
  corrupt=bytearray(restore.flash)
  corrupt[address:address+length]=b'\xff'*length
  reboot=FlashVM(corrupt,ins,bytearray(reboot.ram),{})
  reboot.execute(addr('load_calibration_knots'),limit=500000)
  assert reboot.r[0]==0 and reboot.ram[0xb]==0 and reboot.read(BASE+0x8dc,4)==0,(address,length)
 # An in-range, one-count error between anchors must also be rejected.
 wrong=bytearray(restore.flash)
 raw=knots[0]+1;put(wrong,0x8000+2*raw,restored_angles[raw]+1,2)
 reboot=FlashVM(wrong,ins,bytearray(8192),{})
 reboot.execute(addr('load_calibration_knots'),limit=500000)
 assert reboot.r[0]==0 and reboot.ram[0xb]==0
 # A complete reverse turn can have a one-count raw interval and the
 # factory's signed interpolation overshoot at its shared endpoint.
 reverse=bytearray(image)
 reverse_knots=[50]+[(49-(i-1)*16383//199)&16383 for i in range(1,200)]
 calibration_fixture(reverse,reverse_knots)
 reboot=FlashVM(reverse,ins,bytearray(8192),{})
 reboot.execute(addr('load_calibration_knots'),limit=500000)
 assert reboot.r[0]==1 and reboot.ram[0xb]==1
 for raw in (0,48,49,50,51,16383,*range(77,16384,263)):
  reboot.r[0]=raw;reboot.execute(addr('encoder_inverse_lookup'))
  assert reboot.r[0]==reboot.read(0x8000+2*raw,2),raw
 print('PASS: compiled calibration loader verifies factory interpolation in both directions and rejects erased regions and a one-count interior error.')
