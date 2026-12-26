"""Flies the can's own program on this PC: the real main.py, sensors.py and sx1278.py in firmware/ run unchanged against pretend chips, a pretend clock and a pretend flight.

python flight_sim.py            every case
python flight_sim.py <case>     one of them. OFF=3,-3,3 in front: an accelerometer whose zero is that many g off on x, y and z (0.4 is typical, 6 the most its data sheet allows)
The flight is made up but typical: 12 g for 0.7 s, up to about 317 m, then 11.5 m/s down under the parachute (the PDR's speed).
"""
import json, math, os, struct, subprocess, sys, time, types
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, '..', 'out', 'flight')
CODE = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'firmware')); OFF = [float(q) for q in os.environ.get('OFF', '0.4,-0.4,0.4').split(',')]
CASES = dict(normal='Everything works', cold='Switched on, first height read too soon', knock='Knocked on the ground, then carried 6 m down', wire='A light sensor wire comes loose at burn-out', nobmp='Pressure sensor missing',
             bmpdies='Pressure sensor stops 2 s into the flight', puff='Ejection charge puffs into the pressure sensor', power='Power lost for 1 s in the air', ntc='Heater\'s thermistor unplugged', full='Memory full',
             drone='Lifted slowly by a drone, then dropped', weather='Two hours on the pad while the weather changes', shake='Shaken hard by hand on the ground',
             noacc='Accelerometer missing', noradio='Radio missing', nolight='Both light sensors missing', stuck='Pressure sensor freezes at one number', nochute='Parachute fails, falls at 29 m/s', low='Weak rocket, only about 95 m up', high='Strong rocket, over 500 m up',
             gust='Windy: the pressure jumps about by 4 m', reset='Restarts on the pad 5 s before lift-off', lowbatt='Battery nearly empty, 3.45 V', bump='Power lost for 1 s as it hits the ground', forgot='Last flight never cleared from its memory', wait='Nobody finds it for two hours', forgets='Landing makes the radio forget its settings')
LIFT = dict(weather=7200e3).get; SITE = 100.0


def on_air(sf, n):
    """ms one LoRa packet of n bytes takes: 125 kHz, 4/5, 8 symbols of preamble (Semtech's formula)"""
    T = 2 ** sf / 125; slow = sf >= 11; return (12.25 + 8 + max(math.ceil((8 * n - 4 * sf + 44) / (4 * (sf - 2 * slow))) * 5, 0)) * T


def fly(case):
    T, BOOT, FED, LAST = [0.0], [0.0], [None], []; lift = LIFT(case, 60e3); real_sleep = time.sleep
    class Stop(Exception): pass
    class Reboot(BaseException): pass
    g = 9.81; acc, tb = dict(low=5.6, high=14.).get(case, 11.) * g, .7; v0 = acc * tb; h0 = .5 * acc * tb * tb; tc = v0 / g; top = h0 + v0 * v0 / 2 / g; down = 29. if case == 'nochute' else 11.5; end = lift + (tb + tc + top / down + 20) * 1e3; cut = [lift + 12e3] if case == 'power' else [lift - 5e3] if case == 'reset' else []
    if case == 'drone': top, end = 120.0, lift + (120 / 3 + 5 + 120 / down + 20) * 1e3
    if case in ('knock', 'shake'): end = 100e3

    end += {'gust': 200e3, 'bmpdies': 200e3, 'stuck': 200e3, 'bump': 80e3, 'wait': 7200e3}.get(case, 40e3 if case not in ('knock', 'shake') else 0); FLEW = [case == 'forgot']
    land = lift + (45 + 120 / down if case == 'drone' else tb + tc + top / down) * 1e3 if case not in ('knock', 'shake') else 1e18                    # touchdown: 449 g for 2.6 ms, the PDR's 15 mm of turf
    if case == 'drone': top = 120.0
    if case == 'bump': cut = [land + 1]

    def true(ms):
        """height above the pad (m) and what the accelerometer feels (g)"""
        t = (ms - lift) / 1000
        if 0 <= ms - land < 2.6: return 0, 449
        if case == 'knock': return -6 * min(1, max(0, (ms - 50e3) / 10e3)), 5.0 if 40e3 <= ms < 40.3e3 else 1.0
        if case == 'shake': return .3 * math.sin(ms / 60), abs(6 * math.sin(ms / 60)) if 40e3 <= ms < 46e3 else 1.0
        if t < 0: return 0, 1
        if case == 'drone': return (3 * t if t < 40 else 120 if t < 45 else max(0, 120 - down * (t - 45))), 1
        if t < tb: return .5 * acc * t * t, acc / g + 1
        if t < tb + tc: return h0 + v0 * (t - tb) - g / 2 * (t - tb) ** 2, .1
        return max(0, top - down * (t - tb - tc)), 20 if .6 < t - tb - tc < .65 else 1

    def tick(ms):
        T[0] += ms
        if cut and T[0] > cut[0]: T[0] = cut.pop() + 1000; raise Reboot('power cut')
        if FED[0] and T[0] - FED[0] > 8000: raise Reboot('watchdog')
        if T[0] > end: LAST.append(HEAT[0]); raise Stop
    time.sleep_ms = tick; time.sleep = lambda s: tick(1000 * s); time.sleep_us = lambda n: tick(n / 1000); time.ticks_ms = lambda: int(T[0] - BOOT[0]); time.ticks_diff = lambda a, b: a - b; time.ticks_add = lambda a, b: a + b
    CAL = struct.pack('<HhhHhhhhhhhh', 27504, 26435, -1000, 36477, -10685, 3024, 2855, 140, -7, 15500, -14600, 6000)      # Bosch's worked example

    def pascal(ap):
        v1 = (519888 / 16384 - 27504 / 1024) * 26435; v2 = ((519888 / 131072 - 27504 / 8192) ** 2) * -1000; tf = int(v1 + v2); v1 = tf / 2 - 64000; v2 = v1 * v1 * -7 / 32768 + v1 * 280; v2 = v2 / 4 + 2855 * 65536
        v1 = (1 + (3024 * v1 * v1 / 524288 - 10685 * v1) / 524288 / 32768) * 36477; p = (1048576 - ap - v2 / 4096) * 6250 / v1; return p + (6000 * p * p / 2147483648 - p * 14600 / 32768 + 15500) / 16

    def counts(want):
        lo, hi = 0, 1 << 20
        while hi - lo > 1: mid = (lo + hi) // 2; lo, hi = (mid, hi) if pascal(mid) > want else (lo, mid)
        return lo

    class Bmp:
        """measures every 38 ms and smooths over 16 measurements, as the code sets it up; answers a fixed value until the first one is done"""
        start = None; n = 0; p = None
        def write(s, r, v):
            if r == 0x74 and v & 3 == 3 and s.start is None: s.start = T[0]
        def air(s, ms):
            p = 101325 * (1 - (true(ms)[0] + SITE) / 44330) ** (1 / .1903); t = (ms - lift) / 1000 - tb - tc
            if case == 'weather': p -= 300 * ms / 3600e3
            if case == 'gust': p += 30 * math.sin(ms / 320) + 20 * math.sin(ms / 47)
            if case == 'puff' and .6 <= t < .65: p += 70000                                                              # the charge that pushes the can out: 0.7 bar for 50 ms
            return p
        def read(s, r, n):
            if case == 'nobmp' or (case == 'bmpdies' and T[0] > lift + 2e3): return bytes(n)
            if r == 0x50: return b'\x58' * n
            if r == 0x08: return CAL
            done = -1 if s.start is None else int((T[0] - s.start - (0 if case == 'cold' else -30)) / 38)                # 'cold' starts from nothing; elsewhere the chip has had 30 ms more
            for k in range(max(s.n, done - 400), done): a = s.air(s.start + 38 * (k + 1)); s.p = a if s.p is None else s.p + (a - s.p) / 16
            s.n = max(s.n, done)
            if case == 'stuck' and T[0] > lift + 2e3: s.p = s.same = getattr(s, 'same', s.p)
            p, t = (0x80000, 0x80000) if s.p is None else (counts(s.p), 519888); return bytes([p >> 12, p >> 4 & 255, (p & 15) << 4, t >> 12, t >> 4 & 255, (t & 15) << 4])[:n]
    class Adxl:
        """answers with what it feels now, up to 200 g; can also record 32 readings, 0.3125 ms apart, round a knock on its own"""
        armed = trig = None; buf = []; over = 1e9; keep = 0
        def one(s, ms): return struct.pack('<hhh', *(int(max(-200., min(200., g)) / .049) for g in (OFF[0], OFF[1], OFF[2] - true(ms)[1])))      # it hangs face down, so standing still its z axis reads -1 g
        def write(s, r, v):
            if r == 0x24: s.over = v * .78
            if r == 0x38: s.armed, s.trig, s.buf, s.keep = (T[0] if v >> 6 == 3 else None), None, [], v & 31
        def look(s):
            if s.armed is not None and s.trig is None and s.armed <= land <= T[0] and 449 > s.over: s.trig = land; s.buf = [s.one(land + (k - s.keep) * .3125) for k in range(32)]
        def read(s, r, n):
            if case == 'noacc': return bytes(n)
            if r == 0: return b'\xe5' * n
            if r == 0x39: s.look(); return bytes([32 if s.trig is None else 0x80 | (32 if T[0] > s.trig + 10 else 12)]) * n
            return (s.buf.pop(0) if s.trig and s.buf else s.one(T[0]))[:n]
    class Radio:
        """fresh: what its registers hold after power-up. Packets only count if they would leave in LoRa, on the right channel, at the right power and speed"""
        tx, air, hit = -1e9, 134., False
        def fresh(s): s.r = {0x01: 0x09, 0x06: 0x6c, 0x07: 0x80, 0x08: 0, 0x09: 0x4f, 0x1d: 0x72, 0x1e: 0x70, 0x26: 0, 0x39: 0x12, 0x42: 0x12}
        def __init__(s): s.fresh()
        def knock(s):
            if case == 'forgets' and not s.hit and T[0] >= land: s.hit = True; s.fresh()
        def write(s, r, v):
            s.knock(); s.r[r] = v; q = s.r
            if r == 1 and v & 7 == 3:
                sf = q[0x1e] >> 4; s.tx = T[0]; s.air = on_air(sf, q.get(0x22, 1)); SENT.append((T[0], sf, q[0x22], s.air, v & 0x80 and q[0x1d] == 0x72 and (q[0x1e], q[0x26]) in ((0x84, 4), (0xc4, 12)) and (q[6], q[7], q[8]) == (0x6c, 0x4b, 0x33) and q[9] == 0x88))
        def read(s, r, n): s.knock(); return bytes(n) if case == 'noradio' else bytes([8 if r == 0x12 and T[0] - s.tx > s.air else 0 if r == 0x12 else s.r.get(r, 0)] * n)
    DEV, PINS, HEAT, DID, ROWS, SENT = {}, {}, [0.0], [], [], []
    class Pin:
        OUT, IN, PULL_UP, PULL_DOWN = 1, 0, 1, 2
        def __init__(s, n, mode=None, pull=None, value=None):
            s.n = n
            if value is not None or n not in PINS: PINS[n] = value or 0
            if n == 8 and value == 0: heat(0)
        def value(s, v=None):
            if v is None: return PINS[s.n]
            PINS[s.n] = v
            if s.n in DEV: DEV[s.n][1] = None
        def toggle(s): PINS[s.n] ^= 1
    class SPI:
        def __init__(s, *a, **k): pass
        def sel(s): return next(d for n, d in DEV.items() if PINS.get(n) == 0)
        def write(s, b):
            d = s.sel(); tick(.03); radio = isinstance(d[0], Radio)
            if d[1] is None: d[1] = b[0]; b = b[1:]
            if b and bool(d[1] & 0x80) == radio: d[0].write(d[1] & 0x7f if radio else d[1] & 0x7f, b[0])
        def readinto(s, buf, *a): d = s.sel(); tick(.03); buf[:] = d[0].read(d[1] & (0x3f if isinstance(d[0], Adxl) else 0x7f), len(buf))
        def read(s, n, *a): b = bytearray(n); s.readinto(b); return bytes(b)
    class I2C:
        def __init__(s, i, **k): s.i = i
        def bad(s): return case == 'nolight' or case == 'wire' and s.i == 1 and T[0] > lift + 700
        def writeto_mem(s, *a):
            tick(.2)
            if s.bad(): raise OSError(5, 'EIO')
        def readfrom_mem(s, a, r, n):
            tick(.3)
            if s.bad(): raise OSError(5, 'EIO')
            return struct.pack('<HH', 300, 100)
    HOT = []
    def heat(v):
        if not HOT or abs(HOT[-1][1] - v) > .5: HOT.append((T[0], v))
        HEAT[0] = v
    class PWM:
        def __init__(s, p): s.n = p.n
        def freq(s, *a): pass
        def duty_u16(s, v):
            if s.n == 8: heat(v / 655.35)
        def duty_ns(s, v):
            if v: DID.append((T[0], (v / 1000 - 500) / 2000 * 180))
    class ADC:
        def __init__(s, p): s.n = p.n
        def read_u16(s): return {26: 34260 if case == 'lowbatt' else 39000, 27: 65535 if case == 'ntc' and T[0] > 20e3 else 39800, 28: 42000}[s.n]       # 3.9 V; vial A 15 C, thermistor unplugged after 20 s in 'ntc'
    class UART:
        def __init__(s, *a, **k): pass
        def write(s, *a): pass
    class WDT:
        def __init__(s, timeout=0): FED[0] = T[0]
        def feed(s): FED[0] = T[0]
    class Log:
        def write(s, t):
            if case == 'full' and T[0] > lift + 5e3: raise OSError(28, 'ENOSPC')
            ROWS.append((T[0], t))
        def flush(s): pass
    def reset(): raise Reboot('restart')
    sys.modules['machine'] = types.SimpleNamespace(Pin=Pin, SPI=SPI, I2C=I2C, PWM=PWM, ADC=ADC, UART=UART, WDT=WDT, reset=reset)
    import builtins, io; real = builtins.open
    def fake_open(f, mode='r', *a, **k):
        if f == 'flight_log.csv': return Log()
        if f != 'flew': return real(f, mode, *a, **k)
        if mode == 'w': FLEW[0] = True
        elif not FLEW[0]: raise OSError(2, 'ENOENT')
        return io.StringIO()
    builtins.open = fake_open
    out = sys.stdout; sys.stdout = open(os.devnull, 'w'); sys.path.insert(0, CODE); crash, boots = None, []
    while True:
        for n in ('main', 'sensors', 'sx1278'): sys.modules.pop(n, None)
        import main as fw
        DEV.clear(); PINS.clear(); DEV.update({fw.PIN_PRESS_CS: [Bmp(), None], fw.PIN_IMU_CS: [Adxl(), None], fw.PIN_RA_CS: [Radio(), None]}); BOOT[0] = T[0]; FED[0] = None
        try: (fw.run if hasattr(fw, 'run') else fw.main)()
        except Stop: break
        except Reboot as e: boots.append((T[0], str(e))); continue
        except Exception as e: crash = (T[0], repr(e)); break
    sys.stdout = out; builtins.open = real
    late = [r.split(',') for t, r in ROWS if t > land]; felt = max([float(q[9]) for q in late if len(q) > 10 and q[0].isdigit()] or [0]); wave = next(([float(g) for g in q[2].split()] for q in late if q[0] == 'SHOCK'), [])
    lock = fw.SERVO_LOCK_DEG; opened = next((t for t, a in DID if abs(a - fw.SERVO_RELEASE_DEG) < 1), None); s = lambda t: round((t - lift) / 1000, 2)
    states = []
    for t, r in ROWS:
        q = r.split(',')
        if len(q) > 5 and q[0].isdigit() and (not states or states[-1][1] != q[1]): states.append((s(t), q[1]))
    calls = [q for q in SENT if q[1] == 12]; landed = [q[0] for q in calls if q[0] > land]; b0, b1 = (landed[0], landed[-1]) if len(landed) > 1 else (0, 1); duty = 100 * sum(q[3] for q in SENT if b0 <= q[0] < b1) / (b1 - b0) if len(landed) > 1 else 0      # over whole rounds of the beacon
    pad = [a for t, a in DID if t < lift and abs(a - lock) > 1]; chirp = sum(1 for t, a in DID if t > land + 5e3 and abs(a - lock) > 1)
    after = [(t, len(r)) for t, r in ROWS if t > lift + 45e3]; rate = sum(n for _, n in after) / max(1e-9, (after[-1][0] - after[0][0]) / 1000) if len(after) > 3 else 0
    grid = [(s(ms), round(true(ms)[0], 1)) for ms in [min(lift, 60e3) * 0 + lift - 30e3 + 200 * k for k in range(int((end - lift + 30e3) / 200) + 1)]] if case not in ('knock', 'shake') else [(round(ms / 1000 - 40, 2), round(true(ms)[0], 2)) for ms in range(30000, 100000, 200)]
    res = dict(case=case, title=CASES[case], open_t=None if opened is None else (s(opened) if case not in ('knock', 'shake') else round(opened / 1000 - 40, 2)), open_h=None if opened is None else round(true(opened)[0], 1), up=bool(opened and case not in ('drone',) and lift < opened < lift + (tb + tc) * 1e3),
               locked=any(abs(a - lock) < 1 for _, a in DID), crash=crash and (s(crash[0]), crash[1]), boots=[(s(t), w) for t, w in boots], heater=round((LAST or HEAT)[0]), heater_max=round(max([v for (t, v), (e, _) in zip(HOT, HOT[1:] + [(1e18, 0)]) if e > 25e3])), log_rate=round(rate), noticed=next((round(t - (land - lift) / 1000, 1) for t, n in states if n == 'LANDED'), None), beacons=len(landed), sent=len(SENT), wrong=sum(not q[4] for q in SENT), duty=round(duty, 1), chirps=chirp, moved_on_pad=len(pad), felt=felt, wave=wave, states=states, top=round(top), line=grid)
    return res


def verdict(r):
    if r['case'] in ('knock', 'shake'): return 'legs OPEN on the ground' if r['open_t'] is not None else 'legs stay shut, right'
    if r['open_t'] is None: return 'legs NEVER open'
    if r['moved_on_pad']: return 'SERVO MOVED ON THE PAD'
    if r['duty'] > 10: return 'ON THE AIR FOR TOO LONG'
    if r['noticed'] is not None and r['noticed'] < 0: return 'LANDING NOTICED %.0f s TOO SOON' % -r['noticed']
    if r['wrong']: return '%d RADIO PACKETS SENT WITH WRONG SETTINGS' % r['wrong']
    if not r['beacons'] and r['case'] != 'noradio': return 'NO BEACON after landing'
    return 'legs open at T%+.1f s, %.0f m%s' % (r['open_t'], r['open_h'], ', still going UP' if r['up'] else ', after landing' if r['open_h'] < 1 else '')


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    if len(sys.argv) == 2:
        r = fly(sys.argv[1]); 'OFF' in os.environ or json.dump(r, open(os.path.join(OUT, sys.argv[1] + '.json'), 'w'))
        print('%-46s %s%s | heater %d %%, %d %% at most | landing noticed after %s s | %d packets, %d beacons, %d chirp moves, %.1f %% on air after landing | log %d bytes/s | landing logged as %.0f g%s%s | %s' % (r['title'], verdict(r), ' | PROGRAM STOPS at T%+.1f s: %s' % tuple(r['crash']) if r['crash'] else '', r['heater'], r['heater_max'], r['noticed'], r['sent'], r['beacons'], r['chirps'], r['duty'], r['log_rate'], r['felt'], ' for %.1f ms' % (.3125 * sum(g > 100 for g in r['wave'])) if r['wave'] else '', ''.join(' | restarts at T%+.1f s (%s)' % tuple(b) for b in r['boots']), ' '.join('%s %+.1f' % (n, t) for t, n in r['states'])))
    else:
        from concurrent.futures import ThreadPoolExecutor
        def one(a): p = subprocess.run([sys.executable, os.path.abspath(__file__), a], capture_output=True, text=True); return p.stdout + p.stderr[-600:]
        with ThreadPoolExecutor(6) as ex:
            for o in ex.map(one, CASES): print(o, end='')
