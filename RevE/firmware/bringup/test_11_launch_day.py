"""
TEST 11, launch day: is the can ready to close? Takes a minute. Sends nothing, moves nothing.
GO needs every single line to pass, and a complete PASS of every test before, made with exactly the flight code that is on the board now.
"""
import os
import time

import bench as b

KNOWN = {"main.py": "5054852973c66c76", "parts.py": "2b95e351d072622f", "sensors.py": "06e210b33e74f272", "settings.py": "a2c0483b7c27bbc1", "sx1278.py": "68f980d14c888169"}                  # written by stamp.py from ../manifest.txt: which files belong to the known flight code
NEEDED = ["1_processor", "1b_starts", "2_accelerometer", "3_pressure", "4_radio", "5_heater", "5b_switch", "6_light", "7_servo", "8_everything"]
WITH_THIS_BUILD = ["9 " + n for n in b.FLIGHTS] + ["9 motion shut", "9 motion open"]
ALSO = ["9b_knock", "9b_heater", "9b_watchdog"]
OLD = ("flight_log.csv", "flew", "knock.bin", "dog.txt")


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
    t.inside("vial A", b.thermistor(1), 5, 30, "C", digits=1)
    t.inside("vial B", b.thermistor(2), 0, 30, "C", digits=1)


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
    """It was measured before and after the hundred switch-ons, and again at the end"""
    n = len(b.lines_of("switch.csv"))
    t.check("the switch was measured again", n >= 2, "%d times" % n, "test 5b: after test 1b, and at the very end")


def heater(t):
    """The number in the flight code has to be the one from the meter, and nobody may have worked on the heater since"""
    v, (low, high), (ohms, when) = b.setting("HEATER_OHMS"), b.heater_range(), b.measured_ohms()
    t.check("the heater's ohms are entered", v is not None and low <= v <= high, "%s   (%.1f to %.1f)" % (v, low, high), "measure across the heater's two wires and type it into settings.py. Until then the heater stays off")
    t.check("the same as test 5 has measured", None if ohms is None else v is not None and abs(v - ohms) < 0.11, "test 5: %s ohms, %s" % (ohms, when), "one of the two is old: measure again and run test 5 again")
    b.heater_as_measured(t)


def history(t):
    last, now = b.last_results(), b.build_id(KNOWN) if KNOWN else "no list"
    word = lambda n: last.get(n, ("never run", ""))[0]
    bad = ["%s (%s)" % (n, word(n)) for n in NEEDED + ALSO + WITH_THIS_BUILD if word(n) != "PASS"]
    t.check("every test before ended in PASS", not bad, "; ".join(bad) if bad else "all %d" % len(NEEDED + ALSO + WITH_THIS_BUILD), "PART isn't enough: run them again to the end")
    other = [n for n in WITH_THIS_BUILD if word(n) == "PASS" and last[n][1] != now]
    t.check("the flights were flown with this flight code", not other, "with another version: " + "; ".join(other) if other else "build " + now, "the flight code has changed since: run test 9 again")


test = b.Test("11_launch_day", "ready to close the can?")
print("\n   GO\n" if b.run(test, (chips, battery_full, files, battery_scale, heater, switch, history)) is True else "\n   NO GO\n")
