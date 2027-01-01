"""What the ground station, the laptop and the radio's hourly budget do when things go wrong. Needs nothing but Python; takes a minute.

python ground_test.py            everything
The flights come from flight_sim.py, so every packet is one that the real flight code has sent. Lost packets are known here, and so is the true time of the
launch and the touchdown. The ground station is not told either: its result is compared with them.
"""
import io, os, random, re, sys, time
sys.dont_write_bytecode = True
import flight_sim as F

bad = []
def check(what, ok, more=''):
    print('%-86s %s %s' % (what, 'right' if ok else 'WRONG', more), flush=True)
    if not ok: bad.append(what)


def heard(r, lose, rng):
    """the packets that arrive, with the time at which the ground station's own clock would have them: it started long before and runs on when the can restarts"""
    return [(int(q['t'] + q['air']) + 5_000_000, q['data']) for q in r['w'].sent if q['sf'] == 8 and rng.random() >= lose]


def scores():
    for name, c, lose in (('normal', {}, 0.), ('normal, 15 % lost', {}, .15), ('normal, 60 % lost', {}, .6), ('30 s on the pad, cut at 12 s', dict(wait=30, cuts=[(12, 1)]), 0.), ('31 s on the pad, cut at 12 s', dict(wait=31, cuts=[(12, 1)]), 0.),
                          ('60 s on the pad, cut at 12 s', dict(wait=60, cuts=[(12, 1)]), .1), ('two cuts', dict(wait=31, cuts=[(9, 1), (26, 2)]), .1), ('pressure sensor dies in flight', dict(no_bmp=(9, F.EVER), after=70), 0.),
                          ('no pressure sensor', dict(no_bmp=(-F.EVER, F.EVER), after=70), 0.), ('only a knock', dict(ground=1, pulls=[(0, .3, 5.)]), 0.), ('radio quiet until the descent', {}, 'late')):
        r = F.fly('x', c); w, gs = r['w'], r['gs']; rng = random.Random(4); time.ticks_diff = lambda a, b: a - b
        q = heard(r, 0. if lose == 'late' else lose, rng); q = [x for x in q if lose != 'late' or not w.lift - 9000 < x[0] - 5_000_000 < w.lift + 12_000]; s, said, crash = gs.Score(), None, None
        for ms, raw in q:
            d, ok = gs.decode_telemetry_frame(raw)
            try: said = s.add(d, ms) or said
            except Exception as e: crash = repr(e)
        first = min([w.t(ms - 5_000_000) for ms, raw in q if gs.decode_telemetry_frame(raw)[0]['state'] in (2, 3)] or [0]); lo = 0 if lose != 'late' else first
        true_s = {int(w.t(ms - 5_000_000) - lo) for ms, raw in q for d in [gs.decode_telemetry_frame(raw)[0]] if lo <= w.t(ms - 5_000_000) <= w.land_t and d['pressure_pa'] is not None and d['air_temp_c'] is not None and d['state'] in (0, 2, 3)}
        m = re.search(r'MISSION: (\d+) of (\d+) seconds', said or ''); out = tuple(map(int, m.groups())) if m else None; long = w.land_t - lo if w.land_t < 1e6 else 0
        if c.get('ground'): check('score, ' + name, crash is None and said is None, 'nothing to say'); continue
        known = out is not None and out[0] <= out[1] and abs(out[0] - len(true_s)) <= 3 and (abs(out[1] - long) <= 3 or 'guess' in said)
        check('score, ' + name, crash is None and known, '%s, true: %d of %.0f s%s' % (out, len(true_s), long, crash or ''))
    r = F.fly('x', {}); gs = r['gs']; t = gs.Tally(); rng = random.Random(1); t.begin(); got = [n for n in range(65520, 65640) if rng.random() > .1]; said = [x for n in got for x in [t.add(n & 0xFFFF)] if x]
    first = got[0]; true = len([n for n in got if n - first < 50]); check('count of 50, across the turn of the counter', said and '%d of 50' % true in said[0], said and said[0][:50])


class Broken:
    """a file that fails when told to, like a full or a broken memory"""
    def __init__(s, when): s.q, s.when, s.n = [], when, 0
    def write(s, t):
        s.n += 1
        if s.when(s.n): raise OSError(28, 'ENOSPC')
        s.q.append(t)
    def flush(s): pass


def laptop():
    sys.path.insert(0, F.CODE); import laptop_log as L
    class Cable:
        def __init__(s, lines): s.lines = lines
        def readline(s):
            if not s.lines: raise OSError('cable out')
            return s.lines.pop(0)
    rows = [b'%d,PAD,1\r\n' % i for i in range(300)]
    f, shown = Broken(lambda n: False), []; k = L.Keeper(f, shown.append)
    for part in (rows[:100], rows[100:250], rows[250:]):
        try: L.copy_lines(Cable(list(part)), k, lambda t: None, lambda f_: '12:00:00')
        except OSError: pass
    check('laptop: the cable falls out twice, the same file goes on', [int(l.split(',')[0]) for l in ''.join(f.q).splitlines()] == list(range(300)))
    f, shown = Broken(lambda n: 100 < n < 180), []; k = L.Keeper(f, shown.append)
    try: L.copy_lines(Cable(list(rows)), k, lambda t: None, lambda f_: '12:00:00')
    except OSError: pass
    check('laptop: disk full for 80 lines, nothing lost, said once', [int(l.split(',')[0]) for l in ''.join(f.q).splitlines()] == list(range(300)) and len(shown) == 2, '%d messages' % len(shown))


def copies():
    gs = F.fly('x', dict(ground=1, last=5))['gs']; real = __builtins__.open if hasattr(__builtins__, 'open') else __builtins__['open']
    for where in ('open', 'write 3', 'flush 3'):
        for broken in ('one', 'two'):
            files = {}
            class File:
                def __init__(s, name): s.name, s.n = name, 0; files.setdefault(name, [])
                def write(s, t):
                    s.n += 1
                    if s.name == broken and where == 'write 3' and s.n >= 3: raise OSError(5, 'EIO')
                    files[s.name].append(t)
                def flush(s):
                    if s.name == broken and where == 'flush 3' and s.n >= 3: raise OSError(5, 'EIO')
            def fake(name, how):
                if name == broken and where == 'open': raise OSError(5, 'EIO')
                return File(name)
            gs.open = fake; out = sys.stdout; sys.stdout = io.StringIO()
            try:
                q = [gs.Copy('one'), gs.Copy('two')]
                for i in range(10): [c.write('row %d' % i) for c in q]
            finally: sys.stdout = out
            other = {'one': 'two', 'two': 'one'}[broken]; check('board: copy "%s" fails at %s, the other has everything' % (broken, where), len(files[other]) == 11)


def budget():
    """the radio's budget: nobody may push it over 10 % of an hour, not even with restarts at random"""
    import types
    p = sys.modules['parts']; disk = {}; now = [0]; time.ticks_ms = lambda: now[0]; time.ticks_add = lambda a, b: a + b; time.ticks_diff = lambda a, b: a - b
    class File:
        def __init__(s, name, how): s.name, s.how, s.q = name, how, ''
        def __enter__(s): return s
        def __exit__(s, *a):
            if 'w' in s.how: disk[s.name] = s.q
        def read(s):
            if s.name not in disk: raise OSError(2)
            return disk[s.name]
        def write(s, t): s.q += t
    def fake(name, how='r'):
        if 'r' in how and name not in disk: raise OSError(2)
        return File(name, how)
    p.open = fake
    for name, restarts, period in (('never restarted, 0.8 s', 0, 800), ('restarted once, 0.8 s', 1, 800), ('restarted 6 times, 0.8 s', 6, 800), ('restarted 6 times, 2 s', 6, 2000)):
        worst = 0
        for seed in range(6):
            rng = random.Random(seed); disk.clear(); now[0] = 0; a = p.AirTime(); sent = []; cuts = sorted(rng.uniform(.2, 2.2) * 3.6e6 for _ in range(restarts))
            while now[0] < 2.5 * 3.6e6:
                if cuts and now[0] > cuts[0]: cuts.pop(0); a = p.AirTime()
                a.keep()
                if a.free(134): a.add(134); sent.append(now[0])
                now[0] += period
            j = 0; s = 0
            for t in sent:
                s += 134
                while sent[j] < t - 3.6e6: s -= 134; j += 1
                worst = max(worst, s)
        check('radio budget: ' + name, worst <= 360_000, '%.1f s in the worst hour, 360 are allowed' % (worst / 1000))
    disk.clear(); disk['air'] = '1 2 kaputt'; a = p.AirTime(); check('radio budget: the file can\'t be read', sum(a.slices) == 260_000, 'reckons with %d s' % (sum(a.slices) // 1000))


def cutoff():
    """at which real voltage does the heater go off and on again? For every mix of resistors 1 % off and a 3.3 V that is 2 % off"""
    for scaled in (False, True):
        off, on = [], []
        for r15 in (.99, 1.01):
            for r16 in (.99, 1.01):
                for ref in (.98, 1.02):
                    reads = 2 * r16 / (r15 + r16) / ref; F.fly('x', dict(ground=1, last=-20, settings=dict(HEATER_OHMS=30., BATTERY_SCALE=round(1 / reads, 3) if scaled else 0.))); fw = sys.modules['main']; pid = fw.HeaterPID(); v, low = 4.0, None
                    say = lambda mv: pid.update(15., .2, mv / 1000 * reads * (fw.BATTERY_SCALE or 1.)) > 0
                    off.append(next(mv for mv in range(4000, 3000, -1) if not say(mv))); on.append(next(mv for mv in range(off[-1], 4200) if say(mv)))
        check('heater goes off above 3.50 V, %s' % ('scale measured' if scaled else 'nothing measured'), min(off) >= 3500 and (not scaled or max(off) <= 3535) and min(b - a for a, b in zip(off, on)) > 80, 'off between %d and %d mV, on again at most at %d' % (min(off), max(off), max(on)))


def after_the_flight():
    """check_flight.py on two flights, against what really happened in them"""
    import check_flight as C, contextlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        for name, c in (('normal', {}), ('power cut at 12 s', dict(cuts=[(12, 1)])), ('never launched', dict(ground=1))):
            r = F.fly('x', c); w, gs = r['w'], r['gs']; rng = random.Random(3); a, b = os.path.join(d, 'can.csv'), os.path.join(d, 'laptop.csv'); open(a, 'wb').write(r['disk']['flight_log.csv']); got = []
            with open(b, 'w') as f:
                f.write(gs.CSV_HEAD + ',laptop_time\n# READY\n')
                for q in w.sent:
                    if q['sf'] == 8 and rng.random() > .1: f.write(gs.csv_line(gs.decode_telemetry_frame(q['data'])[0], -80, 9.) + ',12:00:00\n'); got.append(w.t(q['t']))
            with contextlib.redirect_stdout(io.StringIO()): code, out = C.main([a, b])
            t = '\n'.join(out); m = re.search(r'arrived in (\d+) of (\d+) seconds', t); lost = c.get('cuts', [(0, 0)])[0][1] + 4.6 if c.get('cuts') else 0
            if c.get('ground'): check('evaluation, ' + name, 'No flight in this log' in t); continue
            secs = len({int(x) for x in got if 0 <= x <= w.land_t}); ok = m and abs(int(m[1]) - secs) <= 3 and abs(int(m[2]) + lost - w.land_t) <= 3
            check('evaluation, ' + name, ok and ('the power failed about 1' in t) == bool(lost) and ('NOT complete' in t) == bool(lost) and 'The servo was told to open the legs' in t, '%s of %s seconds, true: %d of %.0f' % (m and m[1], m and m[2], secs, w.land_t))


if __name__ == '__main__':
    scores(); laptop(); copies(); budget(); cutoff(); after_the_flight()
    print('%d wrong' % len(bad)); sys.exit(1 if bad else 0)
