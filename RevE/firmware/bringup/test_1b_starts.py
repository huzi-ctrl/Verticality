"""
TEST 1b, a hundred switch-ons. Does the board start every single time, also in the cold? Does the switch stand the current of a switch-on? How long does the clock crystal need?
RUN IT TWICE. Do test 5b before it, and once more after it.

THE FIRST RUN puts a small counting program on the board. Then pull out the USB lead and
  - 80 times on the table, with the load of test 5b still on R8: switch on, wait until the green light has blinked and stays dark (3 s), switch off, count to three.
  - take the load off. Board and battery into a closed freezer bag, an hour in the fridge, then 20 more times, through the bag.
    Open the bag only when everything is warm again, or water settles on the board.
THE SECOND RUN reads what the board has counted and takes the counting program off again. If there was a flight code on the board, it comes back.
You can stop in between and go on another day: the board keeps the count.

starts.csv has one line for each start: chip temperature, battery, how far the battery gave way, and how long the crystal took. To time it, the board
stops its own crystal for a moment and runs on its second clock, which needs none. That costs one quick restart, the short dark moment in between.
"""
import os

import bench as b

COLD, ALL = 20, 100         # so many starts in the fridge, and so many in all. For the ground station's board 20, 20 will do
COLDER = 8                  # a start is a cold one if the chip is at least so many degrees colder than it was at the first run
NAME, KEEP, MINE = "starts.csv", "main_keep.py", "# test 1b"

COUNTER = MINE + '''. Counts switch-ons and times the clock crystal. test_1b_starts.py has put it here and takes it off again
import time
import machine
from machine import ADC, Pin, mem32

DOG, NAME, MARK = 0x40058000, "/starts.csv", 0x57A4
led = Pin(25, Pin.OUT, value=1)


def put(text):
    with open(NAME, "a") as f:
        f.write(text)


def tail():
    with open(NAME, "rb") as f:
        f.seek(max(0, f.seek(0, 2) - 90))
        return f.read()


def mean(adc):
    return sum(adc.read_u16() for _ in range(200)) / 200 / 65535 * 3.3


def ring():
    """kHz of the chip's second clock, counted against the crystal while that is still running"""
    f, t0 = 0x40008080, time.ticks_ms()
    for at, v in ((0, 12000), (16, 10), (4, 0), (8, 0x1FFFFFF), (20, 3)):
        mem32[f + at] = v
    while not mem32[f + 24] & 16:
        if time.ticks_diff(time.ticks_ms(), t0) > 50:
            return 0
    return mem32[f + 28] >> 5 & 0x1FFFFFF


@micropython.viper
def crystal(tries: int, khz: int):
    """Stops the crystal, starts it again and measures until it beats in time. One tick of the timer is 12 beats of the second clock. Ends with a restart of the chip"""
    ck = ptr32(0x40008000)
    xo = ptr32(0x40024000)
    tm = ptr32(0x40054000)
    dog = ptr32(0x40058000)
    psm = ptr32(0x40010000)
    beat = khz * 17 // 9600
    low = beat * 2 // 3
    high = beat * 3 // 2 + 4
    last = khz * 100 // 12
    rest = khz * 40 // 12
    slowest = 0
    flag = 0
    ck[15] = 0
    while int(ck[17]) & 1 == 0:
        pass
    ck[12] = 0
    while int(ck[14]) & 1 == 0:
        pass
    for _ in range(tries):
        xo[0] = 0xD1EAA0
        t0 = int(tm[10])
        while int(tm[10]) - t0 < rest:
            pass
        xo[3] = 1
        t0 = int(tm[10])
        xo[0] = 0xFABAA0
        good = 0
        begin = last
        ready = last
        while good < 3:
            t1 = int(tm[10])
            if t1 - t0 >= last:
                begin = last
                break
            if ready == last:
                if (int(xo[1]) >> 31) & 1 == 1:
                    ready = t1 - t0
            xo[7] = 255
            d = 0
            while d < 60:
                if int(xo[7]) & 255 == 0:
                    break
                d = int(tm[10]) - t1
            if d < low:
                good = 0
            elif d > high:
                good = 0
            else:
                if good == 0:
                    begin = t1 - t0
                good += 1
        if begin > slowest:
            slowest = begin
        if ready > flag:
            flag = ready
        t0 = int(tm[10])
        while int(tm[10]) - t0 < rest >> 2:
            pass
    dog[4] = slowest
    dog[5] = flag
    dog[7] = 0
    dog[3] = 0x57A4
    psm[2] = 0x1FFFC
    one = 1
    dog[0] = one << 31
    while True:
        pass


def switched_on():
    end = tail()
    if not end.endswith(b"\\n"):                # the last start was cut off before its line was complete
        put("?,?\\n")
        end += b"?,?"
    why = mem32[0x40064008]
    chip, bat = ADC(4), ADC(Pin(26))
    t, v = 27 - (mean(chip) - 0.706) / 0.001721, mean(bat) * 2
    load = Pin(8, Pin.OUT, value=1)             # a third of a second. That does no harm, whatever is on R8
    time.sleep_ms(300)
    w = mean(bat) * 2
    load.value(0)
    put("%s,%.1f,%.3f,%.0f," % ("run pin" if why & 0x10000 and not why & 0x100 else "on", t, v, (v - w) * 1000))
    frame = mem32[0x50110048]
    time.sleep_ms(5)
    if mem32[0x50110048] != frame:              # a PC is on the lead. It would lose the board
        put("pc,pc\\n")
        return
    khz = 0 if end.count(b"?") >= 4 else ring()
    if 1500 < khz < 20000:
        mem32[DOG + 24] = khz
        machine.disable_irq()
        crystal(4, khz)
    put("-,-\\n")


if mem32[DOG + 12] == MARK:                     # the restart after the crystal was timed
    mem32[DOG + 12] = 0
    put("%.2f,%.2f\\n" % (mem32[DOG + 16] * 12 / mem32[DOG + 24], mem32[DOG + 20] * 12 / mem32[DOG + 24]))
else:
    switched_on()
for k in range(4):
    led.value(k & 1)
    time.sleep_ms(200)
led.value(0)
'''


def is_ours():
    try:
        with open("/main.py") as f:
            return f.readline().startswith(MINE)
    except OSError:
        return False


def starts():
    """Every start as (cold or not, the fields of its line), and how many of them came after the last first run"""
    out, room, last = [], None, 0
    for line in b.lines_of(NAME):
        p = line.split(",")
        if p[0] == "room":
            room, last = float(p[1]), len(out)
        elif len(p) == 6 and room is not None:
            out.append((float(p[1]) <= room - COLDER, p))
    return out, len(out) - last


def median(v):
    return sorted(v)[len(v) // 2]


# ---------------------------------------------------------------- the first run
def put_on(t):
    if "main.py" in os.listdir("/"):
        os.rename("/main.py", "/" + KEEP)
    new = NAME not in os.listdir("/")
    with open("/" + NAME, "a") as f:
        if new:
            f.write("why,chip_C,battery_V,gives_way_mV,crystal_ms,crystal_ready_ms\n")
        f.write("room,%.1f,%.3f,,,\n" % (b.chip_temp(), b.battery(256)))
    with open("/main.py", "w") as f:
        f.write(COUNTER)
    t.check("the counting program is on the board", is_ours())


def your_turn(t):
    have, _ = starts()
    cold = sum(c for c, _ in have)
    t.note("so far %d starts, %d of them cold. It needs %d, %d of them cold" % (len(have), cold, ALL, COLD))
    t.check("switch-ons", None, "your turn: USB lead out, then on and off as it says at the top of this test. Afterwards run it again")


# ---------------------------------------------------------------- the second run
def every_time(t):
    have, new = starts()
    if new < 2:
        t.check("the board has started every time", None, "nothing counted yet: USB lead out, then switch on and off")
        raise b.Stop("nothing to look at")
    a = b.ask("Did the green light come on EVERY single time? y or n", 180)
    said = b.number("How many times have you switched it on since the first run? Leave out this last time, with the USB lead in", 180)
    ok = None if a is None or said is None else a.startswith("y") and abs(said - (new - 1)) <= 2
    t.check("the board has started every time", ok, "it has counted %d, you %s" % (new - 1, "nothing" if said is None else "%.0f" % said),
            "only in the cold? Take capacitor C10 off (map of the small parts) and do the cold ones again. On the table: battery plug, switch, C22")
    odd = sum(p[0] != "on" for _, p in have)
    t.check("nothing else restarted it", odd == 0, "%d times by the RUN pin" % odd, "RUN is between SWDIO and GP16: a bridge or dirt at U1")


def crystal(t):
    """The oscillator gets stronger with room to spare: by the simulation it still has three times what it needs if it takes 10 ms"""
    have, _ = starts()
    ms = [(c, float(p[4]), float(p[5])) for c, p in have if p[4][:1].isdigit()]
    if len(ms) < 5 and sum(p[4] == "pc" for _, p in have) > len(have) / 2:
        t.check("clock crystal", None, "the USB lead was in nearly every time. Five more in the cold without it, please")
        return
    if len(ms) < 5 or min(min(q[1:]) for q in ms) > 99:
        t.check("clock crystal", True, "couldn't be timed here. The count above has to do")
        return
    i = 1 if min(q[1] for q in ms) < 99 else 2
    cold, warm = [q[i] for q in ms if q[0]], [q[i] for q in ms if not q[0]]
    t.inside("clock crystal beats after, at worst", max(cold + warm), 0.02, 10, "ms", "too weak a swing. Take capacitor C10 off (map of the small parts), nothing else, and do this test again")
    t.note("usually %s ms on the table, %s ms in the cold" % ("%.1f" % median(warm) if warm else "?", "%.1f" % median(cold) if cold else "?"))


def contact(t):
    """With the load on R8 every start also shows how far the battery gives way at 0.8 A"""
    v = [float(p[3]) for c, p in starts()[0] if not c and float(p[3]) > 100]
    n = max(3, len(v) // 5)
    if len(v) < 0.4 * ALL:
        t.check("the switch", True, "the load was on for %d starts only. Test 5b has to show the rest" % len(v))
        return
    t.inside("gives way more at the end by", median(v[-n:]) - median(v[:n]), -80, 50, "mV", "the contact is getting worse: use the second switch", 0)
    t.inside("worst single start", max(v) - median(v), 0, 80, "mV over the usual", "a contact that sometimes closes badly: use the second switch", 0)


def enough(t):
    have, _ = starts()
    cold = sum(c for c, _ in have)
    t.check("%d cold ones" % COLD, True if cold >= COLD else None, "%d so far" % cold)
    t.check("%d in all" % ALL, True if len(have) >= ALL else None, "%d so far" % len(have))
    if t.failed:
        old = b._new_file("starts_old")
        os.rename("/" + NAME, "/" + old)
        t.note("the count is put away as %s. After the repair begin again" % old)
    elif t.skipped:
        t.note("the counting program stays on the board and keeps the count. Do what is missing, then run this test again")
        return
    os.remove("/main.py")
    if KEEP in os.listdir("/"):
        os.rename("/" + KEEP, "/main.py")
    t.check("the counting program is off again", not is_ours(), "the program from before is back as main.py" if "main.py" in os.listdir("/") else "")


if is_ours():
    b.run(b.Test("1b_starts", "what has the board counted?"), (every_time, crystal, contact, enough))
else:
    b.run(b.Test("1b_starts", "a hundred switch-ons, the first run"), (put_on, your_turn))
