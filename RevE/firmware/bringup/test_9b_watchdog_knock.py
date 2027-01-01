"""
TEST 9b, the four things that test 9 leaves out, with the flight code's own programs: a real knock, heater and servo one after the other, the heater's
safety cut-offs, and the watchdog that restarts the board if the program hangs.
LEGS TIED OR THE SERVO'S ARM OFF: it moves the servo twice, and after the restart the flight code starts by itself and moves it again.

RUN IT TWICE. The first time you knock on the table and bridge a thermistor with tweezers, then the program hangs on purpose. After about 3 s the board restarts and Thonny loses it.
Press Stop until the prompt is back and run this test again: the second time it looks at what happened and writes the result down.
Like the flights in test 9 it counts for one version of the flight code only. After a change run it again, and also after a new BATTERY_SCALE.
Leaves capture_N.csv on the board: heater, servo power, 3.3 V, battery side and the current through the switch, from the moment the servo gets its power.
"""
import gc
import os
import time
from array import array

import machine
import micropython
from machine import ADC, PWM, SPI, Pin

MARK = "/dog.txt"
second_run = MARK[1:] in os.listdir("/")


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


trouble = "" if second_run else flight_code()
import bench as b

KNOWN = {"main.py": "e2f197aac88229a7", "parts.py": "21e8f85c6af05113", "sensors.py": "06e210b33e74f272", "settings.py": "285a9fe8cea2c834", "sx1278.py": "68f980d14c888169"}


# ---------------------------------------------------------------- the board as its own oscilloscope, for the current as well
EACH = 60                   # pairs of readings in one block: 0.3 thousandths of a second


@micropython.viper
def blocks_of(out: ptr16, blocks: int, each: int):
    """Battery side and 3.3 V in turn. Six numbers for each block: both averages times 16, the lowest and the highest reading of the 3.3 V,
    how often GP8 was high and, 256 times that, GP9, and how often both. Small, because next to the flight code there is little memory left"""
    adc = ptr32(0x4004C000)
    sio = ptr32(0xD0000000)
    i = 0
    while i < blocks:
        v = 0
        r = 0
        low = 4095
        high = 0
        pins = 0
        both = 0
        k = 0
        while k < each:
            adc[0] = 0x0007
            while int(adc[0]) & 0x100 == 0:
                pass
            v += int(adc[1])
            adc[0] = 0x4007
            while int(adc[0]) & 0x100 == 0:
                pass
            x = int(adc[1])
            r += x
            if x < low:
                low = x
            if x > high:
                high = x
            p = (int(sio[1]) >> 8) & 3
            pins += (p & 1) | (p >> 1) << 8
            both += p & (p >> 1)
            k += 1
        out[0] = v * 16 // each
        out[1] = r * 16 // each
        out[2] = low
        out[3] = high
        out[4] = pins
        out[5] = both
        out = ptr16(int(out) + 12)
        i += 1


def straight(code):
    """In four places a step of the RP2040's converter is about eight steps wide (its known fault E11, one of them at 4.12 V of battery). Puts them straight"""
    return (code + sum(min(8, max(0, 8 * (code - k) + 4)) for k in (512, 1536, 2560, 3584))) * 4096 / 4128


class Look:
    """A longer look at the battery side and the 3.3 V together. Make it early: later there is still enough memory, but no longer in one piece"""

    def __init__(self, blocks):
        self.n, self.raw = blocks, array("H", bytes(12 * blocks))
        self.v = array("f", bytes(4 * blocks))

    def take(self, calm=None):
        """calm: another look, taken while nothing was switched. Its 3.3 V counts as 3.30. Starts at once: no tidying up of memory, which would take milliseconds"""
        blocks = self.n
        ADC(4), ADC(Pin(26))
        self.t0 = time.ticks_us()
        blocks_of(self.raw, blocks, EACH)
        self.step = time.ticks_diff(time.ticks_us(), self.t0) / blocks          # us for one block
        self.calm = calm.calm if calm else sum(self.raw[6 * i + 1] for i in range(blocks)) / blocks / 16
        for i in range(blocks):                 # volts on the battery side as the converter sees them, behind C25
            self.v[i] = straight(self.raw[6 * i] / 16) / 4096 * self.rail(i) * 2 * b.scale()
        return self

    def rail(self, i, which=1):
        """volts. which 2 is the highest single reading of block i, 3 the lowest"""
        r = self.raw[6 * i + which]
        return 3.3 * self.calm / (r / 16 if which == 1 else r)

    def mean(self):
        return sum(self.v) / self.n

    def high(self, which):
        """how many us GP8 (0) or GP9 (1) was high, or both (2)"""
        return sum(self.raw[6 * i + 5] if which == 2 else self.raw[6 * i + 4] >> 8 * which & 255 for i in range(self.n)) * self.step / EACH

    def true_side(self, i, half=3):
        """the same without what C25 smooths away: 50 kilo-ohms and 100 nF make 5 ms. Looks 2 ms wide, or the noise would be too much. None at the two ends"""
        if i < half + 2 or i > self.n - half - 3:
            return None
        early, late = (sum(self.v[i + d + k] for k in (-2, -1, 0, 1, 2)) / 5 for d in (-half, half))
        return (early + late) / 2 + 5000 * (late - early) / (2 * half * self.step)


if not trouble and not second_run:
    import main
    import parts
    import settings as s
    after, calm, warm, readings = Look(300), Look(70), Look(70), array("H", bytes(2 * 1000))             # the biggest first, while the memory still has big pieces
    amps = array("f", bytes(4 * after.n))


def right_code(t):
    if not b.known_build(t, KNOWN):
        raise b.Stop("this isn't the known flight code")
    if trouble:
        t.check("the flight code loads", False, trouble, "look at the numbers in part 1 of settings.py")
        raise b.Stop("it wouldn't start")


class Dummy:
    """As much of a flight as the functions of the flight code need that are tried here"""
    resting, height_ok, height, dt, heater_mean, heater_pct, wdt = False, True, 0.0, 0.2, 0.0, 0.0, None


def pretend_flight(hold_c):
    """The flight code's own heater control on the real heater, thermistors and battery. It holds thermistor A at so many degrees"""
    f = Dummy()
    f.state = s.STATE_PAD
    f.adc_vbat, f.adc_ntc_a, f.adc_ntc_b = ADC(Pin(s.PIN_BATT_SENSE)), ADC(Pin(s.PIN_NTC_A)), ADC(Pin(s.PIN_NTC_B))
    f.pid, f.heater = main.HeaterPID(setpoint_c=hold_c), PWM(Pin(s.PIN_HEATER_PWM))
    f.heater.freq(1000)
    f.heater.duty_u16(0)
    f.servo = parts.LegServo()
    return f


def knock(t):
    """Three real knocks through the flight code: the chip notices, its wire calls, the program fetches all 32 readings"""
    parts.SHOCK_G = 4.0                       # in flight it is 30: no hand on a table can do that
    spi = SPI(1, baudrate=2_000_000, polarity=1, phase=1, sck=Pin(s.PIN_SPI1_SCLK), mosi=Pin(s.PIN_SPI1_MOSI), miso=Pin(s.PIN_SPI1_MISO))
    acc = parts.Accel(spi, Pin(s.PIN_IMU_CS, Pin.OUT, value=1))
    if not acc.ready():
        t.check("the flight code finds the accelerometer", False, "", "test 2")
        return
    if acc.zero() is False:
        t.check("the board lies still", False, "", "the flight code couldn't take the accelerometer's zero. Don't touch the table until it asks for the knocks")
        return
    if hasattr(acc, "watch"):
        acc.watch(False)                      # listening for knocks, as in flight
    good, tops, slow = 0, [], 0
    print("\n>>>  Knock on the table next to the board three times, about a second apart (30 s)")
    t0 = time.ticks_ms()
    while len(tops) < 3 and time.ticks_diff(time.ticks_ms(), t0) < 30000:
        if not acc.knocked():
            time.sleep_ms(1)
            continue
        t1, raw = time.ticks_ms(), None
        while raw is None and time.ticks_diff(time.ticks_ms(), t1) < 60:
            raw = acc.fetch()
        ms = time.ticks_diff(time.ticks_ms(), t1)
        if raw:
            text, top, _ = parts.knock_line(ms, raw, acc.off)
            tops.append(top)
            slow = max(slow, ms)
            good += len(raw) == 192 and top >= 3 and text.count(" ") >= 31
            t.note("knock %d: %.1f g, fetched after %d ms" % (len(tops), top, ms))
        time.sleep_ms(300)
    t.check("three real knocks through the flight code", None if not tops else good == 3, "%d of 3" % good, "INT1 joint of the accelerometer (test 2), or knock harder")
    if tops:
        t.inside("fetched after", slow, 5, 40, "ms", "", 0)


def tried_with():
    """So many amps test 5b has put through this switch for 8 s: 0.8 with three resistors, 1.05 with four"""
    looks = b.switch_looks()
    return 1.05 if looks and looks[-1][1] < 4.3 else 0.8


class Watched:
    """Stands in for the pin that gives the servo its power. The flight code uses it as always, and the readings begin with that very instant"""

    def __init__(self, pin, readings):
        self.pin, self.readings, self.t0, self.each = pin, readings, None, 0

    def value(self, on):
        if not on:
            return self.pin.value(0)
        self.t0 = time.ticks_us()
        b.fast(self.readings, len(self.readings), 0, 5, 1 << b.SERVO_POWER)
        self.each = time.ticks_diff(time.ticks_us(), self.t0) / len(self.readings)              # us from one reading to the next


def one_at_a_time(t):
    """Heater flat out, then the flight code's own move of the servo. Is the heater off before the servo gets its power? What do the 3.3 V and the battery do? How much flows?"""
    ohms = b.measured_ohms()[0]
    if not s.HEATER_MAX_PCT or not b.two_resistors():
        t.check("heater allowed", None, "HEATER_OHMS isn't in settings.py yet, or test 5 hasn't been done")
        raise b.Stop("without the heater this part shows nothing")
    if b.ask("Arm off or legs tied? The servo moves now, twice", 120) is None:
        t.check("heater and servo never on together", None, "nobody answered")
        return
    f = pretend_flight(35.0)
    main.Flight.swing(f, s.SERVO_LOCK_DEG)
    time.sleep_ms(s.SERVO_MS)
    f.servo.off()
    time.sleep_ms(500)
    calm.take()
    f.heater.duty_u16(65535)                                # the heater alone first: its ohms are known, so it is the ruler for everything else
    f.heater_pct = 100.0
    time.sleep_ms(40)
    warm.take(calm)
    gc.collect()
    watched = f.servo.pwr = Watched(f.servo.pwr, readings)
    main.Flight.swing(f, s.SERVO_RELEASE_DEG)               # the real thing
    after.take(calm)
    wrong, t0 = 0, time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < s.SERVO_MS - 200:
        main.Flight.read_slow(f)
        main.Flight.heat(f)
        wrong += f.heater.duty_u16() > 0
        time.sleep_ms(50)
    f.servo.off()
    main.Flight.read_slow(f)
    main.Flight.heat(f)
    again = f.heater.duty_u16() > 0
    f.heater.duty_u16(0)
    b.safe()

    one = watched.each
    both = sum(x >> 12 == 3 for x in readings) * one + after.high(2)
    t.check("the heater was on just before", warm.high(0) > 0, "for %d of %d us" % (warm.high(0), warm.step * warm.n), "Q1, or the heater's joints")
    t.check("heater and servo never on together", not both, "looked at every %.1f us" % one if not both else "together for %.0f us" % both, "never fly this version")
    t.check("the heater stays off while the servo has power", not wrong, "" if not wrong else "on again %d times" % wrong, "never fly this version")
    t.check("and comes back afterwards", again, "", "battery nearly empty, or thermistor A is over 30 C")
    still = calm.calm
    low = 3.3 * still / max(sum(x & 4095 for x in readings[i:i + 8]) / 8 for i in range(0, len(readings) - 8, 4))
    low = min(low, min(after.rail(i) for i in range(after.n)))
    t.inside("3.3 V gives way by", (3.3 - low) * 1000, 0, 250, "mV", "C12, C22 or U3. Or the servo has a big capacitor of its own: then try the other servo", 0)
    path = (calm.mean() - warm.mean()) / (warm.mean() / ohms)           # battery, wires, plug and switch together, in ohms
    t.inside("battery, wires and switch", path, 0.08, 1.5, "ohms", "the heater draws nothing, or a joint is bad")
    if not 0.08 <= path <= 1.5:
        return
    rest = calm.mean()
    for i in range(after.n):
        v = after.true_side(i)
        amps[i] = -1 if v is None else max(0.0, (rest - v) / path + 0.05)                             # the board itself draws about 0.05 A
    t.inside("through the switch, at most", max(amps), 0.2, tried_with(), "A", "under 0.2: the servo isn't there. Too much: test 5b hasn't tried the switch with that yet. Do 5b again with four resistors side by side, then this test again")
    save(t, one, still, time.ticks_diff(after.t0, watched.t0))


def save(t, one, still, later):
    """Everything on one clock. 0 is the moment the servo gets its power"""
    if b.free_kb() < b.KEEP_FREE_KB + 60:
        t.check("capture saved", None, "memory nearly full: delete old test logs")
        return
    name = b._new_file("capture")
    with open(name, "w") as f:
        f.write("us,GP8_heater,GP9_servo,rail_V,rail_V_min,rail_V_max,battery_V,switch_A\n")
        for i in range(0, len(readings) - 3, 4):
            q = readings[i:i + 4]
            v = [3.3 * still / (x & 4095) for x in q]
            f.write("%.0f,%d,%d,%.3f,%.3f,%.3f,,\n" % (i * one, any(x >> 12 & 1 for x in q), any(x >> 13 & 1 for x in q), sum(v) / 4, min(v), max(v)))
        for i in range(after.n):
            pins = after.raw[6 * i + 4]
            f.write("%.0f,%d,%d," % (later + i * after.step, pins & 255 > 0, pins >> 8 & 255 > 0))
            f.write("%.3f,%.3f,%.3f,%.3f,%s\n" % (after.rail(i), after.rail(i, 3), after.rail(i, 2), after.v[i], "" if amps[i] < 0 else "%.3f" % amps[i]))
    t.check("capture saved", True, name + ". On the PC: python read_log.py " + name)


def limits(t):
    """At which numbers does the flight code let go of the heater? Goes through every voltage from 4.0 V down and up again"""
    if not s.HEATER_MAX_PCT:
        t.check("heater allowed", None, "HEATER_OHMS isn't in settings.py yet")
        raise b.Stop("without it the heater stays off anyway")
    p = main.HeaterPID()
    p.update(15.0, 0.2, 4.0)
    off = next((v for v in range(4000, 3300, -5) if not p.update(15.0, 0.2, v / 1000)), 0)
    on = next((v for v in range(off, 4000, 5) if p.update(15.0, 0.2, v / 1000)), 0)
    low = 3500 if s.BATTERY_SCALE else 3590                   # without a measured scale it has to let go earlier
    t.check("heater off under, on again over", low <= off <= 3650 and off + 80 <= on <= 3750, "%.3f V, %.3f V" % (off / 1000, on / 1000), "HEATER_OFF_V and HEATER_ON_V in settings.py")
    t.check("off without a thermistor, off at 30 C", p.update(None, 0.2, 4.0) == 0 and p.update(30.0, 0.2, 4.0) == 0 and p.update(15.0, 0.2, 4.0) > 0)


def lost_thermistor(t):
    """The real thing: the flight code reads thermistor A, drives the heater, and the thermistor goes away"""
    if b.ask("Tweezers ready. After Enter the heater comes on for 20 s. Meanwhile bridge the two joints of TH1 with them, twice, about 3 s each time", 120) is None:
        t.check("heater goes off when the thermistor is lost", None, "nobody answered")
        return

    f = pretend_flight(29.0)                  # so it wants to heat in a warm room too
    lost = wrong = on = times = 0
    before = True
    for _ in range(100):
        main.Flight.read_slow(f)
        gone = f.ntc_a is None
        main.Flight.heat(f)
        live = f.heater.duty_u16() > 0
        lost += gone
        wrong += gone and live
        on += live
        times += gone and before
        before = not gone
        time.sleep_ms(200)
    f.heater.duty_u16(0)
    b.heater(0)
    t.check("heater goes off when the thermistor is lost", None if times < 2 else wrong == 0, "lost %d times, for %d readings. The heater was on in %d of them" % (times, lost, wrong), "never fly this version")
    t.check("and comes back afterwards", None if times < 2 else on > 20, "on for %d of 100 readings" % on, "battery nearly empty, or it is warmer than 29 C")


def hang(t):
    """Never returns. The number in the file grows until the board restarts"""
    if b.ask("Legs tied or arm off? The program hangs now, and after about 3 s the board restarts by itself. Then run this test again", 60) is None:
        t.check("watchdog", None, "nobody answered")
        return
    with open(MARK, "w") as f:
        f.write("0\n")
    d = Dummy()
    main.Flight.start_watchdog(d)             # the flight code's own watchdog, with its own time
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < 12000:
        with open(MARK, "w") as f:
            f.write("%d\n" % time.ticks_diff(time.ticks_ms(), t0))
        time.sleep_ms(50)
    os.remove(MARK)
    t.check("the watchdog restarts a program that hangs", False, "still running after 12 s", "never fly this version")


def afterwards(t):
    try:
        with open(MARK) as f:
            ms = int(f.read())
    except (OSError, ValueError):
        ms = None
    os.remove(MARK)
    t.check("the board says why it restarted", machine.reset_cause() == machine.WDT_RESET, "by the watchdog" if machine.reset_cause() == machine.WDT_RESET else "not by the watchdog",
            "somebody switched it off meanwhile? Then run this test twice again")
    t.inside("it hung for", None if ms is None else ms / 1000, 1.5, 6.0, "s", "", 1)


if second_run:
    b.run(b.Test("9b_watchdog", "did the watchdog bite?"), (right_code, afterwards))
elif all([b.run(b.Test(name, title), (right_code,) + steps) for name, title, steps in (
        ("9b_knock", "a real knock through the flight code", (knock,)), ("9b_servo", "heater and servo, one after the other", (one_at_a_time,)),
        ("9b_heater", "the heater's cut-offs in the flight code", (limits, lost_thermistor)))]):
    b.run(b.Test("9b_watchdog", "a program that hangs"), (right_code, hang))
else:
    print("\nThe watchdog comes after a complete PASS of the three parts before it.")
