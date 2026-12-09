"""Build every part, place it, and export STEP / STL / parts list.

Run:  python3 assembly.py            (builds into ../out)
"""
import os, sys, json, math as m, time
import cadquery as cq
from params import *
from cqh import *
import parts_legs as pl
import parts_body as pb
import bought as bo

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'out')
CACHE = os.path.join(OUT, 'cache'); os.makedirs(CACHE, exist_ok=True)


def cached(name, fn):
    p = os.path.join(CACHE, name + '.brep')
    if os.path.exists(p) and os.environ.get('REBUILD') != '1':
        return cq.Shape.importBrep(p)
    s = fn(); s.exportBrep(p); return s


# ---------------- printed parts catalogue ----------------
PRINTED = {
    'VT-01 shell':            dict(fn=pb.shell, qty=1, mat=MAT_MAIN, infill=100, walls='solid wall (5 perimeters)', orient='upright', colour=COLOUR_OUT),
    'VT-02 base':             dict(fn=pl.base, qty=1, mat=MAT_MAIN, infill=100, walls='100% (it is ballast too)', orient='flip', colour=COLOUR_OUT),
    'VT-03 leg':              dict(fn=pl.leg, qty=3, mat=MAT_MAIN, infill=100, walls='100%, 0.2 layers', orient='leg', colour=COLOUR_OUT),
    'VT-04 hub axle':         dict(fn=lambda: pl.hub(+1), qty=3, mat=MAT_MAIN, infill=100, walls='100%', orient='hub'),
    'VT-04M hub axle mirror': dict(fn=lambda: pl.hub(-1), qty=3, mat=MAT_MAIN, infill=100, walls='100%', orient='hubm'),
    'VT-05 crush foot':       dict(fn=pl.foot, qty=3, mat=MAT_MAIN, infill=30, walls='1 wall, gyroid 25/30/35% to tune, no top skin', orient='foot', colour=COLOUR_FEET),
    'VT-06 spiral spring':    dict(fn=lambda: pl.spring(+1), qty=6, mat=MAT_MAIN, infill=100, walls='0.45 line width, thin walls on', orient='spring'),
    'VT-07 lock finger':      dict(fn=pl.finger, qty=3, mat=MAT_MAIN, infill=100, walls='100%', orient='finger'),
    'VT-08 latch ring':       dict(fn=pb.latch_ring, qty=1, mat=MAT_MAIN, infill=100, walls='100%, tree supports under the band only', orient='upright'),
    'VT-09 pinion':           dict(fn=pb.pinion, qty=1, mat=MAT_MAIN + ' (or PLA)', infill=100, walls='100%, 0.12 layers', orient='pinion'),
    'VT-10 lower bulkhead':   dict(fn=pb.lower_bulkhead, qty=1, mat=MAT_MAIN, infill=40, walls='4 walls', orient='flip'),
    'VT-11 bio-chamber block': dict(fn=pb.block, qty=1, mat=MAT_MAIN + ' (black)', infill=18, walls='2 walls, gyroid 18%', orient='upright'),
    'VT-12A vial sleeve A':   dict(fn=lambda: pb.sleeve(0), qty=1, mat=MAT_MAIN + ' (black)', infill=100, walls='100%, thin walls on', orient='upright'),
    'VT-12B vial sleeve B':   dict(fn=lambda: pb.sleeve(1), qty=1, mat=MAT_MAIN + ' (black)', infill=100, walls='100%, thin walls on', orient='upright'),
    'VT-13 upper bulkhead':   dict(fn=pb.upper_bulkhead, qty=1, mat=MAT_MAIN + ' (black)', infill=40, walls='4 walls', orient='upright'),
    'VT-14 spacer 4.8':       dict(fn=lambda: pb.spacer('lower', 90), qty=3, mat=MAT_MAIN, infill=100, walls='100%', orient='upright'),
    'VT-15 spacer 10.6':      dict(fn=lambda: pb.spacer('upper', 90), qty=3, mat=MAT_MAIN, infill=100, walls='100%', orient='upright'),
    'VT-16 top cap':          dict(fn=pb.cap, qty=1, mat=MAT_MAIN, infill=100, walls='100% - it is the parachute bulkhead', orient='flip', colour=COLOUR_OUT),
}
for _d in PRINTED.values():   # inside parts: light-tight black where it matters, anything else elsewhere
    _d.setdefault('colour', 'black (light-tight)' if '(black)' in _d['mat'] else 'any')
    _d['mat'] = _d['mat'].replace(' (black)', '')


def part(pid):
    return cached(pid.split()[0], PRINTED[pid]['fn'])


def print_pose(pid, s):
    """move a part from its assembly pose to a bed pose (z = 0 on the bed)"""
    o = PRINTED[pid]['orient']
    if o == 'upright':
        pass
    elif o == 'flip':
        s = rotx(s, 180)
    elif o == 'leg':      # on its side, the -y face on the bed (tongue is flush with it)
        s = rotx(s, 90)
    elif o == 'hub':      # stand on the outer end, D-stub up
        s = rotx(s, -90)
    elif o == 'hubm':
        s = rotx(s, 90)
    elif o == 'foot':     # socket end down, spikes up
        pass
    elif o == 'spring':   # flat
        s = rotx(s, 90)
    elif o == 'finger':   # beam face (min u) on the bed: u -> z
        s = roty(s, -90)
    elif o == 'pinion':   # stand on the hub end (horn pocket down)
        s = roty(s, -90)
    b = s.BoundingBox()
    return s.translate(cq.Vector(-(b.xmin + b.xmax) / 2, -(b.ymin + b.ymax) / 2, -b.zmin))


# ---------------- assembly ----------------
def station(s, a):
    return rotz(s, a)


def leg_side(s, a, opened):
    if opened:
        s = pl.open_leg(s, TH_OPEN)
    return rotz(s, a)


def build_assembly(state='flight'):
    """returns list of (name, solid, kind) where kind in printed|bought|pin"""
    opened = state == 'deployed'
    items = []
    P = {pid: part(pid) for pid in PRINTED}
    items.append(('shell', P['VT-01 shell'], 'printed'))
    items.append(('base', P['VT-02 base'], 'printed'))
    hubm = P['VT-04M hub axle mirror']
    for i, a in enumerate(LEGS):
        n = 'L%d' % (i + 1)
        items.append((n + ' leg', leg_side(P['VT-03 leg'], a, opened), 'printed'))
        items.append((n + ' foot', leg_side(P['VT-05 crush foot'], a, opened), 'printed'))
        items.append((n + ' hub+', leg_side(P['VT-04 hub axle'], a, opened), 'printed'))
        items.append((n + ' hub-', leg_side(hubm, a, opened), 'printed'))
        items.append((n + ' spring+', station(cached('spr_inst_p_%d' % opened, lambda: pl.spring_installed(+1, opened)), a), 'printed'))
        items.append((n + ' spring-', station(cached('spr_inst_m_%d' % opened, lambda: pl.spring_installed(-1, opened)), a), 'printed'))
        items.append((n + ' finger', station(P['VT-07 lock finger'], a), 'printed'))
        items.append((n + ' foot pin', leg_side(cached('pin_foot', bo.foot_pin), a, opened), 'pin'))
    ring = P['VT-08 latch ring']
    pin = P['VT-09 pinion']; horn = cached('horn', bo.horn_stub)
    if opened:
        ring = rotz(ring, -REL)
        pin = rotx(pin, -PIN_ROT, c=(0, 0, PIN_ZA)); horn = rotx(horn, -PIN_ROT, c=(0, 0, PIN_ZA))
    items.append(('latch ring', ring, 'printed'))
    items.append(('pinion', pin, 'printed'))
    items.append(('servo horn stub', horn, 'bought'))
    items.append(('lower bulkhead', P['VT-10 lower bulkhead'], 'printed'))
    items.append(('block', P['VT-11 bio-chamber block'], 'printed'))
    items.append(('sleeve A', P['VT-12A vial sleeve A'], 'printed'))
    items.append(('sleeve B', P['VT-12B vial sleeve B'], 'printed'))
    items.append(('upper bulkhead', P['VT-13 upper bulkhead'], 'printed'))
    for a in RODS:
        items.append(('spacer lo %d' % a, rotz(P['VT-14 spacer 4.8'], a - 90), 'printed'))
        items.append(('spacer up %d' % a, rotz(P['VT-15 spacer 10.6'], a - 90), 'printed'))
    items.append(('cap', P['VT-16 top cap'], 'printed'))
    # bought
    items.append(('battery', cached('b_batt', bo.battery), 'bought'))
    items.append(('servo', cached('b_servo', bo.servo), 'bought'))
    items.append(('pcb', cached('b_pcb', bo.pcb), 'bought'))
    for k, s in bo.pcb_parts().items():
        items.append(('pcb ' + k, s, 'bought'))
    items.append(('adxl375', cached('b_adxl', bo.adxl), 'bought'))
    for i, s in enumerate(bo.rods()):
        items.append(('rod %d' % RODS[i], s, 'bought'))
    for i, s in enumerate(bo.nuts()):
        items.append(('nut %d' % i, s, 'bought'))
    items.append(('eyebolt', cached('b_eye', bo.eyebolt), 'bought'))
    for i in (0, 1):
        items.append(('vial ' + 'AB'[i], bo.vial(i), 'bought'))
        items.append(('tsl ' + 'AB'[i], bo.tsl(i), 'bought'))
        items.append(('ntc ' + 'AB'[i], bo.ntc(i), 'bought'))
    items.append(('heater', bo.heater(), 'bought'))
    items.append(('switch', bo.switch(), 'bought'))
    items.append(('antenna', bo.antenna(), 'bought'))
    items.append(('ballast', bo.ballast(), 'bought'))
    for a in BASE_PINS:   # Rev D: steel screws + captive nuts (Rev C: filament cross-pins)
        items.append(('base screw %d' % a, bo.shell_screw(a, BASE_PIN_Z), 'bought'))
        items.append(('base nut %d' % a, bo.shell_nut(a, BASE_PIN_Z, corners_up=True), 'bought'))
    for a in CAP_PINS:
        items.append(('cap screw %d' % a, bo.shell_screw(a, CAP_PIN_Z), 'bought'))
        items.append(('cap nut %d' % a, bo.shell_nut(a, CAP_PIN_Z, corners_up=False), 'bought'))
    return items


ORANGE = (1.0, 0.40, 0.05); YELLOW = (0.98, 0.86, 0.10); BLACK = (0.10, 0.10, 0.11)
COLORS = {'printed': (0.45, 0.47, 0.50), 'bought': (0.70, 0.72, 0.75), 'pin': (0.90, 0.85, 0.70)}
SPECIAL = {'shell': ORANGE, 'base': ORANGE, ' leg': ORANGE, 'cap': ORANGE, 'foot': YELLOW,
           'block': BLACK, 'upper bulkhead': BLACK, 'sleeve': BLACK,
           'screw': (0.55, 0.57, 0.60), ' nut': (0.62, 0.64, 0.67),
           'spring': (0.91, 0.35, 0.05), 'latch ring': (0.82, 0.84, 0.86), 'pinion': (0.95, 0.95, 0.95),
           'battery': (0.66, 0.71, 0.76), 'servo': (0.14, 0.19, 0.30), 'pcb': (0.12, 0.42, 0.21),
           'finger': (0.35, 0.38, 0.41), 'hub': (0.45, 0.48, 0.52), 'ballast': (0.6, 0.62, 0.65)}


def color_for(name, kind):
    for k, c in SPECIAL.items():
        if k in name and not (k == 'cap' and name.startswith(('cap screw', 'cap nut'))) and not (k == 'base' and name.startswith(('base screw', 'base nut'))):
            return c
    return COLORS[kind]


def export_assembly(state):
    items = build_assembly(state)
    asm = cq.Assembly(name='Verticality_Rev%s_' % REV + state)
    for name, s, kind in items:
        asm.add(cq.Workplane().add(s), name=name.replace(' ', '_').replace('+', 'p').replace('-', 'm'),
                color=cq.Color(*color_for(name, kind)))
    p = os.path.join(OUT, 'assembly', 'Verticality_Rev%s_assembly_%s.step' % (REV, state))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    asm.save(p)
    return items, p


def export_parts():
    rows = []
    os.makedirs(os.path.join(OUT, 'step'), exist_ok=True); os.makedirs(os.path.join(OUT, 'stl'), exist_ok=True)
    for pid, d in PRINTED.items():
        s = part(pid)
        fname = pid.replace(' ', '_').replace('.', 'p')
        cq.exporters.export(s, os.path.join(OUT, 'step', fname + '.step'))
        ps = print_pose(pid, s)
        cq.exporters.export(ps, os.path.join(OUT, 'stl', fname + '.stl'), tolerance=0.01, angularTolerance=0.1)
        b = ps.BoundingBox()
        rows.append(dict(id=pid, qty=d['qty'], material=d['mat'], settings=d['walls'], orient=d['orient'],
                         bed_x=round(b.xlen, 1), bed_y=round(b.ylen, 1), height=round(b.zlen, 1), volume_cm3=round(s.Volume() / 1000, 3)))
    return rows


if __name__ == '__main__':
    t = time.time()
    rows = export_parts()
    print('parts exported %.0fs' % (time.time() - t))
    for st in ('flight', 'deployed'):
        t = time.time(); items, p = export_assembly(st); print(st, len(items), 'items ->', os.path.basename(p), '%.0fs' % (time.time() - t))
    json.dump(rows, open(os.path.join(OUT, 'parts_rows.json'), 'w'), indent=1)
    for r in rows: print(r)
