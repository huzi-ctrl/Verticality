"""Flies the can's own program on this PC. The real settings.py, main.py, parts.py, sensors.py and sx1278.py run unchanged against pretend chips, a pretend clock
and a pretend flight, and every packet goes through the real ground_station.py.

python flight_sim.py                every named case below (about a minute; "short" leaves out the two that last two hours)
python flight_sim.py normal         one of them. SAY=1 in front also shows what the program prints
python flight_sim.py pad 600        600 random troubles on the pad, one to three at a time: the legs must stay shut every time
python flight_sim.py cuts           the power fails for 0.2, 1 or 3 s: every quarter of a second from 8 s before the launch on, every half second until 3 s after the landing
python flight_sim.py fine           1,200 finer ones round the launch, one or two in a row. "fine 1/6" is the first of six parts, which can run side by side. So can cuts
python flight_sim.py storm 300      300 random flights, each with one random trouble
python flight_sim.py hard 1000      1,000 scenes on the pad with two to four troubles at once, also in somebody's hands and with old records that look like today's
python flight_sim.py two 500        500 random flights with two troubles at once. Then the legs may stay shut, but never open too early and never be locked in the air

look() holds the requirements. JOBS=2 in front: two at a time instead of six. Anything that misses one is shown with MISSED, and the program ends with an error.
The flight is made up but typical: 12 g for 0.7 s, up to about 317 m, then 11.5 m/s down under the parachute (the PDR's speed).
"""
import builtins, io, json, math, os, random, re, struct, sys, time, types
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); CODE = os.path.abspath(os.path.join(HERE, '..')); OUT = os.path.join(HERE, '..', '..', 'out', 'flight')
G, SITE, EVER = 9.81, 100.0, 1e9          # m/s2, height of the field above the sea in m, "until the end" in s
BOOT_MS = 1900                            # from power-on until main() runs. The emulated chip needs 1500: a real one may be slower
SAVE_MS, SMALL_MS, ERASE_MS = 58, 2.5, 48 # saving a line of the log, saving a small file, and what an erase adds to that now and then (emulated chip, W25Q128 data sheet)

# Times in s after lift-off, on the ground after the 60th second. (from, to) says when something is broken.
# need: what must happen. 'open': the legs open in time, below 150 m or 15 s after the top. 'late', 'timer': nobody knows the height, so only in time. 'shut': they stay shut. 'left': nobody knows whether it still flies, so they are neither opened nor locked
CASES = {
    'normal': dict(title='Everything works'),
    'low': dict(title='Weak rocket, only about 95 m up', acc=5.6),
    'high': dict(title='Strong rocket, over 500 m up', acc=14.),
    'gust': dict(title='Windy: the pressure jumps about by 4 m', gust=1),
    'loose': dict(title='Loose in the rocket: the motor shakes it by 60 %, and it bumps into the wall four times a second while it floats', loose=1),
    'spins': dict(title='The rocket spins, which feels like 0.9 g at first and less as it slows down', spin=.9),
    'puff': dict(title='Ejection charge puffs into the pressure sensor', puff=1),
    'nochute': dict(title='Parachute fails, falls at 29 m/s', down=29.),
    'weather': dict(title='Two hours on the pad while the weather changes', wait=7200, press=[(-7200, 0), (100, -600)]),
    'wait': dict(title='Nobody finds it for two hours', after=7200),
    'cold': dict(title='Switched on, first height read too soon', slow_start=1),
    'nobmp': dict(title='Pressure sensor missing', no_bmp=(-EVER, EVER), need='timer', after=70),
    'bmpdies': dict(title='Pressure sensor stops 2 s into the flight', no_bmp=(2, EVER), need='timer', after=70),
    'bmplate': dict(title='Pressure sensor stops 3 s after the top', no_bmp=(11.5, EVER), need='late', after=70),
    'bmpgap': dict(title='Pressure sensor gone from 5 to 14 s', no_bmp=(5, 14)),
    'bmpreset': dict(title='Pressure sensor loses its power for a moment', bmp_reset=6),
    'stuck': dict(title='Pressure sensor freezes at one number', stuck=(2, EVER), need='timer', after=70),
    'stuck03': dict(title='The same, 0.3 s after the launch', stuck=(.3, EVER), need='timer', after=70),
    'stuck13': dict(title='The same, 1.3 s after the launch', stuck=(1.3, EVER), need='timer', after=70),
    'stucklate': dict(title='The same, 5 s after the top', stuck=(13.4, EVER), need='late', after=70),
    'noacc': dict(title='Accelerometer missing', no_acc=(-EVER, EVER)),
    'accdies': dict(title='Accelerometer stops 0.2 s into the flight', no_acc=(.2, EVER)),
    'accreset': dict(title='Accelerometer loses its power for a moment', acc_reset=1.5),
    'accstuck': dict(title='Accelerometer freezes 1 s into the flight', acc_stuck=(1, EVER)),
    'accstuckpad': dict(title='Accelerometer freezes on the pad, 3 s before the launch', acc_stuck=(-3, EVER)),
    'hangdown': dict(title='Program hangs just before the legs should open', hang=22.9, down=12.75),
    'tilted': dict(title='Accelerometer with a bad zero, 3 g off on every axis', offset=(3., -3., 3.)),
    'blind': dict(title='Pressure sensor and accelerometer both missing', no_bmp=(-EVER, EVER), no_acc=(-EVER, EVER), need='shut'),
    'nolight': dict(title='Both light sensors missing', no_light=(-EVER, EVER)),
    'wire': dict(title='A light sensor wire comes loose at burn-out', no_light=(.7, EVER), which='B'),
    'lightreset': dict(title='A light sensor loses its power at the launch', light_reset=.4),
    'daylight': dict(title='Daylight gets into vial A\'s chamber', bright=(-EVER, EVER)),
    'glare': dict(title='One single look into the light, between two dark ones', glare=8.7),
    'flashes': dict(title='The algae flash four times', flashes=(1.5, 8.7, 20.1, 34.0)),
    'ntc': dict(title='Heater\'s thermistor unplugged', ntc=(-40, EVER)),
    'noradio': dict(title='Radio missing', no_radio=(-EVER, EVER)),
    'nodone': dict(title='Radio never says that a packet is out', no_done=(-EVER, EVER)),
    'detuned': dict(title='Radio can\'t keep the last digits of its frequency', bad_lsb=(-EVER, EVER)),
    'offband': dict(title='Radio can\'t keep its frequency at all', bad_freq=(-EVER, EVER)),
    'forgets': dict(title='Landing makes the radio forget its settings', radio_reset='land'),
    'full': dict(title='Memory full', full=5),
    'slow': dict(title='Slow memory chip, 190 ms for every save', save_ms=190),
    'lowbatt': dict(title='Battery nearly empty, 3.45 V', vbat=3.45),
    'cutoff': dict(title='Battery at 3.49 V, and the board reads 3 % too much', vbat=3.49, adc=1.0306),
    'scaled': dict(title='The same, once the multimeter has been used', vbat=3.49, adc=1.0306, settings=dict(BATTERY_SCALE=.9703)),
    'heater0': dict(title='Heater\'s resistance not typed in', settings=dict(HEATER_OHMS=0.)),
    'heater15': dict(title='Only one heater resistor fitted, 15 ohm', settings=dict(HEATER_OHMS=15.)),
    'power': dict(title='Power lost for 1 s in the air, near the top', cuts=[(12, 1)]),
    'power27': dict(title='Power lost for 1 s after the legs have opened', cuts=[(27, 1)]),
    'reset': dict(title='Restarts on the pad 5 s before lift-off', cuts=[(-5, .3)]),
    'bump': dict(title='Power lost for 1 s as it hits the ground', cuts=[('land', 1)]),
    'hang': dict(title='The program hangs 14 s into the flight', hang=14),
    'forgot': dict(title='Last flight never cleared from its memory', record='L 99000 0 0 0'),
    'drone': dict(title='Drop test: lifted by a drone to 120 m, then dropped', drone=1, settings=dict(DROP_TEST=True, RELEASE_M=60., REAL_FLIGHT_M=80.)),
    'dronesafe': dict(title='The same without DROP_TEST', drone=1, need='shut'),
    'knock': dict(title='Knocked on the ground, then carried 6 m down', ground=1, pulls=[(0, .3, 5.)], press=[(10, 0), (20, 72)]),
    'shake': dict(title='Shaken hard by hand on the ground', ground=1, shake=(0, 6)),
    'padramp': dict(title='On the pad: pressure rises by 450 Pa in 4 s', ground=1, press=[(0, 0), (4, 450)]),
    'paddip': dict(title='On the pad: pressure drops by 700 Pa and comes back', ground=1, press=[(0, 0), (1, -700), (6, -700), (10, 0)]),
    'paddipknock': dict(title='The same with a hard knock', ground=1, press=[(0, 0), (1, -700), (6, -700), (10, 0)], pulls=[(0, .3, 5.)]),
    'padknock': dict(title='On the pad: 5 g for 0.3 s, no pressure sensor', ground=1, no_bmp=(-EVER, EVER), pulls=[(0, .3, 5.)]),
    'padstuck': dict(title='On the pad: pressure sensor freezes, then a knock', ground=1, stuck=(-5, EVER), pulls=[(0, .3, 5.)]),
    'padnoacc': dict(title='On the pad: no accelerometer, pressure drops by 700 Pa and comes back', ground=1, no_acc=(-EVER, EVER), press=[(0, 0), (1, -700), (6, -700), (10, 0)]),
    'padstale': dict(title='Switched on with an old flight\'s record while the pressure rises', ground=1, record='F 99900 0 0 0', press=[(-60, 0), (-54, 675)]),
    # two or three things wrong at once
    'kickdip': dict(title='On the pad: 5 g for 0.35 s, and the pressure drops by 800 Pa and comes back', ground=1, pulls=[(0, .35, 5.)], press=[(0, 0), (.4, -800), (1.6, -800), (6.5, 0)]),
    'kickdipsoft': dict(title='The same, but a push of 0.7 s and a smooth dip of 2200 Pa', ground=1, pulls=[(0, .7, 5.)], dip=(.2, 9., 2200)),
    'noaccdip': dict(title='On the pad: no accelerometer, pressure drops by 2200 Pa and comes back', ground=1, no_acc=(-EVER, EVER), press=[(0, 0), (1.5, -2200), (3, -2200), (12, 0)]),
    'noaccdipsoft': dict(title='The same as a smooth dip', ground=1, no_acc=(-EVER, EVER), dip=(0, 14., 2200)),
    'nobmpkick': dict(title='On the pad: no pressure sensor, 5 g for 0.35 s, then 0.2 g for 3 s', ground=1, no_bmp=(-EVER, EVER), pulls=[(0, .35, 5.), (.35, 3.35, .2)]),
    'oldr': dict(title='Old record "legs told", pressure moves at switch-on', ground=1, record='R 100900 0.4 -0.4 0.4', press=[(-60, -400), (-52, 600)]),
    'oldrlow': dict(title='The same, seen from 150 m up', ground=1, record='R 101900 0.4 -0.4 0.4', press=[(-60, -200), (-48, 1200)]),
    'oldf': dict(title='Old record "in flight", pressure moves at switch-on', ground=1, record='F 101900 0.4 -0.4 0.4', press=[(-60, -200), (-48, 1200)]),
    'oldrdead': dict(title='Old record "legs told", no pressure sensor', ground=1, record='R 100129 0.4 -0.4 0.4', no_bmp=(-EVER, EVER)),
    'oldfdead': dict(title='Old record "in flight", no pressure sensor', ground=1, record='F 100129 0.4 -0.4 0.4', no_bmp=(-EVER, EVER)),
    'halfrecord': dict(title='The saved record is cut off in the middle', ground=1, rawrecord='F 1001'),
    'oldrlog': dict(title='Old record and a log that looks like today, pressure moves at switch-on', ground=1, record='R 101900 0.4 -0.4 0.4', oldlog=dict(), press=[(-60, -200), (-48, 1200)]),
    'oldflog': dict(title='The same without a pressure sensor', ground=1, record='F 101900 0.4 -0.4 0.4', oldlog=dict(up=20.), no_bmp=(-EVER, EVER)),
    'cutblind5': dict(title='Pressure sensor dies 0.25 s before the power goes at 5 s', no_bmp=(4.75, EVER), cuts=[(5, 1)], need='left', after=70),
    'cutblind12': dict(title='The same at 12 s', no_bmp=(11.75, EVER), cuts=[(12, 1)], need='left', after=70),
    'cutblind19': dict(title='The same at 19 s', no_bmp=(18.75, EVER), cuts=[(19, 1)], need='left', after=70),
    'cutblind23': dict(title='The same at 23 s', no_bmp=(22.75, EVER), cuts=[(23, 1)], need='left', after=70),
    'cutblind27': dict(title='The same at 27 s, after the legs have opened', no_bmp=(26.75, EVER), cuts=[(27, 1)], need='late', after=70),
    'padstaleknock': dict(title='The same record, no pressure sensor, a knock', ground=1, record='F 99900 0 0 0', no_bmp=(-EVER, EVER), pulls=[(0, .3, 5.)]),
}


def air_ms(sf, n):
    """ms one LoRa packet of n bytes takes: 125 kHz, 4/5, 8 symbols of preamble (Semtech's formula)"""
    T = 2 ** sf / 125; slow = sf >= 11; return (12.25 + 8 + max(math.ceil((8 * n - 4 * sf + 44) / (4 * (sf - 2 * slow))) * 5, 0)) * T


def sealed(text):
    """a saved record with its checksum, as parts.py writes it"""
    c = 0xFFFF
    for b in text.encode():
        c ^= b << 8
        for _ in range(8): c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return ('%s %04X' % (text, c)).encode()


def old_log(mv=3920, a=20.0, b=17.5, up=12.0):
    """the log of a flight that was cut off `up` seconds after its launch. The numbers say how alike today is"""
    q = ['pkt_num,state,mission_time_ms']; h = lambda s: 317 * (1 - ((s - 8.4) / 8.4) ** 2) if s < 8.4 else 317 - 11.5 * (s - 8.4)
    for i in range(int(up * 5)): q.append('%d,%s,%d,99000,18.00,%.2f,%.2f,6,6,1.0,3,%d,40,%.1f,0,1.00,0,0,0' % (i // 4, 'BOOST' if i < 47 else 'DESCENT', 90000 + 200 * i, a, b, mv, h(i / 5)))
    return ('\n'.join(q) + '\n').encode()


class Stop(BaseException): pass
class Reboot(BaseException): pass


class World:
    """the pretend flight: what is true at any moment, and what is broken"""
    def __init__(s, c, seed=1):
        s.c, s.rng = c, random.Random(seed); s.ground = bool(c.get('ground')); s.lift = 1000. * c.get('wait', 60); a = c.get('acc', 11.) * G; s.a, s.tb = a, .7; s.v0 = a * s.tb; s.h0 = .5 * a * s.tb ** 2
        s.tc = s.v0 / G; s.top = 120. if c.get('drone') else s.h0 + s.v0 ** 2 / 2 / G; s.down = c.get('down', 11.5); s.top_t = 45. if c.get('drone') else s.tb + s.tc; s.land_t = 1e12 if s.ground else s.top_t + s.top / s.down
        s.end = s.lift + 1000 * (c.get('last', 45) if s.ground else s.land_t + c.get('after', 45)); s.T = 0.; s.boot = 0.; s.fed = None; s.hung = False
        s.hits = [(s.lift + 1000 * t, 1000 * (e - t), g) for t, e, g in c.get('pulls', ()) if g > 30] + ([] if s.ground else [(s.lift + 1000 * s.land_t, 2.6, 449.)])
        s.cuts = sorted((s.lift + 1000 * (s.land_t + .001 if t == 'land' else t), 1000 * gap) for t, gap in c.get('cuts', ()))

    def t(s, ms): return (ms - s.lift) / 1000.
    def when(s, key, ms=None):
        """is this fault on at the moment?"""
        q = s.c.get(key); return q is not None and q[0] <= s.t(s.T if ms is None else ms) < q[1]
    def once(s, key, since):
        """has this moment passed since then?"""
        q = s.c.get(key); q = s.land_t if q == 'land' else q; return q is not None and since < s.lift + 1000 * q <= s.T

    def height(s, ms):
        t = s.t(ms)
        if s.ground or t < 0: return 0.
        if s.c.get('drone'): return 3 * t if t < 40 else 120. if t < 45 else max(0., 120 - s.down * (t - 45))
        if t < s.tb: return .5 * s.a * t * t
        if t < s.tb + s.tc: return s.h0 + s.v0 * (t - s.tb) - G / 2 * (t - s.tb) ** 2
        return max(0., s.top - s.down * (t - s.tb - s.tc))

    def pull(s, ms):
        """what the can feels, in g"""
        t = s.t(ms)
        for t0, long, g in s.hits:
            if t0 <= ms < t0 + long: return g
        for t0, t1, g in s.c.get('pulls', ()):
            if t0 <= t < t1: return g
        if s.when('shake', ms): return abs(6 * math.sin(ms / 60))
        if s.ground or t < 0:
            for t0, t1, g, hz in s.c.get('hands', ()):                          # somebody holds it: about 1 g, never quite still
                if t0 <= t < t1: return 1. + g * math.sin(6.2832 * hz * t) + .4 * g * math.sin(14.1 * hz * t)
            return 1.
        if s.c.get('drone'): return 1. if t < 45 or t > 46 else .4
        if t < s.tb: return s.a / G * (1 + (.6 * math.sin(700 * t) if s.c.get('loose') else 0)) + 1
        if t < s.top_t:
            q = .35 * (1 - (t - s.tb) / s.tc) ** 2                                   # the rocket's drag, going up
            if s.c.get('spin'): q = math.hypot(q, s.c['spin'] * (1 - (t - s.tb) / s.tc))
            return 3. if s.c.get('loose') and (t * 3.7) % 1 < .05 else q             # 13 ms against the wall
        t -= s.top_t; return .15 if t < .6 else 20. if t < .65 else 1. + .15 * math.sin(4 * t) if t < s.land_t - s.top_t else 1.

    def pascal(s, ms):
        t = s.t(ms); p = 101325 * (1 - (s.height(ms) + SITE) / 44330) ** (1 / .1903); q = s.c.get('press')
        if q:
            for (a, x), (b, y) in zip(q, q[1:]):
                if a <= t < b: p += x + (y - x) * (t - a) / (b - a)
            if t >= q[-1][0]: p += q[-1][1]
        if s.c.get('dip') and 0 < t - s.c['dip'][0] < s.c['dip'][1]: p -= s.c['dip'][2] * math.sin(math.pi * (t - s.c['dip'][0]) / s.c['dip'][1])
        if s.c.get('gust'): p += 30 * math.sin(ms / 320) + 20 * math.sin(ms / 47)
        if s.c.get('puff') and .6 <= t - s.top_t < .65: p += 70000          # the charge that pushes the can out: 0.7 bar for 50 ms
        return p + s.rng.gauss(0, 1.3)                                      # the chip's own noise (data sheet)


# ---------------- the chips ----------------
class Bmp:
    """BMP280: measures every 38 ms, filters as its config register says, ignores that register while it measures, and shows a fixed value until its first reading"""
    CAL = struct.pack('<HhhHhhhhhhhh', 27504, 26435, -1000, 36477, -10685, 3024, 2855, 140, -7, 15500, -14600, 6000)      # Bosch's worked example
    def __init__(s, w): s.w = w; s.born = w.T; s.reset()
    def reset(s): s.ctrl = s.config = 0; s.start = s.p = None; s.n = 0; s.since = s.w.T
    def dead(s): return s.w.when('no_bmp')
    def wake(s):
        if s.w.once('bmp_reset', s.since): s.reset()
    def write(s, r, data):
        if s.dead(): return
        s.wake(); v = data[0]
        if r == 0x60 and v == 0xB6: s.reset()
        elif r == 0x75 and s.ctrl & 3 != 3: s.config = v
        elif r == 0x74:
            s.ctrl = v
            if v & 3 == 3 and s.start is None: s.start = s.w.T
    @staticmethod
    def pascal(ap):
        v1 = (519888 / 16384 - 27504 / 1024) * 26435; v2 = ((519888 / 131072 - 27504 / 8192) ** 2) * -1000; tf = int(v1 + v2); v1 = tf / 2 - 64000; v2 = v1 * v1 * -7 / 32768 + v1 * 280; v2 = v2 / 4 + 2855 * 65536
        v1 = (1 + (3024 * v1 * v1 / 524288 - 10685 * v1) / 524288 / 32768) * 36477; p = (1048576 - ap - v2 / 4096) * 6250 / v1; return p + (6000 * p * p / 2147483648 - p * 14600 / 32768 + 15500) / 16
    @classmethod
    def raw(c, want):
        lo, hi = 0, 1 << 20
        while hi - lo > 1: mid = (lo + hi) // 2; lo, hi = (mid, hi) if c.pascal(mid) > want else (lo, mid)
        return lo
    def read(s, r, n):
        if s.dead(): return bytes(n)
        s.wake()
        if r == 0x50: return b'\x58' * n
        if r == 0x08: return s.CAL[:n]
        if r == 0x74: return bytes([s.ctrl, s.config])[:n]
        k = {0: 1, 1: 2, 2: 4, 3: 8}.get(s.config >> 2 & 7, 16); done = -1 if s.start is None else int((s.w.T - s.start - (400 if s.w.c.get('slow_start') and s.start < 5000 else 0)) / 38)
        for i in range(max(s.n, done - 120), done): a = s.w.pascal(s.start + 38 * (i + 1)); s.p = a if s.p is None else s.p + (a - s.p) / k
        s.n = max(s.n, done)
        if s.w.when('stuck'): p, t = getattr(s.w, 'same', None) or (s.raw(s.p) if s.p else 0x80000, 519888); s.w.same = (p, t)
        else: p, t = (0x80000, 0x80000) if s.p is None else (s.raw(s.p), 519888 + s.w.rng.randint(-12, 12))
        return bytes([p >> 12, p >> 4 & 255, (p & 15) << 4, t >> 12, t >> 4 & 255, (t & 15) << 4])[:n]


class Adxl:
    """ADXL375: stops at 200 g, and either records 32 readings by itself round a knock, 3200 a second (trigger mode), or keeps the last 32 of 100 a second (stream mode)"""
    def __init__(s, w): s.w = w; s.reset()
    def reset(s): s.r = {0x2C: 0x0A}; s.armed = s.trig = None; s.out = 0; s.since = s.flow = s.w.T
    def dead(s): return s.w.when('no_acc')
    def wake(s):
        if s.w.once('acc_reset', s.since): s.reset()
    def one(s, ms, wild=.25):                                            # wild: 0.25 g at 3200 readings a second, 0.044 at 100 (data sheet: 5 mg per root Hz)
        o = s.w.c.get('offset', (.4, -.4, .4)); g = s.w.rng.gauss; v = (o[0] + g(0, wild), o[1] + g(0, wild), o[2] - s.w.pull(ms) + g(0, wild)); return struct.pack('<hhh', *(int(max(-200., min(200., q)) / .049) for q in v))      # it hangs face down, so standing still its z axis reads -1 g
    def write(s, r, data):
        if s.dead(): return
        s.wake(); v = data[0]; s.r[r] = v
        if r == 0x38: s.armed, s.trig, s.out, s.flow = (s.w.T if v >> 6 == 3 else None), None, 0, s.w.T
    def look(s):
        if s.armed is not None and s.trig is None and s.r.get(0x2D) == 8 and not s.dead():
            for t0, long, g in s.w.hits:
                if s.armed <= t0 + long and t0 <= s.w.T and g > s.r.get(0x24, 255) * .78: s.trig = max(t0, s.armed); s.out = 0; break
    def held(s): return min(32, int((s.w.T - s.trig) / .3125) + (s.r[0x38] & 31) - s.out)       # it goes on collecting until 32 are in, also after some have been taken out
    def int1(s): s.wake(); s.look(); return int(s.trig is not None and bool(s.r.get(0x2E, 0) & 16))
    def read(s, r, n):
        if s.dead(): return bytes(n)
        s.wake()
        if r == 0: return b'\xe5' * n
        s.look()
        if s.r.get(0x38, 0) >> 6 == 2:                                        # stream mode: one every 10 ms, the last 32 are kept
            have = int((s.w.T - s.flow) / 10.); s.flow += 10 * max(0, have - 32); have = min(32, have)
            if r == 0x39: return bytes([have]) * n
            if r == 0x32 and have and s.r.get(0x2D) == 8: s.flow += 10.; q = getattr(s.w, 'same_pull', None) or s.one(s.flow, .044) if s.w.when('acc_stuck') else s.one(s.flow, .044); s.w.same_pull = q if s.w.when('acc_stuck') else None; return q[:n]
        if r == 0x39: return bytes([32 if s.trig is None else 0x80 | max(0, s.held())]) * n
        if r != 0x32: return bytes(s.r.get(r + i, 0) for i in range(n))
        if s.r.get(0x2D) != 8: return bytes(n)
        if s.w.when('acc_stuck'): s.w.same_pull = getattr(s.w, 'same_pull', None) or s.one(s.w.T); return s.w.same_pull[:n]
        if s.trig is not None and s.held() > 0: s.out += 1; return s.one(s.trig + (s.out - 1 - (s.r[0x38] & 31)) * .3125)[:n]
        return s.one(s.w.T)[:n]


class Radio:
    """SX1278. A packet only counts as right if it leaves in LoRa, on the right channel, at the right power and speed"""
    POWER_UP = {0x01: 0x09, 0x06: 0x6c, 0x07: 0x80, 0x08: 0, 0x09: 0x4f, 0x0B: 0x2B, 0x0C: 0x20, 0x0E: 0x80, 0x0F: 0, 0x1d: 0x72, 0x1e: 0x70, 0x20: 0, 0x21: 8, 0x22: 1, 0x26: 0, 0x39: 0x12, 0x42: 0x12, 0x4D: 0x84}
    def __init__(s, w): s.w = w; s.tx, s.air = -1e9, 134.; s.reset()
    def reset(s): s.r = dict(s.POWER_UP); s.fifo = bytearray(256); s.since = s.w.T
    def wake(s):
        if s.w.once('radio_reset', s.since): s.reset()
    def write(s, r, data):
        if s.w.when('no_radio'): return
        s.wake()
        if r == 0: p = s.r.get(0x0D, 0); s.fifo[p:p + len(data)] = data; return
        if r == 8 and s.w.when('bad_lsb') or r in (6, 7, 8) and s.w.when('bad_freq'): return
        s.r[r] = data[0]; q = s.r
        if r == 1 and data[0] & 7 != 3 and s.w.sent and s.w.T < s.tx + s.air: s.w.sent[-1]['air'] = s.air = s.w.T - s.tx          # stopped half-way
        if r == 1 and data[0] & 7 == 3:
            sf = q[0x1e] >> 4; n = q[0x22]; s.tx, s.air = s.w.T, air_ms(sf, n); s.w.sent.append(dict(t=s.w.T, sf=sf, data=bytes(s.fifo[:n]), air=s.air, right=bool(data[0] & 0x80 and q[0x1d] == 0x72 and (q[0x1e], q[0x26]) in ((0x84, 4), (0xc4, 12)) and abs((q[6] << 16 | q[7] << 8 | q[8]) - 0x6c4b33) <= 262 and q[9] == 0x88 and q[0x39] == 0x12)))
    def read(s, r, n):
        if s.w.when('no_radio'): return bytes(n)
        s.wake(); return bytes([(8 if s.w.T - s.tx > s.air and not s.w.when('no_done') else 0) if r == 0x12 else s.r.get(r, 0)] * n)


class Tsl:
    """TSL2591: 200 ms per reading, a few counts of dark noise, off after a power failure"""
    def __init__(s, w, name): s.w, s.name = w, name; s.reset()
    def reset(s): s.r = {0: 0, 1: 0}; s.on = None; s.since = s.w.T
    def bad(s): return s.w.when('no_light') and s.w.c.get('which', s.name) == s.name
    def write(s, r, v):
        if s.w.once('light_reset', s.since): s.reset()
        s.r[r] = v
        if r == 0: s.on = s.w.T if v & 3 == 3 else None
    def read(s, r, n):
        if s.w.once('light_reset', s.since): s.reset()
        if r == 0x12: return b'\x50'
        if r < 2: return bytes([s.r[0], s.r[1]])[:n]
        done = 0 if s.on is None else int((s.w.T - s.on) / 200); a = 0 if not done else s.on + 200 * done; ch0 = ch1 = 0
        if done:
            ch0, ch1 = 6 + s.w.rng.randint(-2, 2), 2
            if s.name == 'A' and any(a - 200 < s.w.lift + 1000 * f + 120 and s.w.lift + 1000 * f < a for f in s.w.c.get('flashes', ())): ch0 += 400
            if s.name == 'A' and (s.w.when('bright') or 'glare' in s.w.c and a - 200 < s.w.lift + 1000 * s.w.c['glare'] <= a): ch0 = ch1 = 65535
        q = struct.pack('<BHH', int(done > 0), ch0, ch1); return q[r - 0x13:][:n]


def fly(case, c, seed=1, say=False):
    """one flight. Returns everything that happened"""
    w = World(c, seed); w.sent, w.servo, w.heat, w.leak, w.both = [], [], [(0., 0.)], 0., 0.; disk = {'flight_log.csv': b''}; chips, pins, mode = {}, {}, {}; settings = dict(HEATER_OHMS=30.); settings.update(c.get('settings', {})); boots, crash = [], None
    if 'record' in c: disk['flew'] = sealed(c['record'])
    if 'rawrecord' in c: disk['flew'] = c['rawrecord'].encode()
    if 'oldlog' in c: disk['flight_log.csv'] = old_log(**c['oldlog'])

    def tick(ms):
        w.T += ms
        if c.get('hang') is not None and not w.hung and w.T > w.lift + 1000 * c['hang']: w.hung = True; w.T += 9000
        if w.fed is not None and w.T - w.fed > w.dog: w.T = w.fed + w.dog; raise Reboot('watchdog')
        if w.cuts and w.T > w.cuts[0][0]: t, gap = w.cuts.pop(0); w.T = t + gap; raise Reboot('power cut')
        if w.T > w.end: raise Stop
        if not pins.get(9) and mode.get(10) == 'pwm': w.leak += ms
        if pins.get(9): on, v = w.heat[-1]; w.both += max(0., w.T - max(on, w.T - ms)) if v > 0 else max(0., min(on, w.T) - (w.T - ms)) if len(w.heat) > 1 and w.heat[-2][1] > 0 else 0.
    time.sleep_ms = tick; time.sleep_us = lambda us: tick(us / 1000); time.sleep = lambda s: tick(1000 * s); time.ticks_ms = lambda: int(w.T - w.boot); time.ticks_diff = lambda a, b: a - b; time.ticks_add = lambda a, b: a + b

    class Pin:
        OUT, IN, PULL_UP, PULL_DOWN = 'out', 'in', 1, 2
        def __init__(s, n, how=None, pull=None, value=None):
            s.n = n
            if how: mode[n] = how
            if value is not None: s.value(value)
            else: pins.setdefault(n, 0)
        def value(s, v=None):
            if v is None: return chips[13].int1() if s.n == 22 else pins[s.n]
            pins[s.n] = v
            if s.n in chips: chips[s.n].cmd = None
            if s.n == 8 and not v: w.heat.append((w.T, 0.))
    class SPI:
        def __init__(s, i, **k): s.i = i
        def sel(s):
            on = [n for n in chips if pins.get(n) == 0 and (n == 17) == (s.i == 0)]; assert len(on) == 1, 'chip selects: %s' % on; return chips[on[0]]
        def write(s, b):
            d = s.sel(); tick(.03 + .004 * len(b)); radio = isinstance(d, Radio)
            if d.cmd is None: d.cmd = b[0]; b = b[1:]
            if s.i == 1 and isinstance(d, Bmp): assert not set(b) | {d.cmd} & {0x3A, 0x3B, 0xA6, 0xA7} or not (set(b) | {d.cmd}) & {0x3A, 0x3B, 0xA6, 0xA7}, 'the ADXL375 would take this for its own address'
            if b and bool(d.cmd & 0x80) == radio: d.write(d.cmd & 0x7f, b)
        def readinto(s, buf, *a): d = s.sel(); tick(.03 + .004 * len(buf)); buf[:] = d.read(d.cmd & (0x3f if isinstance(d, Adxl) else 0x7f), len(buf))
    class I2C:
        def __init__(s, i, **k): s.d = chips['light'][i]; s.f = k.get('freq', 400_000)
        def go(s, n):
            tick(9000. * n / s.f)
            if s.d.bad(): raise OSError(5, 'EIO')
        def writeto_mem(s, a, r, b): s.go(3); s.d.write(r & 31, b[0])
        def readfrom_mem(s, a, r, n): s.go(3 + n); return s.d.read(r & 31, n)
    class PWM:
        def __init__(s, p): s.n = p.n; mode[s.n] = 'pwm'
        def freq(s, *a): pass
        def deinit(s): mode[s.n] = 'in'
        def duty_u16(s, v): w.heat.append((math.floor(w.T) + 1., v / 655.35))         # the chip only takes a new value over at the end of its period, 1 ms at 1 kHz
        def duty_ns(s, v):
            assert mode[s.n] == 'pwm', 'this PWM has lost its pin'
            if v: w.servo.append((w.T, round((v / 1000 - 500) / 2000 * 180, 1), pins.get(9, 0)))
    class ADC:
        def __init__(s, p): s.n = p.n
        def read_u16(s): return {26: int(c.get('vbat', 3.92) * c.get('adc', 1.) / 6.6 * 65535), 27: 65535 if w.when('ntc') else 39800, 28: 42000}[s.n] + w.rng.randint(-30, 30) * (0 if s.n == 27 and w.when('ntc') else 1)
    class UART:
        def __init__(s, *a, **k): pass
        def write(s, *a): pass
    class WDT:
        def __init__(s, timeout=0): w.fed, w.dog = w.T, timeout
        def feed(s): w.fed = w.T
    def reset(): raise Reboot('restart')

    class File:
        """only what has been flushed survives a power cut. A small file is there at once or not at all"""
        def __init__(s, name, how): s.name, s.bytes = name, 'b' in how; s.now = b'' if 'w' in how else disk[name]; s.new = 'w' in how; s.at = 0
        def write(s, q):
            if c.get('full') is not None and w.T > w.lift + 1000 * c['full'] and not w.ground: raise OSError(28, 'ENOSPC')
            s.now += bytes(q) if s.bytes else q.encode(); return len(q)
        def flush(s):
            if c.get('full') is not None and w.T > w.lift + 1000 * c['full'] and not w.ground: raise OSError(28, 'ENOSPC')
            tick(c.get('save_ms', SAVE_MS) if s.name == 'flight_log.csv' else SMALL_MS + (ERASE_MS if w.rng.random() < .07 else 0)); disk[s.name] = s.now
        def close(s):
            if s.new: s.flush()
        def __enter__(s): return s
        def __exit__(s, *a): s.close()
        def seek(s, n, how=0): s.at = (len(disk[s.name]) if how == 2 else 0) + n; return s.at
        def read(s): q = disk[s.name][s.at:]; return q if s.bytes else q.decode()
    real_open = builtins.open
    def fake_open(name, how='r', *a, **k):
        if name not in ('flight_log.csv', 'flew', 'knock.bin', 'air'): return real_open(name, how, *a, **k)
        if name not in disk and 'r' in how: raise OSError(2, 'ENOENT')
        if c.get('full') is not None and 'w' in how and w.T > w.lift + 1000 * c['full'] and not w.ground: raise OSError(28, 'ENOSPC')
        if 'a' in how: disk.setdefault(name, b'')
        return File(name, how)
    def remove(name):
        if name not in disk: raise OSError(2, 'ENOENT')
        tick(SMALL_MS); del disk[name]

    sys.modules['machine'] = types.SimpleNamespace(Pin=Pin, SPI=SPI, I2C=I2C, PWM=PWM, ADC=ADC, UART=UART, WDT=WDT, reset=reset)
    out = sys.stdout; CODE in sys.path or sys.path.insert(0, CODE); builtins.open = fake_open
    if not say: sys.stdout = io.StringIO()
    try:
        w.T = BOOT_MS
        while True:
            for n in ('settings', 'main', 'parts', 'sensors', 'sx1278', 'ground_station'): sys.modules.pop(n, None)
            import settings as st
            if settings:                                                 # as if somebody had typed them in: everything that follows from them changes too
                src = io.open(os.path.join(CODE, 'settings.py'), encoding='utf-8').read()
                for k, v in settings.items(): src, n = re.subn(r'^%s = [^#\n]*' % k, '%s = %r  ' % (k, v), src, flags=re.M); assert n == 1, k
                exec(compile(src, 'settings.py', 'exec'), st.__dict__)
            import parts, main as fw
            fw.gc = types.SimpleNamespace(collect=lambda: None)         # this PC has memory enough, and tidying it up took two thirds of the time
            parts.os = types.SimpleNamespace(remove=remove); pins.clear(); mode.clear(); chips.clear(); chips.update({11: Bmp(w), 13: Adxl(w), 17: Radio(w), 'light': (Tsl(w, 'A'), Tsl(w, 'B'))}); w.boot, w.fed = w.T, None
            for n in (11, 13, 17): chips[n].cmd = None
            try: fw.run()
            except Stop: break
            except Reboot as e: boots.append((w.t(w.T), str(e))); w.heat.append((w.T, 0.)); w.T += BOOT_MS; w.fed = None; continue
            except BaseException as e:
                import traceback; crash = (w.t(w.T), ''.join(traceback.format_exception(e))[-900:]); break
    finally:
        printed = None if say else sys.stdout.getvalue(); sys.stdout = out; builtins.open = real_open
    if printed and 'restarting after' in printed: crash = crash or (0, printed[printed.index('restarting after'):][:300])
    import ground_station as gs
    return dict(case=case, w=w, c=c, boots=boots, crash=crash, disk=disk, st=st, gs=gs, printed=printed)


def look(r):
    """the numbers and the requirements that were missed"""
    w, c, st, gs = r['w'], r['c'], r['st'], r['gs']; t = lambda ms: round(w.t(ms), 2); miss = []; need = c.get('need', 'open'); REL, LOCK = st.SERVO_RELEASE_DEG, st.SERVO_LOCK_DEG
    opened = next((q[0] for q in w.servo if abs(q[1] - REL) < 1), None); o = None if opened is None else w.t(opened); lift, land = w.lift, w.lift + 1000 * w.land_t; cut = bool(r['boots'])
    packets = [(q['t'], q, *gs.decode_telemetry_frame(q['data'])) for q in w.sent if q['sf'] == 8 and q['air'] > 20]; beacons = [q for q in w.sent if q['sf'] == 12]
    r['gap_s'] = max([g for _, g in c.get('cuts', ())] or [0]); names = []
    for ms, _, d, ok in packets:
        if ok and (not names or names[-1][1] != d['state_name']): names.append((t(ms), d['state_name']))
    noticed = next((round(a - w.land_t, 1) for a, n in names if n == 'LANDED'), None); log = r['disk'].get('flight_log.csv', b'').decode().splitlines(); knocks = [q for q in log if q.startswith('SHOCK')]
    if r['crash']: miss.append('PROGRAM STOPPED at %.1f s: %s' % r['crash'])
    if any(not q[2] for q in w.servo): miss.append('servo told to move without power')
    if w.leak > 5: miss.append('servo fed through its signal wire for %.0f ms' % w.leak)
    if w.both > .01: miss.append('heater and servo on together for %.1f ms' % w.both)
    if not all(ok for *_, ok in packets): miss.append('a packet with a wrong checksum')
    # the air: never more than a tenth of any hour, and always with the right settings
    s, a, most = 0., 0, 0.
    for i, q in enumerate(w.sent):
        s += q['air']
        while w.sent[a]['t'] < q['t'] - 3.6e6: s -= w.sent[a]['air']; a += 1
        most = max(most, s / 3.6e6)
    if most > .10: miss.append('on the air for %.1f %% of an hour' % (100 * most))
    wrong = sum(not q['right'] and q['air'] > 20 for q in w.sent)             # one that is stopped within milliseconds is no packet
    if wrong: miss.append('%d packets with wrong radio settings' % wrong)
    # the legs
    short = False
    # after a restart it needs 5 s to start and look round and up to 2.5 s to be sure that it flies. Did the power ever stay on for that long once the legs were due, but before the landing?
    q = sorted([(a, a + g) for a, g in c.get('cuts', ()) if a != 'land'] + [(a, a + 6) for a in (c.get('hang'),) if a is not None])
    if q and not w.ground:
        due = max(w.top_t + 3, next((k / 10 for k in range(int(10 * w.top_t), int(10 * w.land_t)) if w.height(lift + 100 * k) < st.RELEASE_M), 0)) + 1.7; on, short = None, True
        for a, z in q + [(w.land_t - 1, 0)]:
            if a >= due and (on is None or a - on >= 7.5): short = False
            on = z
    if w.ground or need in ('shut', 'left'):
        if opened is not None: miss.append('LEGS OPENED%s at %+.1f s' % (' ON THE GROUND' if w.ground else '', o))
    elif opened is None:
        if need != 'maybe' and not short: miss.append('legs never opened')
    else:
        after = o - w.top_t; h = w.height(opened)
        if o < 0: miss.append('LEGS OPENED ON THE PAD at %+.1f s' % o)
        elif after < 2.9: miss.append('legs opened %.1f s after the top, still in the rocket' % after)
        elif o > w.land_t - 1 and need != 'maybe' and not short: miss.append('legs opened too late, %.1f s before landing' % (w.land_t - o))
        elif h > st.RELEASE_M + (6 if need == 'open' else 25) and after < (4.5 if c.get('spin') and any(k in c for k in ('no_bmp', 'stuck')) else 14.5) and need != 'maybe': miss.append('legs opened too high: %.0f m, %.1f s after the top' % (h, after))
    locks = [q[0] for q in w.servo if abs(q[1] - LOCK) < 1]
    if not w.ground and any(lift < q < land for q in locks): miss.append('LEGS LOCKED IN THE AIR at %.1f s' % w.t(next(q for q in locks if lift < q < land)))
    if not locks and not (any(k in c for k in ('no_bmp', 'stuck')) and any(k in c for k in ('no_acc', 'acc_stuck', 'oldlog', 'hands'))) and not ('record' in c and 'hands' in c and ('dip' in c or 'press' in c)): miss.append('legs never locked')          # with both dead nobody knows where it is. And with the record of a flight, restless, and a pressure that says it moves, it has to take it for a flight
    if any(abs(q[1] - LOCK) > 21 for q in w.servo if w.ground or q[0] < lift): miss.append('servo moved on the pad')      # up to 20 deg is the buzzing that helps to find it: the hooks are held for the first 75
    # what the ground gets to see
    if 'bad_freq' in c and w.sent: miss.append('sent on a wrong frequency')
    if 'glare' in c:
        q = [d for ms, _, d, ok in packets if d['health'] & st.FULL_LIGHT_A]
        if len(q) != 1 or max(d['light_a'] or 0 for ms, _, d, ok in packets) > 100 or packets[-1][2]['flashes_a']: miss.append('one glare: told %d times, highest light %s, %d flashes counted' % (len(q), max(d['light_a'] or 0 for ms, _, d, ok in packets), packets[-1][2]['flashes_a']))
    if not w.ground and not any(k in c for k in ('cuts', 'full', 'record')) and c.get('wait', 60) >= 60 and sum(',PAD,' in q for q in log) < c.get('wait', 60) / 10 - 2: miss.append('the wait on the pad is not in the log')
    if not w.ground and 'no_radio' not in c and 'bad_freq' not in c:
        begin = next((ms for ms, q, d, ok in packets if ok and d['state'] == 2), land) if c.get('drone') else lift + 1000       # a slow lift counts from when the can notices it
        ts = [ms for ms, q, d, ok in packets if begin <= ms <= land]; gaps = [b - a for a, b in zip(ts, ts[1:])]; gap = max(gaps or [9e9])
        if gap > 1000 and not cut and not c.get('hang') and need != 'shut' and not (need == 'maybe' and o is None): miss.append('%.2f s without a packet in flight' % (gap / 1000))
        if any(w.lift + 1000 * a > lift for a, _ in r['boots']) and 'full' not in c and not any(q.startswith('RESTART') for q in log): miss.append('the log doesn\'t say that readings are missing')
        if need == 'shut': pass
        elif noticed is None and not any(a > w.land_t for a, _ in r['boots']) and not (need == 'maybe' and beacons): miss.append('landing never noticed')
        elif noticed is None: pass
        elif noticed < 0: miss.append('landing noticed %.0f s too soon' % -noticed)
        if (noticed is not None or cut) and not beacons and w.end - land > 40e3: miss.append('no beacon after landing')
        dead = lambda key, ms: w.when(key, ms) and w.when(key, before - 500)       # since before the packet before
        for before, (ms, q, d, ok) in zip([packets[0][0] - 4000] + [p[0] for p in packets], packets):
            if d['state'] == 0: continue
            hb = d['health']; bad = lambda bit: hb & bit
            if dead('no_bmp', ms) and (d['pressure_pa'] is not None or not bad(st.NO_PRESS | st.STUCK_PRESS)) or dead('stuck', ms) and (d['pressure_pa'] is not None or not bad(st.STUCK_PRESS | st.NO_PRESS)): miss.append('dead pressure sensor sent as %s' % d['pressure_pa']); break
            if dead('no_acc', ms) and not c.get('hang') and (d['peak_accel_g'] is not None and d['state'] != 4 or not bad(st.NO_ACC)): miss.append('dead accelerometer sent as %s g' % d['peak_accel_g']); break
            if c.get('which') != 'A' and dead('no_light', ms) and (d['light_b'] is not None or not bad(st.NO_LIGHT_B)): miss.append('dead light sensor sent as %s' % d['light_b']); break
            if dead('bright', ms) and not bad(st.FULL_LIGHT_A): miss.append('daylight not reported'); break
            if d['pressure_pa'] is not None and not c.get('puff') and abs(d['pressure_pa'] - w.pascal(ms - 500)) > 900: miss.append('pressure %s sent, %.0f is right' % (d['pressure_pa'], w.pascal(ms))); break
        flown = [d for ms, q, d, ok in packets if lift < ms < land]
        if 'flashes' in c and (packets[-1][2]['flashes_a'], packets[-1][2]['flashes_b']) != (len(c['flashes']), 0): miss.append('%d flashes counted, there were %d' % (packets[-1][2]['flashes_a'], len(c['flashes'])))
    blind = need == 'maybe' and r['boots'] and any(k in c for k in ('no_bmp', 'stuck', 'cuts'))       # two faults, one of them a restart: whether it still flies can't be told then
    if not w.ground and 'full' not in c and not blind and not any(k in c for k in ('no_acc', 'acc_stuck')) and not knocks and need != 'shut' and not any(a - max(r['gap_s'], 5.) - .02 < w.land_t < a + BOOT_MS / 1000 + .5 for a, _ in r['boots']): miss.append('landing knock not in the log')
    on = [v for (ms, v), (nx, _) in zip(w.heat, w.heat[1:] + [(1e18, 0)]) if nx > 8000]                                # the heater, from 8 s after the first switch-on
    if ('ntc' in c and any(v > 0 for ms, v in w.heat if w.when('ntc', ms - 500) and w.when('ntc', ms))) or (c.get('settings', {}).get('HEATER_OHMS', 30) != 30 and max(on or [0]) > 0) or (c.get('vbat', 4) < 3.5 and max(on or [0]) > 0): miss.append('HEATER ON')
    if 'BATTERY_SCALE' in c.get('settings', {}) and any(abs(d['battery_mv'] - 1000 * c['vbat']) > 25 for *_, d, ok in packets): miss.append('battery voltage wrong although its scale is known')
    if w.ground and names and names[-1][1] not in ('PAD', 'BOOST', 'SELF_TEST') and not any(k in c for k in ('record', 'rawrecord')): miss.append('ends in state ' + names[-1][1])      # BOOST: up to a minute if the pressure says that it is up
    grid = [(round(-30 + .2 * k, 1), round(w.height(lift - 30e3 + 200 * k), 1)) for k in range(int((min(w.end, lift + 300e3) - lift + 30e3) / 200) + 1)]
    res = dict(case=r['case'], title=c.get('title', r['case']), miss=miss, open_t=None if o is None else round(o, 2), open_h=None if o is None else round(w.height(opened), 1), boots=[(round(a, 1), b) for a, b in r['boots']], heater_max=round(max(on or [0])), heater=round(w.heat[-1][1]),
               noticed=noticed, packets=len(packets), beacons=len(beacons), air=round(100 * most, 1), wrong=wrong, knocks=len(knocks), knock=knocks[-1][:200] if knocks else None, log_lines=len(log), states=names, top=round(w.top), servo=[(t(a), b) for a, b, _ in w.servo][:12], line=grid,
               gap=None if w.ground or 'no_radio' in c or 'bad_freq' in c or gap > 1e9 else round(gap), health=packets[-1][2]['health'] if packets else None)
    return res


def show(r):
    legs = 'legs stay shut' if r['open_t'] is None else 'legs open at %+.1f s, %.0f m' % (r['open_t'], r['open_h'])
    print('%-58s %s | %s | longest gap %s ms, %d packets, %d beacons, %.1f %% of the hour | landing noticed after %s s, %d knock(s) in the log | heater up to %d %%%s | %s' % (r['title'], 'MISSED: ' + '; '.join(r['miss']) if r['miss'] else 'right', legs, r['gap'], r['packets'], r['beacons'], r['air'], r['noticed'], r['knocks'], r['heater_max'], ''.join(' | %s at %+.1f s' % (b, a) for a, b in r['boots']), ' '.join('%s %+.1f' % (n, t) for t, n in r['states'])), flush=True)


# ---------------- many at once ----------------
def pad_trouble(seed):
    """one to three random things that can go wrong while the can stands on the pad"""
    g = random.Random(seed); c = dict(ground=1, title='pad %d' % seed, wait=25, last=30, offset=tuple(round(g.gauss(0, .6), 2) for _ in range(3))); t = lambda: round(g.uniform(-24, 15), 2)
    def press():
        a = t(); q = [(a, 0.)]
        for _ in range(g.randint(1, 4)): a += g.choice((g.uniform(.05, 1), g.uniform(1, 8))); q.append((round(a, 2), round(g.choice((1, -1)) * g.uniform(50, 1500) if g.random() < .75 else 0., 0)))
        c['press'] = q
    def knock():
        a = t()                                                                         # hard ones are short: nobody can push a standing can with 30 g for longer than some hundredths of a second
        for _ in range(g.randint(1, 3)): a += g.uniform(.3, 3); q = g.uniform(3, 60); c.setdefault('pulls', []).append((round(a, 2), round(a + g.uniform(.02, .4 if q < 10 else .06), 3), round(q, 1)))
    def bmp(): a = t(); c[g.choice(('no_bmp', 'stuck'))] = (a, g.choice((EVER, a + g.uniform(.5, 20))))
    def acc(): a = t(); c[g.choice(('no_acc', 'acc_stuck'))] = (a, g.choice((EVER, a + g.uniform(.5, 20))))
    def old(): c['record'] = '%s %.0f 0.4 -0.4 0.4' % (g.choice('PFRL'), 100129 + g.uniform(-900, 900))
    def blip(): c['cuts'] = [(t(), g.uniform(.1, 3))]
    def shake(): a = t(); c['shake'] = (a, a + g.uniform(1, 10))
    def windy(): c['gust'] = 1
    def chips(): c[g.choice(('bmp_reset', 'acc_reset'))] = t()
    for f in g.sample((press, press, knock, knock, bmp, acc, old, blip, shake, windy, chips), g.randint(1, 3)): f()
    return c


def pad_hard(seed):
    """two to four at once, worse and more cunning than pad_trouble()"""
    g = random.Random(seed + 7_000_000); c = pad_trouble(seed + 7_000_000); t = lambda: round(g.uniform(-24, 15), 2)
    def hands(): a = g.choice((-30., t())); c['hands'] = [(a, a + g.uniform(3, 45), g.uniform(.03, .4), g.uniform(.4, 2.5))]
    def dip(): c['dip'] = (t(), g.uniform(3, 25), g.uniform(500, 3500))
    def ramp(): a = t(); n = g.uniform(3, 15); q = g.choice((-1, 1)) * g.uniform(300, 2500); c['press'] = [(a, 0.), (a + g.uniform(.5, n), -abs(q)), (a + n, -abs(q)), (a + n + g.uniform(3, 15), g.choice((0., q)))]
    def push(): a = t(); q = g.uniform(3, 9); c['pulls'] = [(a, a + g.uniform(.1, min(.7, 20 / 9.81 / (q - 1))), q), (a + .8, a + .8 + g.uniform(.1, 2.5), g.uniform(0, .6))]         # nobody throws a can faster than 20 m/s
    def old(): c['record'] = '%s %.0f 0.4 -0.4 0.4' % (g.choice('FFRRB'), 100129 + g.choice((g.uniform(-900, 900), g.uniform(500, 3500))))
    def log(): old(); c['oldlog'] = dict(mv=3920 + g.uniform(-250, 250), a=15.8 + g.uniform(-4, 4), b=12.5 + g.uniform(-2, 2), up=g.uniform(2, 30))
    def dead(): c[g.choice(('no_bmp', 'stuck', 'no_acc', 'acc_stuck'))] = (g.choice((-EVER, t())), EVER)
    def cut(): c['cuts'] = [(t(), g.uniform(.1, 3))]
    for f in g.sample((hands, hands, dip, ramp, push, old, log, dead, dead, cut), g.randint(1, 3)): f()
    if 'record' in c: q = c['record'].split(); c['record'] = '%s %s %s' % (q[0], q[1], ' '.join('%.2f' % (v + g.gauss(0, .1)) for v in c['offset']))        # the same chip as last time, a little colder or warmer
    c['title'] = 'hard %d: %s' % (seed, ' '.join(k for k in c if k not in ('ground', 'title', 'wait', 'last', 'offset'))); return c


def flight_two(seed):
    """two different troubles in one flight"""
    a, b = flight_trouble(seed + 9_000_000), flight_trouble(seed + 11_000_000); c = dict(b); c.update(a); c['title'] = 'two %d: %s' % (seed, ' '.join(k for k in c if k not in ('title', 'wait', 'after', 'acc', 'down', 'offset', 'press', 'need'))); c['need'] = 'maybe'; c['after'] = 80; return c


def flight_trouble(seed):
    g = random.Random(seed); c = dict(title='flight %d' % seed, wait=20, after=35, acc=g.uniform(9.5, 16), down=g.uniform(10, 15), offset=tuple(round(g.gauss(0, .6), 2) for _ in range(3)), press=[(-60, 0), (60, g.uniform(-60, 60))]); a = g.uniform(-3, 34)
    k = g.choice(('nothing', 'weak', 'gust', 'puff', 'no_bmp', 'stuck', 'no_acc', 'acc_stuck', 'bmp_reset', 'acc_reset', 'light_reset', 'radio_reset', 'no_light', 'no_done', 'save_ms', 'cuts', 'hang', 'bmp_gap', 'bounce'))
    if k in ('gust', 'puff'): c[k] = 1
    elif k == 'weak': c['acc'] = g.uniform(5.5, 9.5)              # 85 to 240 m. Below 150 m a dead accelerometer or a power cut on top of that is too much for it
    elif k in ('no_bmp', 'stuck', 'no_acc', 'acc_stuck', 'no_light', 'no_done'): c[k] = (a, EVER)
    elif k == 'bmp_gap': c['no_bmp'] = (a, a + g.uniform(.3, 6))
    elif k in ('bmp_reset', 'acc_reset', 'light_reset', 'radio_reset'): c[k] = a
    elif k == 'save_ms': c[k] = g.uniform(20, 180)
    elif k == 'cuts': c[k] = [(a if g.random() < .7 else g.uniform(-9, 0), g.uniform(.05, 3))]
    elif k == 'bounce':                                            # a contact that opens several times in a row
        a = g.uniform(-9, 34); q = []
        for _ in range(g.randint(2, 4)): q.append((a, g.uniform(.02, .6))); a += q[-1][1] + g.uniform(.05, 3.5)
        c['cuts'] = q
    elif k == 'hang': c[k] = max(2., a)
    if k in ('no_bmp', 'stuck', 'bmp_gap', 'cuts', 'bounce', 'hang', 'no_acc', 'acc_stuck'): c['need'] = 'any'
    h = random.Random(seed + 5_000_000)                                                    # what every real rocket does more or less
    if h.random() < .5: c['loose'] = 1
    if h.random() < .5: c['spin'] = h.uniform(.1, 1.5)
    return c


def cut_cases():
    w = World({}); return {'cut %+.1f s for %g s' % (t, gap): dict(title='power gone at %+.1f s for %g s' % (t, gap), wait=20, after=45, cuts=[(t, gap)], need='any') for gap in (.2, 1., 3.) for t in [k / 4 for k in range(-32, 4)] + [k / 2 for k in range(2, int(2 * w.land_t) + 7)]}      # from 8 s before the launch on, in finer steps: it may come back just as the rocket goes off


def fine_cases():
    """the power gone once or twice in a row, in steps of a tenth of a second, from 9 s before the launch to 13 s after it"""
    c = lambda n, *q: (n, dict(title=n, wait=20, after=45, cuts=list(q), need='any')); one = [c('one %.2f %g' % (k / 20, gap), (k / 20, gap)) for gap in (.05, .2, .6, 1.5) for k in range(-180, 260, 2)]
    return dict(one + [c('two %.2f %g' % (k / 20, pause), (k / 20, .2), (k / 20 + .2 + pause, .2)) for k in range(-180, 60, 3) for pause in (.4, 1.3, 2.6, 4.2)])


def one(job):
    name, c, seed = job
    return look(fly(name, c, seed))


LONG = ('weather', 'wait')          # two hours each


def many(jobs, quiet=True):
    from concurrent.futures import ProcessPoolExecutor
    out = []
    with ProcessPoolExecutor(int(os.environ.get('JOBS', 6))) as ex:
        for r in ex.map(one, jobs, chunksize=max(1, len(jobs) // 60)):
            out.append(r)
            if r['miss'] or not quiet: show(r)
    return out


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True); v = sys.argv[1:]; keep = lambda r: json.dump(r, open(os.path.join(OUT, r['case'] + '.json'), 'w'))
    if v and v[0] in CASES: q = look(fly(v[0], CASES[v[0]], say='SAY' in os.environ)); keep(q); show(q); res = [q]
    elif v[:1] == ['pad']:
        n = int((v + ['600'])[1]); first = int((v + ['', '0'])[2]) if len(v) > 2 else 0; res = many([('pad %d' % k, pad_trouble(k), k) for k in range(first, first + n)])
    elif v[:1] == ['hard']:
        n = int((v + ['1000'])[1]); first = int(v[2]) if len(v) > 2 else 0; res = many([('hard %d' % k, pad_hard(k), k) for k in range(first, first + n)])
    elif v[:1] == ['two']:
        n = int((v + ['500'])[1]); first = int(v[2]) if len(v) > 2 else 0; res = many([('two %d' % k, flight_two(k), k) for k in range(first, first + n)]); print('legs opened in %d of %d' % (sum(r['open_t'] is not None for r in res), len(res)))
    elif v[:1] == ['storm']:
        n = int((v + ['300'])[1]); first = int(v[2]) if len(v) > 2 else 0; res = many([('flight %d' % k, flight_trouble(k), k) for k in range(first, first + n)])
    elif v[:1] in (['cuts'], ['fine']):
        q = list((cut_cases if v[0] == 'cuts' else fine_cases)().items()); part = v[1:2]; q = q[int(part[0].split('/')[0]) - 1::int(part[0].split('/')[1])] if part else q; res = many([(k, c, 1) for k, c in q])
    else:
        res = many([(k, c, 1) for k, c in CASES.items() if k in v or not v or v == ['short'] and k not in LONG], quiet=False)
        for r in res: keep(r)
    bad = [r for r in res if r['miss']]; print('%d of %d as they should be' % (len(res) - len(bad), len(res))); sys.exit(1 if bad else 0)
