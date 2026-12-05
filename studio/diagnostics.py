"""Read-only support report. No retries or configuration changes."""
from . import protocol as p
from .client import DeviceRejected, LinkError, STATUS_FIELDS, RUN_FIELDS
from . import visuals
from .controller_native import startup_diagnostic
import time

READS = (
    ("Firmware version/capabilities",p.HELLO,("major","minor","patch","capabilities")),
    ("Status",p.STATUS,STATUS_FIELDS),
    ("Runtime",p.GET_RUN,RUN_FIELDS),
    ("Hardware",p.GET_BENCH,p.BENCH_FIELDS),
    ("Drive",p.GET_DRIVE,("microsteps","max_encoder_delta","phase_current_raw","current_gain_q11","pwm_compare_limit","geometry","reverse","trip_current_raw","enable_mode")),
    ("Storage",p.GET_STORAGE,("loaded","enable_mode","generation")),
    ("Travel limits",p.GET_LIMITS,("minimum","maximum","enabled")),
    ("Calibration structure",p.GET_CALIBRATION,("winding","maximum_jump","forward","reverse","flat","flags")),
    ("Sweep",p.CAL_STATUS,("index","raw_angle","flags")),
    ("LUT journal",p.LUT_STATUS,("written_halfwords","upload_active","state")),
    ("Calibration readiness mask",p.CAL_READINESS,("blockers","phase_limit")),
    ("PID",p.GET_PID,("kp_q12","ki_q12","kd_q12","deadband","output_limit")),
    ("Motion",p.GET_MOTION,("speed","acceleration","deceleration","jerk","curve")),
    ("Protection",p.GET_CONFIG,("following_error","stall_error","stall_speed","stall_load","fault_dwell","clear_dwell","policy")),
    ("Acquisition registers",p.GET_ACQUISITION,("timer_period","timer_control","timer_trigger","adc_control","adc_exttrigger1","adc_status","dma_global","dma_config_a","dma_config_b")),
    ("First failure snapshot",p.GET_FAILURE,("reason","tick","pending_fault","dma_status","scale","slot1","slot2","raw_angle","sweep_index_wait","adc_since_tick","current_peak")),
    ("Electrical failure register snapshot",p.GET_ELECTRICAL_FAILURE,("adc_result0_at_capture","adc_result1_at_capture","adc_result2_at_capture","compare_a0_before_close","compare_a1_before_close","compare_b0_before_close","compare_b1_before_close","adc_status_at_capture")),
    ("ADC lifetime statistics",p.GET_ADC_STATS,("samples","low_scale_samples","slot1_rail_samples","slot2_rail_samples","scale_min","scale_max","slot1_min","slot1_max","slot2_min","slot2_max")),
    ("First BRINGUP acquisition anomaly",p.GET_BENCH_EVENT,("reason_mask","controller_tick_ms","dma_status","scale_raw","slot1_raw","slot2_raw","prior_samples")),
    ("PWM inhibit registers",p.GET_INHIBIT_REGS,("gate_a","gate_b","compare_a0","compare_a1","compare_b0","compare_b1","adc_sequence","dma_source")),
    ("Passive full-rate benchmark",p.GET_FAST_BENCH,("window_ms","budget_cycles","irq_count","encoder_ok","math_ok","peak_cycles","deadline_misses","dma_backlogs","shadow_checksum")),
    ("Flash save result",p.GET_FLASH_FAILURE,("stage","address","expected","actual","interrupt_flags","sector_lock","control")),
    ("Timing",p.GET_TIMING,("current_peak","current_overruns","position_peak","position_overruns","command_peak","command_overruns")),
)

def adc_history(client, lines):
    count,reason,total=client.read(p.ADC_HISTORY)
    if count>16 or count>total:raise LinkError("Invalid ADC history size")
    lines.extend(["Frozen ADC history: count={}, reason_mask={}, observations={}".format(count,reason,total),
           "Reason bits: 1 DMA error, 2 DMA width, 8/16 DMA slot1/2 rail, 32 direct rail, 64 direct width. Zero means report-time capture.",
           "Direct registers are sampled after DMA read; they may be from another conversion. PWM compares are register readback only. No energized qualification."])
    labels=("tick_ms","timer_cycles_raw","dma_confb","dma_scale","dma_slot1","dma_slot2","direct0","direct1","direct2","compare_a_packed","compare_b_packed")
    for i in range(count):
        data=client.request(p.ADC_HISTORY_READ,bytes((i,)))
        if len(data)!=p.ADC_HISTORY_ROW.size:raise LinkError("Invalid ADC history row size")
        row=p.ADC_HISTORY_ROW.unpack(data)
        lines.append("ADC[{}]: ".format(i)+", ".join("{}={}".format(k,v) for k,v in zip(labels,row))+", status={}, A0/A1={}/{}, B0/B1={}/{}".format((row[2]>>16)&7,row[9]&65535,row[9]>>16,row[10]&65535,row[10]>>16))
    regs=("ADC_BGR","ADC_CR0","ADC_CR1","ADC_JQR","ADC_IFR","ADC_ICR","ADC_EXTTRIGGER1","ADC_JQRSTART","DMA_GLOBAL","DMA_CONFA","DMA_CONFB","DMA_SRC","DMA_DST","SYSCTRL0","PERI_CLKEN","TIM0_M23CR","TIM1_M23CR","TIM0_ADTR","TIM0_CNT","TIM1_CNT","TIM0_DTR","TIM1_DTR")
    values=client.read(p.ADC_CAPTURE_REGS0)+client.read(p.ADC_CAPTURE_REGS1)
    lines.append("Frozen ADC configuration: "+", ".join("{}=0x{:08X}".format(k,v) for k,v in zip(regs,values)))

def native_readback_time(snapshot):
    age=max(0.0,time.monotonic()-snapshot["received"])
    return time.strftime("%Y-%m-%d %H:%M:%S %z",time.localtime(time.time()-age))

def native_error_lines(snapshot):
    """Describe the supplied readback; callers label stale snapshots separately."""
    data=snapshot.get("data") or {}
    ext=snapshot.get("extension") or {}
    lines=[]
    if not snapshot.get("verified"):
        lines.append("Controller control status incomplete or unverified.")
    for field,label in ((26,"Stall"),(34,"Encoder status"),(39,"Startup state")):
        value=data.get(field)
        if value:
            stage=startup_diagnostic(value) if field==39 else ""
            lines.append("{}: {}{}".format(label,value," ("+stage+")" if stage else ""))
    for key,label in (("storage","Flash/storage fault"),("calibration","Calibration fault")):
        if snapshot.get(key):lines.append(label+": "+str(snapshot[key]))
    if ext.get("cal_state")==5:
        lines.append("Last calibration failed or was cancelled (state 5).")
    if data.get(0) in (1,2):
        for field,label in ((35,"Encoder LUT ready"),(36,"Calibration knot record valid"),(37,"Encoder LUT record valid")):
            if data.get(field)!=1:
                lines.append("{}: not confirmed ({})".format(label,data.get(field)))
    for warning in snapshot.get("warnings") or ():
        lines.append("Warning: "+str(warning))
    if not lines:
        lines.append("No active faults or warnings reported in this snapshot.")
    return lines


def collect_snapshot(client,current=0):
    lines=[];readings={};link_error=None;checks=None;limit=None
    for name,opcode,fields in READS:
        try:
            values=client.read(opcode)
        except DeviceRejected as exc:
            lines.append("{}: {}".format(name,exc))
            continue
        except LinkError as exc:
            link_error=str(exc)
            lines.append("{}: {}. Further reads stopped.".format(name,exc))
            break
        readings[opcode]=values
        if opcode in (p.GET_ACQUISITION,p.GET_INHIBIT_REGS):
            lines.append("{}: {}".format(name,", ".join("{}=0x{:08X}".format(k,v) for k,v in zip(fields,values))))
        else:
            lines.append("{}: {}".format(name,", ".join("{}={}".format(k,v) for k,v in zip(fields,values))))
        if opcode==p.HELLO:
            lines.append("Image type: "+("BRINGUP (diagnostic only)" if values[3]&p.CAP_DIAGNOSTIC_ONLY else "MOTOR / controller"))
        if opcode==p.GET_ADC_STATS and not values[0]:
            lines.append("ADC extrema unavailable: no valid-width samples yet.")
        if opcode==p.GET_BENCH_EVENT:
            reason=values[0]
            labels=[label for bit,label in ((1,"DMA error"),(2,"ADC word outside 12-bit range"),(4,"low scale"),(8,"slot1 at rail"),(16,"slot2 at rail")) if reason&bit]
            lines.append("First BRINGUP anomaly: "+(", ".join(labels) if labels else "None recorded" if not reason else "Unknown reason"))
            if reason and values[2]!=5:lines.append("Raw ADC words unavailable for failed DMA transfer.")
        if opcode==p.GET_INHIBIT_REGS:
            inactive=not ((values[0]|values[1])&0x1000) and all((v&65535)==1200 for v in values[2:6])
            lines.append("PWM register check: "+("both gates clear, compares inactive" if inactive else "UNEXPECTED gate/compare readback; stop testing"))
            lines.append("Register readback only; not a physical output measurement.")
        if opcode==p.GET_FAST_BENCH:
            ms,budget,count,enc,math,peak,late,backlog,_=values
            if ms==1000 and budget:
                lines.append("Passive benchmark: {} ADC IRQ/s, {} successful encoder reads, {} shadow current calculations; peak {} / {} cycles, {} deadline misses, {} DMA backlogs.".format(count,enc,math,peak,budget,late,backlog))
                lines.append("Output inhibited; this is a diagnostic workload, not energized FOC qualification.")
            else:lines.append("Passive full-rate benchmark not complete or unavailable.")
        if opcode==p.GET_FAILURE:
            reasons={0:'None captured',1:'DMA transfer error',2:'ADC result outside 12-bit range',3:'ADC scale below minimum',4:'Electrical current or PWM protection',5:'Encoder protection',6:'Current ISR exceeded its nominal 20 kHz deadline (0.1.7+; 1 ms on older builds)',7:'Sustained DMA completion backlog',8:'Calibration acquisition/tick freshness failure',9:'Calibration position, timing or output protection',10:'Position ISR exceeded 1 ms',11:'Command handler exceeded 1 ms',12:'Current feedback ADC saturated (rail reading; gate was active on 0.1.14+)',13:'Current/PWM check failed with software gate off, outside calibration',14:'Current/PWM check failed during output-disabled calibration priming',15:'Current/PWM check failed with software gate previously enabled',16:'Current feedback ADC saturated while software gate was off (0.1.14+)'}
            lines.append('First failure: '+reasons.get(values[0],'Unknown reason {}'.format(values[0])))
            if values[0]:lines.append('Failure sweep knot: {} | Wait ticks: {} | ADC completions since position tick: {}'.format(values[8]>>16,values[8]&65535,values[9]))
            if values[0] in (4,13,14,15) and p.GET_BENCH in readings and p.GET_DRIVE in readings:
                b=dict(zip(p.BENCH_FIELDS,readings[p.GET_BENCH]));trip=readings[p.GET_DRIVE][7]
                a=b['offset2']-values[6];q=values[5]-b['offset1']
                lines.append('Triggering ADC deviations using current offsets: A(slot2)={:+d}, B(slot1)={:+d}; current trip={}. {}'.format(a,q,trip,'Exceeds current trip; this explains a firmware electrical rejection, not the analog cause.' if max(abs(a),abs(q))>trip else 'Does not exceed current trip; investigate gate/regulator rejection or changed settings.'))
                lines.append('Gate context is firmware state before the check, not a physical bridge measurement.')
        if opcode==p.GET_BENCH:
            flags=values[-1]
            lines.append("Hardware flags: raw_valid={}, calibrated_valid={}, EN_pin_high={}, ADC_valid={}".format(bool(flags&2),bool(flags&1),bool(flags&4),bool(flags&8)))
    version=readings.get(p.HELLO,(0,0,0,0))
    if link_error is None and version[:3]>=(0,1,31) and version[3]&p.CAP_DIAGNOSTIC_ONLY:
        try:adc_history(client,lines)
        except DeviceRejected as exc:lines.append("Frozen ADC capture unavailable: "+str(exc))
        except LinkError as exc:
            link_error=str(exc);lines.append("ADC history incomplete: "+link_error)
    # Compare two real samples in one report. Never synthesize a sample rate.
    if p.GET_BENCH in readings and link_error is None:
        try:
            second=client.read(p.GET_BENCH)
            first=dict(zip(p.BENCH_FIELDS,readings[p.GET_BENCH]))
            last=dict(zip(p.BENCH_FIELDS,second))
            dt=(last["ms"]-first["ms"])&0xffffffff
            dc=last["adc_samples"]-first["adc_samples"]
            lines.append("ADC continuity: {} -> {} samples over {} controller ms".format(first["adc_samples"],last["adc_samples"],dt))
            if 0<dt<0x80000000 and dc>=0 and first["adc_samples"]!=0xffffffff:
                lines.append("ADC observed rate: {:.1f} samples/s{}".format(dc*1000/dt," (NO NEW SAMPLES)" if dc==0 else ""))
            else:lines.append("ADC rate: not measurable from this interval")
        except DeviceRejected as exc:lines.append("ADC continuity unavailable: "+str(exc))
        except LinkError as exc:
            link_error=str(exc);lines.append("ADC continuity interrupted: "+link_error)
    if p.CAL_READINESS in readings:
        mask,limit=readings[p.CAL_READINESS]
        checks=visuals.firmware_checks(mask,limit,current)
        lines.extend(("", "Calibration readiness (firmware):",visuals.checks_text(checks)))
    else:
        lines.extend(("", "Calibration readiness: unavailable (old firmware or failed read)."))
    lines.append("Host serial transactions: {} | Read timeout retries: {}".format(getattr(client,"transactions","unknown"),getattr(client,"read_retries","unknown")))
    if link_error:lines.append("Connection uncertain: "+link_error)
    return "\n".join(lines),checks,limit,link_error

def collect(client,current=0):
    return collect_snapshot(client,current)[0]

# Host-rate snapshots only, never a substitute for a scope or firmware-rate trace.
def capture_bench(client,duration=5.0,interval=0.1,clock=time.monotonic,sleep=time.sleep):
    if not 0<duration<=10 or not 0.05<=interval<=duration:
        raise ValueError("Invalid bench capture duration or interval")
    version=client.read(p.HELLO)
    if not version[3]&p.CAP_DIAGNOSTIC_ONLY:
        raise ValueError("Bench capture requires BRINGUP firmware")
    start=clock();rows=[]
    while clock()-start<duration:
        before=clock()
        try:
            sample=client.read(p.GET_BENCH)
        except LinkError as exc:
            return rows,str(exc)
        rows.append((round(before-start,6),round(clock()-start,6))+tuple(sample))
        remaining=min(interval-(clock()-before),duration-(clock()-start))
        if remaining>0:sleep(remaining)
    return rows,None

BENCH_CSV_FIELDS=("host_request_s","host_reply_s")+p.BENCH_FIELDS

ISSUES_URL = "https://github.com/jackjjh03-cell/SERVO42C-custom-firmware-/issues"

TEST_GUIDE = """BRINGUP — PASSIVE BENCH CHECKS

Before testing: confirm the board revision and stock operation, verify two full private factory backups, secure and unload the motor, and provide independent power removal. Do not mass erase. BRINGUP does not authorize motor output.

MEASUREMENT POINTS
Identify nets using the schematic for the exact PCB revision and unpowered continuity. Do not assume pad locations. A conventional probe ground goes only to confirmed compatible circuit ground. Do not probe motor terminals, switching nodes or high-side gates with an ordinary ground-referenced scope.

1. Logic supply: confirmed 3.3 V rail to logic ground. DC coupling; record DC level and ripple. Approximately nominal voltage, no obvious dips.
2. Encoder: confirmed SCK, CS and data nets at the MT6816; compatible logic analyzer or scope. Rotate shaft by hand; raw angle should change smoothly and wrap, without growing error counts.
3. Current feedback: confirmed SensorA/SensorB ground-referenced analog outputs, motor disabled. DC coupling; record idle level and ripple for both. Compare with ADC offsets (1861–2234 raw counts at startup). Scale must be at least 745 raw counts; current channels should not reach 0 or 4095. Raw codes are not calibrated volts or amperes.
4. UART: confirmed logic-level TX/RX and compatible adapter. BRINGUP uses 115200 baud. Observe requests/replies and dropped bytes.
5. STEP/DIR/EN: use existing compatible input wiring. Observe counter and EN state in Studio; no motor movement expected.
6. PWM inhibit: compare registers should be 1200 and both gate bits clear. Physical inactive logic levels depend on the circuit. Only verified ground-referenced low-voltage logic points may be probed with an ordinary scope. No energized test pulses are available.

CAPTURE
Use Read hardware snapshot, then Copy full report or Save report. For a changing input or manual shaft movement, Capture 5 s bench CSV. Scope photographs should show volts/div, time/div, trigger, coupling and attenuation; note signal, ground reference and stock/BRINGUP image. The CSV is host-rate, not PWM-rate or scope-synchronized. Stop on unexpected current, movement, heat or electrical faults.

REPORTING A PROBLEM
Check existing GitHub issues first:
""" + ISSUES_URL + """

If the behavior is reproducible and not already reported, open an issue with firmware build/commit, Studio version, OS, PCB revision, motor and supply details, steps to reproduce, expected versus observed behavior, and the saved diagnostic report. Attach optional bench CSV and scope photos from the same session. Review attachments and redact private details. Do not upload full factory dumps, device identity or unrelated personal data.

The project is experimental. A good diagnostic snapshot does not demonstrate safe energized motor operation. Exact physical test points are revision-dependent; see docs/hardware.md and docs/bringup-scope.md in the repository.
"""

def bench_findings(b,stats=None,inhibit=None):
    """Flag observed mismatches, not missing optional commands or calibration."""
    findings=[]
    if b["board_status"]:findings.append("board initialization")
    if b["adc_errors"]:findings.append("ADC errors recorded")
    if b["encoder_errors"]:findings.append("encoder errors recorded")
    if b["missed_ticks"]:findings.append("missed ticks recorded")
    if b["uart_dropped"]:findings.append("UART drops recorded")
    if b["adc_samples"] and b["flags"]&8:
        if b["scale"]<745:findings.append("low ADC scale")
        if b["slot1"] in (0,4095) or b["slot2"] in (0,4095):findings.append("current feedback at rail")
    if stats is not None and any(stats[1:4]):findings.append("ADC anomalies since boot")
    if inhibit is not None and (((inhibit[0]|inhibit[1])&0x1000) or any((v&65535)!=1200 for v in inhibit[2:6])):
        findings.append("PWM inhibit register mismatch")
    return findings
