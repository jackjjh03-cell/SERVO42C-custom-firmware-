 # Pause the compiled startup only at ADC, fault display or the OLED loop.
 # Use real UART setup, checksum, parser, dispatcher and reply interrupts.
 class StartupWait(Exception):pass
 def pause_startup(v):raise StartupWait
 class StartupBoard(FlashVM,FaultVM):
  adc_stuck=False
  def read(self,a,n):
   if a==0x400024b0:
    if self.adc_stuck and self.mmio.get(0x400024c8)==1:raise StartupWait
    return 0x20
   if a in (0x40002494,0x40002498):return 2048
   return super().read(a,n)
 def startup_exchange(v,op,args,n):
  address=v.read(BASE+0x740,2)
  frame=bytes((address,op,*args))
  assert v.mmio.get(0x40000004,0)&1
  for byte in frame+bytes((sum(frame)&255,)):
   v.mmio[0x40000010]=1;v.mmio[0x40000000]=byte
   v.execute(addr('uart0_irq'))
  reply=[v.mmio[0x40000000]&255]
  for _ in range(n+1):
   assert v.mmio.get(0x40000004,0)&2
   v.mmio[0x40000010]=2;v.execute(addr('uart0_irq'))
   reply.append(v.mmio[0x40000000]&255)
  v.mmio[0x40000010]=2;v.execute(addr('uart0_irq'))
  assert reply[0]==address and reply[-1]==(sum(reply[:-1])&255),reply
  return int.from_bytes(bytes(reply[1:-1]),'big')
 def setup_button():
  sequence=iter((1,1,0,0,1,1))
  return lambda v:v.r.__setitem__(0,next(sequence,0))
 for stage in (5,4,3,2):
  image=bytearray(flash)
  image[0x7c00:]=b'\xff'*(0x10000-0x7c00)
  if stage!=4:
   image[0x7c00:0x7c40]=good
   put(image,0x7c10,25000,4);put(image,0x7c14,0xe5,2)
  def delay(v):
   if stage==4 and v.r[0]==3:v.ram[0x6e0]=1 # ADC IRQ reports insufficient phase feedback.
  def display(v):
   if stage==4 and v.ram[0x648]==4:pause_startup(v)
  cb={addr('boot_banner'):('banner',lambda v:None),
      addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
      addr('factory_delay_ms'):('elapsed time',delay),
      addr('gpio_read_input_bit'):('menu key',setup_button()),
      addr('encoder_startup_status'):('encoder status',lambda v:v.r.__setitem__(0,int(stage==3))),
      addr('display_three_lines'):('fault display',display),
      addr('factory_foreground_ui'):('OLED menu',pause_startup)}
  boot=StartupBoard(image,ins,bytearray(8192),{},callbacks=cb)
  boot.adc_stuck=stage==5
  boot.execute(addr('initialize_factory_data'))
  put(boot.ram,0x0c,1,4)
  try:boot.execute(addr('factory_startup_diagnostics'),limit=500000)
  except StartupWait:pass
  else:raise AssertionError(('did not enter startup wait',stage))
  assert startup_exchange(boot,0x8d,[39],4)==(128|stage),stage
  assert startup_exchange(boot,0x8d,[0xd4],4)&255==(128|stage),stage
  assert startup_exchange(boot,0x8d,[2],4)==(0xe0 if stage==4 else 0xe5)
  assert boot.read(BASE+0x73c,4)==(0 if stage==4 else 25000)
  assert startup_exchange(boot,0x8d,[1],4)==(115200 if stage==4 else 25000)
  assert startup_exchange(boot,0x8d,[0xf6],4)==0 and not boot.ram[0x5e2]
  assert startup_exchange(boot,0x30,[],6)==0
  if stage==3:
   assert boot.ram[magnet] and boot.mmio[0xe000e180]==0x01000032
   boot.ram[local_busy]=1
   boot.r[0]=0;boot.execute(addr('menu_uart_baud'))
   assert not (boot.mmio[0x40000004]&3)
   boot.r[0]=3;boot.execute(addr('menu_uart_baud'))
   boot.ram[local_busy]=0
   assert startup_exchange(boot,0x8d,[39],4)==0x83 and not boot.operations
  before=bytes(boot.ram)
  boot.ram[0x13]=2  # Startup rejects even the legacy replacement side effect.
  for op,args in ((0x8e,[0]),(0x8e,[4]),(0x80,[0]),(0x82,[0]),(0x84,[4]),
                  (0x8a,[6]),(0xa0,[0,4]),(0xf3,[1]),(0xf6,[129]),(0xfd,[129,0,0,0,1]),(0x3f,[])):
   assert startup_exchange(boot,op,args,1)==0,(stage,op)
   assert boot.ram[0x13]==2 and not boot.ram[0x5e2] and not boot.ram[owner]
   assert all(not(boot.mmio.get(g,0)&0x1000) for g in gates)
  assert bytes(boot.ram[0x72c:0x744])==before[0x72c:0x744] and not boot.operations and bytes(boot.flash)==bytes(image)
 print('PASS: compiled startup UART reports ADC, phase, magnet and missing-calibration states and blocks writes before normal initialization.')

 # Cut power at the erase boundary of the actual NOR-model settings commit.
 # A surviving calibration record identifies an erased commissioned board.
 class RolloverCut(FlashVM,FaultVM):
  def write(self,a,n,value):
   super().write(a,n,value)
   if self.operations==[('erase',0x7c00)]:raise StartupWait
 image=bytearray(flash)
 for i in range(8):image[0x7c00+64*i:0x7c40+64*i]=good
 put(image,0x7f94,1,2);put(image,0x7f96,1,2)
 cutting=RolloverCut(image,ins,bytearray(8192),{})
 cutting.execute(addr('load_or_initialize_settings'))
 assert cutting.read(BASE+4,4)==0x7dc0
 try:cutting.execute(addr('factory_commit'),limit=500000)
 except StartupWait:pass
 else:raise AssertionError('settings rollover never erased its page')
 assert cutting.read(0x7c00,4)==0xffffffff and cutting.read(0x7dfc,4)==0xffffffff
 reboot=StartupBoard(cutting.flash,ins,bytearray(8192),{},callbacks={
  addr('boot_banner'):('banner',lambda v:None),
  addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
  addr('factory_delay_ms'):('must not commission',pause_startup)})
 reboot.execute(addr('initialize_factory_data'))
 put(reboot.ram,0x0c,1,4)
 reboot.execute(addr('factory_startup_diagnostics'))
 put(reboot.ram,0x0c,0,4)
 assert startup_exchange(reboot,0x8d,[0xf2],4)==1 and startup_exchange(reboot,0x8d,[0xf6],4)==0
 for op,args in ((0x8e,[4]),(0x80,[0]),(0x82,[0]),(0x3f,[])):
  assert startup_exchange(reboot,op,args,1)==0 and not reboot.operations
 assert startup_exchange(reboot,0x8e,[0],1)==1 # Explicit Disable remains available.
 assert bytes(reboot.flash)==bytes(cutting.flash) and not reboot.ram[0x5e2]
 assert all(not(reboot.mmio.get(g,0)&0x1000) for g in gates)
 print('PASS: power cut after actual settings-page erase leaves the calibrated unit in a diagnostic storage fault without drive or flash writes.')

 # Use a controller that previously ran OPEN without calibration. Its
 # flash looks exactly like a new unit after rollover erases the settings.
 uncalibrated=bytearray(flash)
 for i in range(8):
  uncalibrated[0x7c00+64*i:0x7c40+64*i]=good
  put(uncalibrated,0x7c09+64*i,0,1)
 cutting_open=RolloverCut(uncalibrated,ins,bytearray(8192),{})
 cutting_open.execute(addr('load_or_initialize_settings'))
 assert cutting_open.ram[0x735]==0
 try:cutting_open.execute(addr('factory_commit'),limit=500000)
 except StartupWait:pass
 else:raise AssertionError('uncalibrated OPEN journal rollover did not erase its page')
 assert cutting_open.flash==flash

 # Observe actual compare-register writes and pause independently of the
 # firmware's call stack so UART can be tested during the button wait.
 class SetupBoard(StartupBoard):
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs)
   self.driven_compares=[]
  def write(self,a,n,value):
   if a in compares and value&65535!=1200:self.driven_compares.append(a)
   super().write(a,n,value)
 setup_msgs=('No config','Press ENT','To set up')
 for sequence,accepted in (([0]*8,False),([1]*8,False),([1,1]+[0]*8,False),
                           ([0,1,0,1,1,1,0,1,0,0,0,1,0,1,1],True)):
  buttons=iter(sequence)
  observed=[]
  def key(v):
   assert v.r[:2]==[0,10] and v.ram[0x648]==6
   value=next(buttons,None)
   if value is None:raise StartupWait
   v.r[0]=value
  def screen(v):
   assert v.ram[0x648]==6
   for address,text in zip(v.r[:3],setup_msgs):
    assert bytes(v.read(address+i,1) for i in range(len(text)+1))==text.encode()+b'\0'
   observed.append('prompt')
  def setup_delay(v):
   if v.r[0]==3:
    assert accepted and v.ram[0x648]==5 and v.driven_compares
    observed.append('phase')
    raise StartupWait
  setup=SetupBoard(cutting_open.flash,ins,bytearray(8192),{},callbacks={
   addr('boot_banner'):('banner',lambda v:None),
   addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
   addr('factory_delay_ms'):('elapsed time',setup_delay),
   addr('display_three_lines'):('setup prompt',screen),
   addr('gpio_read_input_bit'):('setup button',key)})
  setup.execute(addr('initialize_factory_data'))
  put(setup.ram,0x0c,1,4)
  try:setup.execute(addr('factory_startup_diagnostics'),limit=500000)
  except StartupWait:pass
  else:raise AssertionError('did not reach the expected button or phase checkpoint')
  assert observed==(['prompt','phase'] if accepted else ['prompt']),observed
  assert bool(setup.driven_compares)==accepted and not setup.operations
  if not accepted:
   assert startup_exchange(setup,0x8d,[39],4)==0x86
   assert startup_exchange(setup,0x8d,[0xd4],4)&255==0x86
   assert startup_exchange(setup,0x8d,[0xf6],4)==0
   assert startup_exchange(setup,0x8e,[4],1)==0 and startup_exchange(setup,0x3f,[],1)==0
   assert not setup.operations and not setup.driven_compares

 # A usable saved settings record bypasses the entire first-setup path,
 # including OPEN without an encoder calibration.
 for mode in (0,1,2):
  commissioned=bytearray(uncalibrated)
  put(commissioned,0x7dc9,mode,1)
  boot=SetupBoard(commissioned,ins,bytearray(8192),{},callbacks={
   addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
   addr('factory_delay_ms'):('elapsed time',lambda v:None),
   addr('display_three_lines'):('unwanted setup prompt',pause_startup),
   addr('gpio_read_input_bit'):('unwanted setup key',pause_startup),
   addr('encoder_startup_status'):('healthy encoder',lambda v:v.r.__setitem__(0,0))})
  boot.execute(addr('initialize_factory_data'))
  put(boot.ram,0x0c,1,4);boot.ram[0x648]=5
  boot.execute(addr('startup_prepare'),limit=500000)
  # The saved closed-loop records still require calibrated feedback.
  assert boot.r[0]==(2 if mode else 0) and boot.ram[0x735]==mode
  assert not boot.driven_compares and not boot.operations
 print('PASS: erased OPEN journal waits for a fresh debounced Enter press and release with outputs off and diagnostic UART active; saved modes skip setup.')

 # Initial commit can fail after the phase/geometry tests on a blank unit.
 # Use scripted working feedback, with the actual flash wrapper rejecting writes.
 def valid_initial_feedback(v):
  if v.r[0]==3:
   v.ram[0x6e0]=1
   put(v.ram,0x6ec,100,4);put(v.ram,0x6f0,100,4)
 for flash_busy in (False,True):
  virgin=StartupBoard(flash,ins,bytearray(8192),{},callbacks={
   addr('boot_banner'):('banner',lambda v:None),
   addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
   addr('factory_delay_ms'):('time and feedback',valid_initial_feedback),
   addr('gpio_read_input_bit'):('setup button',setup_button()),
   addr('encoder_startup_status'):('healthy encoder',lambda v:v.r.__setitem__(0,0)),
   addr('geometry_abs'):('valid physical geometry',lambda v:v.r.__setitem__(0,61)),
   addr('display_three_lines'):('startup screen',lambda v:None if v.ram[0x648]==6 else pause_startup(v))})
  virgin.busy=flash_busy
  virgin.execute(addr('initialize_factory_data'))
  put(virgin.ram,0x0c,1,4)
  try:virgin.execute(addr('factory_startup_diagnostics'),limit=500000)
  except StartupWait:
   assert not flash_busy and virgin.ram[0x648]==2
   assert virgin.read(0x7c36,2)==1 and len(virgin.operations)==29
  else:
   assert flash_busy and not virgin.operations
   put(virgin.ram,0x0c,0,4)
  assert startup_exchange(virgin,0x8d,[0xf2],4)==int(flash_busy)
  assert startup_exchange(virgin,0x8d,[39],4)==(0 if flash_busy else 0x82)
  assert startup_exchange(virgin,0x8d,[0xf6],4)==0
  assert startup_exchange(virgin,0x8e,[4],1)==0 and not virgin.ram[0x5e2]
 print('PASS: confirmed first setup commits defaults and continues to calibration; an initial commit failure reports inhibited storage fault.')

 # Factory Restore on a calibrated device uses the ordinary settings journal.
 # Exercise the real dispatcher, NOR write and loader, including every point
 # in an append at which power could fail between programmed halfwords.
 restore_before=bytearray(image)
 put(restore_before,0x7c00,64,2);put(restore_before,0x7c14,0xe0,2)
 restore_before[0x7c40:0x7e00]=b'\xff'*448
 class RestoreCut(StartupBoard):
  cut=0
  def write(self,a,n,value):
   count=len(self.operations)
   super().write(a,n,value)
   if len(self.operations)>count and len(self.operations)==self.cut:raise StartupWait
 def make_restore_board(before):
  v=RestoreCut(before,ins,bytearray(8192),{},callbacks={
   addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000)),
   addr('factory_delay_ms'):('OLED delay',lambda v:None),
   addr('display_three_lines'):('Restore success screen',lambda v:None)})
  v.execute(addr('load_or_initialize_settings'))
  v.execute(addr('studio_uart_defaults'));v.execute(addr('factory_apply_uart'))
  return v
 for case in ('append','rollover','busy'):
  before=bytearray(restore_before)
  if case=='rollover':before[0x7c40:0x7e00]=before[0x7c00:0x7c40]*7
  restored=make_restore_board(before)
  restored.busy=case=='busy'
  assert startup_exchange(restored,0x3f,[],1)==int(case!='busy'),case
  assert (('Restore success screen' in restored.calls)==(case!='busy')),case
  assert restored.flash[:0x7c00]==before[:0x7c00] and restored.flash[0x7e00:]==before[0x7e00:]
  assert startup_exchange(restored,0x8d,[0xf2],4)==int(case=='busy')
  if case=='append':
   assert restored.flash[0x7c00:0x7c40]==before[0x7c00:0x7c40]
   assert len(restored.operations)==28 and all(op[0]=='program' for op in restored.operations)
  if case=='rollover':assert restored.operations[0]==('erase',0x7c00) and len(restored.operations)==29
  if case=='busy':assert not restored.operations and restored.flash==before
  loaded=make_restore_board(restored.flash)
  assert loaded.read(BASE+0x72c,2)==(64 if case=='busy' else 16)
  assert loaded.read(BASE+0x742,2)==65535
 for cut in range(1,29):
  restored=make_restore_board(restore_before);restored.cut=cut
  try:startup_exchange(restored,0x3f,[],1)
  except StartupWait:pass
  else:raise AssertionError(('expected cut while restoring defaults',cut))
  loaded=make_restore_board(restored.flash)
  # At the final halfword the marker itself has been programmed.
  assert loaded.read(BASE+0x72c,2)==(16 if cut==28 else 64),cut
  assert not loaded.ram[sf] and not loaded.ram[0x5e2]
  assert restored.flash[:0x7c40]==restore_before[:0x7c40] and restored.flash[0x7e00:]==restore_before[0x7e00:]
 print('PASS: calibrated Factory Restore confirms only a successful journal commit; exhaustively modeled append cuts preserve the last complete record.')

 # The spare timer model advances in prescaled clock ticks. Its latched
 # overflow survives arbitrarily long gaps, even across counter wraps.
 class GapBoard(FlashVM):
  ticks=0
  last_reload=0
  def read(self,a,n):
   if a==0x40000e10:return int(self.ticks-self.last_reload>=6000)
   return super().read(a,n)
  def write(self,a,n,v):
   if a==0x40000e04:self.last_reload=self.ticks
   super().write(a,n,v)
  def receive(self,values,status=1):
   for byte in values:
    self.ticks+=100
    self.mmio[0x40000010]=status;self.mmio[0x40000000]=byte
    self.execute(addr('uart0_irq'))
 serial=GapBoard(flash,ins,bytearray(8192),{},callbacks={
  addr('peripheral_clock_frequency'):('clock',lambda v:v.r.__setitem__(0,48000000))})
 serial.execute(addr('initialize_factory_data'));serial.execute(addr('studio_uart_defaults'))
 serial.execute(addr('factory_apply_uart'))
 assert serial.mmio[0x40000e00]==serial.mmio[0x40000e04]==59536
 assert serial.mmio[0x40000e0c]&0x377f==0x73 # PCLK/256, mode 0 reload, no IRQ or output.
 serial.receive((0xe0,0xfd,0x81))
 assert serial.ram[0x6a8]==3 and not serial.ram[0x6a9]
 serial.ticks+=4*65536
 assert startup_exchange(serial,0x8d,[0xfe],4)==0x4f533432
 assert not serial.ram[0x13] and not serial.operations
 for status in (5,17,4): # Receive+framing, receive+parity, framing without RC.
  body=(0xe0,0x85,2)
  serial.receive(body)
  serial.receive((sum(body)&255,),status)
  assert not serial.ram[0x6a8] and not serial.ram[0x6a9] and not serial.operations
  assert startup_exchange(serial,0x8d,[6],4)==0
 # A valid foreign finite request can contain a complete local diagnostic
 # frame. Consume that payload without answering from the local address.
 foreign=(0xe1,0xfd,0xe0,0x8d,0,0x6d,0)
 serial.receive(foreign+((sum(foreign)&255),))
 assert not serial.ram[0x6a8] and not serial.ram[0x6a9]
 assert startup_exchange(serial,0x8d,[0xfe],4)==0x4f533432 and not serial.operations
 print('PASS: compiled UART discards expired partial frames and errored bytes and consumes complete foreign frames without dispatch.')
