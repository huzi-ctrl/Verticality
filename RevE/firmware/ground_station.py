"""
CanSat Team Verticality - LoRa Ground Station Receiver (MicroPython, second main board)
Goes on the board as main.py, together with sx1278.py and the SAME settings.py as on the can: that is where the channel is set.

Decodes the 34-byte packets (parts.py says what is in them), checks their CRC, skips corrupted ones without crashing (PDR Test T7), and shows every packet
over USB. Values the can couldn't measure stay empty, so they can't be mistaken for measurements.
It keeps two copies on this board. If one of them fails, or the memory is full, it says so and everything else carries on. Both sit in the same chip, so the
copy that counts is the one on the laptop: laptop_log.py saves everything that is shown here.

Lines that start with # are for people:
  # READY / # NOT READY    on the pad: is everything on the can working? Only load it when it says READY
  # WRONG / # ALL WELL     whenever a sensor drops out or comes back
  # MAIN MISSION           after landing: how many seconds of the flight have a fresh pressure and temperature, by this board's own clock:
                           MET, NOT MET or TOO CLOSE TO CALL
  # RADIO                  after landing: how many of the packets sent from the air arrived
  # GO / NO GO             type g and Enter, just before the can goes into the rocket: is everything right at this moment, vial A included?
  # COUNT                  type c and Enter: how many of the next 50 packets arrive (test T7)
  # FIND                   how strong the can is and whether that got better or worse: turn the antenna and walk to where it gets stronger.
                           Every halving of the distance adds about 12 dB

Finding the can: after landing it also sends a slow beacon every 20 s, which can still be read when it is ten times weaker. A radio can only
listen to one of the two at a time. So once the can has been heard coming down and then goes quiet, this program takes turns between them by
itself. If it was never heard coming down, type f and Enter to start that. It never starts by itself before a flight, or it could miss part of the descent.
Start this program again before another flight.
"""

import select
import struct
import sys
import time
from machine import Pin, SPI
from settings import *
from sx1278 import SX1278

TELEM_STRUCT_FULL = "<HBIIhhhHHHBBHHHBH"
FRAME_LEN_BYTES = 34

FIND_AFTER_MS = 20_000                    # nothing heard for this long after it said it had landed: look for the slow beacon too
FIND_ANYWAY_MS = 60_000                   # the same if the last thing heard was from the air. Longer than the way down, so a gap doesn't cost live data
LISTEN_MS = {12: 24_000, 8: 6_000}        # and take turns: long enough for one beacon (every 20 s), then for one normal frame (every 4 s)
FAINTEST_DBM = {8: -126, 12: -136}        # about what the radio can still read
LOW_MV = 3900                             # don't start a flight on less than this

CSV_HEAD = ("pkt_num,state,mission_time_ms,pressure_pa,air_temp_c,chamber_a_c,chamber_b_c,light_a,light_b,peak_accel_g,rms_jerk_gps,battery_mv,"
            "heater_duty_pct,flashes_a,flashes_b,confirmed,legs_told,restarted,locked,health,rssi_dbm,snr_db,heard_ms")


def crc16_ccitt(data_bytes, poly=0x1021, init_val=0xFFFF):
    """Compute 16-bit CRC-CCITT over bytes 0..31 of the 34-byte frame."""
    crc = init_val
    for b in data_bytes:
        crc ^= (b & 0xFF) << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ poly) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def decode_telemetry_frame(raw_bytes):
    """
    Unpack and validate a 34-byte binary telemetry frame.
    Returns (dict_of_fields, True) if CRC-16 is valid, or (None, False) if corrupted. A value the can couldn't measure is None.
    A good CRC only says that the bytes arrived as they were sent. Whether the sensors behind them worked is what "health" says.
    """
    if len(raw_bytes) != FRAME_LEN_BYTES:
        return None, False
    (pkt_num, state, time_ms, pressure, air, a, b, light_a, health, light_b, flashes_a, flashes_b, peak, jerk, battery_mv, heater,
     rx_crc16) = struct.unpack(TELEM_STRUCT_FULL, raw_bytes)
    if crc16_ccitt(raw_bytes[:32]) != rx_crc16:
        return None, False
    cent = lambda v: None if v == -9900 else v / 100.0
    return {
        "pkt_num": pkt_num,
        "state": state & 7,
        "state_name": STATE_NAMES[state & 7] if state & 7 < 5 else "UNK_%d" % (state & 7),
        "restarted": state & RESTARTED != 0,
        "confirmed": state & CONFIRMED != 0,
        "legs_told": state & LEGS_TOLD != 0,
        "locked": state & LOCKED != 0,
        "mission_time_ms": time_ms,
        "pressure_pa": pressure or None,
        "air_temp_c": cent(air),
        "chamber_a_c": cent(a),
        "chamber_b_c": cent(b),
        "light_a": None if light_a == 65535 else light_a,
        "light_b": None if light_b == 65535 else light_b,
        "flashes_a": flashes_a,
        "flashes_b": flashes_b,
        "peak_accel_g": None if peak == 65535 else peak / 10.0,
        "rms_jerk_gps": None if jerk == 65535 else jerk,
        "battery_mv": battery_mv,
        "heater_duty_pct": heater,
        "health": health,
        "crc16": rx_crc16,
    }, True


def csv_line(d, rssi_dbm, snr_db, now_ms):
    n = lambda v, form="%d": "" if v is None else form % v
    return ",".join((
        str(d["pkt_num"]), d["state_name"], str(d["mission_time_ms"]), n(d["pressure_pa"]), n(d["air_temp_c"], "%.2f"), n(d["chamber_a_c"], "%.2f"),
        n(d["chamber_b_c"], "%.2f"), n(d["light_a"]), n(d["light_b"]), n(d["peak_accel_g"], "%.1f"), n(d["rms_jerk_gps"]), str(d["battery_mv"]),
        str(d["heater_duty_pct"]), str(d["flashes_a"]), str(d["flashes_b"]), str(int(d["confirmed"])), str(int(d["legs_told"])), str(int(d["restarted"])), str(int(d["locked"])),
        str(d["health"]), str(rssi_dbm), "%.1f" % snr_db, str(now_ms)))          # heard_ms: this board's clock, the one that the main mission is measured with


def words(health):
    """what is wrong, in words"""
    return [text for i, text in enumerate(HEALTH) if health >> i & 1]


def not_ready(d):
    """what speaks against a flight, in words"""
    bad = words(d["health"]) + (["battery at %d mV: charge it" % d["battery_mv"]] if d["battery_mv"] < LOW_MV else [])
    if not d["locked"]:
        bad.append("the servo hasn't locked the legs yet. Keep the can still")
    g = d["peak_accel_g"]
    if g is not None and not 0.6 < g < 1.6:
        bad.append("accelerometer says %.1f g. If the can stands still: switch it off, stand it upright, switch it on" % g)
    return bad


def last_look(d, age_ms):
    """the very last question before the can goes into the rocket, answered from the newest packet: GO or NO GO"""
    if d is None or age_ms > 10_000:
        return "# NO GO: nothing heard from the can in the last 10 seconds"
    bad = not_ready(d) if d["state"] == 1 else ["the can doesn't think that it stands on the pad (%s)" % d["state_name"]]
    a = d["chamber_a_c"]
    if a is None or not 21.0 <= a <= 23.0:
        bad.append("vial A %s, it has to be between 21 and 23 C" % ("can't be read" if a is None else "is at %.1f C" % a))
    if bad:
        return "# NO GO: " + "; ".join(bad)
    return "# GO: no faults, legs locked, battery %d mV, vial A at %.1f C" % (d["battery_mv"], a)


def decode_beacon(raw_bytes):
    """(number, battery in mV, minutes since landing) of a 10-byte find-me beacon, or None."""
    if len(raw_bytes) != 10 or raw_bytes[:2] != b"VB":
        return None
    count, battery_mv, minutes, crc = struct.unpack("<HHHH", raw_bytes[2:])
    return (count, battery_mv, minutes) if crc == crc16_ccitt(raw_bytes[:8]) else None


class Finder:
    """Warmer or colder: how strong the can comes in, against the reading before."""

    def __init__(self):
        self.last = None
        self.best = None

    def line(self, rssi_dbm, snr_db, sf):
        dbm = rssi_dbm + min(0.0, snr_db)          # under the noise the chip reports the noise, and snr says how far under it is
        spare = int(round(dbm - FAINTEST_DBM[sf]))
        step = "" if self.last is None else "warmer" if dbm > self.last + 3 else "colder" if dbm < self.last - 3 else "same"
        self.best = dbm if self.best is None else max(self.best, dbm)
        self.last = dbm if self.last is None else (self.last + dbm) / 2       # two readings in the same place can differ by a few dB
        bar = "#" * max(0, min(40, int((dbm + 140) / 2)))
        return "# FIND %4d dBm  %-40s %-6s best %d, %d dB to spare" % (round(dbm), bar, step, round(self.best), spare)


class Copy:
    """One copy of everything on this board's own memory. It may fail without stopping anything else."""

    def __init__(self, name):
        self.name, self.f = name, None
        try:
            self.f = open(name, "a")
        except OSError as e:
            self.stop(e)
        self.write(CSV_HEAD)

    def stop(self, e):
        self.f = None
        print("# %s STOPPED (%s). Receiving goes on. Save what the laptop shows" % (self.name, e))

    def write(self, line):
        if self.f is None:
            return
        try:
            self.f.write(line + "\n")
            self.f.flush()
        except OSError as e:
            self.stop(e)


def share(heard, start, end):
    """(worst, best) as (seconds with a fresh pressure and temperature, seconds in all), for every moment at which the flight may have begun and ended.
    heard: when such packets had arrived; start, end: (earliest, latest), everything in ms on the ground station's clock"""
    worst = best = None
    for s in range(int(start[0]), int(start[1]) + 1, 50):
        bins = sorted(set((int(t - s) // 1000, t) for t in heard if t >= s))
        for e in range(int(end[0]), int(end[1]) + 1, 50):
            total, good, last = int(e - s) // 1000 + 1, 0, -1
            for b, t in bins:
                if t > e:
                    break
                if b != last:
                    good, last = good + 1, b
            if worst is None or good * worst[1] < worst[0] * total:
                worst = (good, total)
            if best is None or good * best[1] > best[0] * total:
                best = (good, total)
    return worst, best


def verdict(worst, best):
    """in words. 80 % are needed"""
    enough = lambda q: q[0] * 100 >= 80 * q[1]
    p = tuple(100.0 * q[0] / q[1] for q in (worst, best))
    return ("%.0f %%" % p[0] if p[1] - p[0] < 0.5 else "%.0f to %.0f %%" % p) + ", 80 are needed: " + ("MET" if enough(worst) else "NOT MET" if not enough(best) else "TOO CLOSE TO CALL")


class Score:
    """How the main mission went, by this board's own clock. The can's clock starts again after a power cut, so it can't be the measure.
    The flight goes from the launch to the touchdown, and every second of it counts once if a fresh pressure and air temperature arrived in it. Packets only come
    every now and then, so the launch was somewhere between the last one from the pad and the first one from the air, and the touchdown between the last one
    with a changing pressure and the first one without. All of these moments are tried. If they don't agree, the result says so. check_flight.py knows the two
    moments from the can's log and says the same with a smaller range.
    Three things that belong apart: seconds covered (the main mission), packets that arrived (the radio), and the log in the can, which nobody knows yet."""

    LIKE_PA = 60.0                         # 5 m: this near to where it ended up, it lies on the ground
    FAR_MS = 5_000                         # nothing heard for this long before the first packet from the air: then the launch itself was missed
    AIR_MS = 134                           # a packet arrives this long after it was made

    def __init__(self):
        self.pad = None                    # when the last packet from the pad was made, and how late the can may notice a launch
        self.clear()

    def clear(self):
        self.first_ms, self.seen = None, []     # seen: (ms since the first one, pressure or None, fresh pressure and temperature?) of every packet from the air
        self.start = None                  # the launch: (earliest, latest), in ms before the first packet from the air arrived. None: it was missed
        self.numbers, self.sent, self.got = None, 0, 0

    def count(self, n):
        """packets sent and packets that arrived, from their numbers. After a restart of the can they begin again at 0"""
        last = self.numbers
        self.numbers = n
        self.got += 1
        step = 1 if last is None else (n - last) & 0xFFFF
        self.sent += step if 0 < step < 1000 else 1

    def add(self, d, now_ms):
        """returns the result as text once it has landed"""
        if d["state"] in (2, 3) or d["state"] == 0 and self.first_ms is not None:      # 0: the can has just restarted, in the air
            if self.first_ms is None:
                self.first_ms = now_ms
                if self.pad is not None and time.ticks_diff(now_ms, self.pad[0]) <= self.FAR_MS:
                    self.start = time.ticks_diff(self.pad[0], now_ms) - self.pad[1], -self.AIR_MS
            self.count(d["pkt_num"])
            fresh = d["pressure_pa"] is not None and d["air_temp_c"] is not None
            if len(self.seen) < 600:       # eight minutes
                self.seen.append((time.ticks_diff(now_ms, self.first_ms), d["pressure_pa"], fresh))
        elif d["state"] == 1:
            self.pad = time.ticks_add(now_ms, -self.AIR_MS), 500 if d["peak_accel_g"] is not None else 2_000      # without the accelerometer it has to climb first
            if self.first_ms is not None:
                self.clear()               # it was only a knock
        elif d["state"] == 4 and self.first_ms is not None:
            text = self.result(d, time.ticks_diff(now_ms, self.first_ms))
            self.clear()
            return text

    def result(self, d, at):
        """the text. Everything that isn't known is said, not guessed"""
        down, last, rest = d["pressure_pa"], None, at
        if down is not None:
            for t, p, _ in reversed(self.seen):        # back to the last packet that was made while it still fell
                if p is not None and abs(p - down) > self.LIKE_PA:
                    last = t
                    break
                if p is not None:
                    rest = t
        radio = "\n# RADIO: %d of %d packets from the air arrived (%d %%)\n# The log in the can is a third thing: check_flight.py says whether it is complete" % (self.got, self.sent, 100 * self.got // max(1, self.sent))
        heard = [t for t, _, fresh in self.seen if fresh]
        if self.start is None or last is None:         # one end of the flight is missing: say what there is, but no verdict
            end = self.seen[-1][0] if last is None else rest
            good = len(set(t // 1000 for t in heard if t <= end))
            return "# MAIN MISSION: %d of %d seconds from the %s to the %s have a fresh pressure and temperature. %s, so the share of the whole flight is not known" % (
                good, end // 1000 + 1, "launch" if self.start else "first packet from the air", "last packet from the air" if last is None else "touchdown",
                "The launch was missed" if self.start is None else "Without a pressure the touchdown is not known") + radio
        worst, best = share(heard, self.start, (last - self.AIR_MS, rest - self.AIR_MS + 500))      # 500: on the last 5 m it already counts as down
        return "# MAIN MISSION: about %d of %d seconds from the launch to the touchdown have a fresh pressure and temperature. %s" % (
            (worst[0] + best[0] + 1) // 2, (worst[1] + best[1] + 1) // 2, verdict(worst, best)) + radio


class Tally:
    """Test T7: how many of 50 packets that were sent have arrived. Type c and Enter to begin. Counting until 50 have arrived would hide the lost ones,
    so this goes by the numbers the can gives them"""

    def __init__(self):
        self.first, self.got = None, None

    def begin(self):
        self.first, self.got = None, set()
        return "# COUNT: begins with the next packet, 50 in all"

    def add(self, n):
        if self.got is None:
            return
        if self.first is None:
            self.first = n
        k = (n - self.first) & 0xFFFF
        if k < 50:
            self.got.add(k)
        if k >= 49:
            got, self.got = len(self.got), None
            return "# COUNT: %d of 50 arrived (%d %%), %s" % (got, 2 * got, "enough" if got >= 48 else "48 are needed")


def start_radio(spi):
    """tries until the radio answers"""
    while True:
        try:
            lora = SX1278(spi, cs=Pin(PIN_RA_CS, Pin.OUT, value=1), rst=Pin(PIN_RA_RESET, Pin.OUT, value=1), dio0=Pin(PIN_RA_DIO0, Pin.IN), freq_mhz=LORA_FREQ_MHZ)
            lora.start_rx_continuous()
            return lora
        except Exception as e:
            print("# RADIO:", e, "- trying again")
            time.sleep_ms(1000)


def main():
    led = Pin(PIN_STATUS_LED, Pin.OUT, value=0)
    spi0 = SPI(0, baudrate=4_000_000, polarity=0, phase=0, sck=Pin(PIN_RA_SCLK), mosi=Pin(PIN_RA_MOSI), miso=Pin(PIN_RA_MISO))
    lora = start_radio(spi0)
    print("CanSat Ground Station listening on channel %d: %.3f MHz (SF8, BW125kHz, CR4/5, 34B binary+CRC16)..." % (LORA_CHANNEL, LORA_FREQ_MHZ))
    print(CSV_HEAD)
    copies = [Copy("ground_log_primary.csv"), Copy("ground_log_backup.csv")]

    crc_errors = 0
    finder, score, tally = Finder(), Score(), Tally()
    sf = 8
    last_state = last_health = last_locked = None
    said_ready_ms = None
    flown = False                              # heard coming down or after landing, since this program was started
    asked = False                              # somebody typed f
    hinted = False
    beacon_ms = None                           # when the last beacon came in
    latest = None                              # the newest packet
    keys = select.poll()
    keys.register(sys.stdin, select.POLLIN)
    heard_ms = turn_ms = checked_ms = time.ticks_ms()
    while True:
        key = sys.stdin.read(1) if keys.poll(0) else ""
        if key in ("c", "C"):
            print(tally.begin())
        elif key in ("g", "G"):
            print(last_look(latest, time.ticks_diff(time.ticks_ms(), heard_ms)))
        elif key in ("f", "F") and not asked:
            asked = True
            print("# looking for the slow beacon too, whenever nothing else comes in")
        try:
            res = lora.receive_packet()
        except Exception as e:
            print("# RADIO:", e)
            res, checked_ms = None, time.ticks_add(time.ticks_ms(), -60_000)
        now_ms = time.ticks_ms()
        quiet_ms = time.ticks_diff(now_ms, heard_ms)
        if res is None and time.ticks_diff(now_ms, checked_ms) > 5_000:        # has our own radio forgotten its settings?
            checked_ms = now_ms
            if not lora.settings_ok():
                print("# RADIO: set up again")
                lora = start_radio(spi0)
                sf, turn_ms = 8, now_ms
        if quiet_ms > FIND_ANYWAY_MS and not (flown or asked or hinted):
            hinted = True
            print("# nothing heard for a minute. If it has flown already, type f and Enter to look for its slow beacon too")
        hunting = asked or (flown and quiet_ms > (FIND_AFTER_MS if last_state == 4 else FIND_ANYWAY_MS))
        if res is None and hunting and time.ticks_diff(now_ms, turn_ms) > LISTEN_MS[sf]:
            sf = 20 - sf                       # 8 <-> 12
            lora.set_spreading(sf)
            lora.start_rx_continuous()
            turn_ms = now_ms
            if sf == 12 and (beacon_ms is None or time.ticks_diff(now_ms, beacon_ms) > 30_000):
                print("# nothing heard for %d s, looking for the slow beacon" % ((quiet_ms if beacon_ms is None else min(quiet_ms, time.ticks_diff(now_ms, beacon_ms))) // 1000))
        if res is not None:
            raw_bytes, rssi_dbm, snr_db = res
            led.value(1)
            beacon = decode_beacon(raw_bytes)
            if beacon:
                print(finder.line(rssi_dbm, snr_db, sf))
                print("# beacon %d, battery %d mV, on the ground for %d min" % beacon)
                led.value(0)
                beacon_ms = now_ms
                turn_ms = time.ticks_add(now_ms, -LISTEN_MS[12] - 1)      # try the normal frames next: they come more often
                continue
            decoded, ok = decode_telemetry_frame(raw_bytes)
            if not ok:
                crc_errors += 1
                print(f"# CRC/LEN ERROR (count={crc_errors}, len={len(raw_bytes)}, RSSI={rssi_dbm})")
            else:
                line = csv_line(decoded, rssi_dbm, snr_db, now_ms)
                print(line)                    # first the laptop, then this board's own copies
                for c in copies:
                    c.write(line)
                heard_ms = turn_ms = now_ms
                latest = decoded
                hinted = False
                last_state, health = decoded["state"], decoded["health"]
                if health != last_health:
                    print("# WRONG: " + "; ".join(words(health)) if health else "# ALL WELL")
                if last_state == 1 and (said_ready_ms is None or health != last_health or decoded["locked"] != last_locked or time.ticks_diff(now_ms, said_ready_ms) > 30_000):
                    said_ready_ms = now_ms
                    bad = not_ready(decoded)
                    print("# NOT READY: " + "; ".join(bad) if bad else "# READY")
                last_health, last_locked = health, decoded["locked"]
                try:                           # sums may go wrong, receiving may not
                    result = score.add(decoded, now_ms)
                    if result:
                        print(result)
                    result = tally.add(decoded["pkt_num"])
                    if result:
                        print(result)
                except Exception as e:
                    print("# SCORE: can't be worked out (%s). Receiving goes on" % e)
                    score.clear()
                flown = flown or last_state >= 3       # not 2: a knock while it is loaded into the rocket shows as BOOST for some seconds
                if asked or (flown and last_state not in (2, 3)):
                    print(finder.line(rssi_dbm, snr_db, sf))
            led.value(0)
        time.sleep_ms(10)


if __name__ == "__main__":
    main()
