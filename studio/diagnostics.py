"""Read-only support report. No retries or configuration changes."""
from . import protocol as p
from .client import DeviceRejected, LinkError, STATUS_FIELDS, RUN_FIELDS
from . import visuals
import time

READS = (
    ("Firmware version/capabilities",p.HELLO,("major","minor","patch","capabilities")),
    ("Status",p.STATUS,STATUS_FIELDS),
    ("Runtime",p.GET_RUN,RUN_FIELDS),
    ("Hardware",p.GET_BENCH,p.BENCH_FIELDS),
    ("Drive",p.GET_DRIVE,("microsteps","max_encoder_delta","phase_current_raw","current_gain_q11","pwm_compare_limit","geometry","reverse","trip_current_raw","enable_active_high")),
    ("Storage",p.GET_STORAGE,("loaded","enable_active_high","generation")),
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
    ("Timing",p.GET_TIMING,("current_peak","current_overruns","position_peak","position_overruns","command_peak","command_overruns")),
)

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
        if opcode==p.GET_FAILURE:
            reasons={0:'None captured',1:'DMA transfer error',2:'ADC result outside 12-bit range',3:'ADC scale below minimum',4:'Electrical current or PWM protection',5:'Encoder protection',6:'Current ISR exceeded 1 ms',7:'Sustained DMA completion backlog',8:'Calibration acquisition/tick freshness failure',9:'Calibration position, timing or output protection',10:'Position ISR exceeded 1 ms',11:'Command handler exceeded 1 ms',12:'Current feedback ADC saturated (rail reading)'}
            lines.append('First failure: '+reasons.get(values[0],'Unknown reason {}'.format(values[0])))
            if values[0]:lines.append('Failure sweep knot: {} | Wait ticks: {} | ADC completions since position tick: {}'.format(values[8]>>16,values[8]&65535,values[9]))
        if opcode==p.GET_BENCH:
            flags=values[-1]
            lines.append("Hardware flags: raw_valid={}, calibrated_valid={}, EN_pin_high={}, ADC_valid={}".format(bool(flags&2),bool(flags&1),bool(flags&4),bool(flags&8)))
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
