"""Presentation of confirmed native settings; no new firmware units."""
LABELS={
    "Microsteps (1–256)":"Microsteps",
    "EN (0=L, 1=H, 2=Hold)":"Enable input",
    "Direction (0=CW, 1=CCW)":"Direction",
    "Display sleep (0=off, 1=on)":"Automatic display sleep",
    "Protection (1=on)":"Protection",
    "Interpolation (0=off, 1=on)":"Interpolation",
    "Current index (0–12)":"OPEN Ma (factory setting)",
    "Kp raw":"Kp (Q9 raw)","Ki raw":"Ki (Q9 raw)","Kd raw":"Kd (Q9 raw)",
    "Current-loop gain raw (factory Q11 / ACC)":"Current-loop gain (raw)",
    "PWM limit raw":"PWM limit (raw)",
}
HELP={
    "Microsteps (1–256)":"Any integer 1–256, including custom counts such as 17. Common values are 1, 2, 4, 8, 16, 32, 64, 128 and 256. Changing this value changes the pulse-to-position scale.",
    "EN (0=L, 1=H, 2=Hold)":"Active low / active high / Hold. Hold ignores external EN, not the PC output inhibit.",
    "Direction (0=CW, 1=CCW)":"Factory Direction CW (normal) or CCW (reversed). Matching firmware applies this sign to Studio and OLED coordinates as well as external STEP/DIR. Verify shaft-end rotation before assigning physical labels.",
    "Display sleep (0=off, 1=on)":"Original factory OLED automatic display sleep (SDD). Does not change the motor control mode or output enable.",
    "Protection (1=on)":"Stall protection. On is required for Studio-controlled motion. Off requires explicit confirmation with output inhibited; it also affects standalone operation after restart.",
    "Interpolation (0=off, 1=on)":"Off or On. Native external step interpolation.",
    "Current index (0–12)":"Factory OPEN Ma setting: 0–2400 in steps of 200. Native OPEN adds 600 raw units to nonzero settings. FOC/UART regulate current dynamically; this stored value does not cap them. Neither the setting nor raw demand is measured winding current.",
    "Kp raw":"0–65535, factory Q9. Proportional position-loop gain; increasing it may cause oscillation.",
    "Ki raw":"0–65535, factory Q9. Integral position-loop gain; excessive gain may cause overshoot.",
    "Kd raw":"0–65535, factory Q9. Derivative position-loop gain; excessive gain may amplify noise.",
    "Current-loop gain raw (factory Q11 / ACC)":"0–65535 raw, native Q11 / ACC parameter. Changes the factory current-loop response; retain the original value unless tuning.",
    "PWM limit raw":"0–1200 raw. Native control output limit, not amperes or measured torque.",
}
CHOICES={"EN (0=L, 1=H, 2=Hold)":("Active low","Active high","Hold"),
         "Direction (0=CW, 1=CCW)":("CW","CCW"),
         "Protection (1=on)":("Off","On"),"Interpolation (0=off, 1=on)":("Off","On"),
         "Display sleep (0=off, 1=on)":("Off","On")}
def display_value(key,value):
    if value is None:return "—"
    if key=="Current index (0–12)":return str(value*200)
    if key in CHOICES and 0<=value<len(CHOICES[key]):return CHOICES[key][value]
    return str(value)
def valid_value(key,raw):
    try:value=int(raw)
    except (ValueError,TypeError):return False
    if key=="Microsteps (1–256)":return 1<=value<=256
    if key in CHOICES:return 0<=value<len(CHOICES[key])
    if key=="Current index (0–12)":return 0<=value<=12
    if key=="PWM limit raw":return 0<=value<=1200
    return 0<=value<=65535
