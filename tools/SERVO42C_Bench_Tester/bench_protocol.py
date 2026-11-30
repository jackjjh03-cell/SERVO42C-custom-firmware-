"""Bench Tester protocol helpers. No GUI or serial dependency."""
import re

PRESETS = {
    'Signal check: 100 pulses / 100 Hz': (100,100),
    'Signal check: 1000 pulses / 1 kHz': (1000,1000),
    'Slow motion: 200 pulses / 200 Hz': (200,200),
    'Slow motion: 800 pulses / 400 Hz': (800,400),
    'Custom': None,
}

def command(count, rate, direction, energized=False):
    n,hz=int(count),int(rate)
    if direction not in ('+','-') or not 1<=n<=100000 or not 20<=hz<=5000:
        raise ValueError('Count 1–100,000; frequency 20–5000 Hz; direction + or −.')
    ticks=(1000000+hz//2)//hz
    if n*ticks>(9000000 if energized else 10000000):
        raise ValueError('Maximum duration: 9 s for movement, 10 s for signal test.')
    return '{} {} {} {}'.format('MOVE' if energized else 'PULSE',n,hz,direction)

STATUS=re.compile(r'^STATUS ms=(\d+) sent=(\d+) remaining=(\d+) running=([01]) EN=(ACTIVE|INACTIVE)$')
def parse_status(line):
    m=STATUS.fullmatch(line)
    if not m:return None
    return tuple(int(v) for v in m.groups()[:4])+(m.group(5),)
