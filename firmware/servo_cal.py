"""
Bench set-up of the leg-release servo for CAD Rev E (MicroPython, RP2040): an arm on the servo's shaft with a peg in the latch ring's slot.
Changed on 26 Dec 2026. The version before was for Rev D's geared ring.

A. Arm off, servo screwed into the core, shaft pointing down:
   1. Copy this file to the board (Thonny: File > Save copy > Raspberry Pi Pico), stop main.py with Ctrl-C, then
      >>> import servo_cal as c
      >>> c.go(90)          # middle of its travel. Push the arm on pointing straight out at the shell wall, as near as the teeth allow
                            # (they are 17 deg apart, so it can be up to 9 deg off). Put its screw in.
      >>> c.go(94)          # step a few degrees until the arm points exactly straight out. That angle is SERVO_OUT_DEG
   2. >>> c.go(110)         # look at the arm from BELOW. Did it turn ANTICLOCKWISE as the number went up? SERVO_DIR = 1. Clockwise? SERVO_DIR = -1

B. Stack in the shell, peg in the ring's slot, base still off:
      >>> c.check(94, -1)   # your two numbers. RELEASE, LOCK, RELEASE: the ring must turn freely, and at RELEASE its three gaps must sit at the three leg slots
      Put both numbers into main.py: SERVO_OUT_DEG and SERVO_DIR.

C. Base and legs on:
      >>> c.fold(94, -1)    # goes to RELEASE, gives you 10 s to fold the three legs in and hold them, then LOCKS
      >>> c.release(94, -1) # opens them again

The servo is only powered (through Q2) while it moves, exactly as in flight.
"""
import time
from machine import PWM, Pin

PIN_SERVO_PWR = 9    # GP9  -> /SERVO_P (R10 -> Q2 AO3400A gate -> J6 servo ground switch)
PIN_SERVO_PWM = 10   # GP10 -> /SERVO_S (J6.3 MG90S signal)
LOCK_DEG = 40.0      # LOCK is this far one side of straight out ...
RELEASE_DEG = 60.0   # ... and RELEASE this far the other side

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


def angles(out_deg, direction):
    """(LOCK, RELEASE) servo angles, or None if the arm has to go back on nearer to straight out."""
    d = 1 if direction >= 0 else -1
    lock, rel = out_deg - d * LOCK_DEG, out_deg + d * RELEASE_DEG
    if not (0.0 <= lock <= 180.0 and 0.0 <= rel <= 180.0):
        print("LOCK %.0f / RELEASE %.0f is outside 0-180: go(90), take the arm off and put it back on pointing straight out" % (lock, rel))
        return None
    return lock, rel


def lock(out_deg, direction):
    a = angles(out_deg, direction)
    if a:
        go(a[0])


def release(out_deg, direction):
    a = angles(out_deg, direction)
    if a:
        go(a[1])


def check(out_deg, direction, pause_s=2):
    """RELEASE, LOCK, RELEASE, with a pause each time so you can watch the ring."""
    a = angles(out_deg, direction)
    if a:
        for angle in (a[1], a[0], a[1]):
            go(angle)
            time.sleep(pause_s)
        print("In main.py: SERVO_OUT_DEG = %.1f, SERVO_DIR = %d" % (out_deg, 1 if direction >= 0 else -1))


def fold(out_deg, direction, wait_s=10):
    """RELEASE, time to fold the legs in and hold them shut, then LOCK."""
    a = angles(out_deg, direction)
    if a:
        go(a[1])
        for s in range(wait_s, 0, -1):
            print("hold the three legs shut: locking in", s)
            time.sleep(1)
        go(a[0])
