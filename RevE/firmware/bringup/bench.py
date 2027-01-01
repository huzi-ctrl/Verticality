"""
Tools for the CanSat's bench tests. Save this one file ON THE BOARD (Thonny: File > Save copy > Raspberry Pi Pico, call it bench.py).
The tests (test_1_processor.py and so on) stay on the PC: open one and press the green Run button.

Every test prints PASS or FAIL for each thing it checks and ends with a RESULT line, which also goes into results.csv on the board.
PART instead of PASS means that nothing failed, but something wasn't tried or somebody stopped it. It doesn't count: run it again.
The chips have their own small drivers here. So a mistake in the flight code can't hide in these tests, nor the other way round.
What a function does stands in comments, not in docstrings as in the other files: tests 9 and 9b have to fit into the memory next to the flight code,
and MicroPython keeps every docstring there while it reads a file in.

Two ways of keeping data:
  Interval   one line every few seconds, for hours. Each line has the average, the lowest and the highest since the line before,
             so a short dip between two lines isn't lost. Saved at once.
  Intense    every single reading, as fast as the board can take them. Kept in memory first, because saving would slow it down.
"""
import gc
import hashlib
import math
import os
import select
import struct
import sys
import time
from array import array

import micropython
from machine import ADC, I2C, PWM, SPI, Pin, unique_id

# GPIO numbers, checked against the board file
HEATER, SERVO_POWER, SERVO_SIGNAL, LED = 8, 9, 10, 25
PRESSURE_CS, SENSOR_MISO, ACCEL_CS, SENSOR_CLK, SENSOR_MOSI, ACCEL_INT = 11, 12, 13, 14, 15, 22
RADIO_MISO, RADIO_CS, RADIO_CLK, RADIO_MOSI, RADIO_RESET, RADIO_DIO0 = 16, 17, 18, 19, 20, 21
KEEP_FREE_KB = 200          # logs stop before the memory is fuller than this, so the flight log always has room
RESULTS = "/results.csv"    # with the slash: test 9 works in a folder of its own, and its results have to end up here all the same


# ---------------------------------------------------------------- results
class Test:
    # Collects the checks of one test.

    def __init__(self, name, title):
        self.name, self.passed, self.failed, self.skipped, self.stopped, self.build = name, 0, [], 0, False, ""
        safe()
        gc.collect()
        print("\n==== %s  %s" % (name, title))
        print("     battery %.2f V, chip %.0f C, %d KB free" % (battery(), chip_temp(), free_kb()))
        keep(name, BEGUN)

    def check(self, what, ok, found="", hint=""):
        # ok can be True, False, or None for 'not tested'.
        word = "PASS" if ok else "skip" if ok is None else "FAIL"
        print(" %s  %-34s %s" % (word, what, found))
        if ok:
            self.passed += 1
        elif ok is None:
            self.skipped += 1
        else:
            self.failed.append(what)
            if hint:
                print("       -> " + hint)
        return ok

    def inside(self, what, value, low, high, unit="", hint="", digits=2):
        # PASS if low <= value <= high. value None means there was no reading.
        if value is None:
            return self.check(what, False, "no reading", hint)
        n = "%%.%df" % digits
        return self.check(what, low <= value <= high, (n + " %s   (" + n + " to " + n + ")") % (value, unit, low, high), hint)

    def note(self, text):
        print("       " + text)

    def end(self):
        # Writes the result. True only if everything was done and everything passed: PART is not enough
        safe()
        line = "%d passed, %d failed, %d not tested" % (self.passed, len(self.failed), self.skipped)
        word = "FAIL" if self.failed else "PASS" if self.passed and not self.skipped else "PART"
        print("RESULT %s %s: %s%s" % (self.name, word, line, "  | " + "; ".join(self.failed) if self.failed else ""))
        keep(self.name, word, self.build, line + " " + " / ".join(self.failed))
        return word == "PASS"


class Stop(Exception):
    # A step raises this when the steps after it would make no sense
    pass


BEGUN, CUT_OFF = "begun", "cut off"


def board_id():
    # The last six digits of the number that the memory chip was born with. So results that were copied over from another board don't count here
    return "".join("%02x" % c for c in unique_id()[-3:])


def keep(name, word, made="", text=""):
    # One more line for results.csv: when, test, result, made with, board, what. The last field, "end", shows that the line is whole.
    # Every test writes one when it begins and one when it is through. So if the power fails in between, no older PASS is left standing
    torn = False
    try:
        with open(RESULTS, "rb") as f:
            n = f.seek(0, 2)
            if n:
                f.seek(n - 1)
                torn = f.read(1) != b"\n"
    except OSError:
        pass                                    # the first line of all
    try:
        with open(RESULTS, "a") as f:
            f.write((" %s\n" % CUT_OFF if torn else "") + ",".join((stamp(), name, word, made, board_id(), text.replace(",", " "), "end")) + "\n")
    except OSError as e:
        print("       RESULTS.CSV CAN'T BE WRITTEN (%s). This run won't count: delete old test logs, then run it again" % e)


def history():
    # Every line that this board has written into results.csv, one after the other: (when, test, result, made with). One that isn't whole says "cut off".
    # Never all of them at once: after a whole season of tests they wouldn't fit into the memory
    me = board_id()
    try:
        with open(RESULTS) as f:
            for line in f:
                p = line.strip().split(",")
                if len(p) == 7 and p[6] == "end" and line.endswith("\n"):
                    if p[4] == me:
                        yield p[0], p[1], p[2], p[3]
                elif p != [""]:
                    yield p[0], p[1] if len(p) > 2 else "", CUT_OFF, ""
    except OSError:
        pass                                    # no test has been done yet


def last_results():
    # {test: (result, made with, when)} of the last run of every test
    return {name: (word, made, when) for when, name, word, made in history()}


def servo_tests():
    # How often test 7 has been started so far
    return sum(name == "7_servo" and word == BEGUN for _, name, word, _ in history())


def run(test, steps):
    # Runs the steps one after the other. Whatever happens, heater and servo are off afterwards. True only if every step was done and passed.
    k = 0
    try:
        for k, step in enumerate(steps):
            before = test.passed + test.skipped + len(test.failed)
            try:
                step(test)
                if test.passed + test.skipped + len(test.failed) == before:
                    test.check(step.__name__.replace("_", " "), None, "nothing was checked")
            except Stop as e:
                print("       the other steps are left out: " + str(e))
                test.skipped += len(steps) - k
                break
            except Exception as e:              # a broken part must not stop the tests that come after it
                test.check(step.__name__.replace("_", " "), False, repr(e), "this step stopped before its end")
    except KeyboardInterrupt:
        print("stopped by hand")
        test.stopped = True
        test.skipped += len(steps) - k
    finally:
        safe()
    return test.end()


def ask(text, seconds=60):
    # Shows text and waits for Enter. After `seconds` without an answer it goes on and returns None.
    print("\n>>>  %s   then press Enter (waits %d s)" % (text, seconds))
    p = select.poll()
    p.register(sys.stdin, select.POLLIN)
    t0, typed = time.ticks_ms(), ""
    while time.ticks_diff(time.ticks_ms(), t0) < seconds * 1000:
        if p.poll(50):
            c = sys.stdin.read(1)
            if c in "\r\n":
                return typed.strip().lower()
            typed += c
    print("     nobody answered, going on")
    return None


def number(text, seconds=60):
    # The same for a number. None if nobody typed one
    a = ask(text, seconds)
    try:
        return float((a or "").replace(",", "."))
    except ValueError:
        return None


# The six named flights of test 9, then the harder ones. Each has its own line in results.csv, and launch day wants a PASS for every one of them
FLIGHTS = ("normal", "pressure sensor dead", "accelerometer dead", "knock on the pad", "pressure jump on the pad", "knock with dead pressure sensor",
           "low flight", "high flight", "power cut in the air", "shaken while the pressure drifts", "pressure drifts with dead accelerometer",
           "shaken and dropped with dead pressure sensor", "old record and pressure drift",
           "power cut just before the launch", "two power cuts in the air")
# These lines of settings.py are different for every can, so they don't count for its checksum
PERSONAL = ("LORA_CHANNEL =", "SERVO_OUT_DEG =", "SERVO_DIR =", "HEATER_OHMS =", "BATTERY_SCALE =", "NTC_A_LAG_C =", "AIR_WARM_C =")


# What a result depends on besides the flight code: lines of settings.py that are this can's own. With another number there the old PASS doesn't count
DEPENDS = {"9 motion shut": ("SERVO_OUT_DEG", "SERVO_DIR"), "9 motion open": ("SERVO_OUT_DEG", "SERVO_DIR"), "9b_heater": ("BATTERY_SCALE",)}

_sums = {}


def checksum(name):
    # The first 16 hex digits of a file's SHA-256, without carriage returns. As in RevE/firmware/manifest.txt. None if the file isn't there
    if name in _sums:
        return _sums[name]
    h, own = hashlib.sha256(), tuple(p.encode() for p in PERSONAL) if name == "settings.py" else ()
    try:
        with open("/" + name, "rb") as f:
            for line in f:
                if not (own and line.startswith(own)):
                    h.update(line.replace(b"\r", b""))
    except OSError:
        return None
    _sums[name] = "".join("%02x" % c for c in h.digest()[:8])
    return _sums[name]


def build_id(known):
    # One short number for the whole set of flight files, so that a test result can be tied to the version it was made with
    h = hashlib.sha256()
    for name in sorted(known):
        h.update((name + (checksum(name) or "missing")).encode())
    return "".join("%02x" % c for c in h.digest()[:4])


def made_with(name, known):
    # What a test was made with: the version of the flight code, and the can's own numbers that this test depends on
    return " ".join([build_id(known)] + [n + "=%s" % setting(n) for n in DEPENDS.get(name, ())])


def known_build(t, known):
    # Are exactly these flight files on the board? known: {name: checksum}
    if not known:
        t.check("the known flight code is on the board", None, "this test has no list of checksums", "run stamp.py on the PC")
        return False
    bad = [n for n in sorted(known) if checksum(n) != known[n]]
    t.build = made_with(t.name, known)
    t.check("the known flight code is on the board", not bad, "build " + t.build if not bad else "not the known version: " + " ".join(bad), "copy these files from RevE/firmware to the board again")
    return not bad


def setting(name):
    # The number behind one line of settings.py, as text. None if it isn't there exactly once or isn't a plain number
    found = []
    try:
        with open("/settings.py") as f:
            for line in f:
                if line.startswith(name + " ="):
                    found.append(line.split("#")[0].split("=", 1)[1].strip())
    except OSError:
        return None
    try:
        return float(found[0]) if len(found) == 1 else None
    except ValueError:
        return None


def stamp():
    # Date and time if a PC has set the clock, otherwise the time since switch-on.
    t = time.localtime()
    return "%04d-%02d-%02d %02d:%02d" % t[:5] if t[0] > 2024 else "%d s after switch-on" % (time.ticks_ms() // 1000)


def free_kb():
    s = os.statvfs("/")
    return s[0] * s[3] // 1024


def write_down(name, number):
    # Keeps one measured number on the board, with the date
    with open("/" + name, "w") as f:
        f.write("%s,%s" % (number, stamp()))


def written_down(name):
    # (number, when), or (None, "never")
    try:
        with open("/" + name) as f:
            p = f.read().strip().split(",")
        return float(p[0]), p[1]
    except (OSError, ValueError, IndexError):
        return None, "never"


def lines_of(name):
    # The lines of a table on the board, without its head and without a last line that was cut off
    try:
        with open("/" + name) as f:
            return [line.strip() for line in f if line.endswith("\n")][1:]
    except OSError:
        return []


def switch_looks():
    # The good lines of switch.csv, which test 5b writes: [(mV lost at the switch, ohms of the load, switch-ons before it, servo tests before it)]
    good = [p for p in (line.split(",") for line in lines_of("switch.csv")) if len(p) == 8 and p[7] == "good"]
    return [(float(p[3]), float(p[4]), int(p[5]), int(p[6])) for p in good]


# ---------------------------------------------------------------- the board itself
def servo_off():
    # Q2 off, and the signal pin let go. Driven low, that pin would carry up to 8 mA for the servo, which then never is quite off.
    Pin(SERVO_POWER, Pin.OUT, value=0)
    Pin(SERVO_SIGNAL, Pin.IN, None)


def servo_go(angle, power=True):
    # 0 to 180 degrees, same pulses as the flight code. PWM has to be made new each time, because servo_off took the pin away from it.
    # power=False: only the signal. Somebody else switches the power on
    p = PWM(Pin(SERVO_SIGNAL))
    p.freq(50)
    p.duty_ns(int(500 + angle / 180 * 2000) * 1000)
    if power:
        Pin(SERVO_POWER, Pin.OUT, value=1)


HEATER_OFF_ON, HEATER_OFF_UNKNOWN = (3.52, 3.62), 3.61      # HEATER_OFF_V and HEATER_ON_V in settings.py: with BATTERY_SCALE, and without it
OHMS_LOW, OHMS_HIGH = 28.0, 31.0         # two 15 ohm resistors in a row. The same as HEATER_OHMS_MIN and HEATER_OHMS_MAX in settings.py, which count if it is on the board
_two = None


def heater_range():
    try:
        with open("/settings.py") as f:
            for line in f:
                if line.startswith("HEATER_OHMS_MIN, HEATER_OHMS_MAX ="):
                    low, high = line.split("#")[0].split("=")[1].split(",")
                    return float(low), float(high)
    except (OSError, ValueError):
        pass
    return OHMS_LOW, OHMS_HIGH


def measured_ohms():
    # (ohms, when) as test 5 has written it down, or (None, "never")
    return written_down("heater_ohms.txt")


def forget_ohms():
    # After any soldering on the heater the old measurement says nothing any more
    global _two
    _two = False
    try:
        os.remove("/heater_ohms.txt")
    except OSError:
        pass


def two_resistors(ohms=None):
    # True if the meter showed the resistance of two resistors in a row across R8. Test 5 asks for the number and keeps it in heater_ohms.txt.
    # Without it no test heats: one resistor instead of two makes the plastic next to it soft, and no program can notice that.
    global _two
    if ohms is not None:
        write_down("heater_ohms.txt", "%.1f" % ohms)
        _two = None
    if _two is None:
        v, (low, high) = measured_ohms()[0], heater_range()
        _two = v is not None and low <= v <= high
    return _two


def heater_as_measured(t):
    # Asks whether somebody has worked on the heater since it was measured. If so, the old number is thrown away
    v, when = measured_ohms()
    if v is None:
        t.check("heater", None, "left out: never measured. Test 5 comes first")
        return False
    a = ask("The heater was measured %s: %.1f ohms. Has anybody changed or soldered anything on the heater, its wires or R8 since then? y or n" % (when, v), 60)
    if a and a.startswith("y"):
        forget_ohms()
        t.check("heater unchanged since it was measured", False, "the old number is deleted", "run test 5 again")
        return False
    return t.check("heater unchanged since it was measured", True if a and a.startswith("n") else None, "%.1f ohms, %s" % (v, when) if a else "nobody answered")


def heater(percent):
    if percent <= 0 or not two_resistors():
        Pin(HEATER, Pin.OUT, value=0)
        return
    p = PWM(Pin(HEATER))
    p.freq(1000)
    p.duty_u16(int(min(percent, 100) * 655.35))


def safe():
    # Heater off, servo off, no chip selected. The pressure chip is called once, because that is what switches it to SPI for good.
    heater(0)
    servo_off()
    for n in (ACCEL_CS, RADIO_CS, PRESSURE_CS):
        Pin(n, Pin.OUT, value=1)
    Pin(PRESSURE_CS).value(0)
    Pin(PRESSURE_CS).value(1)


_scale = None


def scale():
    # Your meter divided by the board, as test 1 has worked it out. 1 if it hasn't
    global _scale
    if _scale is None:
        _scale = written_down("battery_scale.txt")[0] or 1.0
    return _scale


def battery(n=64, raw=False):
    # Volts on the switched side of the battery, corrected with the scale that test 1 has worked out from your meter.
    # It can't read lower than about 3.4 V: below that the 3.3 V it is compared with sags too.
    a = ADC(Pin(26))
    return sum(a.read_u16() for _ in range(n)) / n / 65535 * 3.3 * 2 * (1.0 if raw else scale())


def keep_scale(k):
    # Meter divided by board. The same number belongs into settings.py: BATTERY_SCALE
    global _scale
    write_down("battery_scale.txt", "%.3f" % k)
    _scale = None


def chip_temp():
    a = ADC(4)
    return 27 - (sum(a.read_u16() for _ in range(32)) / 32 / 65535 * 3.3 - 0.706) / 0.001721


def thermistor(channel, beta=3950):
    # Degrees C of thermistor A (channel 1) or B (channel 2), None if it isn't connected or shorted.
    a = ADC(Pin(26 + channel))
    raw = sum(a.read_u16() for _ in range(32)) / 32
    if not 4000 < raw < 62500:
        return None
    return 1 / (1 / 298.15 + math.log(raw / (65535 - raw)) / beta) - 273.15


# ---------------------------------------------------------------- the board as its own oscilloscope
# The chip can watch its own supply. Its temperature sensor gives a steady 0.7 V, so if the reading jumps up, it isn't that voltage that rose but the
# 3.3 V it is compared with that fell. Straight at the registers one reading takes 2.4 millionths of a second.
BEFORE = 400                # so many readings before something is switched


@micropython.native
def _grab(read, buf):
    for i in range(len(buf)):
        buf[i] = read()


@micropython.viper
def fast(out: ptr16, n: int, at: int, reg: int, bits: int):
    # n readings of the 3.3 V in a row. Just before number `at` a pin is switched: reg 5 is high, 6 is low. Bits 12 and 13 say whether GP8 and GP9 were high
    adc = ptr32(0x4004C000)
    sio = ptr32(0xD0000000)
    k = 0
    while k < n:
        if k == at:
            sio[reg] = bits
        adc[0] = 0x4007
        while int(adc[0]) & 0x100 == 0:
            pass
        out[k] = int(adc[1]) | ((int(sio[1]) >> 8) & 3) << 12
        k += 1


@micropython.viper
def _extreme(buf: ptr16, begin: int, end: int, wide: int, mask: int, top: int) -> int:
    # The highest (top 1) or lowest (top 0) sum of so many readings in a row. Single ones are noise
    k = begin
    s = 0
    while k < begin + wide:
        s += int(buf[k]) & mask
        k += 1
    best = s
    while k < end:
        s += (int(buf[k]) & mask) - (int(buf[k - wide]) & mask)
        if top:
            if s > best:
                best = s
        elif s < best:
            best = s
        k += 1
    return best


def watch(channel, start, n=3000):
    # Reads one ADC channel as fast as MicroPython can while start() has just switched something on. Returns the readings and how long they took in ms.
    a, buf = ADC(4) if channel == 4 else ADC(Pin(26 + channel)), array("H", bytes(2 * n))
    gc.collect()
    start()
    t0 = time.ticks_us()
    _grab(a.read_u16, buf)
    return buf, time.ticks_diff(time.ticks_us(), t0) / 1000


def _rail(act, n, wide, top):
    # (what the 3.3 V reads while all is calm, its highest or lowest reading while `act` switches something, averaged over `wide` of them).
    # act is a function, or (GPIO, 0 or 1). That pin is then switched in the middle of the readings, so not even the first millionth of a second is missing
    a = ADC(4)
    if type(act) is tuple:
        pin, level = act
        Pin(pin, Pin.OUT)
        buf = array("H", bytes(2 * (n + BEFORE)))
        gc.collect()
        fast(buf, n + BEFORE, BEFORE, 5 if level else 6, 1 << pin)
        return sum(x & 4095 for x in buf[:BEFORE]) / BEFORE, _extreme(buf, BEFORE, len(buf), wide, 4095, top) / wide
    calm = sum(a.read_u16() for _ in range(500)) / 500
    buf = watch(4, act, n)[0]
    return calm, _extreme(buf, 0, n, wide, 65535, top) / wide


def rail_dip(start, n=3000):
    # How far the 3.3 V drops for a moment when something is switched on, in mV. Eight readings are averaged against noise
    calm, high = _rail(start, n, 8, 1)
    return max(0, 3300 * (1 - calm / high))


def rail_jump(stop, n=3000):
    # The other way round: how far the 3.3 V shoots up for a moment when a load ends. Four readings averaged, 10 millionths of a second
    calm, low = _rail(stop, n, 4, 0)
    return max(0, 3300 * (calm / low - 1))


# ---------------------------------------------------------------- keeping data
def _new_file(name):
    k = 1
    while True:
        f = "%s_%d.csv" % (name, k)
        try:
            os.stat(f)
            k += 1
        except OSError:
            return f


class Interval:
    def __init__(self, name, channels, every_s):
        self.file, self.channels, self.every = _new_file(name), channels, int(every_s * 1000)
        self.t0 = self.last = time.ticks_ms()
        self.seconds = 0
        self.full = False
        self._clear()
        self._put("s,note," + ",".join("%s,%s_min,%s_max,%s_missing" % (c, c, c, c) for c in channels))
        print("       writing %s, one line %s" % (self.file, "every %g s" % every_s if every_s else "each round"))

    def _clear(self):
        self.sum, self.n = [0.0] * len(self.channels), [0] * len(self.channels)
        self.low, self.high, self.missing = [None] * len(self.channels), [None] * len(self.channels), [0] * len(self.channels)

    def _put(self, line):
        if self.full or free_kb() < KEEP_FREE_KB:
            if not self.full:
                print("       memory nearly full, this log ends here")
            self.full = True
            return
        with open(self.file, "a") as f:
            f.write(line + "\n")

    def add(self, *values):
        # One reading of every channel. None counts as missing.
        for i, v in enumerate(values):
            if v is None:
                self.missing[i] += 1
                continue
            self.sum[i] += v
            self.n[i] += 1
            self.low[i] = v if self.low[i] is None or v < self.low[i] else self.low[i]
            self.high[i] = v if self.high[i] is None or v > self.high[i] else self.high[i]

    def due(self):
        return time.ticks_diff(time.ticks_ms(), self.last) >= self.every

    def line(self, note=""):
        # Writes the line and starts the next one. Returns the averages.
        now = time.ticks_ms()
        self.seconds += time.ticks_diff(now, self.last) / 1000
        self.last = now
        mean = [s / n if n else None for s, n in zip(self.sum, self.n)]
        g = lambda v: "" if v is None else "%.1f" % v if abs(v) >= 1000 else "%.4g" % v
        self._put("%.1f,%s,%s" % (self.seconds, note, ",".join("%s,%s,%s,%d" % (g(m), g(a), g(b), x) for m, a, b, x in zip(mean, self.low, self.high, self.missing))))
        self._clear()
        return mean


class Intense:
    def __init__(self, name, channels, room):
        self.name, self.channels, self.room, self.n = name, channels, room, 0
        gc.collect()
        self.t = array("L", bytes(4 * room))
        self.v = [array("h", bytes(2 * room)) for _ in channels]
        self.t0 = time.ticks_us()

    def add(self, *values):
        # Whole numbers from -32768 to 32767. Returns False once the memory set aside is full.
        i = self.n
        if i >= self.room:
            return False
        self.t[i] = time.ticks_diff(time.ticks_us(), self.t0)
        for a, v in zip(self.v, values):
            a[i] = v
        self.n = i + 1
        return True

    def save(self):
        if free_kb() - self.n * 6 * (len(self.channels) + 1) // 1024 < KEEP_FREE_KB:
            print("       no room for", self.name)
            return None
        name = _new_file(self.name)
        with open(name, "w") as f:
            f.write("us," + ",".join(self.channels) + "\n")
            for i in range(self.n):
                f.write("%d,%s\n" % (self.t[i], ",".join(str(a[i]) for a in self.v)))
        gaps = [self.t[i + 1] - self.t[i] for i in range(self.n - 1)] or [0]
        print("       %s: %d readings, %.0f a second, longest gap %.1f ms" % (name, self.n, 1e6 / max(1, sum(gaps) / len(gaps)), max(gaps) / 1000))
        return name


# ---------------------------------------------------------------- the chips
def sensor_bus(baud=2_000_000):
    return SPI(1, baudrate=baud, polarity=1, phase=1, sck=Pin(SENSOR_CLK), mosi=Pin(SENSOR_MOSI), miso=Pin(SENSOR_MISO))


class Chip:
    # A chip on SPI: read(register, count) and write(register, value).

    def __init__(self, spi, cs, read_bit=0x80, many_bit=0x00, write_mask=0x7F, write_bit=0x00):
        self.spi, self.cs, self.read_bit, self.many_bit, self.write_mask, self.write_bit = spi, Pin(cs, Pin.OUT, value=1), read_bit, many_bit, write_mask, write_bit

    def read(self, reg, n=1):
        buf = bytearray(n)
        self.cs.value(0)
        self.spi.write(bytes([reg | self.read_bit | (self.many_bit if n > 1 else 0)]))
        self.spi.readinto(buf)
        self.cs.value(1)
        return buf if n > 1 else buf[0]

    def write(self, reg, value):
        self.cs.value(0)
        self.spi.write(bytes([reg & self.write_mask | self.write_bit, value]))
        self.cs.value(1)

    def echo(self, reg, times, mask=0xFF):
        # Writes changing numbers and reads them back. Returns how many came back wrong.
        wrong, x = 0, 0x5A
        for _ in range(times):
            x = (x * 5 + 0x35) & 0xFF
            self.write(reg, x & mask)
            wrong += self.read(reg) & mask != x & mask
        return wrong


def silent(value):
    # What a wrong first answer usually means.
    return "nothing drives MISO: check GND, 3.3 V and the CS joint" if value in (0x00, 0xFF) else "answers, but wrongly: check MOSI, MISO and the clock joint"


class Accel(Chip):
    # ADXL375
    G = 0.049          # g per count

    def __init__(self, baud=2_000_000):
        super().__init__(sensor_bus(baud), ACCEL_CS, many_bit=0x40, write_mask=0x3F)

    def start(self, rate=0x0B):
        # rate 0x0B is 200 readings a second, 0x0D 800, 0x0F 3200. 12.5 x 2 ** (rate - 7) in general
        for reg, v in ((0x2D, 0x00), (0x31, 0x0B), (0x2C, rate), (0x2E, 0x00), (0x38, 0x00), (0x2D, 0x08)):
            self.write(reg, v)
        time.sleep_ms(20)

    def raw(self):
        return struct.unpack("<hhh", self.read(0x32, 6))

    def mean(self, n=100, wait_ms=5):
        # Average of n readings in g, and how much the strongest axis wobbles (standard deviation).
        s, q = [0, 0, 0], [0, 0, 0]
        for _ in range(n):
            for i, v in enumerate(self.raw()):
                s[i] += v
                q[i] += v * v
            time.sleep_ms(wait_ms)
        return [v / n * self.G for v in s], max(math.sqrt(max(0, b / n - (a / n) ** 2)) for a, b in zip(s, q)) * self.G


class Pressure(Chip):
    # BMP280 (or BME280)

    def __init__(self, baud=2_000_000):
        super().__init__(sensor_bus(baud), PRESSURE_CS)

    def start(self):
        # Settings first, measuring after: while it measures, the chip may ignore a change of its filter. Returns True if it kept them.
        self.write(0x74, 0x00)
        time.sleep_ms(50)
        self.write(0x75, 0x10)
        self.write(0x74, 0x57)
        self.cal = struct.unpack("<HhhHhhhhhhhh", self.read(0x88, 24))
        time.sleep_ms(120)
        return self.read(0xF4) == 0x57 and self.read(0xF5) == 0x10

    def get(self):
        # (degrees C, pascal), or None while there is no measurement
        d = self.read(0xF7, 6)
        p, t = d[0] << 12 | d[1] << 4 | d[2] >> 4, d[3] << 12 | d[4] << 4 | d[5] >> 4
        c = self.cal
        if p in (0, 0x80000, 0xFFFFF) or not c[0] or not c[3]:
            return None
        a = (t / 16384 - c[0] / 1024) * c[1] + (t / 131072 - c[0] / 8192) ** 2 * c[2]
        x = a / 2 - 64000
        y = (x * x * c[8] / 32768 + x * c[7] * 2) / 4 + c[6] * 65536
        z = (1 + (c[5] * x * x / 524288 + c[4] * x) / 524288 / 32768) * c[3]
        q = (1048576 - p - y / 4096) * 6250 / z
        return a / 5120, q + (c[11] * q * q / 2147483648 + q * c[10] / 32768 + c[9]) / 16


class Radio(Chip):
    # Ra-02 with an SX1278, set up like the flight code
    CHANNELS = (433.175, 433.475, 433.775, 434.075, 434.375)

    def __init__(self):
        super().__init__(SPI(0, baudrate=4_000_000, polarity=0, phase=0, sck=Pin(RADIO_CLK), mosi=Pin(RADIO_MOSI), miso=Pin(RADIO_MISO)), RADIO_CS, read_bit=0, write_bit=0x80)
        self.rst, self.dio0 = Pin(RADIO_RESET, Pin.OUT, value=1), Pin(RADIO_DIO0, Pin.IN, Pin.PULL_DOWN)

    def reset(self):
        self.rst.value(0)
        time.sleep_ms(10)
        self.rst.value(1)
        time.sleep_ms(10)

    def start(self, sf=8, mhz=433.175, dbm=10):
        frf = int(mhz * 1e6 / 61.03515625)
        self.reset()
        self.write(0x01, 0x80)
        time.sleep_ms(10)
        for reg, v in ((0x06, frf >> 16), (0x07, frf >> 8 & 255), (0x08, frf & 255), (0x0E, 0), (0x0F, 0), (0x0C, 0x23), (0x0B, 0x2B), (0x4D, 0x84), (0x09, 0x80 | max(0, min(15, dbm - 2))),
                       (0x1D, 0x72), (0x1E, sf << 4 | 4), (0x26, 0x0C if sf > 10 else 0x04), (0x39, 0x12), (0x40, 0x40), (0x01, 0x81)):
            self.write(reg, v)
        self.sf = sf

    def airtime(self, n):
        # ms one packet of n bytes takes on air (Semtech's formula)
        t, slow = 2 ** self.sf / 125, self.sf > 10
        return (20.25 + max(math.ceil((8 * n - 4 * self.sf + 44) / (4 * (self.sf - 2 * slow))) * 5, 0)) * t

    def load(self, data):
        for reg, v in ((0x01, 0x81), (0x12, 0xFF), (0x0D, 0x00), (0x22, len(data))):
            self.write(reg, v)
        self.cs.value(0)
        self.spi.write(b"\x80" + data)
        self.cs.value(1)

    def go(self):
        self.write(0x01, 0x83)

    def sent(self, timeout_ms=3000):
        # Waits until the packet is out. Returns (ms by the chip's own flag, whether the DIO0 wire reported it too), or (None, ...) if it never finished.
        t0 = time.ticks_us()
        while not self.read(0x12) & 8:
            if time.ticks_diff(time.ticks_us(), t0) > timeout_ms * 1000:
                self.write(0x01, 0x81)
                return None, False
        ms, wire = time.ticks_diff(time.ticks_us(), t0) / 1000, self.dio0.value() == 1
        self.write(0x12, 0xFF)
        return ms, wire and self.dio0.value() == 0

    def noise(self, mhz, n=200):
        # Average and strongest signal on a channel in dBm, while nothing of ours is sending
        self.start(mhz=mhz)
        self.write(0x01, 0x85)
        time.sleep_ms(20)
        v = []
        for _ in range(n):
            v.append(self.read(0x1B) - 164)
            time.sleep_ms(2)
        self.write(0x01, 0x81)
        return sum(v) / n, max(v)


class Light:
    # TSL2591. Sensor A is on bus 0, B on bus 1
    ADDRESS = 0x29

    def __init__(self, which, freq=100_000):
        n = "AB".index(which)
        self.bus = I2C(n, scl=Pin(5 + 2 * n), sda=Pin(4 + 2 * n), freq=freq)

    def read(self, reg, n=1):
        return self.bus.readfrom_mem(self.ADDRESS, 0xA0 | reg, n)

    def start(self, gain=0x30, steps=1):
        # gain 0x00 is 1x, 0x10 25x, 0x20 428x, 0x30 9876x. steps x 100 ms per reading
        self.bus.writeto_mem(self.ADDRESS, 0xA0, b"\x00")
        self.bus.writeto_mem(self.ADDRESS, 0xA1, bytes([gain | steps - 1]))
        self.bus.writeto_mem(self.ADDRESS, 0xA0, b"\x03")
        time.sleep_ms(110 * steps + 20)

    def get(self):
        # (all light, infrared only) in counts
        return struct.unpack("<HH", self.read(0x14, 4))
