"""
TEST 6, the two light sensors (U7 is A, the heated vial. U8 is B).
SECONDS is how long the intense log runs. 60 is right for a first look. For the algae (test T9) set it to 300, put a vial in, wait
half an hour in the dark, and then knock on the box: the flashes are in light_fast_N.csv.
"""
import time

import machine
import micropython
from machine import Pin

import bench as b

SECONDS = 60
eyes = {n: b.Light(n) for n in "AB"}
found = {}


def answers(t):
    for n, e in eyes.items():
        try:
            i = e.read(0x12)[0]
            found[n] = i == 0x50
            t.check("sensor %s answers" % n, i == 0x50, "0x%02X" % i, "another kind of chip: a TSL2591 says 0x50")
        except OSError:
            t.check("sensor %s answers" % n, False, "nothing", "VIN and GND first, then SDA and SCL. Match the names printed on the little board")
    if not found:
        raise b.Stop("no sensor answers")


def wires(t):
    for n in found:
        for khz in (100, 400):
            e, wrong = b.Light(n, khz * 1000), 0
            for _ in range(1000):
                try:
                    wrong += e.read(0x12)[0] != 0x50
                except OSError:
                    wrong += 1
            if khz == 100:
                t.check("%s, 1000 questions at 100 kHz" % n, wrong == 0, "%d failed" % wrong, "loose wire")
            else:
                t.note("%s at 400 kHz: %d of 1000 failed. The flight code should use 100 kHz" % (n, wrong))
        eyes[n] = b.Light(n)


@micropython.asm_thumb
def climb(r0, r1):
    """Lets go of a wire that was held low and counts turns of 7 clock beats until the chip reads it as high. r0: address of the pins, r1: the pin's bit"""
    mov(r2, 0)
    str(r1, [r0, 0x28])
    label(LOOP)
    ldr(r3, [r0, 4])
    and_(r3, r1)
    bne(DONE)
    add(r2, 1)
    cmp(r2, 250)
    blt(LOOP)
    label(DONE)
    mov(r0, r2)


def pull_ups(t):
    """R18 to R21 on our board are left out on purpose: the little sensor boards bring their own pull-up resistors. Are they strong enough for these wires?"""
    for n in found:
        worst, slow = 0, []
        for name, pin in (("SDA", 4 + 2 * "AB".index(n)), ("SCL", 5 + 2 * "AB".index(n))):
            turns = []
            for _ in range(50):
                Pin(pin, Pin.OUT, value=0)
                time.sleep_us(20)
                turns.append(climb(0xD0000000, 1 << pin))
            Pin(pin, Pin.IN, None)
            ns = sorted(turns)[25] * 7e9 / machine.freq()
            slow.append("%s %s" % (name, "never" if ns > 1900 else "%.0f" % ns))
            worst = max(worst, ns)
        eyes[n] = b.Light(n)
        t.check("%s, its wires climb by themselves" % n, worst <= 700, "%s ns   (up to 700)" % ", ".join(slow), "no pull-up resistors on the little board, or too weak ones, or a joint on SDA, SCL or VIN")


def mean(n, times=10, gain=0x30, steps=1):
    e, s = eyes[n], 0
    e.start(gain, steps)
    for _ in range(times):
        time.sleep_ms(105 * steps)
        s += e.get()[0]
    return s / times


def sees(t):
    """Which sensor is which, with a torch"""
    for n in found:
        dark = mean(n, 5, 0x00)
        if b.ask("Shine a phone torch straight at sensor %s" % n, 60) is None:
            t.check("%s sees the torch" % n, None)
            continue
        lit = {k: mean(k, 3, 0x00) for k in found}
        t.check("%s sees the torch" % n, lit[n] > dark + 100 and lit[n] == max(lit.values()), ", ".join("%s %.0f" % q for q in lit.items()), "sensors swapped, or the chip faces away")


def dark(t):
    if b.ask("Now make it completely dark: into the closed core, or a tin with a lid", 120) is None:
        t.check("dark", None)
        return
    time.sleep(2)
    for n in found:
        d = mean(n, 30)
        t.inside("%s in the dark, highest gain" % n, d, 0, 60, "counts", "light gets in. Under 60 a flash of 10 still shows", 1)


def our_own_light(t):
    """Does the green light on our own board reach the sensors?"""
    led = Pin(b.LED, Pin.OUT, value=0)
    for n in found:
        eyes[n].start(0x30, 1)
    s = {n: [0, 0] for n in found}
    for k in range(20):
        led.value(k & 1)
        time.sleep_ms(230)
        for n in found:
            s[n][k & 1] += eyes[n].get()[0] / 10
    led.value(0)
    for n in found:
        t.inside("%s: green light on or off" % n, s[n][1] - s[n][0], -3, 3, "counts", "the board's own light leaks in: it has to stay off in flight", 1)


def intense(t):
    """Every reading of both sensors, ten a second"""
    if not found:
        return
    log = b.Intense("light_fast", [n + x for n in found for x in ("_all", "_infrared")], int(SECONDS * 10))
    for n in found:
        eyes[n].start(0x30, 1)
    top, last, due = {n: 0 for n in found}, {}, time.ticks_ms()
    while True:
        due = time.ticks_add(due, 100)
        v = []
        for n in found:
            a, i = eyes[n].get()
            v += [min(a, 32767), min(i, 32767)]
            top[n] = max(top[n], a - last.get(n, a))
            last[n] = a
        if not log.add(*v):
            break
        time.sleep_ms(max(0, time.ticks_diff(due, time.ticks_ms())))
    t.check("intense log", log.save() is not None, "biggest jump " + ", ".join("%s %d" % q for q in top.items()))


b.run(b.Test("6_light", "TSL2591 on U7 and U8"), (answers, pull_ups, wires, sees, dark, our_own_light, intense))
