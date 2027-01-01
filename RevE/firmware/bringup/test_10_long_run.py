"""
TEST 10, the long run: fridge (T4), shaking (T6), battery. It runs WITHOUT a PC, also in the closed can.
Save it on the board under the name main.py (keep the flight code's main.py on the PC meanwhile). It starts by itself at every switch-on.
  - seconds_N.csv: one line a second with both vials, battery and heater, as the design review asks for T4.
  - long_N.csv: every EVERY_S seconds the average, lowest and highest of everything since the line before.
  - restarts.csv: a line for every switch-on, and one if somebody stops it. So a restart that nobody noticed shows afterwards.
  - knocks.csv: a line for every knock over 5 g: strongest force, direction, how long, how much speed it was.
    knock_N.csv: the whole knock, 1600 readings a second on all three axes, from 5 ms before it until it is quiet again. read_log.py draws it.
  - The heater holds vial A at 22 C, as in flight. It goes off above 30 C, without a thermistor and below 3.52 V. It never goes on before test 5 was done.
shake_g is the force on top of lying still, so a quiet board shows about 0.2. Directions are the can's own when it stands upright: up is the push of a launch.
The green light blinks once a line, and stays on when the time is over. Then, or at any time before, press Stop in Thonny: the board is free for the next test.
If it blinks quickly for 10 s right after switch-on, old logs take up so much room that the new ones would stop before the end: copy them to the PC and delete them.
SEND: set it to True only if the antenna is clipped on.
"""
import math
import struct
import time

import machine

import bench as b

HOURS, EVERY_S = 3.5, 10
KB_AN_HOUR = 190            # both logs together
SEND = False
TARGET_C = 22.0
OVER_G = 5.0
WAVES = 60                  # so many knocks are kept in full, each about 4 KB. After that only the line in knocks.csv
ROOM = 160                  # readings of one knock: 100 ms


def put(name, *lines, head=None):
    if b.free_kb() > b.KEEP_FREE_KB:
        if head and name not in b.os.listdir():
            lines = (head,) + lines
        with open(name, "a") as f:
            f.write("\n".join(lines) + "\n")


def arm(acc):
    """The chip watches by itself and keeps the 8 readings before a knock"""
    for reg, v in ((0x2C, 0x0E), (0x24, 6), (0x27, 0x70), (0x2F, 0), (0x2E, 0x10)):
        acc.write(reg, v)
    acc.read(0x30)
    acc.write(0x38, 0x00)
    acc.write(0x38, 0xC8)


def record(acc, zero, buf):
    """The chip has noticed a knock. Fetches what it holds and goes on until it has been quiet for 20 ms. Returns how many readings.
    The chip holds 32. If it was full already, the program came late, and what follows would have a gap: then these 32 are all."""
    n, quiet, first, t0 = 0, 0, True, time.ticks_ms()
    calm = [int(z / acc.G) for z in zero]
    edge = int(2 / acc.G)
    while n < ROOM and quiet < 32 and time.ticks_diff(time.ticks_ms(), t0) < 200:
        k = min(acc.read(0x39) & 0x3F, ROOM - n)
        for _ in range(k):
            d = acc.read(0x32, 6)
            buf[6 * n:6 * n + 6] = d
            n += 1
            x, y, z = struct.unpack("<hhh", d)
            quiet = quiet + 1 if abs(x - calm[0]) < edge and abs(y - calm[1]) < edge and abs(z - calm[2]) < edge else 0
        if first and k >= 32:
            break
        first = False
    return n


def describe(buf, n, zero, g):
    """(strongest g, its direction, ms from the first to the last reading over OVER_G, speed in m/s along that direction)"""
    top, where, a, z, runs = 0.0, "", None, 0, [0.0, 0.0, 0.0]
    for i in range(n):
        v = [q * g - o for q, o in zip(struct.unpack_from("<hhh", buf, 6 * i), zero)]
        m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        for k in range(3):
            runs[k] += v[k]
        if m > OVER_G:
            a, z = i if a is None else a, i
        if m > top:
            top, k = m, max(range(3), key=lambda k: abs(v[k]))
            where, axis = (("x-", "x+"), ("y-", "y+"), ("up", "down"))[k][v[k] > 0], k           # the chip hangs face down: a push upwards makes its z more negative
    return top, where, 0 if a is None else (z - a + 1) * 0.625, abs(runs[axis]) * 9.81 * 0.000625 if where else 0.0


def knock(acc, zero, buf, seconds):
    n = record(acc, zero, buf)
    arm(acc)
    if not n:
        return
    top, where, ms, speed = describe(buf, n, zero, acc.G)
    name = b._new_file("knock")
    if int(name[6:-4]) <= WAVES and b.free_kb() > b.KEEP_FREE_KB:
        with open(name, "w") as f:
            f.write("us,x,y,z\n")
            for i in range(n):
                f.write("%d,%.1f,%.1f,%.1f\n" % ((i * 625,) + tuple(q * acc.G - o for q, o in zip(struct.unpack_from("<hhh", buf, 6 * i), zero))))
    else:
        name = ""
    put("knocks.csv", "%.1f,%.1f,%s,%.1f,%.2f,%d,%s" % (seconds, top, where, ms, speed, n, name), head="s,strongest_g,direction,ms_over_5g,speed_m_s,readings,file")


def main():
    b.safe()
    led = machine.Pin(b.LED, machine.Pin.OUT, value=1)
    wire = machine.Pin(b.ACCEL_INT, machine.Pin.IN, machine.Pin.PULL_DOWN)
    why = {machine.PWRON_RESET: "switched on", machine.WDT_RESET: "restarted by the watchdog"}.get(machine.reset_cause(), "unknown")
    put("restarts.csv", "%s,%s,%.2f V" % (b.stamp(), why, b.battery()))
    if not b.two_resistors():
        put("restarts.csv", "the heater stays off: test 5 comes first")
    if b.free_kb() < b.KEEP_FREE_KB + HOURS * KB_AN_HOUR:
        put("restarts.csv", "%s,only %d KB free: the logs will stop before the %g hours are over. Delete old ones,%.2f V" % (b.stamp(), b.free_kb(), HOURS, b.battery()))
        for _ in range(100):
            led.toggle()
            time.sleep_ms(100)
    print("long run:", why, "- Stop in Thonny ends it")
    time.sleep(5)
    acc, press, radio, eyes = b.Accel(), b.Pressure(), b.Radio(), {}
    has_p, has_a = press.read(0xD0) in (0x58, 0x60), acc.read(0) == 0xE5
    if has_p:
        press.start()
    radio.reset()
    has_r = radio.read(0x42) == 0x12
    if has_r:
        radio.start()
    for n in "AB":
        try:
            eyes[n] = b.Light(n)
            eyes[n].start(0x30, 2)
        except OSError:
            del eyes[n]
    zero, buf = [0, 0, 0], bytearray(6 * ROOM)
    if has_a:
        acc.start(0x0B)
        zero, _ = acc.mean(50)
        arm(acc)
    log = b.Interval("long", ("A", "B", "air", "pascal", "battery", "heater", "light_A", "light_B", "shake_g", "round_ms", "radio_ok"), EVERY_S)
    each, lines, last_s = b._new_file("seconds"), ["s,A,B,battery,heater"], -1
    dog = machine.WDT(timeout=8000)
    t0, slow, percent, k, seconds, low = time.ticks_ms(), 0.0, 0.0, 0, 0.0, False

    def wait(until):
        """Until the next round. A knock is fetched the moment the chip reports it"""
        while time.ticks_diff(until, time.ticks_ms()) > 0:
            if has_a and wire.value():
                knock(acc, zero, buf, seconds)
            time.sleep_ms(1)

    while seconds < HOURS * 3600:
        r0 = time.ticks_ms()
        a, c, v = b.thermistor(1), b.thermistor(2), b.battery(16)
        was, low = low, v < b.HEATER_OFF_ON[low]
        if low and not was:
            put("restarts.csv", "%s,heater off after %.0f min,%.2f V" % (b.stamp(), seconds / 60, v))
        if a is None or a > 30 or low or not b.two_resistors():
            percent = slow = 0.0
        else:
            e = TARGET_C - a
            slow = max(0.0, min(100.0, slow + 0.02 * e)) if 0 < 60 * e + slow < 100 else slow
            percent = max(0.0, min(100.0, 60 * e + slow))
        b.heater(percent)
        q = press.get() if has_p else None
        g = None
        if has_a:
            if wire.value() or acc.read(0x39) & 0x80:
                knock(acc, zero, buf, seconds)
            g = math.sqrt(sum((x * acc.G - z) ** 2 for x, z in zip(acc.raw(), zero)))
        lux = {}
        for n in "AB":
            try:
                lux[n] = eyes[n].get()[0] if n in eyes else None
            except OSError:
                lux[n] = None
        ok = None
        if has_r and SEND and k % 4 == 0:
            radio.load(b"long run" + bytes(26))
            radio.go()
            ok = 1 if radio.sent(500)[0] else 0
        elif has_r:
            ok = 1 if radio.read(0x42) == 0x12 else 0
        log.add(a, c, q[0] if q else None, q[1] if q else None, v, percent, lux["A"], lux["B"], g, time.ticks_diff(time.ticks_ms(), r0), ok)
        if int(seconds) != last_s:
            last_s = int(seconds)
            lines.append("%d,%s,%s,%.3f,%.0f" % (last_s, "" if a is None else "%.2f" % a, "" if c is None else "%.2f" % c, v, percent))
            if len(lines) >= 10:
                put(each, *lines)
                lines = []
        if log.due():
            led.value(1)
            log.line()
            led.value(0)
        dog.feed()
        k += 1
        wait(time.ticks_add(r0, 500))
        seconds += time.ticks_diff(time.ticks_ms(), t0) / 1000
        t0 = time.ticks_ms()
    b.safe()
    if lines:
        put(each, *lines)
    log.line("end")
    put("restarts.csv", "%s,finished,%.2f V" % (b.stamp(), b.battery()))
    led.value(1)
    while True:
        dog.feed()
        time.sleep(1)


try:
    main()
except KeyboardInterrupt:               # Stop in Thonny, or another test that is started from there
    machine.mem32[0x4005B000] = 1 << 30     # puts the watchdog to rest (clears ENABLE in its CTRL register). Otherwise it would restart the board 8 s later, in the middle of that test
    put("restarts.csv", "%s,stopped by hand,%.2f V" % (b.stamp(), b.battery()))
    print("long run stopped. At the next switch-on it starts again, unless main.py is replaced")
finally:
    b.safe()
