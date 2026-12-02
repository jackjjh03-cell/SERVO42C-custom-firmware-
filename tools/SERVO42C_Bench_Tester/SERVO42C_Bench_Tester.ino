// SERVO42C Bench Tester - Arduino Uno / ATmega328P, CNC Shield X signal pins.
// No motor power on shield. Verify actual interface and inactive EN before connection.
#include <Arduino.h>
#include <avr/interrupt.h>
#include <util/atomic.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#if !defined(__AVR_ATmega328P__) || F_CPU != 16000000UL
#error Select the 16 MHz Arduino Uno (ATmega328P).
#endif
// Electrical level at Uno D8, NOT the level after an external interface.
// Change only after verifying the interface and target enable polarity.
constexpr bool EN_ACTIVE_LOW = true;
constexpr uint32_t HOLD_MS = 10000;
constexpr uint32_t LINK_MS = 1200;
uint32_t lastHeartbeat = 0;
volatile uint32_t left = 0, sent = 0;
volatile bool running = false, highPulse = false, enabled = false, finished = false;
uint32_t holdStart = 0;
char line[64]; uint8_t length = 0; bool overflow = false;

static inline void enableOutput(bool on) {
  if (on == EN_ACTIVE_LOW) PORTB &= ~_BV(PB0); else PORTB |= _BV(PB0);
  enabled = on;
}
static inline void haltOutput() {
  TIMSK1 &= ~_BV(OCIE1A); TCCR1B = _BV(WGM12);
  enableOutput(false); PORTD &= ~_BV(PD2); PORTB &= ~_BV(PB5);
  running = false; highPulse = false; left = 0;
}
ISR(TIMER1_COMPA_vect) {
  if (!highPulse) { PORTD |= _BV(PD2); highPulse = true; }
  else {
    PORTD &= ~_BV(PD2); highPulse = false; ++sent;
    if (--left == 0) { haltOutput(); finished = true; }
  }
}
void stopNow() { ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { haltOutput(); finished = false; } }
void help() {
  Serial.println(F("HELLO | PING | STATUS | STOP | HOLD | PULSE n hz +/- | MOVE n hz +/-"));
  Serial.println(F("PULSE: EN inactive; MOVE: explicit enable; 20..5000 Hz, <=10 s."));
  Serial.println(F("HOLD: <=10 s. MOVE ends with EN inactive. PING required every 1.2 s while enabled."));
  Serial.println(F("STOP: disable and stop pulse train. Independent power stop required."));
}
void status() {
  uint32_t n, remaining; bool active, en;
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { n=sent; remaining=left; active=running; en=enabled; }
  Serial.print(F("STATUS ms=")); Serial.print(millis()); Serial.print(F(" sent=")); Serial.print(n); Serial.print(F(" remaining=")); Serial.print(remaining);
  Serial.print(F(" running=")); Serial.print(active); Serial.print(F(" EN=")); Serial.println(en ? F("ACTIVE") : F("INACTIVE"));
}
void command(char *s) {
  if (!strcmp(s,"STOP")) { stopNow(); Serial.println(F("STOPPED")); return; }
  if (!strcmp(s,"HELLO")) { Serial.println(F("BENCH 2.0")); status(); return; }
  if (!strcmp(s,"PING")) { lastHeartbeat=millis(); return; }
  if (!strcmp(s,"HELP")) { help(); return; }
  if (!strcmp(s,"STATUS")) { status(); return; }
  if (running) { Serial.println(F("Busy; use STOP or STATUS.")); return; }
  if (!strcmp(s,"HOLD")) {
    // Explicit request; no extension of an existing enable lease.
    if (enabled) { Serial.println(F("Already enabled; STOP before new HOLD.")); return; }
    holdStart=lastHeartbeat=millis(); ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { enableOutput(true); }
    Serial.println(F("HOLD START - EN active for at most 10 s.")); return;
  }
  bool dry = !strncmp(s,"PULSE ",6), move = !strncmp(s,"MOVE ",5);
  if (!dry && !move) { Serial.println(F("Unknown command. HELP")); return; }
  // Parse strictly: reject signs on numbers, excessive digits and trailing text.
  char *p=s+(dry?6:5), *end;
  while (*p==' ') ++p;
  if (*p<'0'||*p>'9') { Serial.println(F("Invalid pulse count.")); return; }
  unsigned long n=strtoul(p,&end,10);
  if (end-p>6 || *end!=' ') { Serial.println(F("Invalid pulse count.")); return; }
  p=end; while (*p==' ') ++p;
  if (*p<'0'||*p>'9') { Serial.println(F("Invalid frequency.")); return; }
  unsigned long hz=strtoul(p,&end,10);
  if (end-p>4 || *end!=' ') { Serial.println(F("Invalid frequency.")); return; }
  p=end; while (*p==' ') ++p;
  char dir=*p;
  if ((dir!='+'&&dir!='-')||p[1]!='\0'||n<1||n>100000UL||hz<20||hz>5000) { Serial.println(F("Invalid count, rate or direction.")); return; }
  uint32_t halfTicks=(1000000UL+hz/2)/hz; // Timer1 /8, 0.5 us per tick
  // Bound before any potentially overflowing product is used for authorization.
  if (n>hz*10UL || n>10000000UL/halfTicks) { Serial.println(F("Maximum train duration 10 s.")); return; }
  if (move && n>9000000UL/halfTicks) { Serial.println(F("MOVE maximum 9 s.")); return; }
  if (enabled) { stopNow(); Serial.println(F("STOPPED - previous enable lease; retry explicitly.")); return; }
  // MOVE is a single explicit command, not a queued HOLD followed by RUN.
  // Establish direction and enable, then allow the verified interface to settle.
  if (move) {
    holdStart=lastHeartbeat=millis();
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
      if (dir=='+') PORTD |= _BV(PD5); else PORTD &= ~_BV(PD5);
      enableOutput(true);
    }
    delay(10);
  }
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
    if (dry) enableOutput(false);
    if (dir=='+') PORTD |= _BV(PD5); else PORTD &= ~_BV(PD5);
    PORTD &= ~_BV(PD2); PORTB |= _BV(PB5);
    sent=0; left=n; highPulse=false; finished=false; running=true;
    TCCR1A=0; TCCR1B=_BV(WGM12); TCNT1=0; OCR1A=(uint16_t)(halfTicks-1);
    TIFR1=_BV(OCF1A); TIMSK1=_BV(OCIE1A); TCCR1B=_BV(WGM12)|_BV(CS11);
  }
  Serial.print(F("START requested Hz=")); Serial.print(hz);
  Serial.print(F(" actual nominal Hz=")); Serial.println(1000000.0/halfTicks,2);
}
void setup() {
  // Set inactive latch before configuring the output direction.
  enableOutput(false); DDRB |= _BV(DDB0)|_BV(DDB5); PORTB &= ~_BV(PB5);
  PORTD &= ~(_BV(PD2)|_BV(PD5)); DDRD |= _BV(DDD2)|_BV(DDD5);
  stopNow(); Serial.begin(115200); Serial.println(F("BENCH 2.0 - EN inactive")); help();
}
void loop() {
  if (enabled && (millis()-holdStart>=HOLD_MS || millis()-lastHeartbeat>=LINK_MS)) { stopNow(); Serial.println(F("TIMEOUT - EN inactive")); status(); }
  bool done=false;
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { if (finished) { finished=false; done=true; } }
  if (done) { Serial.println(F("DONE - EN inactive")); status(); }
  // Limit input processing per pass so timeout checks cannot be starved.
  for (uint8_t i=0;i<32&&Serial.available();++i) {
    char ch=(char)Serial.read(); if(ch=='\r')continue;
    if(ch=='\n') { if(overflow) { stopNow(); Serial.println(F("Line too long; stopped.")); }
      else if(length) { line[length]=0; command(line); }
      length=0;overflow=false;
    } else if (length<sizeof(line)-1 && !overflow) line[length++]=ch;
    else overflow=true;
  }
}
