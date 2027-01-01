"""
TEST 4, the radio (U5, Ra-02), without a ground station.
THE SPRING ANTENNA HAS TO BE CLIPPED ON. Sending without one can damage the radio, so it asks first. Not the directional antenna: with that one
10 mW from the radio would be stronger in the air than the law allows. The ground station may use it because it only listens.
It proves that the radio obeys and really sends for as long as it should. Whether anything arrives needs the second board.
Sends about 3 s in all at 10 mW, far below the 10 % of an hour that is allowed.
"""
import time

import bench as b

r = b.Radio()
found = {"antenna": False}


def answers(t):
    r.reset()
    ids = [r.read(0x42) for _ in range(200)]
    t.check("chip answers", ids.count(0x12) == 200, "0x%02X, %d of 200 right" % (ids[0], ids.count(0x12)), b.silent(ids[0]))
    if not ids.count(0x12):
        raise b.Stop("the radio doesn't answer")


def wires(t):
    r.start()
    t.check("4 million bits a second", (w := r.echo(0x39, 1000)) == 0, "%d of 1000 wrong" % w, "loose joint on SCK, MOSI or MISO")
    r.write(0x39, 0x34)
    r.reset()
    t.check("reset wire", r.read(0x39) == 0x12, "sync word 0x%02X" % r.read(0x39), "the RESET joint, pad 4")


def quiet(t):
    """Listens on the five channels we may use. The one with the lowest numbers is the best to ask for on launch day"""
    best = None
    for i, mhz in enumerate(r.CHANNELS):
        mean, top = r.noise(mhz)
        t.note("channel %d, %.3f MHz: %.0f dBm on average, %.0f at most" % (i, mhz, mean, top))
        best = min(best or (99, 0), (mean, i))
    t.inside("background noise", best[0], -140, -85, "dBm", "very strong: something nearby is sending, or the antenna plug isn't on", 0)


def antenna(t):
    a = b.ask("Is the spring antenna clipped on, not the directional one? y or n", 60)
    found["antenna"] = bool(a and a.startswith("y"))
    t.check("antenna is on", found["antenna"] or None, "" if found["antenna"] else "so nothing is sent")


def sends(t):
    if not found["antenna"]:
        t.check("sends 10 packets", None)
        return
    r.start()
    want, times, wire = r.airtime(34), [], 0
    for k in range(10):
        r.load(bytes([k]) * 34)
        r.go()
        ms, w = r.sent()
        if ms:
            times.append(ms)
        wire += w
        if k == 2 and not times:
            break
        time.sleep_ms(300)
    t.check("sends 10 packets", len(times) == 10, "%d finished" % len(times), "the radio starts but never finishes: weak 3.3 V, look at U3 and C12")
    if times:
        t.inside("time on air", sum(times) / len(times), want - 3, want + 5, "ms", "wrong speed setting, or one of the two crystals is off", 1)
    if not times:
        raise b.Stop("it never finishes a packet")
    t.check("DIO0 wire", wire == 10, "%d of 10" % wire, "pad 5 of the radio. The flight code doesn't need it")
    r.start(sf=12)
    r.load(b"VBbeacon!!")
    r.go()
    ms, _ = r.sent(4000)
    t.inside("find-me beacon, slow", ms, r.airtime(10) - 15, r.airtime(10) + 15, "ms", digits=0)


def supply(t):
    """What sending does to the 3.3 V and to the battery"""
    if not found["antenna"]:
        t.check("3.3 V while it starts to send", None)
        return
    r.start()
    r.load(b"U" * 34)
    dip = b.rail_dip(r.go, 5000)
    r.sent()
    t.inside("3.3 V while it starts to send", dip, 0, 250, "mV dip", "U3 or C12: a cold joint shows here first", 0)
    r.load(b"U" * 34)
    r.go()
    time.sleep_ms(int(r.airtime(34)) - 25)          # the readings begin before the packet ends and go on after it
    jump = b.rail_jump(lambda: None, 9000)
    r.sent()
    t.inside("3.3 V when it stops sending", jump, 0, 250, "mV jump", "C12 or U3. The main chip can take 3.63 V at most", 0)
    before = b.battery()
    r.load(b"U" * 34)
    r.go()
    time.sleep_ms(60)
    during = b.battery()
    r.sent()
    t.inside("battery while it sends", (before - during) * 1000, -15, 80, "mV less", "thin or badly joined battery wires", 0)


def remembers(t):
    """Fifty times the set-up from nothing. A cold joint fails now and then"""
    bad = 0
    for _ in range(50):
        r.start()
        bad += (r.read(0x06), r.read(0x07), r.read(0x08), r.read(0x09), r.read(0x1D), r.read(0x1E)) != (0x6C, 0x4B, 0x33, 0x88, 0x72, 0x84)
    r.write(0x01, 0x80)
    t.check("set up 50 times", bad == 0, "%d went wrong" % bad)


b.run(b.Test("4_radio", "Ra-02 on U5, no ground station needed"), (answers, wires, quiet, antenna, sends, supply, remembers))
