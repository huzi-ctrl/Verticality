"""
Bench calibration of the leg-release servo for the Rev C latch ring (MicroPython, RP2040).

Why: the 12-tooth pinion can mesh with the latch ring one tooth either way when the stack goes
into the shell (one tooth = 30 deg of servo = 7.5 deg of ring), while the ring notches only clear
the leg hooks within +/-1.3 deg of ring (+/-5.1 deg of servo). Centring the 88 deg stroke around
90 deg mid-travel (46 <-> 134 deg, 990 <-> 1988 us) gives +/-46 deg (>1.5 pinion teeth) of margin
inside [0, 180] on both ends so you never run out of servo travel.

How:
  A. Before pressing the pinion + horn onto the MG90S shaft (Assembly Step 7):
     1. Copy this file to the Pico (Thonny: File > Save copy > Raspberry Pi Pico), stop main.py
        with Ctrl-C, and import it:
        >>> import servo_cal as c
        >>> c.go(90)           # mid-travel (1500 us)
        >>> c.go(110)          # watch the bare servo spline face: CW = direction +1 (standard MG90S),
                               # CCW = direction -1 (reversed clone)
        >>> c.seat_horn(1)     # moves to 134 deg (or c.seat_horn(-1) -> 46 deg); press the horn on now
                               # so it aligns when the stack meets the latch ring at RELEASE.

  B. Once the stack and latch ring are pinned inside the shell (Assembly Step 9, base still OUT):
     2. >>> c.go(134)          # (or 46 if direction=-1) look up into the open shell from below
        >>> c.go(130)          # step a few degrees until all three ring notches sit centred on the
        >>> c.go(132)          # three leg slots: that angle is RELEASE
     3. >>> c.check(132)       # goes to LOCK (RELEASE - 88), pauses, comes back to RELEASE
        From LOCK to RELEASE the ring turns clockwise seen from above, which looks ANTICLOCKWISE
        when you look up at it from below (pass direction=-1 if reversed: c.check(48, direction=-1)).
     4. Put the printed numbers in main.py: SERVO_RELEASE_DEG = <angle>, SERVO_DIR = 1 or -1.

The servo is only powered (through Q2) while it moves, exactly as in flight.
"""
import time
from machine import PWM, Pin

PIN_SERVO_PWR = 9    # GP9  -> /SERVO_P (R10 -> Q2 AO3400A gate -> J6 servo ground switch)
PIN_SERVO_PWM = 10   # GP10 -> /SERVO_S (J6.3 MG90S signal)
SWEEP_DEG = 88.0     # 22.0 deg of latch ring at 4:1

_pwr = Pin(PIN_SERVO_PWR, Pin.OUT, value=0)
_pwm = PWM(Pin(PIN_SERVO_PWM))
_pwm.freq(50)
_pwm.duty_ns(0)


def go(angle_deg, hold_ms=700):
    """Power the servo, move it to angle_deg (0-180, same pulse mapping as main.py), then cut power."""
    a = max(0.0, min(180.0, float(angle_deg)))
    duty_us = int(500 + a / 180.0 * 2000)
    _pwr.value(1)
    _pwm.duty_ns(duty_us * 1000)
    time.sleep_ms(hold_ms)
    _pwm.duty_ns(0)
    _pwr.value(0)
    print("servo at %.1f deg (%d us)" % (a, duty_us))


def seat_horn(direction=1):
    """Move to nominal RELEASE (134 deg for CW/+1, 46 deg for CCW/-1) so LOCK<->RELEASE centres on 90 deg."""
    rel = 90.0 + (1 if direction >= 0 else -1) * (SWEEP_DEG / 2.0)
    go(rel)
    print("Press horn/pinion on at %.1f deg (mid-centred RELEASE for direction=%d)" % (rel, 1 if direction >= 0 else -1))


def check(release_deg, direction=1, pause_s=2):
    """Go to LOCK (release - direction * 88), pause, then back to RELEASE so you can watch the ring turn."""
    d = 1 if direction >= 0 else -1
    lock = release_deg - d * SWEEP_DEG
    if not (0.0 <= lock <= 180.0 and 0.0 <= release_deg <= 180.0):
        print("LOCK would be %.1f deg, outside [0, 180]: flip direction or re-seat horn with seat_horn(%d)" % (lock, d))
        return
    go(lock)
    time.sleep(pause_s)
    go(release_deg)
    print("LOCK %.1f -> RELEASE %.1f deg. In main.py: SERVO_RELEASE_DEG = %.1f, SERVO_DIR = %d"
          % (lock, release_deg, release_deg, d))
