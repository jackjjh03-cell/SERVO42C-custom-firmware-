"""Thread-safe bounded serial traffic history. No serial or Tk ownership."""
from collections import deque
from dataclasses import dataclass
from threading import Lock
from datetime import datetime
from functools import lru_cache
from . import protocol as p

@dataclass(frozen=True)
class Record:
    index:int
    stamp:str
    source:str
    kind:str
    opcode:int
    sequence:int
    data:bytes
    note:str
    error:bool
    important:bool

class TrafficLog:
    def __init__(self,capacity=16000,important_capacity=8000):
        self.lock=Lock();self.recent=deque(maxlen=capacity);self.important=deque(maxlen=important_capacity)
        self.index=0;self.recent_evicted=0;self.important_evicted=0
    def record(self,source,kind,opcode=0,sequence=-1,data=b"",note="",error=False):
        significant=error or (kind!="BYTES" and (source!="poll" or kind=="EVENT"))
        with self.lock:
            self.index+=1
            entry=Record(self.index,datetime.now().astimezone().isoformat(timespec="milliseconds"),source,kind,opcode,sequence,bytes(data),str(note),bool(error),significant)
            if len(self.recent)==self.recent.maxlen:self.recent_evicted+=1
            self.recent.append(entry)
            if significant:
                if len(self.important)==self.important.maxlen:self.important_evicted+=1
                self.important.append(entry)
    def event(self,note,error=False):
        self.record("system","EVENT",note=note,error=error)
    def snapshot(self):
        with self.lock:
            rows={e.index:e for e in self.important};rows.update((e.index,e) for e in self.recent)
            return sorted(rows.values(),key=lambda e:e.index),self.recent_evicted,self.important_evicted,self.index
    def clear(self):
        with self.lock:
            self.recent.clear();self.important.clear();self.recent_evicted=0;self.important_evicted=0;self.index+=1

@lru_cache(maxsize=1)
def command_names():
    from .client import READ_FORMATS,WRITE_FORMATS,NO_PAYLOAD
    codes=set(READ_FORMATS)|set(WRITE_FORMATS)|NO_PAYLOAD|{p.TEACH_CAPTURE,p.TRACE_READ,p.ADC_HISTORY_READ}
    return {value:name for name,value in vars(p).items() if type(value) is int and value in codes and (name.startswith(("GET_","SET_","CAL_","LUT_","TRACE_","TEACH_","ADC_")) or name in ("HELLO","STATUS","ARM","ACK","DISABLE","SELECT_MODE","MOVE_ABS","CONFIRM_REFERENCE","SAVE_SETTINGS")) and not name in ("CAL_ACTIVE","CAL_READY","CAL_DONE","CAL_ABORTED","LUT_LEGACY","LUT_DIRTY","LUT_VERIFIED")}

NAMES=command_names

@lru_cache(maxsize=1)
def field_names():
    from .diagnostics import READS
    return {code:fields for _,code,fields in READS}

def describe(record,hex_data=True):
    from .client import READ_FORMATS,WRITE_FORMATS
    name=NAMES().get(record.opcode&127,"OP_"+str(record.opcode&127)) if record.opcode else "-"
    seq=" seq={:03d}".format(record.sequence) if record.sequence>=0 else ""
    head="{} #{:06d} {:<8} {:<5} {}{}".format(record.stamp,record.index,record.source,record.kind,name,seq)
    detail=record.note
    if record.kind in ("TX","RX") and record.data:
        try:
            _,op,payload=p.decode(record.data)
            if record.kind=="RX" and op&128 and payload:
                status=payload[0];body=payload[1:]
                text="status={} ({})".format(status,{0:"OK",1:"bad length",2:"rejected",3:"unsupported"}.get(status,"unknown"))
                fmt=READ_FORMATS.get(op&127)
                if not status and fmt and len(body)==fmt.size:
                    fields=field_names().get(op&127,())
                    values=fmt.unpack(body)
                    text+=" "+(" ".join("{}={}".format(k,v) for k,v in zip(fields,values)) if len(fields)==len(values) else repr(values))
                elif body:text+=" payload="+body.hex(" ").upper()
            elif record.kind=="TX":
                fmt=WRITE_FORMATS.get(op)
                text="values="+repr(fmt.unpack(payload)) if fmt and len(payload)==fmt.size else ("payload="+payload.hex(" ").upper() if payload else "no payload")
            else:text="echo/unmatched request frame"
            detail=(detail+" | " if detail else "")+text
        except (ValueError,TypeError):pass
    line=head+(" | "+detail if detail else "")
    if hex_data and record.data:line+=" | HEX "+record.data.hex(" ").upper()
    return line

FILTERS=("Important","Console","Errors","Background polling","All decoded","Raw RX chunks","Everything")

def select(rows,view="Important",query=""):
    needle=query.strip().lower()
    for e in rows:
        match={"Important":e.important,"Console":e.source=="console","Errors":e.error,
               "Background polling":e.source=="poll" and e.kind!="BYTES",
               "All decoded":e.kind!="BYTES","Raw RX chunks":e.kind=="BYTES","Everything":True}.get(view,False)
        if match and (not needle or needle in describe(e).lower()):yield e

def export(log,view="Everything",query="",limit=None,hex_data=True):
    rows,evicted,important_evicted,_=log.snapshot()
    chosen=list(select(rows,view,query))
    if limit is not None:chosen=chosen[-limit:]
    header="OpenSERVO42C serial traffic | filter={} | retained={} | recent-ring evictions={} | important-ring evictions={}\n".format(view,len(rows),evicted,important_evicted)
    return header+"\n".join(describe(e,hex_data) for e in chosen)
