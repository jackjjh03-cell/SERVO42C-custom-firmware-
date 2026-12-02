"""Read-only connection discovery, including interrupted commissioning."""
from . import protocol as p
from .client import DeviceRejected, LinkError


def probe(client):
    """Return (operation, version, monitor). Never send a write.

    An interrupted LUT upload excludes HELLO until explicitly aborted. A sweep
    does the same until stopped or timed out. Neither condition authorizes motion.
    """
    try:
        version = client.read(p.HELLO)
    except DeviceRejected as exc:
        if exc.status != 2:
            raise
        for op, label, active in ((p.LUT_STATUS, 'LUT upload', lambda v: bool(v[1])),
                                  (p.CAL_STATUS, 'Calibration sweep', lambda v: bool(v[2]&p.CAL_ACTIVE))):
            try:
                value = client.read(op)
            except DeviceRejected:
                continue
            if active(value):
                return label, None, None
        # A sweep may have ended during the probe. Read again, never write.
        version = client.read(p.HELLO)
    if version[:3] not in ((0,1,1),(0,1,2),(0,1,3),(0,1,4),(0,1,5),(0,1,6),(0,1,7),(0,1,8),(0,1,9),(0,1,10),(0,1,11),(0,1,12),(0,1,13),(0,1,14),(0,1,15),(0,1,16),(0,1,17),(0,1,18),(0,1,19),(0,1,20),(0,1,21),(0,1,22),(0,1,23),(0,1,24),(0,1,25),(0,1,26),(0,1,27),(0,1,28),(0,1,29),(0,1,30),(0,1,31),(0,1,32)):
        raise LinkError('Unsupported OpenSERVO42C firmware version: {}'.format(version[:3]))
    if version[3] & p.CAP_DIAGNOSTIC_ONLY:
        return 'Diagnostic firmware', version, None
    status = client.status()
    try:
        run = client.run_status()
    except DeviceRejected as exc:
        if exc.status != 3:
            raise
        # Failed board initialization exposes only the bench dispatcher.
        return 'Bench diagnostics only', version, None
    return None, version, (status, run)
