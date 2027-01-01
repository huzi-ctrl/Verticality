"""
TEST 5b, the switch and both supply lines at full load. Three times: right after test 1, once more after test 1b (a hundred switch-ons), and at the very end,
when nothing but the launch is still to come. Launch day asks for all three.

You need THE LOAD: three of the spare 15 ohm resistors side by side, their legs twisted together at both ends. That is 5 ohms. At 4 V it draws 0.8 A,
as much as a servo that is jammed. Push its two ends into the two big holes of R8, either way round. If the heater is on already, hold them onto the heater's two joints.
It gets hot: three times 1 W for a few seconds. Hold it by the legs, and let nothing touch it that melts.
Only if test 9b finds that your servo draws more than 0.8 A: do this test again with FOUR of them side by side, 3.75 ohms, 1.05 A.

The maker rates the switch for 0.5 A at 24 V, for at least 8500 switchings, and promises 0.05 ohm or less for a new one. A jammed servo is a third more than that,
for 0.7 s. What counts is the voltage lost at the contact: below 90 mV silver stays cool and hard, whatever flows.
This test is about that heat and nothing else. The short surge of every switch-on is tried by test 1b, a hundred times, and the servo's own start by test 9b.

A fully automatic multimeter can't show the few millivolts across a switch: it takes them for a resistance. So this test compares two ordinary voltages,
before and behind the switch, and the board watches at the same time how far the battery gives way.
Adds a line to switch.csv: what the switch loses, and how many switch-ons and servo tests lie behind it. So the end can be compared with the beginning.
If you have put in another switch meanwhile, say so when it asks.
"""
import os
import time

import bench as b
from machine import Pin

BURST_S = 8                 # long enough for an automatic meter to settle
LIMIT_MV = 80               # at 0.8 A that is 0.1 ohm for the switch and its two joints together
MANY = 100                  # so many switch-ons have to lie between the first time and the next
kept = {"ohms": 5.0, "sag": None, "rail": None, "lost": None}


def load(on):
    """Straight to Q1. The rule for the heater (two resistors, measured) doesn't count for this load"""
    Pin(b.HEATER, Pin.OUT, value=1 if on else 0)


def the_load(t):
    if "switch.csv" in os.listdir("/"):
        a = b.ask("Is it still the same switch as the first time? y or n", 120)
        if a and a.startswith("n"):             # a new switch is compared with its own first time, and needs its own hundred switch-ons
            for n in ("switch", "starts"):
                if n + ".csv" in os.listdir("/"):
                    os.rename("/%s.csv" % n, "/" + b._new_file(n + "_old"))
            t.note("a new switch: this is its first time. Test 1b comes next, and it begins at 0 again")
    ohms = b.number("Meter across the load alone, before it goes onto the board: how many ohms?", 180)
    fine = ohms is not None and (4.6 <= ohms <= 5.5 or 3.4 <= ohms <= 4.2)
    t.check("the load is three resistors side by side", None if ohms is None else fine, "nobody measured" if ohms is None else "%.1f ohms   (4.6 to 5.5, or 3.4 to 4.2 for four)" % ohms,
            "7.5: only two of them. 15: only one. 30: they are in a row")
    if not fine:
        raise b.Stop("wrong load")
    kept["ohms"] = ohms
    if b.ask("Put the load onto R8. Nothing that melts or burns near it? Five short bursts now", 180) is None:
        t.check("load on R8", None, "nobody answered")
        raise b.Stop("no load")


def both_rails(t):
    """The board alone, five times two seconds: what does the battery side do, what the 3.3 V?"""
    idle, means, low, dip, jump = b.battery(256), [], 9, 0, 0
    for _ in range(5):
        dip = max(dip, b.rail_dip((b.HEATER, 1)))
        v, t0 = [], time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < 2000:
            v.append(b.battery(16))
            time.sleep_ms(4)
        jump = max(jump, b.rail_jump((b.HEATER, 0)))
        low = min(low, min(v))
        means.append(sum(v[20:]) / len(v[20:]))
        time.sleep(1)
    sag = (idle - sum(means) / 5) * 1000
    kept["sag"], kept["rail"] = sag, dip
    t.inside("battery side gives way by", sag, 100, 600, "mV", "under 100: the load isn't on R8, or Q1. Over 600: battery nearly empty, thin wires, bad joint, or the switch", 0)
    t.inside("battery side, lowest", low, 3.4, 4.2, "V", "charge the battery")
    t.inside("3.3 V gives way by", dip, 0, 250, "mV", "U3, C12 or C22", 0)
    t.inside("3.3 V jumps when the load ends", jump, 0, 250, "mV", "C12 or U3", 0)
    t.inside("the same every time", (max(means) - min(means)) * 1000, 0, 40, "mV apart", "a contact that changes from one time to the next", 0)


def burst(where):
    """Load on while somebody reads the meter. (volts that were typed, volts behind the switch by the board's own measurement meanwhile)"""
    if b.ask("Black probe on TP2 (ground), red probe on %s. Hold them there and press Enter: the load then comes on for %d s. Remember what the meter shows at the end" % (where, BURST_S), 180) is None:
        return None
    load(1)
    v = []
    try:
        for k in range(BURST_S):
            print("       load on, %d s left" % (BURST_S - k))
            t0 = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t0) < 1000:
                if k >= BURST_S - 3:
                    v.append(b.battery(32))
                time.sleep_ms(10)
    finally:
        load(0)
    typed = b.number("How many volts did it show? Type every digit", 90)
    return None if typed is None else (typed, sum(v) / len(v))


def switch(t):
    before = burst("the MIDDLE hole of SW1, the battery's side of the switch")
    behind = before and burst("TP3, behind the switch")
    if not behind or not (3 < before[0] < 4.4 and 3 < behind[0] < 4.4):
        t.check("switch and its joints lose", None, "nobody measured" if not behind else "%.3f V and %.3f V can't be right" % (before[0], behind[0]))
        return
    lost = (before[0] - behind[0] - (before[1] - behind[1])) * 1000         # the battery sinks a little between the two bursts. The board has seen how much
    amps = behind[0] / kept["ohms"]
    kept["lost"] = lost
    t.inside("switch and its joints lose", lost, -25, LIMIT_MV, "mV", "clean the switch by moving it ten times, solder its joints again. No better? Then the second switch", 0)
    t.note("%.2f A flowed, so that is %.0f thousandths of an ohm" % (amps, lost / amps))
    known = b.written_down("battery_scale.txt")[0]
    t.inside("the board measures the same as the meter", behind[1] - behind[0], *((-0.04, 0.04) if known else (-0.1, 0.1)), "V", "delete battery_scale.txt and do test 1 again. Still off: R15, R16 or U3")


def touch(t):
    """A worn contact shows up when somebody moves it"""
    if b.ask("Now tap the switch with a pen and press its lever a little to every side, WITHOUT switching it off. Press Enter to start, 8 s", 120) is None:
        t.check("contact stays closed when it is touched", None)
        return
    load(1)
    time.sleep_ms(300)
    calm, dips, deep, t0 = b.battery(256), 0, 0, time.ticks_ms()
    try:
        while time.ticks_diff(time.ticks_ms(), t0) < 8000:
            v = b.battery(4)
            if calm - v > 0.06:
                dips += 1
                deep = max(deep, calm - v)
            else:
                calm += (v - calm) * 0.01
    finally:
        load(0)
    t.check("contact stays closed when it is touched", dips == 0, "no dip" if not dips else "%d dips, the deepest %.0f mV" % (dips, deep * 1000), "the switch, or its joints")


def compare(t):
    """Against the first good time, which was before the hundred switch-ons, 50 swings and all the rest"""
    if None in (kept["sag"], kept["lost"]):
        t.check("written down", None)
        return
    good = b.switch_looks()
    starts, servo = sum(line.startswith(("on,", "run")) for line in b.lines_of("starts.csv")), b.servo_tests()
    if good:
        t.inside("worse than the first time by", kept["lost"] - good[0][0], -200, 30, "mV", "the switch is wearing out: use the second one", 0)
        n = starts - good[0][2]
        t.check("%d switch-ons in between" % MANY, True if n >= MANY else None, "%d counted" % n, "test 1b counts them")
    new = "switch.csv" not in os.listdir("/")
    with open("/switch.csv", "a") as f:
        if new:
            f.write("when,battery_gives_way_mV,rail_gives_way_mV,switch_loses_mV,load_ohms,starts,servo_tests,result\n")
        f.write("%s,%.0f,%.0f,%.0f,%.2f,%d,%d,%s\n" % (b.stamp(), kept["sag"], kept["rail"], kept["lost"], kept["ohms"], starts, servo, "bad" if t.failed else "part" if t.skipped else "good"))
    t.check("written down", True, "switch.csv, after %d switch-ons and %d servo tests" % (starts, servo))
    b.ask("Take the load off R8 now", 60)


b.run(b.Test("5b_switch", "the switch at 0.8 A"), (the_load, both_rails, switch, touch, compare))
