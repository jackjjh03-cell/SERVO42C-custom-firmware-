"""Standalone SERVO42C Bench Tester, Python 3.8 / Tkinter / pyserial."""
import csv
import io
import json
import os
import zipfile
from bench_guides import TESTS
import datetime
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from bench_protocol import PRESETS, command, parse_status

class App:
    def __init__(self, root, serial_module):
        self.root=root;self.serial=serial_module;self.port=None;self.ready=False;self.pending=False
        self.buffer=bytearray();self.started=time.monotonic();self.last_reply=0;self.next_poll=0;self.next_ping=0;self.opened=0;self.log=[]
        self.latest=None;self.last_status=0;self.ack=False;self.pending_since=0;self.attachments=[];self.observations=[];self.metadata={};self.expected_ack=()
        root.title('SERVO42C Bench Tester');root.geometry('920x760');root.minsize(760,600)
        style=ttk.Style(root);style.theme_use('clam');root.configure(bg='#1b2027')
        for name in ('TFrame','TLabel','TLabelframe','TLabelframe.Label','TCheckbutton','TRadiobutton'):
            style.configure(name,background='#20262e',foreground='#e4ebf4')
        style.configure('TButton',background='#36485c',foreground='white',padding=6);style.map('TButton',background=[('active','#47617b')],foreground=[('disabled','#89929e')])
        style.configure('Stop.TButton',background='#a23742',foreground='white');style.map('Stop.TButton',background=[('active','#bd4652')])
        style.configure('TEntry',fieldbackground='#151a21',foreground='white');style.configure('TCombobox',fieldbackground='#151a21',foreground='white');style.map('TCombobox',fieldbackground=[('readonly','#151a21')],foreground=[('readonly','white')])
        body=ttk.Frame(root,padding=12);body.pack(fill='both',expand=True)
        bar=ttk.Frame(body);bar.pack(fill='x');self.port_name=tk.StringVar();self.conn=tk.StringVar(value='Disconnected')
        ttk.Label(bar,text='Arduino COM port').pack(side='left');self.ports=ttk.Combobox(bar,textvariable=self.port_name,width=13);self.ports.pack(side='left',padx=5)
        ttk.Button(bar,text='Refresh',command=self.refresh).pack(side='left');ttk.Button(bar,text='Connect',command=self.connect).pack(side='left',padx=4);ttk.Button(bar,text='Disconnect',command=self.disconnect).pack(side='left')
        ttk.Label(bar,textvariable=self.conn).pack(side='right')
        self.state=tk.StringVar(value='No confirmed Arduino status');ttk.Label(body,textvariable=self.state,font=('TkDefaultFont',13,'bold'),wraplength=800).pack(anchor='w',pady=10)
        cfg=ttk.LabelFrame(body,text='Test setup',padding=9);cfg.pack(fill='x');self.image=tk.StringVar(value='Arduino only');self.preset=tk.StringVar(value=next(iter(PRESETS)));self.n=tk.StringVar(value='100');self.hz=tk.StringVar(value='100');self.direction=tk.StringVar(value='+');self.steps=tk.StringVar(value='200');self.micro=tk.StringVar(value='16');self.preview=tk.StringVar()
        for row,label,var,choices in [(0,'Controller firmware',self.image,('Stock','BRINGUP','Qualified MOTOR','Arduino only')),(1,'Test preset',self.preset,tuple(PRESETS)),(2,'Pulse count',self.n,None),(3,'Frequency (Hz)',self.hz,None),(4,'Direction logic',self.direction,('+','-')),(2,'Motor full steps/rev',self.steps,None),(3,'Configured microsteps',self.micro,None)]:
            col=2 if var in (self.steps,self.micro) else 0
            ttk.Label(cfg,text=label).grid(row=row,column=col,sticky='w',padx=5,pady=2)
            w=ttk.Combobox(cfg,textvariable=var,values=choices,state='readonly',width=31 if var==self.preset else 15) if choices else ttk.Entry(cfg,textvariable=var,width=15)
            w.grid(row=row,column=col+1,sticky='w',padx=5,pady=2)
            if var==self.preset:w.bind('<<ComboboxSelected>>',self.select_preset)
        ttk.Label(cfg,textvariable=self.preview,wraplength=750).grid(row=5,column=0,columnspan=4,sticky='w',pady=4)
        ttk.Button(cfg,text='Hardware details',command=self.edit_metadata).grid(row=4,column=2,columnspan=2,sticky='w',padx=5)
        for var in (self.n,self.hz,self.steps,self.micro):var.trace_add('write',lambda *_:self.update_preview())
        self.image.trace_add('write',lambda *_:self.image_changed());self.update_preview()
        self.confirmed=tk.BooleanVar(value=False)
        ttk.Checkbutton(body,text='Wiring, physical EN polarity, unloaded motor and independent stop verified',variable=self.confirmed,command=self.update_controls).pack(anchor='w',pady=5)
        controls=ttk.Frame(body);controls.pack(fill='x',pady=4)
        self.signal=ttk.Button(controls,text='Run signal test (EN inactive)',command=lambda:self.run(False));self.signal.pack(side='left')
        self.move=ttk.Button(controls,text='Move motor',command=lambda:self.run(True));self.move.pack(side='left',padx=6)
        self.hold=ttk.Button(controls,text='Hold 10 s max',command=self.hold_motor);self.hold.pack(side='left')
        ttk.Button(controls,text='STOP / DISABLE',style='Stop.TButton',command=self.stop).pack(side='right')
        guide=ttk.LabelFrame(body,text='Guided tests',padding=7);guide.pack(fill='x',pady=4)
        self.test=tk.StringVar(value=next(iter(TESTS)));self.guide=tk.StringVar(value=TESTS[self.test.get()][4])
        gbar=ttk.Frame(guide);gbar.pack(fill='x')
        picker=ttk.Combobox(gbar,textvariable=self.test,values=tuple(TESTS),state='readonly',width=44);picker.pack(side='left');picker.bind('<<ComboboxSelected>>',self.select_test)
        self.guide_run=ttk.Button(gbar,text='Run selected test',command=self.run_test);self.guide_run.pack(side='left',padx=6)
        ttk.Label(guide,textvariable=self.guide,wraplength=840,justify='left').pack(anchor='w',pady=3)
        obs=ttk.Frame(guide);obs.pack(fill='x');self.result=tk.StringVar(value='Not assessed');self.observation=tk.StringVar()
        ttk.Combobox(obs,textvariable=self.result,values=('Not assessed','Pass','Unexpected','Not tested'),state='readonly',width=13).pack(side='left')
        ttk.Entry(obs,textvariable=self.observation).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(obs,text='Record observation',command=self.add_observation).pack(side='right')
        self.message=tk.StringVar(value='Connect the Arduino with the servo disconnected first.');ttk.Label(body,textvariable=self.message,wraplength=800).pack(anchor='w',pady=4)
        notes=ttk.Frame(body);notes.pack(fill='x');self.note=tk.StringVar();ttk.Label(notes,text='Session note').pack(side='left');ttk.Entry(notes,textvariable=self.note).pack(side='left',fill='x',expand=True,padx=5);ttk.Button(notes,text='Add note',command=self.add_note).pack(side='left');ttk.Button(notes,text='Export test ZIP',command=self.export_bundle).pack(side='right',padx=4);ttk.Button(notes,text='Attach files',command=self.attach).pack(side='right');ttk.Button(notes,text='CSV',command=self.export).pack(side='right')
        logframe=ttk.Frame(body);logframe.pack(fill='both',expand=True,pady=6);self.console=tk.Text(logframe,height=8,wrap='word',bg='#11161d',fg='#dce6f1',state='disabled');sb=ttk.Scrollbar(logframe,command=self.console.yview);self.console.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');self.console.pack(fill='both',expand=True)
        ttk.Label(body,text='Logs Arduino commands and reported pulses only. Motor position/current require Studio or instruments.',wraplength=800).pack(anchor='w')
        root.protocol('WM_DELETE_WINDOW',self.close);self.refresh();self.update_controls();root.after(40,self.pump)
    def refresh(self):
        try:
            from serial.tools import list_ports
            ports=tuple(p.device for p in list_ports.comports());self.ports['values']=ports
            if len(ports)==1 and not self.port_name.get():self.port_name.set(ports[0])
        except Exception as exc:self.message.set(str(exc))
    def record(self,kind,text,display=True):
        stamp=datetime.datetime.now().isoformat(timespec='milliseconds');elapsed=round(time.monotonic()-self.started,3)
        st=parse_status(text) if kind=='RX' else None
        self.log.append((stamp,elapsed,self.image.get(),kind,text)+ (st if st else ('','','','','')))
        if display:
            self.console.configure(state='normal');self.console.insert('end',stamp[11:23]+' '+kind+' '+text+'\n');self.console.see('end');self.console.configure(state='disabled')
    def send(self,line,log=True):
        if not self.port:return False
        try:
            data=(line+'\n').encode('ascii')
            if self.port.write(data)!=len(data):raise OSError('Short serial write')
            if log:self.record('TX',line)
            return True
        except Exception as exc:self.lost(str(exc));return False
    def connect(self):
        if self.port:return
        if not self.port_name.get().strip():self.message.set('Select or enter an Arduino COM port.');return
        try:
            self.port=self.serial.Serial(self.port_name.get().strip(),115200,timeout=0,write_timeout=.2)
        except Exception as exc:self.message.set(str(exc));return
        self.ready=False;self.pending=False;self.ack=False;self.latest=None;self.buffer.clear();self.confirmed.set(False);self.opened=time.monotonic();self.next_poll=self.opened+2;self.conn.set('Identifying…');self.record('EVENT','Serial opened; Arduino may reset');self.update_controls()
    def disconnect(self):
        if not self.port:return
        self.send('STOP');self.lost('Disconnected; verify physical output is inactive.')
    def lost(self,reason):
        port,self.port=self.port,None
        if port:
            try:port.close()
            except Exception:pass
        self.ready=False;self.pending=False;self.latest=None;self.confirmed.set(False);self.conn.set('Disconnected');self.state.set('Output state UNKNOWN — use independent stop');self.message.set(reason);self.record('EVENT',reason);self.update_controls()
    def receive(self,line):
        st=parse_status(line);self.record('RX',line,not bool(st))
        if line.startswith('BENCH 2.0'):
            self.ready=True;self.conn.set('Bench 2.0 connected');self.last_reply=time.monotonic();self.stop()
        if self.pending and self.expected_ack and line.startswith(self.expected_ack):
            self.ack=True
        if st is not None and self.ready:
            self.latest=st;self.last_status=self.last_reply=time.monotonic()
            if self.pending and self.ack:self.pending=False;self.ack=False
            ms,sent,left,running,en=st;self.state.set('EN request: {}   |   Pulses completed: {}   |   Remaining: {}   |   {}'.format(en,sent,left,'Running' if running else 'Idle'))
        self.update_controls()
    def pump(self):
        now=time.monotonic()
        if self.port:
            try:
                data=self.port.read(min(self.port.in_waiting,4096)) if self.port.in_waiting else b''
                self.buffer.extend(data)
                if len(self.buffer)>8192:raise OSError('Invalid serial stream')
                while b'\n' in self.buffer:
                    raw,_,rest=self.buffer.partition(b'\n');self.buffer=bytearray(rest);self.receive(raw.decode('ascii',errors='replace').strip())
                if self.port and now>=self.next_poll:
                    self.send('STATUS' if self.ready else 'HELLO',False);self.next_poll=now+.25 if self.ready else now+1
                if self.port and self.ready and self.pending and now-self.pending_since>2.0:
                    self.send('STOP');self.lost('Command acknowledgement timeout. Verify physical output.');
                if self.port and self.ready and now-self.last_reply<1.0 and now>=self.next_ping:
                    self.send('PING',False);self.next_ping=now+.25
                if self.port and ((self.ready and now-self.last_reply>2.5) or (not self.ready and now-self.opened>8)):
                    self.send('STOP');self.lost('Arduino response timeout. Check correct sketch and COM port.')
            except Exception as exc:self.lost(str(exc))
        self.update_controls();self.root.after(40,self.pump)
    def select_preset(self,_=None):
        pair=PRESETS[self.preset.get()]
        if pair:self.n.set(str(pair[0]));self.hz.set(str(pair[1]))
    def update_preview(self):
        try:
            n,hz,steps,micro=map(int,(self.n.get(),self.hz.get(),self.steps.get(),self.micro.get()))
            if min(n,hz,steps,micro)<=0:raise ValueError()
            self.preview.set('Requested: {:.2f} s · {:.3f} rev · {:.2f} RPM (nominal, not measured)'.format(n/hz,n/(steps*micro),60*hz/(steps*micro)))
        except ValueError:self.preview.set('Enter valid pulse and motor settings.')
    def update_controls(self):
        if not hasattr(self,'signal'):return
        idle=bool(self.ready and self.latest and not self.pending and not self.latest[3] and self.latest[4]=='INACTIVE' and time.monotonic()-self.last_status<1)
        allowed=idle and self.confirmed.get() and self.image.get() in ('Stock','Qualified MOTOR')
        safe_signal=idle and (self.image.get()=='Arduino only' or self.confirmed.get())
        self.signal.configure(state='normal' if safe_signal else 'disabled');self.move.configure(state='normal' if allowed else 'disabled');self.hold.configure(state='normal' if allowed else 'disabled')
        if hasattr(self,'guide_run'):
            kind=TESTS[self.test.get()][0]
            signal_mode=(self.image.get()=='BRINGUP' if self.test.get().startswith('09') else self.image.get()=='Arduino only')
            self.guide_run.configure(state='normal' if (kind=='OBSERVE' or (kind=='PULSE' and safe_signal and signal_mode) or (kind in ('MOVE','HOLD') and allowed)) else 'disabled')
    def issue(self,cmd):
        self.record('SETUP','steps/rev={} microsteps={} selected test={}'.format(self.steps.get(),self.micro.get(),self.test.get()))
        if self.send(cmd):
            self.pending=True;self.ack=False;self.pending_since=time.monotonic()
            self.expected_ack=(('HOLD START',) if cmd=='HOLD' else ('START requested',))+('Busy','Already enabled','Invalid','Maximum','MOVE maximum','Unknown command','Line too long','STOPPED - previous')
            self.update_controls();self.message.set('Command sent; wait for Arduino status.')
    def run(self,energized):
        if str((self.move if energized else self.signal).cget('state'))!='normal':return
        try:cmd=command(self.n.get(),self.hz.get(),self.direction.get(),energized)
        except ValueError as exc:self.message.set(str(exc));return
        if energized and (not self.confirmed.get() or self.image.get() not in ('Stock','Qualified MOTOR')):return
        if energized and not messagebox.askyesno('Confirm motion',cmd+'\nMotor may move immediately. Independent power stop ready?'):return
        self.update_controls()
        if str((self.move if energized else self.signal).cget('state'))=='normal':self.issue(cmd)
    def hold_motor(self):
        if str(self.hold.cget('state'))!='normal' or not self.confirmed.get() or self.image.get() not in ('Stock','Qualified MOTOR'):return
        if messagebox.askyesno('Confirm hold','Request motor enable for up to 10 seconds?'):
            self.update_controls()
            if str(self.hold.cget('state'))=='normal':self.issue('HOLD')
    def stop(self):
        if self.send('STOP'):self.pending=True;self.ack=False;self.expected_ack=('STOPPED',);self.pending_since=time.monotonic();self.send('STATUS',False);self.update_controls()
        else:self.message.set('No serial connection. Use independent power stop.')
    def edit_metadata(self):
        window=tk.Toplevel(self.root);window.title('Hardware and measurement details');window.transient(self.root)
        frame=ttk.Frame(window,padding=12);frame.pack(fill='both',expand=True)
        values={}
        for i,label in enumerate(('PCB revision / controller','Servo firmware version / build','Motor model / rated current','Supply voltage / current limit','Scope / logic analyzer','Probe attenuation / ground reference','Interface wiring / EN polarity')):
            ttk.Label(frame,text=label).grid(row=i,column=0,sticky='w',pady=3)
            v=tk.StringVar(value=self.metadata.get(label,''));values[label]=v;ttk.Entry(frame,textvariable=v,width=45).grid(row=i,column=1,padx=6,pady=3)
        def save():
            self.metadata={key:v.get() for key,v in values.items()};self.record('HARDWARE',json.dumps(self.metadata,ensure_ascii=False));window.destroy()
        ttk.Button(frame,text='Save details',command=save).grid(row=len(values),column=1,sticky='e',pady=8)
    def image_changed(self):
        if hasattr(self,'confirmed'):
            self.confirmed.set(False)
            if self.port and self.ready:self.stop()
        self.update_controls()
    def select_test(self,_=None):
        kind,n,hz,d,guide=TESTS[self.test.get()];self.guide.set(guide)
        self.result.set('Not assessed');self.observation.set('')
        if n:self.n.set(str(n));self.hz.set(str(hz));self.direction.set(d);self.preset.set('Custom')
        self.update_controls()
    def run_test(self):
        if str(self.guide_run.cget('state'))!='normal':return
        kind,n,hz,d,guide=TESTS[self.test.get()]
        self.record('TEST',self.test.get()+' | '+guide)
        if kind=='OBSERVE':self.message.set('Manual observation: follow guide, then record result and readings.');return
        if kind=='HOLD':self.hold_motor();return
        self.n.set(str(n));self.hz.set(str(hz));self.direction.set(d);self.preset.set('Custom');self.run(kind=='MOVE')
    def add_observation(self):
        entry={'test':self.test.get(),'firmware':self.image.get(),'result':self.result.get(),'observation':self.observation.get(),'time':datetime.datetime.now().isoformat()}
        self.observations.append(entry);self.record('OBSERVATION',json.dumps(entry,ensure_ascii=False));self.observation.set('')
    def attach(self):
        for path in filedialog.askopenfilenames(title='Choose scope images, Studio reports or CSV files'):
            if path not in self.attachments:self.attachments.append(path)
        self.message.set('{} attachment(s) selected for the next ZIP export.'.format(len(self.attachments)))
    def export_bundle(self):
        path=filedialog.asksaveasfilename(defaultextension='.zip',initialfile='SERVO42C-test-session.zip',filetypes=[('ZIP archive','*.zip')])
        if not path:return
        if not messagebox.askyesno('Export session','Include the test log and {} selected files? Review them for private information before sharing. Nothing is uploaded automatically.'.format(len(self.attachments))):return
        try:
            buf=io.StringIO();writer=csv.writer(buf);writer.writerow(('host_time','elapsed_s','selected_firmware','event','message','uno_ms','completed_pulses','remaining','running','enable_request'));writer.writerows(self.log)
            info={'application':'SERVO42C Bench Tester 2.0','exported':datetime.datetime.now().isoformat(),'port':self.port_name.get(),'selected_firmware':self.image.get(),'motor_full_steps':self.steps.get(),'microsteps':self.micro.get(),'hardware_details':self.metadata,'observations':self.observations,'unrecorded_note':self.note.get(),'unrecorded_observation':self.observation.get(),'limitations':'Arduino output requests and counted pulses only; not physical motor measurements. Firmware selection is user supplied.'}
            with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
                z.writestr('session.csv',buf.getvalue().encode('utf-8-sig'));z.writestr('summary.json',json.dumps(info,indent=2,ensure_ascii=False));z.writestr('test-guide.txt','\n\n'.join(name+'\n'+v[4] for name,v in TESTS.items()))
                for i,file in enumerate(self.attachments):z.write(file,'attachments/{:02d}-{}'.format(i+1,os.path.basename(file)))
            self.message.set('Session ZIP saved: '+path)
        except (OSError,ValueError,RuntimeError) as exc:self.message.set('Export failed: '+str(exc))
    def add_note(self):
        if self.note.get().strip():self.record('NOTE',self.note.get().strip());self.note.set('')
    def export(self):
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='bench-session.csv',filetypes=[('CSV','*.csv')])
        if path:
            try:
                with open(path,'w',newline='',encoding='utf-8-sig') as f:
                    w=csv.writer(f);w.writerow(('host_time','elapsed_s','selected_firmware','event','message','uno_ms','completed_pulses','remaining','running','enable_request'));w.writerows(self.log)
                self.message.set('Session saved: '+path)
            except OSError as exc:self.message.set(str(exc))
    def close(self):
        self.disconnect();self.root.destroy()

def main():
    import serial
    root=tk.Tk();App(root,serial);root.mainloop()
if __name__=='__main__':main()
