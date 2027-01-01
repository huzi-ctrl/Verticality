"""
TEST 5, the thermistors (TH1, TH2) and the heater (R8).
FIRST, WITH THE BATTERY UNPLUGGED: the meter across the two big holes of R8 must show 28.0 to 31.0 ohms.
15 means that only one resistor is in there: stop. One alone makes the plastic next to it soft, and no program can notice that.
Over 31.0 the vial gets too cold in the fridge test: take two other resistors.
The test asks for this number and keeps it on the board in heater_ohms.txt, with the date. Without it neither this test nor any other switches the heater on.
Any soldering on the heater, its wires or R8 makes that number worthless: measure again and run this test again.
On the bench, tape thermistor A to the heater. In the finished core leave everything as it is and set WHERE = "core":
that run is called 5_core in results.csv and doesn't replace the one on the bench.
Leaves heater_N.csv on the board.
"""
import time

import bench as b

WHERE = "bench"             # or "core"
MINUTES = 3 if WHERE == "bench" else 20
STOP_C = 45 if WHERE == "bench" else 27      # hotter than this: off at once


def plugged_in(t):
    a, c = b.thermistor(1), b.thermistor(2)
    t.inside("thermistor A", a, 0, 45, "C", "TH1: open, shorted, or R13", 1)
    t.inside("thermistor B", c, 0, 45, "C", "TH2: open, shorted, or R14", 1)
    if a is not None and c is not None and WHERE == "bench":
        t.inside("A and B agree", a - c, -2.5, 2.5, "C", "let both lie in the same place for ten minutes, then again", 1)
    v = [b.thermistor(1) for _ in range(100)]
    if None not in v:
        t.inside("A is steady", max(v) - min(v), 0, 1, "C", "a loose wire")


def which_is_which(t):
    """If A and B were swapped, the heater would watch the wrong vial"""
    if WHERE != "bench":
        t.check("A and B were told apart on the bench", b.last_results().get("5_heater", ("never",))[0] == "PASS", "", "in the core nobody can. Run this test on the bench first")
        return
    a, c = b.thermistor(1), b.thermistor(2)
    if None in (a, c) or b.ask("Hold thermistor A (the one on TH1) between two fingers", 60) is None:
        t.check("A is really A", None)
        return
    time.sleep(12)
    da, dc = b.thermistor(1) - a, b.thermistor(2) - c
    t.check("A is really A", da > 1 and da > dc + 0.7, "A %+.1f C, B %+.1f C" % (da, dc), "A and B are swapped, or it wasn't warm enough")


def two_resistors(t):
    b.forget_ohms()                     # an old number never counts here
    ohms = b.number("What did the meter show across the two big holes of R8 while the battery was out, measured TODAY? Type the ohms", 120)
    low, high = b.heater_range()
    t.check("two resistors in a row", None if ohms is None else b.two_resistors(ohms), "nobody measured" if ohms is None else "%.1f ohms   (%.1f to %.1f)" % (ohms, low, high),
            "15: only one of the two. A little too much: a bad joint, or two resistors from the upper end. Do not go on")
    if ohms is None or not b.two_resistors():
        raise b.Stop("the heater stays off")
    t.note("type this number into settings.py of the flight code: HEATER_OHMS = %.1f" % ohms)


def supply(t):
    """The heater can't be measured from here, but the battery gives way a little when it is on"""
    off = [], []
    for _ in range(20):
        for i, pc in enumerate((0, 100)):
            b.heater(pc)
            time.sleep_ms(60)
            off[i].append(b.battery())
    b.heater(0)
    sag = (sum(off[0]) - sum(off[1])) / 20 * 1000
    t.inside("heater draws current", sag, 8, 120, "mV less", "0: heater, R8 or Q1 not joined. Far too much: weak battery or only one resistor", 0)


def warms_up(t):
    a0, b0 = b.thermistor(1), b.thermistor(2)
    if None in (a0, b0):
        t.check("heater warms A", None, "no thermistor")
        return
    if b.ask("Heater on for %d minutes. Is thermistor A next to the heater, and nothing that burns?" % MINUTES, 120) is None:
        t.check("heater warms A", None)
        return
    log = b.Interval("heater", ("A", "B", "battery", "percent"), 5)
    t0, on, most = time.ticks_ms(), 100, -99
    b.heater(on)
    while time.ticks_diff(time.ticks_ms(), t0) < MINUTES * 60000:
        a = b.thermistor(1)
        if on and (a is None or a > STOP_C or b.battery(8) < 3.5):
            on = 0
            b.heater(0)
            t.note("switched off: " + ("A is lost" if a is None else "%.1f C" % a if a > STOP_C else "battery under 3.5 V"))
        c = b.thermistor(2)
        if None not in (a, c):
            most = max(most, (a - a0) - (c - b0))       # not only at the end: the heater may have switched itself off long before
        log.add(a, c, b.battery(8), on)
        if log.due():
            log.line()
        time.sleep_ms(200)
    b.heater(0)
    a = b.thermistor(1)
    t.inside("heater warms A", None if a is None else most, 5 if WHERE == "bench" else 1, 60, "C more than B", "heater not on, or A isn't touching it", 1)
    time.sleep(30)
    d = b.thermistor(1)
    t.check("cools once it is off", d is not None and a is not None and d < a + 0.3, "" if d is None else "%.1f, 30 s later %.1f C" % (a, d), "HEATER STAYS ON: unplug the battery. Q1, R7 or R9")


b.run(b.Test("5_heater" if WHERE == "bench" else "5_core", "thermistors and heater"), (plugged_in, which_is_which, two_resistors, supply, warms_up))
