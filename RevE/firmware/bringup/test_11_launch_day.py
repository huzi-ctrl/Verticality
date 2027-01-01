"""
TEST 11, launch day: is the can ready to close? Takes two minutes. Sends nothing, moves nothing.
GO needs every single line to pass, and a complete PASS of every test before: made on this very board, with exactly the flight code and the servo numbers
that are on it now, and with a mechanism that nobody has touched since.
GO means that the can may be closed, and no more than that. One look is left, right before it goes into the rocket, and this test can't take it for you:
type g on the ground station. It has to say GO as well, with vial A between 21 and 23 C.
"""
import os
import sys

import bench as b

KNOWN = {"main.py": "e2f197aac88229a7", "parts.py": "21e8f85c6af05113", "sensors.py": "06e210b33e74f272", "settings.py": "285a9fe8cea2c834", "sx1278.py": "68f980d14c888169"}                  # written by stamp.py from ../manifest.txt: which files belong to the known flight code
NEEDED = ["1_processor", "1b_starts", "2_accelerometer", "3_pressure", "4_radio", "5_heater", "5b_switch", "6_light", "7_servo", "8_everything"]
MOTION = ["9 motion shut", "9 motion open"]
WITH_THIS_BUILD = ["9 " + n for n in b.FLIGHTS] + MOTION + ["9b_knock", "9b_servo", "9b_heater", "9b_watchdog"]
OLD = ("flight_log.csv", "flew", "knock.bin", "dog.txt")
MANY = 100                  # switch-ons between the first look at the switch and the next


def chips(t):
    acc, press, radio = b.Accel(), b.Pressure(), b.Radio()
    t.check("accelerometer", acc.read(0) == 0xE5)
    t.check("pressure sensor", press.read(0xD0) in (0x58, 0x60) and press.start())
    q = press.get()
    t.inside("air pressure", q and q[1] / 100, 870, 1070, "hPa", digits=1)
    radio.reset()
    t.check("radio", radio.read(0x42) == 0x12)
    for n in "AB":
        try:
            t.check("light sensor " + n, b.Light(n).read(0x12)[0] == 0x50)
        except OSError:
            t.check("light sensor " + n, False, "nothing")
    # only whether the two answer and make sense. Whether vial A is warm enough is the last look, see above
    t.inside("thermistor A answers", b.thermistor(1), 5, 30, "C", digits=1)
    t.inside("thermistor B answers", b.thermistor(2), 0, 30, "C", digits=1)


def battery_full(t):
    t.inside("battery", b.battery(), 4.05, 4.3, "V", "charge it: a full one keeps vial A warm on a cold day")


def files(t):
    """The right program, unchanged, with this can's own numbers in it"""
    b.known_build(t, KNOWN)
    t.check("DROP_TEST is off", b_text("DROP_TEST") == "False", "", "with it on the legs open by height alone. Never in a rocket. Set it to False in settings.py")
    for name, low, high, whole in (("LORA_CHANNEL", 0, 4, True), ("SERVO_OUT_DEG", 0, 180, False), ("SERVO_DIR", -1, 1, True), ("NTC_A_LAG_C", 0, 6, False), ("AIR_WARM_C", -3, 12, False)):
        v = b.setting(name)
        t.check(name, v is not None and low <= v <= high and (not whole or v == int(v)) and (name != "SERVO_DIR" or v != 0), "%g" % v if v is not None else "not a plain number", "settings.py")
    old = [n for n in OLD if n in os.listdir("/")]
    t.check("no old flight on it", not old, " ".join(old), "copy flight_log.csv to the PC first, then delete these files")
    t.inside("free memory", b.free_kb(), 400, 20000, "KB", "delete old test logs", 0)


def settings_load(t):
    """settings.py checks itself as it is read in. With a servo angle that can't be, the flight code wouldn't even start. So let it judge"""
    sys.modules.pop("settings", None)
    try:
        import settings as s
        lock, free = s.SERVO_LOCK_DEG, s.SERVO_RELEASE_DEG
    except Exception as e:                      # whatever it is, it would stop the flight code as well
        t.check("settings.py loads", False, repr(e), "the flight code wouldn't start. Look at the numbers in part 1 of settings.py")
        return
    t.check("settings.py loads", 0 <= lock <= 180 and 0 <= free <= 180, "locks at %g degrees, lets go at %g" % (lock, free), "the servo only turns from 0 to 180 degrees")


def b_text(name):
    """The text behind a line of settings.py that isn't a number"""
    try:
        with open("/settings.py") as f:
            found = [line.split("#")[0].split("=", 1)[1].strip() for line in f if line.startswith(name + " =")]
    except OSError:
        return None
    return found[0] if len(found) == 1 else None


def battery_scale(t):
    """0 is allowed: the heater then goes off 0.09 V earlier. Any other number has to be the one that test 1 has worked out on this very board"""
    v, (k, when) = b.setting("BATTERY_SCALE"), b.written_down("battery_scale.txt")
    if v == 0:
        t.check("BATTERY_SCALE", True, "0, so the heater goes off earlier. Fine" + ("" if k is None else ". Test 1 has measured %.3f" % k))
    else:
        t.check("BATTERY_SCALE", v is not None and 0.95 <= v <= 1.05 and k is not None and abs(v - k) < 0.0015, "%s, test 1: %s, %s" % (v, k, when), "type the number from test 1 into settings.py, or 0.0")


def switch(t):
    """Three good looks at it: before the hundred switch-ons, after them, and at the very end. switch.csv says how many switch-ons and servo tests lay behind each"""
    good = b.switch_looks()
    missing = "the first one"
    if good:
        later = [k for k, look in enumerate(good) if look[2] - good[0][2] >= MANY]
        missing = "one after %d more switch-ons" % MANY if not later else "the one at the very end" if later[0] == len(good) - 1 else "one after the last servo test" if good[-1][3] != b.servo_tests() else ""
    t.check("the switch was measured three times", not missing, "%d good ones" % len(good) + ("" if not missing else ". Missing: " + missing), "test 5b: before test 1b, after it, and when nothing but the launch is still to come")


def heater(t):
    """The number in the flight code has to be the one from the meter, and nobody may have worked on the heater since"""
    v, (low, high), (ohms, when) = b.setting("HEATER_OHMS"), b.heater_range(), b.measured_ohms()
    t.check("the heater's ohms are entered", v is not None and low <= v <= high, "%s   (%.1f to %.1f)" % (v, low, high), "measure across the heater's two wires and type it into settings.py. Until then the heater stays off")
    t.check("the same as test 5 has measured", None if ohms is None else v is not None and abs(v - ohms) < 0.11, "test 5: %s ohms, %s" % (ohms, when), "one of the two is old: measure again and run test 5 again")
    b.heater_as_measured(t)


def mechanism(t):
    """No program can see whether somebody has put another arm on the servo since the legs were last watched"""
    word, _, when = b.last_results().get("9 motion open", ("never run", "", ""))
    if word != "PASS":
        t.check("lock unchanged since the motion test", None, "there is no good motion test yet")
        return
    a = b.ask("The legs last opened and clicked in the motion test, %s. Has anybody changed the servo, its arm, the latch ring, the base or the shell since then? y or n" % when, 60)
    same = None if not a or a[0] not in "yn" else a[0] == "n"
    if same is False:
        for n in MOTION:
            b.keep(n, "FAIL", "", "something was changed on the lock afterwards")
    t.check("lock unchanged since the motion test", same, a or "nobody answered", "the old PASS is deleted. Run test 9 with MODE = \"motion\" again")


def history(t):
    last, lines, end, need = {}, 0, "", NEEDED + WITH_THIS_BUILD
    for _, name, word, made in b.history():
        if name != t.name:                      # the lines of this very test don't count
            last[name], lines, end = (word, made), lines + 1, word
    t.check("results.csv is whole", end != b.CUT_OFF, "%d lines" % lines, "its last line was cut off. Run the last test again")
    word = lambda n: last.get(n, ("never run on this board", ""))[0]
    bad = ["%s (%s)" % (n, word(n)) for n in need if word(n) != "PASS"]
    t.check("every test before ended in PASS", not bad, "; ".join(bad) if bad else "all %d" % len(need), "run them again to the end. PART isn't enough, and \"begun\" means that it never got there")
    other = [n for n in WITH_THIS_BUILD if word(n) == "PASS" and last[n][1] != b.made_with(n, KNOWN)] if KNOWN else ["no list"]
    t.check("made with this code and these numbers", not other, "not these: " + "; ".join(other) if other else "build " + b.build_id(KNOWN), "the flight code, a servo number or BATTERY_SCALE has changed since. Run them again")


test = b.Test("11_launch_day", "ready to close the can?")
if b.run(test, (chips, battery_full, files, settings_load, battery_scale, heater, switch, mechanism, history)) is True:
    print("\n   GO\n\n   The can may be closed. One look is left, right before it goes into the rocket: type g on the ground station.\n   It has to say GO, with vial A between 21.0 and 23.0 C. \"Nearly there\" is a no.\n")
else:
    print("\n   NO GO\n")
