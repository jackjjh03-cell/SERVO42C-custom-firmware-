"""Persist non-machine UI preferences, never command values or drive settings."""
import json
import os
from pathlib import Path
from . import units

RANGES = ('10 s', '30 s', '60 s', '120 s', '300 s')
VIEWS = ('Position', 'Error', 'Speed', 'Load')
DEFAULTS = {'port':'COM3', 'baud':'115200', 'address':'E0', 'graph_range':'60 s', 'graph_view':'Position','graph_scale':'Auto',
            'display_unit':'Revolutions','travel_per_rev':'','window_width':1160,'window_height':800,
            'curve':'Trapezoid','ramp':'6','increment':'10'}
NATIVE_GRAPH_VIEWS = ('Position','Error','Speed','Drive demand','Current feedback','Electrical phase')


def path():
    return Path(os.environ.get('APPDATA') or Path.home()/'.config')/'OpenSERVO42C'/'studio.json'


def validate(value):
    result = dict(DEFAULTS)
    if isinstance(value, dict):
        port = value.get('port')
        if isinstance(port, str) and 0 < len(port) <= 260 and all(ord(c)>=32 for c in port):
            result['port'] = port
        if value.get('baud') in ('9600','19200','25000','38400','57600','115200'):result['baud']=value['baud']
        if value.get('address') in tuple('{:02X}'.format(i) for i in range(0xe0,0xea)):result['address']=value['address']
        if value.get('graph_range') in RANGES:
            result['graph_range'] = value['graph_range']
        if value.get('graph_view') in set(VIEWS)|set(NATIVE_GRAPH_VIEWS):
            result['graph_view'] = value['graph_view']
        if value.get('graph_scale') in ('Auto','Include zero'):result['graph_scale']=value['graph_scale']
        if value.get('display_unit') in units.UNITS:result['display_unit']=value['display_unit']
        lead=value.get('travel_per_rev')
        if isinstance(lead,str) and len(lead)<=32:
            try:units.scale('Millimeters',lead);result['travel_per_rev']=lead
            except ValueError:pass
        for key,lo,hi in (('window_width',700,4000),('window_height',480,3000)):
            n=value.get(key)
            if type(n) is int and lo<=n<=hi:result[key]=n
        if value.get('curve') in ('Constant','Trapezoid','S-curve'):result['curve']=value['curve']
        if value.get('ramp') in tuple(str(i) for i in range(13)):result['ramp']=value['ramp']
        if value.get('increment') in ('Hold','1','5','10','25','50','100','200'):result['increment']=value['increment']
    return result


def load(location):
    try:
        with location.open('r', encoding='utf-8') as f:
            return validate(json.loads(f.read(8193)))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(location, values):
    location.parent.mkdir(parents=True, exist_ok=True)
    tmp = location.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(validate(values), indent=2)+'\n', encoding='utf-8')
        os.replace(str(tmp), str(location))
    finally:
        if tmp.exists():
            tmp.unlink()


def graph_series(history, seconds, view):
    """Select an elapsed-time window; columns remain in controller-native units."""
    if view not in VIEWS or seconds <= 0:
        raise ValueError('Invalid graph view')
    if not history:
        return [], []
    cutoff = history[-1][0]-seconds
    rows = [r for r in history if r[0]>=cutoff]
    if view == 'Position':
        return rows, [(1,'Actual','#66b8f5'),(2,'Target','#eea34a')]
    index = {'Speed':3, 'Load':4}.get(view)
    if index is not None:
        return [(r[0],r[index]/10 if view=='Load' else r[index]) for r in rows], [(1,view,'#66b8f5')]
    return [(r[0],r[2]-r[1]) for r in rows], [(1,'Target − actual','#eea34a')]
