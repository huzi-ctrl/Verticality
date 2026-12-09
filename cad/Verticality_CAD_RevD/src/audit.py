"""Build audit for the Rev D CAD: runs every check on the real solids and writes out/audit/audit.json.

python3 audit.py [section ...]   sections: interference envelope sweep ring finger clearance print mass mech joints
"""
import os, sys, json, math as m, time
import numpy as np
import cadquery as cq
import trimesh
from shapely.geometry import Point, Polygon, box as sbox
from shapely.ops import unary_union
from shapely import affinity
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from params import *
from cqh import *
import geo2d as g
import parts_legs as pl
import parts_body as pb
import bought as bo
import assembly as A

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'out', 'audit')
os.makedirs(OUT, exist_ok=True)
R = {}


def ivol(a, b):
    try:
        return a.intersect(b).Volume()
    except Exception:
        return float('nan')


def dist(a, b):
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    d.Perform()
    return d.Value() if d.IsDone() else float('nan')


def bbo(a, b, pad=0.05):
    A_, B_ = a.BoundingBox(), b.BoundingBox()
    return not (A_.xmax + pad < B_.xmin or B_.xmax + pad < A_.xmin or A_.ymax + pad < B_.ymin or B_.ymax + pad < A_.ymin
                or A_.zmax + pad < B_.zmin or B_.zmax + pad < A_.zmin)


def tess(s, tol=0.02):
    v, f = s.tessellate(tol, 0.15)
    return trimesh.Trimesh(np.array([[p.x, p.y, p.z] for p in v]), np.array(f), process=True)


# ------------------------------------------------------------------ interference
# designed press fits: lock-finger roots in the base, and the staggered vial-sleeve retention pads (vial and block bore)
PLANNED_FITS = {frozenset(p) for p in [('base', 'L1 finger'), ('base', 'L2 finger'), ('base', 'L3 finger'),
                                         ('sleeve A', 'vial A'), ('sleeve B', 'vial B'), ('block', 'sleeve A'), ('block', 'sleeve B')]}


def interference():
    res = {}
    for state in ('flight', 'deployed'):
        items = A.build_assembly(state)
        hits, n = [], 0
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if not bbo(a[1], b[1]):
                    continue
                n += 1
                v = ivol(a[1], b[1])
                if v != v or v > 0.02:
                    hits.append(dict(a=a[0], b=b[0], vol_mm3=round(v, 3), planned=frozenset((a[0], b[0])) in PLANNED_FITS))
        res[state] = dict(pairs_checked=n, items=len(items), overlaps=hits,
                          unplanned=[h for h in hits if not h['planned']])
        print(state, 'pairs', n, 'overlaps', len(hits), 'unplanned', len(res[state]['unplanned']))
        for h in hits:
            print('   ', h)
    R['interference'] = res


# ------------------------------------------------------------------ envelope
def envelope():
    items = A.build_assembly('flight')
    rmax, zmin, zmax, who = 0, 1e9, -1e9, ''
    for name, s, kind in items:
        msh = tess(s, 0.01)
        r = np.sqrt(msh.vertices[:, 0] ** 2 + msh.vertices[:, 1] ** 2).max()
        if r > rmax:
            rmax, who = r, name
        zmin = min(zmin, msh.vertices[:, 2].min()); zmax = max(zmax, msh.vertices[:, 2].max())
    R['envelope'] = dict(max_radius=round(float(rmax), 3), max_radius_part=who, z_min=round(float(zmin), 2), z_max=round(float(zmax), 2),
                         diameter=round(float(2 * rmax), 2), height=round(float(zmax - zmin), 2), can=dict(d=CAN_D, h=CAN_H),
                         ok=bool(2 * rmax <= OD + 0.01 and zmax - zmin <= CAN_H))
    print(R['envelope'])


# ------------------------------------------------------------------ leg sweep
def leg_group(state_open_th):
    P = {pid: A.part(pid) for pid in ('VT-03 leg', 'VT-05 crush foot', 'VT-04 hub axle', 'VT-04M hub axle mirror')}
    parts = [P['VT-03 leg'], P['VT-05 crush foot'], P['VT-04 hub axle'], P['VT-04M hub axle mirror'], bo.foot_pin()]
    return [pl.open_leg(s, state_open_th) for s in parts]


def sweep():
    flight = {n: s for n, s, k in A.build_assembly('flight')}
    dep = {n: s for n, s, k in A.build_assembly('deployed')}
    obst_names = ['base', 'shell', 'latch ring', 'lower bulkhead', 'block', 'battery', 'servo', 'pinion', 'switch']
    res = {}
    for li, a in enumerate(LEGS):
        rows = []
        for th in list(np.arange(0, TH_OPEN + 0.01, 5.0)) + [TH_OPEN - 1, TH_OPEN - 0.5]:
            grp = [rotz(s, a) for s in leg_group(float(th))]
            worst = []
            for on in obst_names:
                ob = dep[on] if on in ('latch ring', 'pinion') else flight[on]
                for s in grp:
                    if bbo(s, ob):
                        v = ivol(s, ob)
                        if v > 0.02:
                            worst.append((on, round(v, 3)))
            rows.append(dict(th=float(th), hits=worst))
        bad = [r for r in rows if r['hits']]
        res['L%d' % (li + 1)] = dict(angles=len(rows), clear=len(bad) == 0, hits=bad)
        print('leg', li + 1, 'angles', len(rows), 'hits', bad[:6])
    a = LEGS[0]; mins = []
    for th in list(np.arange(5, TH_OPEN - 4, 10.0)) + [TH_OPEN - 4, TH_OPEN - 3, TH_OPEN - 2, TH_OPEN - 1, TH_OPEN - 0.5]:
        lg = rotz(pl.open_leg(A.part('VT-03 leg'), float(th)), a)
        mins.append((float(th), round(dist(lg, flight['base']), 3), round(dist(lg, flight['shell']), 3)))
    res['running_clearance_L1'] = mins
    lock = []
    for th in (0.5, 1.0, 2.0, 4.0):
        lg = rotz(pl.open_leg(A.part('VT-03 leg'), th), a)
        lock.append((th, round(ivol(lg, flight['latch ring']), 3)))
    res['locked_ring_blocks_opening'] = lock
    over = []
    for th in (TH_OPEN + 0.5, TH_OPEN + 1.0, TH_OPEN + 2.0):
        lg = rotz(pl.open_leg(A.part('VT-03 leg'), th), a)
        over.append((th, round(ivol(lg, flight['base']), 3)))
    res['stop_blocks_overtravel'] = over
    print('locked blocks', lock, 'stop', over)
    R['sweep'] = res


# ------------------------------------------------------------------ ring rotation + gear mesh
def ring_rot():
    flight = {n: s for n, s, k in A.build_assembly('flight')}
    ring = A.part('VT-08 latch ring'); pin = A.part('VT-09 pinion')
    obst = ['shell', 'lower bulkhead', 'servo', 'battery', 'base', 'L1 leg', 'L2 leg', 'L3 leg', 'block', 'switch']
    rows = []
    for t in np.arange(0, REL + 0.01, 1.0):
        rr = rotz(ring, -float(t))
        pp = rotx(pin, -float(t) * SECT_RM / (MOD * NPIN / 2), c=(0, 0, PIN_ZA))
        hits = []
        for on in obst:
            if bbo(rr, flight[on]):
                v = ivol(rr, flight[on])
                if v > 0.02:
                    hits.append((on, round(v, 3)))
        mesh = ivol(rr, pp)
        gap = dist(rr, pp)
        rows.append(dict(t=float(t), hits=hits, ring_pinion_overlap=round(mesh, 4), ring_pinion_gap=round(gap, 3)))
    R['ring'] = dict(rows=rows, clear=all(not r['hits'] for r in rows),
                     max_gear_overlap=max(r['ring_pinion_overlap'] for r in rows),
                     min_gear_gap=min(r['ring_pinion_gap'] for r in rows))
    print('ring clear', R['ring']['clear'], 'max gear overlap', R['ring']['max_gear_overlap'], 'min gap', R['ring']['min_gear_gap'])
    for r in rows:
        if r['hits']:
            print('  ', r)


# ------------------------------------------------------------------ finger kinematics (2D, along the tooth band)
def finger():
    kn = g.knuckle().difference(g.lock_notch()).difference(g.stowed_detent())
    tooth = g.finger_tooth_uw()
    rows = []
    for th in np.arange(0, TH_OPEN + 0.01, 2.5):
        k = g.rot_cw(kn, float(th))
        lo, hi = 0.0, 3.0
        for _ in range(30):
            mid = (lo + hi) / 2
            if affinity.translate(tooth, -mid, 0).intersection(k).area > 1e-6:
                lo = mid
            else:
                hi = mid
        rows.append((float(th), round(hi if hi > 1e-3 else 0.0, 3)))
    defl = [d for _, d in rows]
    Lb = FING['tooth_y'][1] - FING['y_clamp'] - (FING['tooth_y'][1] - FING['tooth_y'][0]) / 2
    I = FING['h'] * FING['t'] ** 3 / 12
    k = 3 * E_PCTG * I / Lb ** 3
    dmax = max(defl)
    strain = 3 * FING['t'] * dmax / (2 * Lb ** 2)
    F = k * dmax
    fric = 0.30 * F * KN_R
    R['finger'] = dict(deflection_vs_angle=rows, relaxed_stowed=rows[0][1] < 0.05, locked_open=rows[-1][1] < 0.05,
                       max_deflection=dmax, beam_free_len=round(Lb, 2), stiffness_N_per_mm=round(k, 2), force_N=round(F, 2),
                       strain_pct=round(100 * strain, 2), friction_torque_Nmm=round(fric, 2))
    print({k_: v for k_, v in R['finger'].items() if k_ != 'deflection_vs_angle'})
    print('  defl', rows[::6])


# ------------------------------------------------------------------ clearances
PAIRS = [('latch ring', 'battery'), ('latch ring', 'servo'), ('latch ring', 'pinion'), ('pinion', 'lower bulkhead'), ('pinion', 'shell'),
         ('latch ring', 'lower bulkhead'), ('latch ring', 'shell'), ('L1 leg', 'latch ring'), ('L2 leg', 'latch ring'), ('L3 leg', 'latch ring'),
         ('servo', 'battery'), ('servo', 'lower bulkhead'), ('battery', 'shell'), ('battery', 'base'), ('battery', 'L1 leg'), ('battery', 'L2 leg'), ('battery', 'L3 leg'),
         ('L1 leg', 'shell'), ('L1 leg', 'base'), ('L1 leg', 'lower bulkhead'), ('L1 foot', 'block'), ('L1 foot', 'shell'), ('L3 foot', 'block'),
         ('pcb c22', 'cap'), ('pcb bmp', 'cap'), ('pcb bmp', 'shell'), ('pcb j1', 'cap'), ('pcb u3', 'cap'), ('pcb ra02', 'cap'), ('eyebolt', 'pcb u1'), ('eyebolt', 'pcb'),
         ('adxl375', 'pcb'), ('adxl375', 'pcb u3_leads'), ('antenna', 'pcb ra02'), ('antenna', 'rod 210'), ('antenna', 'cap nut 270'),
         ('cap nut 150', 'pcb bmp'), ('cap nut 30', 'pcb j1'), ('cap', 'pcb bmp'), ('cap screw 30', 'shell'), ('cap nut 30', 'cap'),
         ('base nut 90', 'battery'), ('base screw 90', 'ballast'), ('base screw 210', 'ballast'), ('base nut 90', 'base'),
         ('base screw 90', 'shell'), ('eyebolt', 'pcb u2'), ('eyebolt', 'cap'),
         ('nut 0', 'servo'), ('nut 0', 'latch ring'), ('nut 2', 'latch ring'), ('nut 4', 'latch ring'), ('block', 'L2 foot'),
         ('switch', 'battery'), ('switch', 'servo'), ('switch', 'latch ring'), ('sleeve A', 'heater'), ('vial A', 'tsl A'), ('vial B', 'tsl B'),
         ('L1 hub+', 'base'), ('L1 spring+', 'base'), ('L1 finger', 'L1 leg'), ('L1 finger', 'base'), ('lower bulkhead', 'block'), ('cap', 'pcb')]


def clearance():
    flight = {n: s for n, s, k in A.build_assembly('flight')}
    rows = []
    for a, b in PAIRS:
        if a in flight and b in flight:
            rows.append(dict(a=a, b=b, gap=round(dist(flight[a], flight[b]), 3)))
    R['clearance'] = rows
    for r in rows:
        print('  %-18s %-18s %6.3f' % (r['a'], r['b'], r['gap']))


# ------------------------------------------------------------------ printability
BEDS = {'Prusa MK4': (250, 210, 220), 'Ender 3': (220, 220, 250), 'Bambu P1/X1': (256, 256, 256)}


def printability():
    stl = os.path.join(OUT, '..', 'stl')
    rows = []
    for pid, d in A.PRINTED.items():
        fn = os.path.join(stl, pid.replace(' ', '_').replace('.', 'p') + '.stl')
        msh = trimesh.load(fn)
        ext = msh.extents
        fits = {k: bool(ext[0] <= v[0] and ext[1] <= v[1] and ext[2] <= v[2]) or bool(ext[1] <= v[0] and ext[0] <= v[1] and ext[2] <= v[2]) for k, v in BEDS.items()}
        nz = msh.face_normals[:, 2]
        cz = msh.triangles_center[:, 2]
        A_ = msh.area_faces
        off_bed = cz > 0.25
        down45 = (nz < -0.7072) & off_bed
        flat = (nz < -0.985) & off_bed
        steep = down45 & ~flat
        pts, fid = trimesh.sample.sample_surface_even(msh, 6000, seed=1)
        nrm = msh.face_normals[fid]
        orig = pts - nrm * 1e-3
        loc, ri, ti = msh.ray.intersects_location(orig, -nrm, multiple_hits=False)
        th = np.full(len(pts), np.nan)
        th[ri] = np.linalg.norm(loc - orig[ri], axis=1)
        th = th[~np.isnan(th)]
        rows.append(dict(id=pid, qty=d['qty'], bed=[round(float(x), 1) for x in ext], fits=fits,
                         watertight=bool(msh.is_watertight), volume_cm3=round(float(msh.volume) / 1000, 3),
                         overhang_steep_mm2=round(float(A_[steep].sum()), 1), ceiling_flat_mm2=round(float(A_[flat].sum()), 1),
                         thick_p1=round(float(np.percentile(th, 1)), 2), thick_min=round(float(th.min()), 2),
                         thin_lt_0p8_pct=round(float((th < 0.8).mean() * 100), 1), thin_lt_0p45_pct=round(float((th < 0.42).mean() * 100), 2)))
        r = rows[-1]
        print('  %-24s bed %-18s wt %s steep %7.1f flat %7.1f thick p1 %.2f min %.2f  <0.8 %4.1f%%  <0.42 %.2f%%' % (
            pid, r['bed'], r['watertight'], r['overhang_steep_mm2'], r['ceiling_flat_mm2'], r['thick_p1'], r['thick_min'], r['thin_lt_0p8_pct'], r['thin_lt_0p45_pct']))
    R['print'] = rows


# ------------------------------------------------------------------ mass, CoM, tipping
SHELL_T = {'2 walls': 0.8, '3 walls': 1.2, '4 walls': 1.6, '1 wall': 0.45}


def printed_mass(pid, s):
    d = A.PRINTED[pid]
    rho = RHO['TPU'] if 'TPU' in d['mat'] else RHO.get(MAT_MAIN, RHO['PCTG'])
    V = s.Volume() / 1000.0
    if d['infill'] >= 100:
        return rho * V
    t = 1.2
    for k, v in SHELL_T.items():
        if k in d['walls']:
            t = v
    Vs = min(V, s.Area() * t / 1000.0)
    return rho * (Vs + (V - Vs) * d['infill'] / 100.0)


BOUGHT_OF = {'battery': 'battery', 'servo': 'servo', 'servo horn stub': 'horn', 'pcb': 'pcb', 'pcb ra02': 'ra02', 'pcb c22': 'c22',
             'pcb u3': 'u3', 'pcb j1': 'j1', 'pcb bmp': 'bmp', 'adxl375': 'adxl', 'eyebolt': 'eyebolt', 'heater': 'heater',
             'switch': 'switch', 'antenna': 'antenna'}


def mass():
    items = A.build_assembly('flight')
    name2pid = {'shell': 'VT-01 shell', 'base': 'VT-02 base', 'latch ring': 'VT-08 latch ring', 'pinion': 'VT-09 pinion',
                'lower bulkhead': 'VT-10 lower bulkhead', 'block': 'VT-11 bio-chamber block', 'sleeve A': 'VT-12A vial sleeve A',
                'sleeve B': 'VT-12B vial sleeve B', 'upper bulkhead': 'VT-13 upper bulkhead', 'cap': 'VT-16 top cap'}
    rows, tm, mz = [], 0.0, 0.0
    ballast_item = None
    for name, s, kind in items:
        cz = s.Center().z
        mg = None
        if kind == 'printed':
            pid = name2pid.get(name)
            if pid is None:
                if ' leg' in name: pid = 'VT-03 leg'
                elif 'foot' in name: pid = 'VT-05 crush foot'
                elif 'hub+' in name: pid = 'VT-04 hub axle'
                elif 'hub-' in name: pid = 'VT-04M hub axle mirror'
                elif 'spring' in name: pid = 'VT-06 spiral spring'
                elif 'finger' in name: pid = 'VT-07 lock finger'
                elif 'spacer lo' in name: pid = 'VT-14 spacer 4.8'
                elif 'spacer up' in name: pid = 'VT-15 spacer 10.6'
            mg = printed_mass(pid, A.part(pid))
        elif kind == 'pin':
            mg = RHO.get(MAT_MAIN, RHO['PCTG']) * s.Volume() / 1000.0
        else:
            if name == 'ballast':
                ballast_item = (s, cz); continue
            key = BOUGHT_OF.get(name)
            if key is None:
                if name.startswith(('base screw', 'cap screw')): key = 'csk_screw'
                elif name.startswith(('base nut', 'cap nut')): key = 'hexnut'
                elif name.startswith('rod'): key = 'rod'
                elif name.startswith('nut'): key = 'nut'
                elif name.startswith('vial'): key = 'vial'
                elif name.startswith('tsl'): key = 'tsl'
                elif name.startswith('ntc'): key = 'ntc'
                elif name.endswith('_leads') or name in ('pcb u1', 'pcb u2'): key = None
            mg = bo.BOUGHT_MASS.get(key, 0.0) if key else 0.0
        rows.append(dict(name=name, kind=kind, g=round(mg, 2), z=round(cz, 1)))
        tm += mg; mz += mg * cz
    tm += bo.BOUGHT_MASS['wires']; mz += bo.BOUGHT_MASS['wires'] * 55.0
    rows.append(dict(name='wires', kind='bought', g=bo.BOUGHT_MASS['wires'], z=55.0))
    tm += bo.BOUGHT_MASS['washer']; mz += bo.BOUGHT_MASS['washer'] * (EYE['pocket_floor'] - EYE['floor_t'])   # eyebolt washer
    no_ballast = tm
    # Rev D: keep the ballast pocket full (lowest CoM, best tip angle) unless that would take the total past 340 g
    target = 340.0
    need = target - tm - bo.BOUGHT_MASS['parachute']
    bs, bz = ballast_item
    cap_g = bs.Volume() / 1000.0 * BALLAST['packing'] * RHO['steel']
    ball = max(0.0, min(need, cap_g))
    can_mass = tm + ball
    can_z = (mz + ball * bz) / can_mass
    total = can_mass + bo.BOUGHT_MASS['parachute']
    dep = {n: s for n, s, k in A.build_assembly('deployed')}
    feet = []
    for i in (1, 2, 3):
        msh = tess(dep['L%d foot' % i], 0.02)
        v = msh.vertices[np.argmin(msh.vertices[:, 2])]
        feet.append(v)
    feet = np.array(feet)
    fz = feet[:, 2].min()
    tri = Polygon(feet[:, :2])
    edge = tri.exterior.distance(Point(0, 0))
    h_leg = can_z - fz
    tip_legs = m.degrees(m.atan(edge / h_leg))
    tip_legs_crushed = m.degrees(m.atan(edge / (h_leg - 10.0)))
    tip_base = m.degrees(m.atan(RO / can_z))
    R['mass'] = dict(rows=rows, printed_g=round(sum(r['g'] for r in rows if r['kind'] in ('printed', 'pin')), 1),
                     bought_g=round(sum(r['g'] for r in rows if r['kind'] == 'bought'), 1), no_ballast_g=round(no_ballast, 1),
                     parachute_g=bo.BOUGHT_MASS['parachute'], ballast_needed_g=round(need, 1), ballast_capacity_g=round(cap_g, 1),
                     ballast_used_g=round(ball, 1), can_mass_g=round(can_mass, 1), total_with_parachute_g=round(total, 1),
                     com_z=round(can_z, 1), feet=[[round(float(c), 1) for c in f] for f in feet], foot_circle_d=round(2 * float(np.hypot(feet[:, 0], feet[:, 1]).mean()), 1),
                     ground_clearance=round(-float(fz), 1), tip_on_legs=round(tip_legs, 1), tip_on_legs_crushed=round(tip_legs_crushed, 1), tip_on_base=round(tip_base, 1))
    print({k: v for k, v in R['mass'].items() if k != 'rows'})


# ------------------------------------------------------------------ mechanics summary
def mech():
    Lsp = g.spiral_length()
    th_open = SP['pre']; th_90 = SP['pre'] + m.radians(TH_OPEN - 90); th_st = SP['pre'] + m.radians(TH_OPEN)
    I = LEG_W * LEG_T ** 3 / 12
    Pcr = m.pi ** 2 * E_PCTG * I / L ** 2
    T_st = 2 * g.spring_torque(th_st)
    hook_lever = ((TIP[2] + TIP[3]) / 2)
    F_hook = T_st / hook_lever
    T_ring = 3 * F_hook * 0.35 * RING_RI
    T_servo = T_ring * (MOD * NPIN / 2) / SECT_RM
    rp = MOD * NPIN / 2; rb = rp * m.cos(m.radians(PA)); ra = rp + MOD
    pb_ = m.pi * MOD * m.cos(m.radians(PA))
    la = m.sqrt(ra ** 2 - rb ** 2) - rp * m.sin(m.radians(PA)) + MOD / m.sin(m.radians(PA))
    cr = la / pb_
    E10 = 0.5 * 0.325 * 10 ** 2
    R['mech'] = dict(material=MAT_MAIN, modulus_MPa=E_PCTG, spring_len=round(Lsp, 1), spring_t=SP['t'],
                     spring_torque_leg_open=round(2 * g.spring_torque(th_open), 2),
                     spring_torque_leg_90=round(2 * g.spring_torque(th_90), 2), spring_torque_leg_stowed=round(T_st, 2),
                     spring_stress_stowed=round(g.spring_stress(th_st), 1), spring_stress_limit=YIELD_PCTG,
                     buckling_N=round(Pcr, 0), crush_N=CRUSH_N, hook_force_N=round(F_hook, 2), ring_friction_Nmm=round(T_ring, 1),
                     servo_torque_needed_Nmm=round(T_servo, 1), servo_torque_avail_Nmm=130, pinion_turn_deg=round(PIN_ROT, 1),
                     ring_turn_deg=REL, gear_contact_ratio=round(cr, 2), landing_energy_J_10ms=round(E10, 1),
                     seat_clearance=SEAT_CLR, hub_journal_gap=round(HUB_HOLE_R - HUB_D / 2, 3))
    print(R['mech'])


# ------------------------------------------------------------------ parachute load path (Launch Access: up to 90 g opening shock)
TAU_PRINT = (15.0, 25.0)   # MPa, shear strength range assumed for printed PETG across a vertical plane (conservative .. typical)
TAU_PIN = 30.0             # MPa, shear strength assumed for a 1.75 mm PETG filament pin (Rev C)


def joints():
    """loads at the opening shock and rough capacities of the cap->shell and shell->base joints and the eyebolt floor"""
    if 'mass' not in R:
        mass()
    rows = R['mass']['rows']
    G = 90.0 * 9.81 / 1000.0   # N per gram at 90 g
    below_base = {'base', 'battery', 'ballast'}
    hang_base = sum(r['g'] for r in rows if r['name'] in below_base or r['name'].startswith(('L1', 'L2', 'L3', 'base screw', 'base nut')))
    hang_base += R['mass']['ballast_used_g']
    hang_cap = hang_base + sum(r['g'] for r in rows if r['name'] == 'shell' or r['name'].startswith(('switch', 'latch ring')))
    total = R['mass']['total_with_parachute_g'] - R['mass']['parachute_g']
    n = 3
    F_cap, F_base, F_eye = hang_cap * G / n, hang_base * G / n, total * G
    t = RO - RI
    e = CAP_PIN_Z - 0.0
    e_cap = TUBE_Z[1] - CAP_PIN_Z; e_base = BASE_PIN_Z - TUBE_Z[0]
    def tear(e_):
        # two shear planes from the hole to the shell edge; the countersink thins the outer 1.75 mm of the 2 mm wall
        lig_in = e_ - CSK['hole'] / 2; lig_out = e_ - CSK['sink_d'] / 2
        A_ = 2 * t * (lig_in + lig_out) / 2
        return A_, [round(A_ * tau, 0) for tau in TAU_PRINT]
    A_cap, cap_cap = tear(e_cap); A_base, cap_base = tear(e_base)
    bearing = F_cap / (CSK['d'] * t)
    pin_cap = m.pi / 4 * XPIN_D ** 2 * TAU_PIN
    # eyebolt floor: nyloc + washer punching up through the 5 mm floor (cylinder of the washer OD)
    A_punch = m.pi * 7.0 * EYE['floor_t']
    R['joints'] = dict(g_load=90, hang_below_cap_g=round(hang_cap, 1), hang_below_base_g=round(hang_base, 1),
                       per_cap_screw_N=round(F_cap, 1), per_base_screw_N=round(F_base, 1), eyebolt_N=round(F_eye, 0),
                       shell_bearing_MPa=round(bearing, 1), edge_distance_cap=e_cap, edge_distance_base=e_base,
                       tearout_area_cap_mm2=round(A_cap, 1), tearout_capacity_cap_N=cap_cap,
                       tearout_area_base_mm2=round(A_base, 1), tearout_capacity_base_N=cap_base,
                       tau_assumed_MPa=TAU_PRINT, revc_pin_shear_capacity_N=round(pin_cap, 0),
                       revc_pin_margin=round(pin_cap / F_cap, 2), revd_margin=[round(c / F_cap, 2) for c in cap_cap],
                       eye_floor_t=EYE['floor_t'], eye_floor_punch_area_mm2=round(A_punch, 0),
                       eye_floor_capacity_N=[round(A_punch * tau, 0) for tau in TAU_PRINT],
                       tug_test_kg=round(F_eye / 9.81, 1))
    print(R['joints'])


SECTIONS = dict(interference=interference, envelope=envelope, sweep=sweep, ring=ring_rot, finger=finger,
                clearance=clearance, print=printability, mass=mass, mech=mech, joints=joints)

if __name__ == '__main__':
    todo = sys.argv[1:] or list(SECTIONS)
    p = os.path.join(OUT, 'audit.json')
    if os.path.exists(p):
        R.update(json.load(open(p)))
    for s in todo:
        t = time.time(); print('==', s); SECTIONS[s](); print('   %.0fs' % (time.time() - t))
        json.dump(R, open(p, 'w'), indent=1, default=float)
