"""
TEST 9b, the three things that test 9 leaves out, with the flight code's own programs: a real knock, the heater's safety cut-offs,
and the watchdog that restarts the board if the program hangs.
LEGS TIED OR THE SERVO'S ARM OFF: after the restart the flight code starts by itself and moves the servo.

RUN IT TWICE. The first time you knock on the table and bridge a thermistor with tweezers, then the program hangs on purpose. After about 3 s the board restarts and Thonny loses it.
Press Stop until the prompt is back and run this test again: the second time it looks at what happened and writes the result down.
"""
import os
import time

import bench as b
import machine
from machine import SPI, Pin

MARK = "/dog.txt"


def knock(t):
    """Three real knocks through the flight code: the chip notices, its wire calls, the program fetches all 32 readings"""
    import parts
    from settings import PIN_IMU_CS, PIN_SPI1_MISO, PIN_SPI1_MOSI, PIN_SPI1_SCLK
    parts.SHOCK_G = 4.0                       # in flight it is 30: no hand on a table can do that
    spi = SPI(1, baudrate=2_000_000, polarity=1, phase=1, sck=Pin(PIN_SPI1_SCLK), mosi=Pin(PIN_SPI1_MOSI), miso=Pin(PIN_SPI1_MISO))
    acc = parts.Accel(spi, Pin(PIN_IMU_CS, Pin.OUT, value=1))
    if not acc.ready():
        t.check("the flight code finds the accelerometer", False, "", "test 2")
        return
    acc.zero()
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


def limits(t):
    """At which numbers does the flight code let go of the heater? Goes through every voltage from 4.0 V down and up again"""
    import main
    import settings as s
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
    import main
    import settings as s
    from machine import ADC, PWM
    if b.ask("Tweezers ready. After Enter the heater comes on for 20 s. Meanwhile bridge the two joints of TH1 with them, twice, about 3 s each time", 120) is None:
        t.check("heater goes off when the thermistor is lost", None, "nobody answered")
        return

    class Dummy:                              # as much of a flight as these two functions of the flight code need
        resting, state, height_ok, height, dt, heater_mean, heater_pct = False, s.STATE_PAD, True, 0.0, 0.2, 0.0, 0.0
    f = Dummy()
    f.servo, f.servo.since = Dummy(), None
    f.adc_vbat, f.adc_ntc_a, f.adc_ntc_b = ADC(Pin(s.PIN_BATT_SENSE)), ADC(Pin(s.PIN_NTC_A)), ADC(Pin(s.PIN_NTC_B))
    f.pid, f.heater = main.HeaterPID(setpoint_c=29.0), PWM(Pin(s.PIN_HEATER_PWM))         # 29 C: so it wants to heat in a warm room too
    f.heater.freq(1000)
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
    import main
    if b.ask("Legs tied or arm off? The program hangs now, and after about 3 s the board restarts by itself. Then run this test again", 60) is None:
        t.check("watchdog", None, "nobody answered")
        return
    class Dummy:
        wdt = None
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


if MARK[1:] in os.listdir("/"):
    b.run(b.Test("9b_watchdog", "did the watchdog bite?"), (afterwards,))
elif b.run(b.Test("9b_knock", "a real knock through the flight code"), (knock,)) and b.run(b.Test("9b_heater", "the heater's cut-offs in the flight code"), (limits, lost_thermistor)):
    b.run(b.Test("9b_watchdog", "a program that hangs"), (hang,))
else:
    print("\nThe watchdog comes after three good knocks and a complete PASS of the heater's cut-offs.")
