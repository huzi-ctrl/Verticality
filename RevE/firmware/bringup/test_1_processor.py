"""
TEST 1, the processor. Needs: regulator U3, capacitor C22, battery, switch and the USB lead. Nothing else soldered on yet.
Takes about a minute. HAVE THE METER READY: the first time it asks what the meter shows between TP3 (red) and TP2 (black). Look at the green light at the end.
Run it again whenever something behaves oddly: it also finds pins that touch each other.
"""
import gc
import os
import sys
import time

import machine
import uctypes
from machine import Pin, mem32

import bench as b

USB_FRAME = 0x50110048      # counts up once a millisecond, in step with the PC's own clock


def the_chip(t):
    t.check("MicroPython runs", sys.platform == "rp2", "%s on %s" % (os.uname().release, os.uname().machine))
    t.inside("chip temperature", b.chip_temp(), 5, 50, "C", "hot with nothing connected: switch off and look for a short")
    cause = {machine.PWRON_RESET: "by the switch", machine.WDT_RESET: "by a program or the watchdog"}
    t.note("last start: " + cause.get(machine.reset_cause(), "unknown"))


def battery_voltage(t):
    t.inside("battery through the divider", b.battery(), 3.3, 4.3, "V", "compare with the meter on TP3 and TP2. About 0: R15 or R16. Much higher: the 3.3 V is too low")


def scale(t):
    """R15 and R16 can be 1 % off and the 3.3 V 2 %, so the board may be 0.1 V wrong about its own battery. The flight code switches the heater off by this voltage"""
    k, when = b.written_down("battery_scale.txt")
    if k:
        t.check("battery scale", True, "%.3f, measured %s. To do it again, delete battery_scale.txt" % (k, when))
        return
    before = b.battery(512, True)
    volts = b.number("Red probe on TP3, black on TP2: how many volts does the meter show? Type every digit", 180)
    if volts is None:
        t.check("battery scale", None, "nobody measured")
        return
    k = volts / ((before + b.battery(512, True)) / 2)
    if t.inside("battery scale, meter by board", k, 0.95, 1.05, "", "read the meter again. Still out: R15 or R16, or the 3.3 V is off (TP1 to TP2)", 3):
        b.keep_scale(k)
        t.note("write it down. In settings.py of the flight code it becomes   BATTERY_SCALE = %.3f" % k)
        t.note("the heater then goes off when this meter would show %.2f V, and on again at %.2f V" % b.HEATER_OFF_ON)
        t.note("without the number it goes off at %.2f V already, to be on the safe side" % (b.HEATER_OFF_UNKNOWN * k))


def clock(t):
    """The crystal against the PC's clock, over 4 s"""
    a = mem32[USB_FRAME] & 2047
    time.sleep_ms(50)
    if mem32[USB_FRAME] & 2047 == a:
        t.check("crystal against the PC", None, "no USB from a PC")
        return
    f = mem32[USB_FRAME] & 2047
    while mem32[USB_FRAME] & 2047 == f:
        pass
    t0, f, n = time.ticks_us(), mem32[USB_FRAME] & 2047, 0
    while n < 4000:
        x = mem32[USB_FRAME] & 2047
        if x != f:
            n += (x - f) & 2047
            f = x
    ppm = (time.ticks_diff(time.ticks_us(), t0) / (n * 1000) - 1) * 1e6
    t.inside("crystal against the PC", ppm, -300, 300, "millionths", "the crystal runs at the wrong speed: look at Y1, C10, C11", 0)


def memory(t):
    gc.collect()
    t.inside("working memory free", gc.mem_free() / 1024, 120, 260, "KB", digits=0)
    look = lambda at: uctypes.bytes_at(0x10000000 + at, 256)
    size = 1
    while size < 16 and look(size << 20) != look(0):        # a smaller chip would show its beginning again
        size *= 2
    t.check("flash chip is 16 MB", size == 16, "%d MB" % size)
    block, worst, wrong = bytes((i * 7 + 3) & 255 for i in range(4096)), 0, 0
    with open("try.bin", "wb") as f:
        for _ in range(24):
            t0 = time.ticks_us()
            f.write(block)
            f.flush()
            worst = max(worst, time.ticks_diff(time.ticks_us(), t0) / 1000)
    with open("try.bin", "rb") as f:
        for _ in range(24):
            wrong += f.read(4096) != block
    os.remove("try.bin")
    t.check("96 KB written and read back", wrong == 0, "%d blocks wrong" % wrong)
    t.inside("slowest save of 4 KB", worst, 0, 400, "ms", "a worn or faulty flash chip", 0)


def pins(t):
    """Drives each pin and looks whether another one follows"""
    use = [n for n in range(30) if n not in (b.HEATER, b.SERVO_POWER, b.LED, 26, 27, 28)]
    known, radio = set(), b.Radio()             # selecting or resetting a chip changes what it says. That isn't a short
    radio.reset()
    if radio.read(0x42) == 0x12:
        known |= {(17, 16), (20, 16), (20, 21)}
    if b.Pressure().read(0xD0) in (0x58, 0x60):
        known.add((11, 12))
    if b.Accel().read(0x00) == 0xE5:
        known.add((13, 12))
    bad, stuck = set(), set()
    print("       if the board restarts now, GP16 or GP17 touches the RUN pin next to it")
    for up in (True, False):
        pull = Pin.PULL_UP if up else Pin.PULL_DOWN
        for n in use:
            Pin(n, Pin.IN, pull)
        time.sleep_ms(2)
        rest = {n: Pin(n).value() for n in use}
        for n in use:
            p = Pin(n, Pin.OUT, value=not up)
            time.sleep_us(300)
            if p.value() == up:
                stuck.add((n, "3.3 V" if up else "GND"))
            for m in use:
                if m != n and rest[m] == up and Pin(m).value() != up and (n, m) not in known:
                    bad.add((min(n, m), max(n, m)))
            Pin(n, Pin.IN, pull)
            time.sleep_us(300)
    b.safe()
    t.check("no pin touches another", not bad, ", ".join("GP%d with GP%d" % q for q in sorted(bad)) or "%d pins tried" % len(use), "neighbours on the chip: solder bridge at U1. Otherwise look at the last thing you soldered")
    t.check("no pin is stuck", not stuck, ", ".join("GP%d to %s" % q for q in sorted(stuck)), "a pin joined to 3.3 V or GND")


def rail(t):
    t.inside("3.3 V stays quiet", b.rail_dip(lambda: None), 0, 60, "mV dip", "C12 or U3", 0)


def light(t):
    p = Pin(b.LED, Pin.OUT)
    for _ in range(12):
        p.toggle()
        time.sleep_ms(150)
    p.value(0)
    a = b.ask("Did the green light on the board blink? y or n", 30)
    t.check("green light", None if a is None else a.startswith("y"), a or "nobody looked", "D1 or R12")


b.run(b.Test("1_processor", "the bare processor"), (the_chip, battery_voltage, scale, clock, memory, pins, rail, light))
