"""
Runs on the PC: reads the can's log and the laptop's file after a flight, a table flight (T10) or a fridge test (T4), and says what they prove and what they don't.
It needs nothing but Python.

    python check_flight.py flight_log.csv                         the can's log alone
    python check_flight.py flight_log.csv ground_2027-02-27.csv   and what the ground station heard, measured by its clock

Three things are kept apart, because they need different evidence: the seconds for which a pressure and a temperature arrived (main mission), the packets that
arrived (radio), and whether the log in the can is complete.
"""
import csv
import sys

HEALTH = ("pressure sensor: no answer", "pressure sensor stuck", "accelerometer: no answer", "accelerometer stuck", "a knock past 200 g", "light A: no answer", "light A: too bright",
          "light B: no answer", "light B: too bright", "thermistor A loose", "thermistor B loose", "log not saving", "radio: a packet didn't get out", "last flight not cleared", "heater not allowed",
          "DROP_TEST on")
AIR = ("BOOST", "DESCENT")


def num(v):
    return float(v) if v not in ("", None) else None


def read_can(path):
    """rows of the last flight or wait in the log: [(seconds since the first row, row as a dict)], knocks, restarts. After a restart the can's clock begins again, so
    its time is added on; how long the power was off isn't known, and none of it is added"""
    head, rows, knocks, restarts, base, last, first = None, [], [], [], 0.0, 0.0, True
    for line in open(path, encoding="utf-8", errors="replace"):
        q = line.rstrip("\r\n").split(",")
        if q[0] == "pkt_num":
            head = q
        elif q[0] == "RESTART":
            restarts.append((last, q[2] if len(q) > 2 else ""))
        elif q[0] == "SHOCK":
            knocks.append(q)
        elif head and len(q) == len(head):
            r = dict(zip(head, q))
            t = float(r["mission_time_ms"]) / 1000.0
            if rows and t + base < last - 5.0:
                base = last - t + 0.2
            last = t + base
            rows.append((last, r))
    return rows, knocks, restarts


def flight(rows):
    """(launch, top, touchdown) in seconds, None for what isn't in there. The touchdown is where the height stops changing, not where the can says LANDED"""
    air = [(t, r) for t, r in rows if r["state"] in AIR]
    if not air:
        return None, None, None
    begin = air[-1][0]
    for t, r in reversed(rows):                              # back to the last row from the pad
        if r["state"] == "PAD":
            break
        if r["state"] in AIR:
            begin = t
    h = [(t, num(r["rel_alt_m"])) for t, r in rows if t >= begin and num(r["rel_alt_m"]) is not None]
    if not h:
        return begin, None, None
    top = max(h, key=lambda q: q[1])
    end = None
    for t, v in reversed(h):
        if abs(v - h[-1][1]) > 5.0:
            break
        end = t
    return begin, top, end if end is not None and end > top[0] else None


def share(heard, start, end):
    """(worst, best) as (seconds with a fresh pressure and temperature, seconds in all), for every moment at which the flight may have begun and ended.
    heard: when such packets had arrived; start, end: (earliest, latest), everything in ms on the ground station's clock. The same as in ground_station.py"""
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


def on_the_ground(rows, heard):
    """puts the can's log on the ground station's clock: {row's time in the log: ms on the ground}, for every stretch between two restarts of which a packet was heard. Each
    packet is also a line of the log, with the same number, time and pressure, and it arrives 134 ms after it was made. So the time without power counts as well"""
    at, before = {}, None
    lines = {(r["pkt_num"], r["mission_time_ms"], r["pressure_pa"]): t for t, r in rows}
    parts = []
    for t, r in rows:
        ms = float(r["mission_time_ms"])
        if before is None or ms < before:
            parts.append([])
        before = ms
        parts[-1].append((t, ms))
    found = {lines[k]: float(r["heard_ms"]) - 134.0 for r in heard for k in [(r["pkt_num"], r["mission_time_ms"], r["pressure_pa"])] if k in lines}
    for p in parts:
        off = [found[t] - ms for t, ms in p if t in found]
        if off:
            at.update((t, ms + sorted(off)[len(off) // 2]) for t, ms in p)
    return at, found


def main(argv):
    out = []

    def say(text=""):
        out.append(text)
        print(text)

    rows, knocks, restarts = read_can(argv[0])
    if not rows:
        say("no readable lines in " + argv[0])
        return 1, out
    begin, top, down = flight(rows)
    flew = begin is not None
    pad = [(t, r) for t, r in rows if r["state"] == "PAD" and (not flew or t <= begin)]
    until = down if down is not None else rows[-1][0]

    # S1: the vial, over the whole time and not only in flight
    say("S1  Vial A at 21 to 23 C, from the first moment inside to %s" % ("the touchdown" if down is not None else "the last line"))
    a = [(t, num(r["chamber_a_c"])) for t, r in rows if t <= until and num(r["chamber_a_c"]) is not None]
    # The count begins with the first line inside: the can may only be loaded once it is there. From then on every line counts
    warm = next((i for i, (t, v) in enumerate(a) if 21.0 <= v <= 23.0 and (not flew or t <= begin)), None)
    if a and warm:
        say("    %.0f min of warming up before that, from %.1f C" % ((a[warm][0] - a[0][0]) / 60, a[0][1]))
        a = a[warm:]
    if a:
        span, inside = 0.0, 0.0
        for (t0, v), (t1, _) in zip(a, a[1:]):               # by time, because there are more lines in flight than on the pad
            d = min(t1 - t0, 15.0)
            span += d
            inside += d if 21.0 <= v <= 23.0 else 0.0
        say("    %.1f C at the start, lowest %.1f, highest %.1f. Inside for %.0f %% of %.0f min" % (a[0][1], min(v for _, v in a), max(v for _, v in a), 100 * inside / span if span else 0, span / 60))
        say("    " + ("NOT MET: it never got there before %s" % ("the launch" if flew else "the end") if warm is None else "MET" if all(21.0 <= v <= 23.0 for _, v in a) else "NOT MET: it left that range"))
    else:
        say("    no reading of vial A")
    wide = [t1 - t0 for (t0, _), (t1, _) in zip(pad, pad[1:])]
    if pad:
        say("    on the pad: %d lines in %.0f min%s" % (len(pad), (pad[-1][0] - pad[0][0]) / 60, ", but one gap of %.0f s" % max(wide) if wide and max(wide) > 15 else ""))
    volts = [num(r["battery_mv"]) for t, r in rows if num(r["battery_mv"])]
    duty = [num(r["heater_duty_pct"]) for t, r in rows if t <= until]
    say("    battery %.2f to %.2f V, heater on for %.0f %% on average, %d restart(s)" % (min(volts) / 1000, max(volts) / 1000, sum(duty) / len(duty), len(restarts)))

    if flew:
        fly = [(t, r) for t, r in rows if begin <= t <= until]
        total = int(until - begin) + 1
        good = {int(t - begin) for t, r in fly if num(r["pressure_pa"]) is not None and num(r["air_temp_c"]) is not None}
        gaps = [t1 - t0 for (t0, _), (t1, _) in zip(fly, fly[1:])]
        say("\nS2  The flight took %d s from the launch to %s" % (total, "the touchdown" if down is not None else "the last line: the touchdown can't be seen in this log"))
        cut = [t for t, _ in restarts if begin <= t <= until]
        whole = not cut and gaps and max(gaps) <= 0.45
        say("    log in the can: %s. Longest gap %.1f s, a pressure and a temperature in %d of %d seconds" % ("complete" if whole else "NOT complete", max(gaps) if gaps else 0, len(good), total))
        for t in cut:
            say("    the power failed about %.0f s after the launch. How long it was off isn't in this log, so the flight took longer than this. The ground station's clock has run on" % (t - begin))
        if len(argv) > 1:
            heard = [r for r in csv.DictReader(q for q in open(argv[1], encoding="utf-8", errors="replace") if q[:1].isdigit() or q.startswith("pkt_num")) if r.get("mission_time_ms", "").isdigit()]
            heard = [r for r in heard if (r.get("heard_ms") or "").isdigit()]
            at, found = on_the_ground(rows, heard)
            numbers = {r["pkt_num"] for t, r in fly}
            arrived = {r["pkt_num"] for t, r in fly if t in found}
            say("    radio: %d of %d packets arrived (%d %%)" % (len(arrived), len(numbers), 100 * len(arrived) // max(1, len(numbers))))
            first = next((r for t, r in fly if t == begin), None)
            pad_row = [t for t, r in rows if t < begin]
            if begin not in at or down is None or down not in at:
                say("    MAIN MISSION: can't be worked out, because %s" % ("nothing was heard from the can around the launch" if begin not in at else "the touchdown isn't in the log" if down is None else "nothing was heard from the can around the touchdown"))
            else:
                late = 400.0 if first and num(first["accel_g"]) is not None else 2_000.0                    # how long after the launch the can notices it
                if any(pad_row and pad_row[-1] <= t <= begin for t, _ in restarts):                        # the power was off around the launch
                    late = at[begin] - at[pad_row[-1]] if pad_row[-1] in at else 5_000.0
                start, end = (at[begin] - late, at[begin]), (at[down], at[down] + 900.0)                    # on the last 5 m it already counts as down, and the sensor lags a little
                shift = at[down] - next(float(r["mission_time_ms"]) for t, r in rows if t == down)
                hits = [float(k[1]) + shift for k in knocks if k[1].isdigit() and end[0] - 500.0 <= float(k[1]) + shift <= end[1] + 500.0]
                if hits:                                                                                   # the landing knock says it exactly, to the few ms that it took to fetch it
                    end = hits[0] - 100.0, hits[0]
                worst, best = share([float(r["heard_ms"]) for r in heard if r["pressure_pa"] and r["air_temp_c"]], start, end)
                say("    MAIN MISSION: about %d of %d seconds from the launch to the touchdown have a fresh pressure and temperature, by the ground station's clock" % ((worst[0] + best[0] + 1) // 2, (worst[1] + best[1] + 1) // 2))
                say("    that is " + verdict(worst, best))
        else:
            say("    main mission and radio: only the laptop's file can show them. Give it as the second name")

        f = [max(int(r[k] or 0) for t, r in fly) for k in ("flashes_a", "flashes_b")]
        blind = [sum(1 for t, r in fly if int(r["health"]) & bit) for bit in (0x40, 0x100)]
        say("\nS3  Flashes counted in flight: %d in vial A, %d in vial B" % tuple(f) + (". Too bright to measure in %d and %d lines, which don't count" % tuple(blind) if any(blind) else ""))
        if not any(f):
            say("    none is a result too, if the vials that stayed behind flash afterwards. It isn't a flash in flight")

        told = next(((t, r) for t, r in fly if r["legs_told"] == "1"), None)
        say("\nS5  " + ("The servo was told to open the legs at %s, %.1f s after the launch%s" % ("%s m" % told[1]["rel_alt_m"] if told[1]["rel_alt_m"] else "an unknown height", told[0] - begin, ", %.1f s after the top" % (told[0] - top[0]) if top else "") if told else "The servo was NOT told to open the legs"))
        say("    whether they opened and clicked, only a film or a look at the can shows")
        if top:
            say("    top: %.0f m, %.1f s after the launch" % (top[1], top[0] - begin))
        if knocks:
            k = knocks[-1]
            say("    landing knock: %s g, %s ms over 30 g, %s m/s lost%s" % (k[2], k[4], k[5], ". It hit the sensor's 200 g limit in %s readings, so force and speed are lower limits" % k[3] if k[3] != "0" else ""))
        else:
            say("    NO landing knock in the log")
    else:
        say("\nNo flight in this log")

    seen = 0
    for t, r in rows:
        if t <= until:
            seen |= int(r["health"] or 0)
    say("\nWarnings along the way: " + ("; ".join(w for i, w in enumerate(HEALTH) if seen >> i & 1) or "none"))
    for t, text in restarts:
        say("Restart after %.0f s: %s" % (t, text))
    return 0, out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:])[0])
