"""
TEST 3, the pressure sensor (U6, BMP280), and then both sensors on their shared wires.
It asks you to lift the board by about a metre. MINUTES is how long the interval log at the end runs.
Leaves pressure_N.csv on the board.
"""
import math
import time

import bench as b

MINUTES = 2
p = b.Pressure()


def answers(t):
    ids = [p.read(0xD0) for _ in range(200)]
    good = ids.count(0x58) + ids.count(0x60)
    t.check("chip answers", good == 200, "0x%02X, %d of 200 right" % (ids[0], good), b.silent(ids[0]))
    if not good:
        raise b.Stop("the chip doesn't answer")


def settings(t):
    t.check("keeps its settings", p.start(), "", "wrong answers now and then: the CS or MOSI joint")
    t.check("factory numbers", all(0 < p.cal[i] < 65535 for i in (0, 3)), str(p.cal[:4]), "empty calibration: broken or fake chip")
    if not p.cal[0]:
        raise b.Stop("without its factory numbers it can't measure")


def reads(t):
    v = []
    for _ in range(100):
        v.append(p.get())
        time.sleep_ms(50)
    v = [q for q in v if q]
    if len(v) < 90:
        t.check("measures", False, "%d of 100 readings" % len(v))
        return
    hpa, c = [q[1] / 100 for q in v], v[-1][0]
    m = sum(hpa) / len(hpa)
    t.inside("air pressure", m, 900, 1070, "hPa", "compare with a weather app: 12 hPa less for every 100 m above the sea", 1)
    t.inside("temperature", c, 5, 45, "C")
    t.check("not frozen", len(set(hpa)) > 5, "%d different values" % len(set(hpa)), "the chip repeats one number")
    t.inside("wobble", 100 * math.sqrt(sum((x - m) ** 2 for x in hpa) / len(hpa)), 0, 8, "Pa", "a draught, or a bad supply joint", 1)


def lift(t):
    mean = lambda: sum(p.get()[1] for _ in range(20) if time.sleep_ms(60) is None) / 20
    if b.ask("Leave the board on the table. Ready to lift it?", 60) is None:
        t.check("lifted by a metre", None)
        return
    low = mean()
    if b.ask("Lift it up by about 1 metre and hold it there", 60) is None:
        t.check("lifted by a metre", None)
        return
    time.sleep(2)
    t.inside("lifted by a metre", (low - mean()) / 12, 0.4, 2.2, "m", "the vent hole of the chip is blocked, or a door opened")


def both(t):
    """The two chips share clock, MOSI and MISO. Reads them in turn, thousands of times"""
    a = b.Accel()
    if a.read(0x00) != 0xE5:
        t.check("both sensors in turn", None, "no accelerometer on yet")
        return
    a.start(0x0F)
    wrong = 0
    for _ in range(3000):
        q = p.get()
        wrong += a.read(0x00) != 0xE5 or q is None or not 85000 < q[1] < 110000 or p.read(0xD0) not in (0x58, 0x60)
    t.check("both sensors in turn", wrong == 0, "%d of 3000 rounds wrong" % wrong, "one of them doesn't let go of MISO: check both CS joints")


def interval(t):
    log = b.Interval("pressure", ("pascal", "celsius", "battery"), 5)
    first = last = None
    for _ in range(int(MINUTES * 12)):
        while not log.due():
            q = p.get()
            log.add(q[1] if q else None, q[0] if q else None, b.battery(8))
            time.sleep_ms(100)
        last = log.line()
        first = first or last
    if first and first[0] is not None and last[0] is not None:
        t.inside("drift while it runs", last[0] - first[0], -60, 60, "Pa", "", 0)
        t.note("it warmed up by %.1f C. The radio and processor next to it do that" % (last[1] - first[1]))


b.run(b.Test("3_pressure", "BMP280 on U6"), (answers, settings, reads, lift, both, interval))
