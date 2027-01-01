"""
TEST 9, whole flights on the table (test T10 of the plan). The REAL flight code runs on the real board, with the real radio, servo, memory and clock.
Only the height and the forces are made up: they are added to what the two sensors really measure. The watchdog is left out and the landing knock is put in,
so those two have a test of their own, 9b.

  MODE = "electronics"   LEGS TIED OR THE SERVO'S ARM OFF, antenna on. All flights in the list FLIGHTS of bench.py, about 16 minutes. Nobody touches the board.
  MODE = "motion"        THE FINISHED CAN, antenna on, standing upright on a glass so that the legs hang free, folded and held shut until the servo has locked them.
                       Then hands and faces away. Two flights: in the first nothing may move, in the second all three legs have to open and click.
                       Somebody films it, and somebody types what happened: the board can't know where the legs really are.
Needs all files of the flight code on the board, next to bench.py. If main.py is running, press Thonny's Stop button first.
PAD_S is the wait on the pad: 30 for a try, 600 (ten minutes) for the real T10. In "electronics" before the lift-off of the normal flight, the others wait 12 s.
In "motion" before the knock in the first flight, with the legs pulling on their hooks all the time.
In "electronics" the heater works as on a cold day: the flight code is told to hold thermistor A at 29 C instead of 22. So A has to lie at the heater, as in test 5.
Above 30 C the flight code still switches it off by itself.
"motion" belongs to one pair of servo numbers: after any change of SERVO_OUT_DEG or SERVO_DIR it has to run again.
If recorded.csv is on the board (a flight_log.csv of an earlier flight, renamed), it is flown too.
What the flights save goes into a folder called replay, so the log of a real flight is never touched.
"""
import gc
import math
import os
import struct
import time
from array import array

from machine import Timer, mem32


def flight_code():
    """Reads the flight code in, first of all, even before bench.py: for a moment that takes nearly all of the memory. Returns what went wrong.
    Only the flight code, though: the long run (test 10) and the counter of test 1b are called main.py too, and would start at once"""
    gc.collect()
    try:
        with open("/main.py") as f:
            if not any(line.startswith("class Flight:") for line in f):
                return "main.py on the board isn't the flight code"
        import main
        return ""
    except Exception as e:
        return repr(e)


trouble = flight_code()
import bench as b

MODE = "electronics"
PAD_S = 30
FLIGHTS = b.FLIGHTS
KNOWN = {"main.py": "e2f197aac88229a7", "parts.py": "21e8f85c6af05113", "sensors.py": "06e210b33e74f272", "settings.py": "285a9fe8cea2c834", "sx1278.py": "68f980d14c888169"}                  # written by stamp.py from ../manifest.txt: which files belong to the known flight code

# The rule for letting the legs go. Never less than CLEAR_S after the top. Above RELEASE_M never before TIMER_S after the top. And not much later than it could
CLEAR_S, RELEASE_M, TIMER_S, LATE_S = 3.0, 150.0, 15.0, 1.7
DOUBT_S = 0.3               # the flight code looks five times a second, so it knows the top itself only this well
GAP_S = 1.0                 # the rules ask for a packet every second
AIR = ("normal", "pressure sensor dead", "accelerometer dead", "low flight", "high flight", "power cut in the air", "power cut just before the launch", "two power cuts in the air", "recorded")
# When the power goes away, in seconds after lift-off. It is back a second later. None: right after the flight code has written down the restart before.
# An earlier version of the flight code went wrong there, and also if the rocket went off just as it began to lock the legs again after a restart
CUTS = {"power cut in the air": (12.0,), "power cut just before the launch": (-3.1,), "two power cuts in the air": (12.0, None)}
G = 9.81


class Done(BaseException):
    """Ends a flight from inside the flight code"""


class Cut(BaseException):
    """The power goes away"""


class Flight:
    """What the two sensors feel. s is seconds after lift-off. Up with a push of so many g for so long, then weightless to the top and down at 11.5 m/s:
    the flight in the design review"""
    DOWN = 11.5

    def __init__(self, name, pad_s=12):
        self.name, self.air, self.pad_s, self.start, self.landed, self.cuts = name, name in AIR, pad_s, time.ticks_ms(), False, list(CUTS.get(name, ()))
        push, burn = {"low flight": (9.0, 0.66), "high flight": (13.0, 0.75)}.get(name, (12.0, 0.7))
        v = (push - 1) * G * burn
        self.push, self.burn, self.v, self.h0 = push, burn, v, v * burn / 2
        self.top_s, self.top = burn + v / G, v * burn / 2 + v * v / 2 / G
        self.land_s = self.top_s + self.top / self.DOWN
        self.end = self.land_s + 15 if self.air else 45
        if name == "high flight":               # only the way to the release matters
            self.end = self.top_s + 22

    def s(self):
        return time.ticks_diff(time.ticks_ms(), self.start) / 1000 - self.pad_s

    def height(self, s):
        if not self.air:
            return self.drift(s)
        if s < 0:
            return 0
        if s < self.burn:
            return self.v / self.burn * s * s / 2
        if s < self.top_s:
            return self.h0 + self.v * (s - self.burn) - G * (s - self.burn) ** 2 / 2
        return max(0, self.top - self.DOWN * (s - self.top_s))

    def drift(self, s):
        """The can stands on the ground, but its pressure sensor sees something else. In metres it seems to be up"""
        if self.name == "pressure jump on the pad":
            return -38 * min(1, max(0, s) / 4)                                  # 450 Pa more within 4 s
        if self.name == "shaken while the pressure drifts":
            return 67 * max(0, min(1, s / 2, (9 - s) / 5))                      # 800 Pa less, then back at 13 m/s: looks like a small flight
        if self.name == "pressure drifts with dead accelerometer":
            return 187 * max(0, min(1, s / 4, (21 - s) / 16))                   # 2200 Pa less, then back at 11.7 m/s: looks like a big one
        if self.name == "old record and pressure drift":
            return max(0, 48 - 8 * (s + self.pad_s))                            # sinks at 8 m/s in the first 6 s after switch-on
        return 0

    def force(self, s):
        """in g"""
        if not self.air:
            if self.name in ("knock on the pad", "knock with dead pressure sensor"):
                return 5 if 0 <= s < 0.3 else 1
            if self.name in ("shaken while the pressure drifts", "shaken and dropped with dead pressure sensor"):
                return 5 if 0 <= s < 0.35 else 0.2 if "dropped" in self.name and s < 1.65 and s >= 0.35 else 1
            return 1
        if s < 0:
            return 1
        if s < self.burn:
            return self.push
        if s < self.top_s:
            return 0.1
        if 0.6 < s - self.top_s < 0.85:
            return 20                                                           # the parachute opens
        return 1 if s > self.land_s else 1 + 0.15 * math.sin(5 * s)             # it swings under the parachute


class Recorded(Flight):
    """The same from the log of an earlier flight: height and force as they were written down, from the launch to just after the landing"""

    def __init__(self, path, pad_s=12):
        super().__init__("recorded", pad_s)
        t0 = top_t = down = None
        top = -1.0
        for t, h, g in self.rows(path):
            if t0 is None:
                if g < 3:
                    continue
                t0 = t
            if h > top:
                top, top_t, down = h, t, None
            elif down is None and h < 3:
                down = t
            last = t
        if t0 is None or top < 50:
            raise b.Stop("there is no flight in recorded.csv")
        down = down or last
        self.t0, self.top, self.top_s, self.land_s = t0, top, top_t - t0, down - t0
        self.end = self.land_s + 15
        self.t, self.h, self.g, self.i = array("f"), array("f"), array("f"), 0
        for t, h, g in self.rows(path):
            if t0 - 1 <= t <= down + 5 and len(self.t) < 1500:
                self.t.append(t - t0)
                self.h.append(h)
                self.g.append(g)

    @staticmethod
    def rows(path):
        """(seconds, m, g) of every line that has all three"""
        want = [2, 13, 15]
        with open(path) as f:
            for line in f:
                p = line.strip().split(",")
                if p[0] == "pkt_num":
                    want = [p.index(n) for n in ("mission_time_ms", "rel_alt_m", "accel_g")]
                    continue
                try:
                    yield int(p[want[0]]) / 1000, float(p[want[1]]), float(p[want[2]])
                except (ValueError, IndexError):
                    pass

    def at(self, s):
        """the line of the log that belongs to this moment"""
        while self.i < len(self.t) - 2 and self.t[self.i + 1] <= s:
            self.i += 1
        while self.i > 0 and self.t[self.i] > s:
            self.i -= 1
        return self.i

    def height(self, s):
        i = self.at(s)
        k = min(1.0, max(0.0, (s - self.t[i]) / max(0.001, self.t[i + 1] - self.t[i])))
        return 0.0 if s > self.land_s else max(0.0, self.h[i] + (self.h[i + 1] - self.h[i]) * k)

    def force(self, s):
        return self.g[self.at(s)] if 0 <= s < self.land_s else 1


def release_fault(f, s):
    """What is wrong with letting the legs go s seconds after lift-off? "" if nothing"""
    after, h = s - f.top_s, f.height(s)
    if after < CLEAR_S - 0.01:
        return "too early: %.1f s after the top, %.0f m up" % (after, h)
    if h > RELEASE_M and after < TIMER_S - DOUBT_S:
        return "too early: still %.0f m up and only %.1f s after the top" % (h, after)
    if s >= f.land_s:
        return "too late: on the ground"
    below = next(x / 10 for x in range(0, 2000) if f.height(f.top_s + x / 10) <= RELEASE_M)
    if after > max(CLEAR_S, min(TIMER_S, below)) + LATE_S:
        return "too late: %.1f s after the top, %.0f m up" % (after, h)
    return ""


def longest_gap(f, starts, end, begin=0.0):
    """The longest time without a packet between lift-off and landing, and when it began. The stretches before the first and after the last one count too"""
    marks = [begin] + [s for s in starts if begin <= s <= end] + [end]
    return max((z - a, a) for a, z in zip(marks, marks[1:]))


def the_judge(t):
    """The rule itself, tried just before, at and after each of its limits"""
    low, mid, high = Flight("low flight"), Flight("normal"), Flight("high flight")
    at150 = mid.top_s + (mid.top - 150) / mid.DOWN
    tries = ((low, low.top_s + 2.9, False), (low, low.top_s + 3.0, True), (low, low.top_s + 3.1, True),
             (mid, 12.0, False), (mid, at150 - 0.1, False), (mid, at150 + 0.1, True),
             (high, high.top_s + 14.6, False), (high, high.top_s + 15.0, True), (high, high.top_s + 15.1, True), (high, high.top_s + 17.0, False),
             (mid, mid.land_s + 0.1, False))
    wrong = [k for k, (f, s, fine) in enumerate(tries) if (release_fault(f, s) == "") != fine]
    even = [k * 0.8 for k in range(45)]
    gaps = ((even, True), ([x * 1.1 / 0.8 for x in even], False), (even[2:], False), (even[:-3], False), (even[:20] + even[22:], False), ([k * 1.0 for k in range(37)], True))
    wrong += [100 + k for k, (q, fine) in enumerate(gaps) if (longest_gap(mid, q, mid.land_s)[0] <= GAP_S + 0.001) != fine]
    t.check("the judge tells right from wrong", not wrong, "%d of %d made-up cases" % (len(tries) + len(gaps) - len(wrong), len(tries) + len(gaps)), "cases %s" % wrong)


class NoDog:
    """The watchdog can't be switched off again once it runs, so these flights go without it"""

    def __init__(self, *a, **k):
        pass

    def feed(self):
        pass


def fly(f):
    """Runs the flight code through one flight. Returns (packets as [start, got out], servo moves as (when, angle), s of each power cut,
    how many looks there were, how often the heater was on, and how often heater and servo at the same time)"""
    import main
    from parts import FlightLog, LegServo
    from sensors import ADXL375_SPI, BMP280_SPI
    from sx1278 import SX1278
    main.WDT = NoDog
    packets, servo, undo, cuts, seen = [], [], [], [], [0, 0, 0]
    no_height, no_force = f.name in ("pressure sensor dead", "knock with dead pressure sensor", "shaken and dropped with dead pressure sensor"), f.name in ("accelerometer dead", "pressure drifts with dead accelerometer")

    def clock():
        s = f.s()
        if s > f.end:
            raise Done
        if f.cuts and f.cuts[0] is not None and s > f.cuts[0]:
            f.cuts.pop(0)
            raise Cut
        return s

    def swap(chip, name, make):
        """Puts something of ours in front of one function of the flight code. It still calls the real one"""
        real = getattr(chip, name)
        undo.append((chip, name, real))
        setattr(chip, name, make(real))

    def height(real):
        def read(self):
            s = clock()
            if no_height:
                raise OSError("pretend: no answer")
            c, hpa, _ = real(self)
            hpa *= (1 - f.height(s) / 44330) ** 5.2559
            return c, hpa, 44330 * (1 - (hpa / self.sea_level_hpa) ** 0.1903)
        return read

    def pull(real):
        def read_steady_g(self, *a):
            s = clock()
            if no_force:
                raise OSError("pretend: no answer")
            return max(0.0, real(self, *a) - 1 + f.force(s))
        return read_steady_g

    def batch(real):
        """on the pad and during the launch the flight code fetches every reading since the last time, 10 ms apart"""
        def read_batch(self):
            s = clock()
            if no_force:
                raise OSError("pretend: no answer")
            q = real(self)
            return [max(0.0, g - 1 + f.force(s - 0.01 * (len(q) - 1 - i))) for i, g in enumerate(q)]
        return read_batch

    def shock(real):
        def shock_raw(self):
            if no_force:
                raise OSError("pretend: no answer")
            k = real(self)
            if f.air and not f.landed and f.s() > f.land_s:
                f.landed = True
                return bytearray(b"".join(struct.pack("<hhh", 0, 0, -4080 if 8 <= i < 16 else -20) for i in range(32)))
            return k
        return shock_raw

    def start(real):
        def start_packet(self, data):
            if f.s() > -10:                     # the ones before don't matter, and after ten minutes on the pad there would be no memory left for the list
                packets.append([f.s(), False])
            return real(self, data)
        return start_packet

    def done(real):
        def tx_done(self):
            ok = real(self)
            if ok and packets:
                packets[-1][1] = True
            return ok
        return tx_done

    def note(real):
        def write(self, *lines, **k):
            out = real(self, *lines, **k)
            if f.cuts and f.cuts[0] is None and any(x.startswith("RESTART") for x in lines):
                f.cuts[0] = f.s()
            return out
        return write

    def lock(real):
        def to(self, *a):
            if f.name == "power cut just before the launch" and cuts and f.s() < 0:
                f.start = time.ticks_add(time.ticks_ms(), 50 - int(f.pad_s * 1000))         # and off it goes, 50 ms from now
            return real(self, *a)
        return to

    def look(_):
        """Forty times a second: is the servo's power on, what angle does its signal ask for, and is the heater on? Read from the chip itself"""
        hot = mem32[0x4005005C] & 0xFFFF and mem32[0x40014044] & 31 == 4          # the heater's share of the time, while its pin belongs to the PWM
        seen[0] += 1
        seen[1] += hot > 0
        if mem32[0xD0000010] >> b.SERVO_POWER & 1:
            seen[2] += hot > 0
            wide = (mem32[0x40050070] & 0xFFFF) / ((mem32[0x40050074] & 0xFFFF) + 1) * 20000
            a = round((wide - 500) / 2000 * 180) if wide > 300 else None
            if a is not None and (not servo or abs(servo[-1][1] - a) > 3):
                servo.append((f.s(), a))

    if MODE == "electronics":
        undo.append((main, "HeaterPID", main.HeaterPID))
        main.HeaterPID = lambda **k: undo[0][2](setpoint_c=29.0)
    timer = Timer(period=25, mode=Timer.PERIODIC, callback=look)
    try:
        for chip, name, make in ((BMP280_SPI, "read", height), (ADXL375_SPI, "read_steady_g", pull), (ADXL375_SPI, "read_batch", batch), (ADXL375_SPI, "shock_raw", shock),
                                 (SX1278, "start_packet", start), (SX1278, "tx_done", done), (FlightLog, "write", note), (LegServo, "to", lock)):
            if hasattr(chip, name):
                swap(chip, name, make)
        while True:
            try:
                main.main()
            except Cut:                             # power away for a second, then the program starts from nothing. Only what is in the memory chip is left
                cuts.append(f.s())
                b.safe()
                gc.collect()
                time.sleep(1)
                f.landed = False
    except Done:
        pass
    finally:
        for chip, name, real in undo:
            setattr(chip, name, real)
        timer.deinit()
        b.safe()
        gc.collect()
    return packets[:-1], servo, cuts, seen


def empty_folder():
    if "replay" not in os.listdir("/"):
        os.mkdir("/replay")
    os.chdir("/replay")
    for n in os.listdir():
        os.remove(n)


def judge(t, f, packets, servo, cuts, seen):
    import settings
    lock, release = settings.SERVO_LOCK_DEG, settings.SERVO_RELEASE_DEG
    free = lambda a: abs(a - release) < abs(a - lock) - 20            # nearer to RELEASE: the hooks let go there
    opened = [(s, a) for s, a in servo if free(a)]
    t.note("servo: " + (", ".join("%.1f s %d deg" % q for q in servo[:9]) or "never moved"))
    if seen[1]:
        t.check("heater and servo never on together", not seen[2], "the heater was on for %d %% of the time" % (100 * seen[1] / seen[0]) if not seen[2] else "together in %d of %d looks" % (seen[2], seen[0]), "never fly this version")
    elif MODE == "electronics":
        t.note("the heater was never on: HEATER_OHMS isn't typed in, the battery is low, or thermistor A is at 29 C already")
    if not f.air:
        t.check("legs stay shut", not opened, "" if not opened else "OPENED at %.1f s" % opened[0][0], "never fly this version")
        return
    s = opened[0][0] if opened else None
    fault = "never" if s is None else release_fault(f, s)
    t.check("legs open at the right moment", not fault, fault or "%.1f s after the top, %.0f m up" % (s - f.top_s, f.height(s)), "never fly this version")
    shut = [q for q, a in servo if 0 < q < f.land_s and not free(a)]
    t.check("never locked in the air", not shut, "" if not shut else "LOCKED at %.1f s" % shut[0], "never fly this version")
    end = min(f.land_s, f.end - 0.5)
    starts = [p[0] for p in packets]
    if not cuts:
        gap, begins = longest_gap(f, starts, end)
        t.inside("longest gap between packets", gap, 0.5, GAP_S, "s", "the rules ask for one every second from lift-off to landing. This gap begins %s" % ("at lift-off" if not begins else "%.1f s after lift-off" % begins))
    else:
        again = [p for p in starts if p > cuts[-1]]
        t.inside("without packets round the power cut", min(again or [99]) - max([p for p in starts if p <= cuts[0]] or [-99]), 1, 6 + 2 * (len(cuts) - 1), "s")
        t.inside("longest gap after that", longest_gap(f, again, end, max(0.0, min(again or [0.0])))[0], 0.5, GAP_S, "s")        # on the pad they are 2 s apart
    t.check("every packet got out", packets and all(p[1] for p in packets if all(abs(p[0] - c) > 1 for c in cuts)), "%d of %d" % (sum(p[1] for p in packets), len(packets)), "radio or its 3.3 V")
    n, knocks, states, last, hole = 0, 0, [], None, 0
    try:
        with open("/replay/flight_log.csv") as log:
            for line in log:
                p = line.split(",")
                if p[0] == "SHOCK":
                    knocks += 1
                elif p[0].isdigit():
                    n += 1
                    if not states or states[-1] != p[1]:
                        states.append(p[1])
                    if p[1] in ("BOOST", "DESCENT"):
                        ms = int(p[2])
                        hole = max(hole, ms - last) if last is not None and ms > last else hole
                        last = ms
    except OSError:
        pass
    whole = f.end > f.land_s
    t.check("log", n > 4 * min(f.land_s, f.end) * (0.6 if cuts else 1) and ("LANDED" in states or not whole), "%d lines, %s" % (n, " > ".join(states)), "it should go through BOOST and DESCENT to LANDED")
    if not cuts:
        t.inside("longest gap in the log", hole / 1000, 0.1, 1.0, "s", "the memory chip is slow")
    if whole and "accelerometer" not in f.name:
        t.check("the landing knock is in the log", knocks > 0)


def one(name, f, questions=None):
    """One flight, one result line of its own"""
    t = b.Test(name, "")
    def flight(t):
        if not b.known_build(t, KNOWN):
            raise b.Stop("this isn't the known flight code")
        import main, parts, sensors, sx1278                  # from the board's top folder, before the flight moves into its own
        gc.collect()
        t.note("%d KB of working memory free beside the flight code" % (gc.mem_free() // 1024))
        empty_folder()
        if f.name == "old record and pressure drift":
            old_record()
        f.start = time.ticks_ms()
        judge(t, f, *fly(f))
        if questions:
            questions(t)
    try:
        ok = b.run(t, (flight,))
    finally:
        os.chdir("/")
    return ok, t.stopped


def old_record():
    """As if the can had let its legs go in an earlier flight, 50 m further down, and nobody had cleared that"""
    import parts
    p, a = b.Pressure(), b.Accel()
    p.start()
    a.start(0x0B)
    x, y, z = a.mean(60)[0]                   # the sensor's own error, as the flight code would have written it down. With a wrong one the can would seem to float
    parts.write_record("R", p.get()[1] + 600.0, (x, y, z + 1.0))


def right_code(t):
    if not b.known_build(t, KNOWN):
        raise b.Stop("this isn't the known flight code")
    if trouble:
        t.check("the flight code loads", False, trouble, "look at the numbers in part 1 of settings.py")
        raise b.Stop("it wouldn't start")


def electronics():
    first = b.Test("9_flight", "the real flight code flies on the table")
    def ready(t):
        right_code(t)
        the_judge(t)
        n = (PAD_S + 55 + 60 * (len(FLIGHTS) - 1)) // 60 + 1
        if b.ask("Legs tied or arm off, antenna on, thermistor A at the heater? The flights take %d minutes. Then don't touch the board" % n, 60) is None:
            t.check("legs tied or arm off", None)
            raise b.Stop("nobody answered")
        t.check("legs tied or arm off", True)
    flights = [(n, None) for n in FLIGHTS] + ([("recorded", "/recorded.csv")] if "recorded.csv" in os.listdir("/") else [])
    def all_of_them(t):
        if t.failed or t.skipped:
            raise b.Stop("not ready")
        for n, path in flights:
            ok, stopped = one("9 " + n, Recorded(path) if path else Flight(n, PAD_S if n == "normal" else 12))
            t.check(n, ok, "" if ok else "see above")
            if stopped:
                raise KeyboardInterrupt
    b.run(first, (ready, all_of_them))


def motion():
    def ready(t):
        right_code(t)
        a = b.ask("Is the can standing upright on a glass, legs folded, somebody holding them shut, antenna on, a phone filming? y or n", 180)
        t.check("ready", True if a and a.startswith("y") else None)
        if not a or not a.startswith("y"):
            raise b.Stop("not ready")
        print("\n       In a few seconds the servo locks the legs. Then let go and step back.")
    def stayed(t):
        a = b.ask("Did all three legs stay shut the whole time? y or n", 120)
        t.check("nothing moved", None if a is None else a.startswith("y"), a or "nobody looked", "never fly like this")
    def opened(t):
        a = b.number("How many legs opened AND clicked into place? 0 to 3", 180)
        t.check("legs open and locked", None if a is None else a == 3, "nobody looked" if a is None else "%d of 3" % a, "never fly like this")
        a = b.ask("Did any leg move BEFORE the servo turned? y or n", 120)
        t.check("no leg moved before that", None if a is None else a.startswith("n"), a or "nobody looked", "never fly like this")
        t.note("write down the time on the film at which each leg clicked, and keep the film")
    if not b.run(b.Test("9 motion ready", "the finished can, with its legs"), (ready,)):
        return
    ok, stopped = one("9 motion shut", Flight("knock on the pad", max(20, PAD_S)), stayed)
    if ok and not stopped:
        one("9 motion open", Flight("normal", 20), opened)


motion() if MODE == "motion" else electronics()
