"""
TEST 7, the servo (J6). Brown is -, red +, orange the signal.
TAKE THE ARM OFF THE SERVO, OR KEEP THE LEGS TIED. It moves by itself.
CYCLES is how often it swings in the endurance part. 50 for the servo on the bench, 10 in the can.
Do it once more with a battery that is nearly empty, right after the long run (test 10): the servo has to start and finish then too, and the board
has to measure its battery correctly down there, because that is where the heater is switched off.
Leaves servo_N.csv on the board, one line for each swing.
"""
import time

from machine import Pin

import bench as b

CYCLES = 50
found = {}


def really_off(t):
    """With its power off the servo's ground hangs free, and its electronics can feed themselves through the signal wire"""
    b.servo_off()
    time.sleep_ms(200)
    high = sum(Pin(b.SERVO_SIGNAL).value() for _ in range(100))
    t.note("signal pin let go: reads %s. That current is under 1 mA and does no harm" % ("high, so the servo leaks through it" if high > 50 else "low"))
    v = b.number("Red probe on the servo's signal joint (orange), black on TP2: how many volts?", 120)
    t.check("signal wire while it is off", None if v is None else -0.1 <= v <= 3.5, "nobody measured" if v is None else "%.2f V   (up to 3.5)" % v, "more than the chip's pin stands. R17, or the servo's red and orange are swapped")
    a = b.ask("Is the servo silent and still? y or n", 30)
    t.check("still while it is off", None if a is None else a.startswith("y"), a or "", "Q2 or R11: it shouldn't have power now")


def meter(t):
    """The scale from test 1 was worked out with a full battery. Does it still hold with this one?"""
    v = b.number("Red probe on TP3, black stays on TP2: how many volts? Type every digit", 120)
    if v is None:
        t.check("the board measures the same as the meter", None, "nobody measured")
        return
    room = 0.03 if b.written_down("battery_scale.txt")[0] else 0.1
    t.inside("the board measures the same as the meter", b.battery(512) - v, -room, room, "V", "delete battery_scale.txt and do test 1 again")


def swing(angle, ms=700):
    """Moves the servo and returns the battery's lowest voltage meanwhile, and how long it was more than 50 mV down"""
    calm = b.battery()
    b.servo_go(angle)
    t0, low, busy = time.ticks_ms(), 9, 0
    while time.ticks_diff(time.ticks_ms(), t0) < ms:
        v = b.battery(8)
        low = min(low, v)
        if v < calm - 0.05:
            busy = time.ticks_diff(time.ticks_ms(), t0)
    b.servo_off()
    return calm, low, busy


def moves(t):
    if b.ask("Arm off, or legs tied? It moves now", 60) is None:
        t.check("moves", None)
        return
    found["go"] = True
    for angle in (90, 60, 120, 90):
        calm, low, busy = swing(angle)
        t.note("to %d degrees: battery %.2f, lowest %.2f V, working for %d ms" % (angle, calm, low, busy))
        time.sleep_ms(300)
    a = b.ask("Did it move four times, there and back? y or n", 60)
    t.check("moves", None if a is None else a.startswith("y"), a or "", "signal wire on the round hole at the end of J6? Q2? The servo wants 4.8 V, so try a full battery")


def supply(t):
    if not found:
        t.check("battery while it starts", None)
        return
    calm, low, _ = swing(60)
    t.inside("battery gives way while it starts", (calm - low) * 1000, 10, 400, "mV", "%.2f V at the lowest. Under 10: the servo gets no power. Over 400: battery nearly dead, thin wires or a bad joint" % low, 0)
    time.sleep_ms(300)
    b.servo_go(120, power=False)                # the signal is there already. Its power comes in the middle of the readings
    dip = b.rail_dip((b.SERVO_POWER, 1), 20000)
    time.sleep_ms(600)
    jump = b.rail_jump((b.SERVO_POWER, 0), 4000)
    b.servo_off()
    full = b.battery() > 3.8                    # with a full battery 250 mV less leaves enough room for an empty one
    t.inside("3.3 V while it starts", dip, 0, 250 if full else 500, "mV dip", "the radio and sensors feel this. C22, C12, U3. Or the servo has a big capacitor of its own, which is empty at that moment: then try the other servo", 0)
    t.inside("3.3 V when it stops", jump, 0, 250, "mV jump", "C12 or U3", 0)


def endurance(t):
    if not found:
        t.check("%d swings" % CYCLES, None)
        return
    log, first, worst = b.Interval("servo", ("lowest", "busy_ms"), 0), 0, 0
    for k in range(CYCLES):
        calm, low, busy = swing(130 if k & 1 else 30)
        log.add(low, busy)
        log.line(str(k + 1))
        if k < 5:
            first += busy / 5
        worst = max(worst, busy)
        time.sleep_ms(300)
    t.check("%d swings" % CYCLES, worst < 690, "first ones took %.0f ms, the slowest %.0f ms" % (first, worst), "it was still pushing when the power went off: jammed, too cold or too little voltage")
    b.servo_go(90)
    time.sleep_ms(700)


b.run(b.Test("7_servo", "MG90S on J6"), (really_off, meter, moves, supply, endurance))
