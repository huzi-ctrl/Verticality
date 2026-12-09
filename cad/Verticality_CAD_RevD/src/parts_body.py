"""Structure parts: shell, latch ring, pinion, lower bulkhead + servo cradle, bio-chamber block,
vial sleeves (A & B), upper bulkhead, rod spacers, top cap. Assembly coordinates, flight (locked) state."""
import math as m
from shapely.geometry import Polygon, Point, box as sbox, LineString
from shapely.ops import unary_union
from shapely import affinity
import cadquery as cq
from params import *
import geo2d as g
from cqh import *


def radial_block(r0, r1, hw, z0, z1, ang):
    return rotz(box(r0, r1, -hw, hw, z0, z1), ang)


def radial_hole(d, r0, r1, z, ang):
    return rotz(cyl_x(d / 2, r0, r1, y=0, z=z), ang)


def csk_cut(z, ang, r_in):
    """radial clearance for an M3 countersunk screw through the shell wall: 6.4 spot-face outside the head's top plane
    (so the flat head clears the curved R32 surface), 90 deg countersink, then the 3.4 clearance hole in to r_in"""
    c = CSK
    h = (c['sink_d'] - c['hole']) / 2
    cone = cq.Solid.makeCone(c['hole'] / 2, c['sink_d'] / 2, h, pnt=cq.Vector(c['top_r'] - h, 0, z), dir=cq.Vector(1, 0, 0))
    s = cyl_x(c['hole'] / 2, r_in, RO + 1, z=z).fuse(cyl_x(c['sink_d'] / 2, c['top_r'] - 0.01, RO + 1, z=z)).fuse(cone)
    return rotz(s, ang)


def pcb_xy(kx, ky):
    """KiCad board coords -> can frame (board turned PCB_ROT)"""
    X, Y = kx - 100.0, -(ky - 100.0)
    c, s = m.cos(m.radians(PCB_ROT)), m.sin(m.radians(PCB_ROT))
    return X * c - Y * s, X * s + Y * c


# ---------------- shell tube ----------------
def shell():
    s = ring(RI, RO, TUBE_Z[0], TUBE_Z[1])
    # ring ledges with 45 deg underside, plus radial guide blocks for the ring OD
    led = Polygon([(LEDGE['r'][0], LEDGE['z_top']), (RI + 0.4, LEDGE['z_top']), (RI + 0.4, LEDGE['z_top'] - LEDGE['h'] - 3.3),
                   (LEDGE['r'][0], LEDGE['z_top'] - 1.5)])
    adds = []
    for a in LEDGES:
        adds.append(rotz(poly_xz(led, -LEDGE['w'] / 2, LEDGE['w'] / 2), a))
        adds.append(radial_block(GUIDE['r'][0], RI + 0.4, LEDGE['w'] / 2, GUIDE['z'][0] - 0.01, GUIDE['z'][1], a))
    # slide-switch holder on the inner wall (recessed seat_r=28.8 so 3.0 mm -G3 knob stays inside D64.0)
    r_in_sw = SW['seat_r'] - SW['h']
    hw_pock = SW['l'] / 2 + SW['clr']
    hz_pock = SW['w'] / 2 + SW['clr']
    zb = SW['z'] - hz_pock - 0.8
    zt_sw = SW['z'] + hz_pock + 0.9
    adds.append(radial_block(r_in_sw, RI + 0.4, hw_pock + 1.5, zb, zt_sw, SWITCH_ANG))
    ch = Polygon([(r_in_sw, zb + 0.01), (RI + 0.4, zb + 0.01), (RI + 0.4, zb - (RI + 0.4 - r_in_sw))])
    adds.append(rotz(poly_xz(ch, -(hw_pock + 1.5), hw_pock + 1.5), SWITCH_ANG))
    s = s.fuse(union(adds))
    cuts = []
    for a in LEGS:
        cuts.append(radial_block(RI - 3.0, RO + 1, SLOT_W / 2, TUBE_Z[0] - 1, SLOT_Z1, a))
    # battery corner reliefs (cell diagonal 60.5 > 60 bore)
    bx, by = BATT['x'] / 2 + BATT_RELIEF, BATT['y'] / 2 + BATT_RELIEF
    cuts.append(box(-bx, bx, -by, by, BATT['z0'] - 0.2, BATT['z1'] + 0.4))
    # Rev D: countersunk M3 screw holes (heads flush) instead of filament cross-pin holes
    for a in BASE_PINS:
        cuts.append(csk_cut(BASE_PIN_Z, a, RI - 0.5))
    for a in CAP_PINS:
        cuts.append(csk_cut(CAP_PIN_Z, a, RI - 0.5))
    # switch pocket (open to the inside down to r_in_sw - 0.5) and actuator window through outer wall
    cuts.append(radial_block(r_in_sw - 0.5, SW['seat_r'], hw_pock, SW['z'] - hz_pock, SW['z'] + hz_pock, SWITCH_ANG))
    cuts.append(radial_block(SW['seat_r'] - 0.2, RO + 1, SW['act'][0] / 2, SW['z'] - SW['act'][1] / 2, SW['z'] + SW['act'][1] / 2, SWITCH_ANG))
    return s.cut(union(cuts)).clean()


# ---------------- latch ring with crown-gear sector ----------------
def crown_tooth(ang):
    r0, r1 = TOOTH_R
    w0 = [(r0, t, ROOT_Z + z) for t, z in g.rack_tooth(r0 / SECT_RM)]
    w1 = [(r1, t, ROOT_Z + z) for t, z in g.rack_tooth(r1 / SECT_RM)]
    wa = cq.Wire.makePolygon([cq.Vector(*p) for p in w0], close=True)
    wb = cq.Wire.makePolygon([cq.Vector(*p) for p in w1], close=True)
    t = cq.Solid.makeLoft([wa, wb], True)
    # sink the tooth root 0.05 into the shelf so it fuses cleanly
    t = move(t, z=-0.05)
    return rotz(t, ang)


def notch_half_angle():
    return m.degrees(m.asin((NOTCH_CH / 2) / RING_RI))


def latch_ring():
    s = ring(RING_RI, RING_RO, BAND_Z[0], BAND_Z[1])
    lips = ring(RING_RI, RING_RO, LIP_Z[0] - 0.01, LIP_Z[1])
    na = notch_half_angle()
    cuts = []
    for a in LEGS:
        c = a + REL
        cuts.append(ring(RING_RI - 1, RING_RO + 1, LIP_Z[0], LIP_Z[1] + 1, c - na, c + na))
        # 45 deg lead-in on the inner vertical edges of the notch
        for e in (c - na, c + na):
            sgn = 1 if e > c else -1
            p0 = (RING_RI * m.cos(m.radians(e)), RING_RI * m.sin(m.radians(e)))
            ea = e + sgn * m.degrees(LEADIN / RING_RI)
            p1 = (RING_RI * m.cos(m.radians(ea)), RING_RI * m.sin(m.radians(ea)))
            p2 = ((RING_RI + LEADIN) * m.cos(m.radians(e)), (RING_RI + LEADIN) * m.sin(m.radians(e)))
            tri = Polygon([(p0[0] * 0.98, p0[1] * 0.98), p1, p2]).buffer(0.01)
            cuts.append(poly_xy(tri, LIP_Z[0], LIP_Z[1] + 1, simplify=0))
    lips = lips.cut(union(cuts))
    a0, a1 = SECT_A
    web = ring(RING_RI, RING_RO, SHELF_Z[0], BAND_Z[0] + 0.01, a0, a1)
    shelf = ring(SHELF_R[0], RING_RI + 0.01, SHELF_Z[0], SHELF_Z[1], a0, a1)
    teeth = [crown_tooth(a0 + APITCH * (i + 0.5)) for i in range(NTEETH)]
    s = union([s, lips, web, shelf] + teeth)
    return s.clean()


# ---------------- pinion (12T m1) ----------------
def pinion():
    prof = g.pinion_profile()
    yz = affinity.affine_transform(prof, [0, 1, -1, 0, 0, PIN_ZA])   # y = q, z = -p + PIN_ZA
    gear = poly_yz(yz, PIN_FACE[0], PIN_FACE[1], simplify=0.002)
    hubc = cyl_x(PHUB_D / 2, HUB_X[0], PIN_FACE[0] + 0.01, z=PIN_ZA)
    s = gear.fuse(hubc)
    hp = HORN_POCKET
    st = unary_union([sbox(-hp['l'] / 2 + hp['w'] / 2, -hp['w'] / 2, hp['l'] / 2 - hp['w'] / 2, hp['w'] / 2),
                      Point(-hp['l'] / 2 + hp['w'] / 2, 0).buffer(hp['w'] / 2, resolution=32),
                      Point(hp['l'] / 2 - hp['w'] / 2, 0).buffer(hp['w'] / 2, resolution=32)])
    st = affinity.translate(st, 0, PIN_ZA)
    s = s.cut(poly_yz(st, HUB_X[0] - 0.01, HUB_X[0] + hp['d']))
    s = s.cut(cyl_x(HORN_SCREW / 2, HUB_X[0] - 1, PIN_FACE[1] + 1, z=PIN_ZA))
    s = s.cut(cyl_x(2.1, PIN_FACE[1] - 1.2, PIN_FACE[1] + 1, z=PIN_ZA))
    return s.clean()


# ---------------- lower bulkhead + servo cradle + ring hold-down tabs ----------------
def lower_bulkhead():
    z0, z1 = LB_Z
    s = cyl_z(R_IN, z0, z1)
    adds = []
    for a in LEDGES:
        adds.append(radial_block(HOLD['r'][0], HOLD['r'][1], HOLD['w'] / 2, LIP_Z[1] + HOLD['gap'], z0 + 0.01, a))
    sv = SERVO
    for (ya, yb) in ((sv['hole_y'][0] - 2.5, sv['y0'] - 0.2), (sv['y1'] + 0.2, sv['hole_y'][1] + 2.5)):
        adds.append(box(sv['tab_x'][1] + 0.10, sv['tab_x'][1] + 3.10, ya, yb, sv['z0'], z0 + 0.01))
    s = s.fuse(union(adds))
    cuts = []
    for a in RODS:
        cuts.append(rotz(cyl_z(ROD_HOLE / 2, z0 - 1, z1 + 1, x=ROD_R), a))
    for a in LEGS:
        cuts.append(radial_block(RO - LEG_T - 0.5, RO + 1, LEG_W / 2 + 0.6, z0 - 1, z1 + 1, a))
    for a in RISERS:
        cuts.append(radial_block(RISER['r'][0], RO, RISER['w'] / 2, z0 - 1, z1 + 1, a))
    for hy in sv['hole_y']:
        cuts.append(cyl_x(SCREW_PILOT / 2, sv['tab_x'][1] - 0.5, sv['tab_x'][1] + 2.6, y=hy, z=PIN_ZA))
    return s.cut(union(cuts)).clean()


# ---------------- bio-chamber block ----------------
def tsl_pocket_xy(vx, vy):
    y0 = vy + VBORE_R + 1.0
    py = TSL.get('pocket_y', TSL['y'] + 0.6)
    return (vx - TSL['x'] / 2 - 0.35, vx + TSL['x'] / 2 + 0.35, y0, y0 + py)


def heater_xy():
    vx, vy = VIAL_XY[0]
    return (vx - (VBORE_R + 0.8 + HEATER['bore'] / 2), vy)


def ntc_xy(i):
    vx, vy = VIAL_XY[i]
    a = m.radians(300 if i == 0 else 240)
    d = VBORE_R + 0.3
    return (vx + d * m.cos(a), vy + d * m.sin(a))


def block():
    z0, z1 = BLOCK_Z
    s = cyl_z(R_IN, z0, z1)
    cuts = []
    for a in RODS:
        cuts.append(rotz(cyl_z(ROD_HOLE / 2, z0 - 1, z1 + 1, x=ROD_R), a))
    for a in LEGS:
        cuts.append(radial_block(RO - LEG_T - 0.3, RO + 1, LEG_W / 2 + 0.6, z0 - 1, SLOT_Z1 + 0.4, a))
    for a in RISERS:
        cuts.append(radial_block(RISER['r'][0], RO, RISER['w'] / 2, z0 - 1, z1 + 1, a))
    for i, (vx, vy) in enumerate(VIAL_XY):
        cuts.append(cyl_z(VBORE_R, VIAL_Z0 - SLEEVE['floor'] - 0.3, z1 + 1, x=vx, y=vy))
        x0, x1, y0, y1 = tsl_pocket_xy(vx, vy)
        cuts.append(box(x0, x1, y0, y1, TSL_Z - TSL['z'] / 2 - 0.5, z1 + 1))
        cuts.append(cyl_y(TSL['win_d'] / 2, vy + VBORE_R - 0.6, y0 + 0.1, x=vx, z=TSL_Z))
        nx, ny = ntc_xy(i)
        cuts.append(cyl_z(NTC_HOLE / 2, TSL_Z - 2, z1 + 1, x=nx, y=ny))
    hx, hy = heater_xy()
    cuts.append(cyl_z(HEATER['bore'] / 2, TSL_Z - HEATER['l'] / 2 - 1, z1 + 1, x=hx, y=hy))
    # wire channels on the top face (covered by the upper bulkhead): pockets/holes -> notches
    chans = []
    (ax0, ax1, ay0, ay1), (bx0, bx1, by0, by1) = [tsl_pocket_xy(*v) for v in VIAL_XY]
    chans.append(LineString([((ax0 + ax1) / 2 - 4, (ay0 + ay1) / 2), (hx, hy + 2.5), (-R_IN + 1, 0)]))
    chans.append(LineString([((bx0 + bx1) / 2 + 4, (by0 + by1) / 2), (R_IN - 1, 0)]))
    n0, n1 = ntc_xy(0), ntc_xy(1)
    ra = m.radians(240); rb = m.radians(300)
    chans.append(LineString([n0, (25.0 * m.cos(ra), 25.0 * m.sin(ra)), (28.5 * m.cos(ra), 28.5 * m.sin(ra))]))
    chans.append(LineString([n1, (25.0 * m.cos(rb), 25.0 * m.sin(rb)), (28.5 * m.cos(rb), 28.5 * m.sin(rb))]))
    cuts.append(poly_xy(unary_union([c.buffer(1.25) for c in chans]), z1 - 1.5, z1 + 1, simplify=0.01))
    return s.cut(union(cuts)).clean()


def sleeve_rib_angles(i):
    """Return (outer_angs, inner_angs) staggered by 60 deg so the 1.5 mm PETG wall flexes in 3-lobe ring bending.
    Outer pads sit >=45 deg clear of the sensor (+Y), NTC (300/240 deg) and Chamber A heater (180 deg) features."""
    wins = [90.0, 300.0 if i == 0 else 240.0] + ([180.0] if i == 0 else [])
    n = SLEEVE_RIB['n']; step = 360.0 / n
    def clear(o):
        return min(min(abs((o + k * step - w + 180.0) % 360.0 - 180.0) for w in wins) for k in range(n))
    best = max(range(0, int(step)), key=lambda o: (clear(o), -o))
    outer = [(best + k * step) % 360.0 for k in range(n)]
    inner = [(a + step / 2.0) % 360.0 for a in outer]
    return outer, inner


def _tapered_pad(r, px, py, z0, z1):
    """Short axial pad with 45-deg conical lead-in/lead-out ramps at both ends (zero steep overhang, smooth in & out)."""
    h = r - 0.02
    c = cyl_z(r, z0, z1, x=px, y=py)
    ct = cq.Solid.makeCone(r, 0.02, h, cq.Vector(px, py, z1), cq.Vector(0, 0, 1))
    cb = cq.Solid.makeCone(r, 0.02, h, cq.Vector(px, py, z0), cq.Vector(0, 0, -1))
    return c.fuse(ct).fuse(cb)


def sleeve(i):
    """PETG vial sleeve with staggered top/bottom compliant pads: i=0 Chamber A (300 deg NTC + -X heater window), i=1 Chamber B (240 deg NTC, no heater cutout)."""
    vx, vy = VIAL_XY[i]
    zb = VIAL_Z0 - SLEEVE['floor']
    top = VIAL_Z0 + VIAL['l'] + 0.5
    s = cyl_z(SLEEVE['od'] / 2, zb, top, x=vx, y=vy)
    s = s.cut(cyl_z(SLEEVE['id'] / 2, VIAL_Z0, top + 1, x=vx, y=vy))
    s = s.cut(cyl_z(SLEEVE['id_cap'] / 2, VIAL_Z0 + VIAL['l'] - VIAL['cap_l'], top + 1, x=vx, y=vy))
    # windows: light sensor (+Y), NTC, and the heater side on vial A only
    s = s.cut(cyl_y(2.0, vy, vy + 10, x=vx, z=TSL_Z))
    nx, ny = ntc_xy(i)
    a = m.atan2(ny - vy, nx - vx)
    for dz in (-2.0, -1.0, 0.0, 1.0, 2.5):
        s = s.cut(cyl_dir(1.4, (vx, vy, TSL_Z + dz), (m.cos(a), m.sin(a), 0), 10))
    if i == 0:
        s = s.cut(box(vx - 10, vx - 3, vy - 2.5, vy + 2.5, TSL_Z - HEATER['l'] / 2, TSL_Z + HEATER['l'] / 2))
    # Short 60-deg-staggered retention pads at two Z bands (clear of all mid-height windows) so the rigid PETG ring flexes elastically
    rr = SLEEVE_RIB
    outer_angs, inner_angs = sleeve_rib_angles(i)
    pads = []
    for dz_band in rr['z_bands']:
        z0, z1 = VIAL_Z0 + dz_band, VIAL_Z0 + dz_band + rr['pad_l']
        rc_in = SLEEVE['id'] / 2 + rr['r'] - rr['inner']
        for ang in inner_angs:
            ca, sa = m.cos(m.radians(ang)), m.sin(m.radians(ang))
            pads.append(_tapered_pad(rr['r'], vx + rc_in * ca, vy + rc_in * sa, z0, z1))
        rc_out = SLEEVE['od'] / 2 - rr['r'] + rr['outer']
        for ang in outer_angs:
            ca, sa = m.cos(m.radians(ang)), m.sin(m.radians(ang))
            pads.append(_tapered_pad(rr['r'], vx + rc_out * ca, vy + rc_out * sa, z0, z1))
    s = s.fuse(union(pads))
    return s.clean()


# ---------------- upper bulkhead (Adafruit ADXL375 #5374 pocket on top) ----------------
UB_NOTCHES = [0.0, 120.0, 180.0, 240.0, 300.0]


def upper_bulkhead():
    z0, z1 = UB_Z
    s = cyl_z(R_IN, z0, z1)
    cuts = []
    for a in RODS:
        cuts.append(rotz(cyl_z(ROD_HOLE / 2, z0 - 1, z1 + 1, x=ROD_R), a))
    for a in UB_NOTCHES:
        cuts.append(radial_block(RISER['r'][0], RO, RISER['w'] / 2, z0 - 1, z1 + 1, a))
    ax, ay = ADXL['xy']
    clr = ADXL.get('clr', 0.30)
    cuts.append(box(ax - ADXL['x'] / 2 - clr, ax + ADXL['x'] / 2 + clr, ay - ADXL['y'] / 2 - clr, ay + ADXL['y'] / 2 + clr,
                    z1 - ADXL['t'] - 0.2, z1 + 1))
    # finger slot to lift the board out
    cuts.append(box(ax - 3, ax + 3, ay + ADXL['y'] / 2 - 0.5, ay + ADXL['y'] / 2 + 2.0, z1 - ADXL['t'] - 0.2, z1 + 1))
    return s.cut(union(cuts)).clean()


# ---------------- rod spacers ----------------
SPACERS = dict(lower=(UB_Z[1], PCB_Z[0]), upper=(PCB_Z[1], CAP_Z[0]))


def spacer(which, ang):
    z0, z1 = SPACERS[which]
    s = cyl_z(SPACER_D / 2, z0, z1, x=ROD_R).cut(cyl_z(ROD_HOLE / 2, z0 - 1, z1 + 1, x=ROD_R))
    return rotz(s, ang)


# ---------------- top cap ----------------
def bmp_xy():
    """Centre of inverted GY-BMP280-3.3 module overhanging inward from U6 header at KiCad (120.2, 102.0)"""
    hx, hy = pcb_xy(120.2, 102.0)
    return hx + 3.5, hy


def c22_xy():
    return pcb_xy(107.2, 112.8)


CAP_RING_T = 2.0


def cap():
    """parachute bulkhead: 3 mm flange on a hollow centring ring, with bosses only where they are needed
    (5 mm eyebolt floor, rod nuts, M3 screw bosses with nut traps, antenna saddle). Print at 100% infill."""
    zs, zf, zt = CAP_Z
    e = EYE
    adds = [cyl_z(RO, zf, zt), ring(R_IN - CAP_RING_T, R_IN, zs, zf + 0.01),
            cyl_z(e['boss_r'], e['pocket_floor'] - e['floor_t'], zf + 0.01)]
    for a in RODS:
        adds.append(rotz(cyl_z(3.4, zs, zf + 0.01, x=ROD_R), a))
        adds.append(radial_block(ROD_R, R_IN - CAP_RING_T + 0.2, 2.0, zs, zf + 0.01, a))   # tie rod boss into the ring
    cb = CAP_BOSS
    for a in CAP_PINS:   # screw bosses: reach 1.6 mm below the ring so the nut trap is fully enclosed
        adds.append(radial_block(cb['r0'], R_IN - CAP_RING_T + 0.2, cb['hw'], cb['z0'], zf + 0.01, a))
    ar = ANT['d'] / 2 + 0.15
    adds.append(box(-ANT['l'] / 2 - 1.5, ANT['l'] / 2 + 1.5, ANT['y'] - ar - 1.6, ANT['y'] + ar + 1.6, zs, zf + 0.01))  # antenna saddle
    s = union(adds)
    cuts = []
    cuts.append(cyl_z(e['pocket_d'] / 2, e['pocket_floor'], zt + 1))
    cuts.append(cyl_z(ROD_HOLE / 2, e['pocket_floor'] - e['floor_t'] - 1, e['pocket_floor'] + 0.1))
    for a in RODS:
        cuts.append(rotz(cyl_z(ROD_HOLE / 2, zs - 1, zt + 1, x=ROD_R), a))
        x, y = ROD_R * m.cos(m.radians(a)), ROD_R * m.sin(m.radians(a))
        cuts.append(hexagon_z(NYLOC['af'] + 0.3, zt - NYLOC['h'] - 0.2, zt + 1, x=x, y=y, rot=a))
    for a in CAP_PINS:
        # 3.4 clearance hole, and a hex nut trap (flats level) open to the inside: push the nut in along the
        # screw axis (or pull it in with a spare screw) before the cap goes into the shell
        cuts.append(radial_hole(CSK['hole'], cb['r0'] - 1, RO + 1, CAP_PIN_Z, a))
        cuts.append(rotz(hex_yz(NUT_POCKET['af'], cb['r0'] - 1, NUT_POCKET['r'][1], z=CAP_PIN_Z), a))
    # parallel vent slots over the inward-mounted GY-BMP280-3.3, spaced 2.2 mm apart (1.0 mm uniform ribs)
    bx, by = bmp_xy()
    br = m.hypot(bx, by)
    ux, uy = bx / br, by / br
    vx, vy = -uy, ux
    for off in (-3.3, -1.1, 1.1, 3.3):
        cx, cy = bx + off * vx, by + off * vy
        sl = LineString([(cx - 3.5 * ux, cy - 3.5 * uy), (cx + 3.5 * ux, cy + 3.5 * uy)]).buffer(0.6, cap_style=1)
        cuts.append(poly_xy(sl, zs - 1, zt + 1, simplify=0.01))
    # helical antenna channel in the saddle (D5.0 x L21.0 BW433SNX21-5W2): straight sides, round top; two dabs of silicone hold it
    cuts.append(cyl_x(ar, -ANT['l'] / 2 - 0.5, ANT['l'] / 2 + 0.5, y=ANT['y'], z=zs + ar))
    cuts.append(box(-ANT['l'] / 2 - 0.5, ANT['l'] / 2 + 0.5, ANT['y'] - ar, ANT['y'] + ar, zs - 1, zs + ar))
    return s.cut(union(cuts)).clean()


if __name__ == '__main__':
    import time
    for name, f in (('shell', shell), ('ring', latch_ring), ('pinion', pinion), ('lower_bulkhead', lower_bulkhead),
                    ('block', block), ('sleeveA', lambda: sleeve(0)), ('sleeveB', lambda: sleeve(1)), ('upper_bulkhead', upper_bulkhead),
                    ('spacer_lo', lambda: spacer('lower', 90)), ('spacer_up', lambda: spacer('upper', 90)), ('cap', cap)):
        t0 = time.time(); s = f()
        print('%-15s vol %9.1f mm3  valid %s  bbox %s  %.1fs' % (name, s.Volume(), s.isValid(), tuple(round(v, 2) for v in bbox(s)), time.time() - t0))
