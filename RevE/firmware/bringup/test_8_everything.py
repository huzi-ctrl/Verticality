"""
TEST 8, everything at once, the way a flight uses it: five rounds a second, a radio packet every second, heater on,
and EVERY line of the log saved at once. That is the hardest thing the board ever has to do, only for minutes instead of seconds.
A part that isn't soldered on yet is left out and named.
Leaves all_fast_N.csv: how long every single round took (the intense log).
"""
import time

import bench as b

MINUTES = 3
BEAT_MS = 200


ROUNDS = int(MINUTES * 60000 / BEAT_MS)
# Reserved first of all. At the end there is still enough memory, but no longer in one piece
log, late = b.Intense("all_fast", ("round_ms", "sensors_ms10", "save_ms10", "gap_ms"), ROUNDS), [0] * ROUNDS


def everything(t):
    radio, press, acc, eyes, wrong = b.Radio(), b.Pressure(), b.Accel(), {}, {}
    here = {"pressure": press.read(0xD0) in (0x58, 0x60) and press.start(), "accelerometer": acc.read(0) == 0xE5}
    acc.start(0x0F)
    for n in "AB":
        e = b.Light(n)
        try:
            e.start(0x30, 2)
            here["light " + n], eyes[n] = True, e
        except OSError:
            here["light " + n] = False
    here["thermistor A"], here["thermistor B"] = b.thermistor(1) is not None, b.thermistor(2) is not None
    radio.reset()
    there = radio.read(0x42) == 0x12
    a = b.ask("Is the antenna clipped on? y or n", 60) if there else None
    here["radio"] = bool(a and a.startswith("y"))
    for k in sorted(k for k, v in here.items() if not v):
        t.check(k, None, "left out: not there, or it doesn't answer")
    if here["radio"]:
        radio.start()
    heat = b.heater_as_measured(t) and b.two_resistors()
    wrong = {k: 0 for k in here}
    if heat:
        b.heater(40)
    name, sent, last, longest, lowest = "all_try.csv", 0, None, 0, 9.0
    f = open(name, "w")
    beat, log.t0 = time.ticks_ms(), time.ticks_us()
    for k in range(ROUNDS):
        t0, gap, line = time.ticks_us(), 0, [k]
        if here["pressure"]:
            q = press.get()
            wrong["pressure"] += q is None or not 85000 < q[1] < 110000
            line.append(q)
        if here["accelerometer"]:
            v = acc.raw()
            wrong["accelerometer"] += acc.read(0) != 0xE5
            line.append(v)
        for n, e in eyes.items():
            try:
                line.append(e.get())
            except OSError:
                wrong["light " + n] += 1
        for i, n in ((1, "thermistor A"), (2, "thermistor B")):
            c = b.thermistor(i)
            wrong[n] += here[n] and c is None
            line.append(c)
        lowest = min(lowest, b.battery(8))
        t1 = time.ticks_us()
        f.write("%s\n" % (line,))
        f.flush()
        t2 = time.ticks_us()
        if k % 5 == 0 and here["radio"]:
            now = time.ticks_ms()
            gap = 0 if last is None else time.ticks_diff(now, last)
            last, longest = now, max(longest, gap)
            radio.load(bytes([k & 255]) * 34)
            radio.go()
            ms, _ = radio.sent(500)
            sent += ms is not None
            wrong["radio"] += ms is None
        log.add(min(32767, time.ticks_diff(time.ticks_us(), t0) // 1000), min(32767, time.ticks_diff(t1, t0) // 100), min(32767, time.ticks_diff(t2, t1) // 100), min(32767, gap))
        if k % 300 == 299:
            f.close()                       # start the trial file again, or it fills the memory
            f = open(name, "w")
        beat = time.ticks_add(beat, BEAT_MS)
        wait = time.ticks_diff(beat, time.ticks_ms())
        if wait > 0:
            time.sleep_ms(wait)
        elif wait < -1000:
            beat = time.ticks_ms()
    b.heater(0)
    f.close()
    b.os.remove(name)
    for k, v in here.items():
        if v:
            t.check(k, wrong[k] == 0, "%d of %d rounds wrong" % (wrong[k], ROUNDS if k != "radio" else ROUNDS // 5), "fine alone but not here: look at its joints and at the battery")
    for k in range(ROUNDS):
        late[k] = log.v[0][k]
    late.sort()
    t.inside("slowest round", late[-1], 0, 1000, "ms", "", 0)
    t.note("half of the rounds took under %d ms, 99 of 100 under %d ms" % (late[len(late) // 2], late[len(late) * 99 // 100]))
    t.inside("slowest save of one line", max(log.v[2]) / 10, 0, 450, "ms", "the memory chip is slow. The flight code then saves once a second", 0)
    if here["radio"]:
        t.inside("longest gap between packets", longest, 900, 1200, "ms", "the rules ask for one every second", 0)
    t.inside("lowest battery reading", lowest, 3.4, 4.3, "V", "charge the battery")
    t.check("intense log", log.save() is not None)


b.run(b.Test("8_everything", "all parts at the same time"), (everything,))
