"""
TEST 2, the accelerometer (U4, ADXL375). Run it as soon as it is soldered on.
Lay the board still on the table first. It asks you to turn the board over and to knock on the table.
Leaves accel_fast_N.csv on the board: 3 s of every reading (the intense log).
"""
import math
import time

from machine import Pin

import bench as b

a = b.Accel()
found = {}


def answers(t):
    ids = [a.read(0x00) for _ in range(200)]
    good = ids.count(0xE5)
    t.check("chip answers", good == 200, "0x%02X, %d of 200 right" % (ids[0], good), b.silent(ids[0]))
    if not good:
        raise b.Stop("the chip doesn't answer")


def wires(t):
    t.check("2 million bits a second", (w := a.echo(0x1D, 1000)) == 0, "%d of 1000 wrong" % w, "loose joint or long wire on clock, MOSI or MISO")
    fast = b.Accel(5_000_000)
    t.check("5 million, some to spare", (w := fast.echo(0x1D, 1000)) == 0, "%d of 1000 wrong" % w, "works, but with nothing to spare: resolder U4")
    b.Accel()


def at_rest(t):
    a.start(0x0B)
    m, wobble = a.mean(200)
    t.note("x %.2f  y %.2f  z %.2f g" % tuple(m))
    t.check("zero of each axis", all(abs(v) < 7 for v in m), "", "more than 6 g off at rest is outside the data sheet")
    t.inside("wobble at rest", wobble, 0.01, 0.6, "g", "exactly 0: the reading is frozen. Too much: loose supply joint")
    found["rest"] = m


def right_way(t):
    """1 g up against 1 g down is 2 g, whatever the zero is. A relabelled ADXL345 would show 25 g"""
    if b.ask("Turn the board UPSIDE DOWN and lay it flat", 60) is None:
        t.check("turned over: z changes by 2 g", None)
        return
    time.sleep(1)
    m, _ = a.mean(200)
    t.inside("turned over: z changes by 2 g", abs(m[2] - found["rest"][2]), 1.5, 2.5, "g", "not an ADXL375, or it wasn't lying flat")


def self_test(t):
    """The chip pulls on its own sensor. The data sheet's typical answer is 6.4 g on z"""
    a.start(0x0D)
    off, _ = a.mean(100, 2)
    a.write(0x31, 0x8B)
    time.sleep_ms(20)
    on, _ = a.mean(100, 2)
    a.write(0x31, 0x0B)
    t.inside("built-in self-test", on[2] - off[2], 2, 14, "g", "the sensing part is damaged or stuck")


def intense(t):
    """800 readings a second for 3 s"""
    a.start(0x0D)
    log = b.Intense("accel_fast", ("x", "y", "z"), 2400)
    due = time.ticks_us()
    while log.add(*a.raw()):
        due = time.ticks_add(due, 1250)
        while time.ticks_diff(due, time.ticks_us()) > 0:
            pass
    t.check("intense log", log.save() is not None)


def knock(t):
    """The way a landing is caught: the chip keeps 32 readings, 0.3 ms apart, by itself"""
    a.start(0x0F)
    for reg, v in ((0x24, 4), (0x27, 0x70), (0x2F, 0x00), (0x2E, 0x10)):
        a.write(reg, v)
    a.read(0x30)
    a.write(0x38, 0x00)
    a.write(0x38, 0xC8)
    wire = Pin(b.ACCEL_INT, Pin.IN, Pin.PULL_DOWN)
    print("\n>>>  Knock on the table next to the board, now (20 s)")
    t0, saw = time.ticks_ms(), False
    while time.ticks_diff(time.ticks_ms(), t0) < 20000:
        saw = saw or wire.value() == 1
        if a.read(0x39) & 0x80:
            time.sleep_ms(15)
            saw = saw or wire.value() == 1
            n = a.read(0x39) & 0x3F
            peak = max(math.sqrt(sum((v * a.G - z) ** 2 for v, z in zip(a.raw(), found["rest"]))) for _ in range(n))
            t.check("a knock is recorded", n == 32, "%d readings, strongest %.1f g" % (n, peak))
            t.check("INT1 wire", saw, "", "the joint of INT1. The flight code doesn't need it")
            return
    t.check("a knock is recorded", None, "no knock over 3 g felt")


b.run(b.Test("2_accelerometer", "ADXL375 on U4"), (answers, wires, at_rest, right_way, self_test, intense, knock))
