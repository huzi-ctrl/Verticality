"""2D profiles (shapely) used to build the 3D parts.

Leg frame: u = radial distance out from the hinge axis, w = up from the hinge axis (stowed pose).
Opening rotates the leg clockwise in the u-w plane (top goes outward and down).
"""
import math as m
from shapely.geometry import Polygon, Point, box, LineString, MultiPolygon
from shapely.ops import unary_union
from shapely import affinity
from params import *


def rot_cw(g, th):
    return affinity.rotate(g, -th, origin=(0, 0))


def swept(g, th1, n=151):
    return unary_union([rot_cw(g, th1 * i / (n - 1)) for i in range(n)])


# ---------------- leg ----------------
def knuckle():
    return Point(0, 0).buffer(KN_R, resolution=96)


def leg_core():
    """knuckle + web + panel (full 8 mm width)"""
    web = box(0, 0, X_IN + 0.01, WEB_H)
    panel = box(X_IN, 0, X_OUT, FOOT_W[0])
    return unary_union([knuckle(), web, panel])


def tongue():
    u0 = X_IN + (LEG_T - TONGUE['u']) / 2
    return box(u0, TONGUE['w'][0] - 0.01, u0 + TONGUE['u'], TONGUE['w'][1])


def hook():
    stem = box(STEM[0], STEM[2], STEM[1] + 0.01, STEM[3])
    tip = box(TIP[0], TIP[2], TIP[1], TIP[3] + 0.01)
    return unary_union([stem, tip])


def slot_at(ang, depth_r0, cw, r_out=3.8):
    """radial slot cut into the knuckle at local angle ang (deg), floor at radius depth_r0, chord width cw"""
    a = m.radians(ang); ux, uy = m.cos(a), m.sin(a); vx, vy = -uy, ux; w = cw / 2
    return Polygon([(ux * depth_r0 + vx * w, uy * depth_r0 + vy * w), (ux * r_out + vx * w, uy * r_out + vy * w),
                    (ux * r_out - vx * w, uy * r_out - vy * w), (ux * depth_r0 - vx * w, uy * depth_r0 - vy * w)])


def lock_notch():
    return slot_at(NOTCH_ANG, NOTCH_R0, NOTCH_CW)


def stowed_detent():
    """slot at 180 deg with a ramp on the opening side so the tooth climbs out as the leg opens"""
    s = slot_at(DETENT_ANG, NOTCH_R0, NOTCH_CW)
    # ramp: from the slot's opening-side edge at r=NOTCH_R0 up to the rim over DETENT_RAMP degrees
    a0 = DETENT_ANG + m.degrees(m.asin((NOTCH_CW / 2) / NOTCH_R0))
    pts = [(NOTCH_R0 * m.cos(m.radians(DETENT_ANG)), NOTCH_R0 * m.sin(m.radians(DETENT_ANG)))]
    n = 24
    for i in range(n + 1):
        a = a0 + (DETENT_ANG + DETENT_RAMP + 8 - a0) * i / n
        r = NOTCH_R0 + (KN_R - NOTCH_R0) * min(1.0, (a - a0) / DETENT_RAMP)
        pts.append((r * m.cos(m.radians(a)), r * m.sin(m.radians(a))))
    for i in range(n, -1, -1):
        a = a0 + (DETENT_ANG + DETENT_RAMP + 8 - a0) * i / n
        pts.append((3.8 * m.cos(m.radians(a)), 3.8 * m.sin(m.radians(a))))
    ramp = Polygon(pts).buffer(0)
    return unary_union([s, ramp])


def dog_slot():
    """slot in each knuckle side face that the hub dog keys into (local angle 90 deg = up)"""
    r0, r1 = DOG['r'][0] - 0.10, DOG['r'][1] + 0.15
    return box(-DOG['w'] / 2 - 0.10, r0, DOG['w'] / 2 + 0.10, r1)


# ---------------- base hinge-pocket cavity (leg plane, |y| <= CHEEK[0]) ----------------
def base_zone():
    """base cross-section in the leg plane: flange to RO for Z0-2, spigot to SPIGOT_R for Z2-10"""
    fl = box(-14, -ZP, RO - RP, FLANGE_T - ZP)
    sp = box(-14, FLANGE_T - ZP - 0.01, SPIGOT_R - RP, BASE_T - ZP)
    return unary_union([fl, sp])


def sweep_cavity():
    """region of the base that must be cleared so the leg can swing 0 -> TH_OPEN, leaving
    (a) a seat round the knuckle with SEAT_CLR gap and (b) a solid stop ahead of the root face at TH_OPEN."""
    leg = leg_core()
    kn = knuckle()
    root = leg.intersection(box(-4, -4, X_OUT + 0.5, 14)).difference(kn.buffer(0.02))
    t = m.radians(TH_OPEN)
    nx, ny = m.cos(t), -m.sin(t); tx, ty = -ny, nx
    o = (nx * (X_OUT + END_CLR), ny * (X_OUT + END_CLR)); B = 60   # half-plane sits END_CLR beyond the open leg's outer face
    half = Polygon([(o[0] + tx * B, o[1] + ty * B), (o[0] - tx * B, o[1] - ty * B),
                    (o[0] - tx * B - nx * B, o[1] - ty * B - ny * B), (o[0] + tx * B - nx * B, o[1] + ty * B - ny * B)])
    ux, uy = m.cos(-t), m.sin(-t); n2 = (-m.sin(t), -m.cos(t))
    wedge = Polygon([(0, 0), (60 * ux, 60 * uy), (60 * (ux + n2[0]), 60 * (uy + n2[1])), (60 * n2[0], 60 * n2[1])])
    clear = unary_union([swept(root.buffer(0.3), TH_OPEN).intersection(half).difference(wedge),
                         rot_cw(root, TH_OPEN), Point(0, 0).buffer(KN_R + SEAT_CLR, resolution=96),
                         root.buffer(0.3)])  # stowed pose keeps its running gap too
    # the stowed panel continues up out of the base: open the cavity to the top over the panel/web
    up = box(-0.35, 0, X_OUT + 0.5, BASE_T - ZP + 1)
    clear = unary_union([clear, up.intersection(root.buffer(0.3).union(box(X_IN - 0.3, 0, X_OUT + 0.5, BASE_T)))])
    return clear.intersection(base_zone().buffer(0.01))


def hub_hole():
    return Point(0, 0).buffer(HUB_HOLE_R, resolution=64)


def bay_profile():
    """spring bay: circle round the axis, open to the underside, plus a vertical groove for the outer tab"""
    a = m.radians(SP['anchor'])
    r_tab = SP['r_out'] + 1.1
    tab_u, tab_w = r_tab * m.cos(a), r_tab * m.sin(a)
    groove = box(min(tab_u, -BAY_R) - 0.65, -ZP - 1, -BAY_R + 0.6, tab_w + 0.9)
    # open the bay straight out through the spigot side (the shell wall closes it): no knife edges
    window = box(2.5, -BAY_R, SPIGOT_R - RP + 3.0, BAY_R)
    return unary_union([Point(0, 0).buffer(BAY_R, resolution=96), box(-BAY_R, -ZP - 1, BAY_R, 0), groove, window])


# ---------------- finger (insert) ----------------
def finger_beam_uw():
    u0, u1 = FING['u_relaxed']
    return box(u0, -FING['h'] / 2, u1, FING['h'] / 2)


def finger_tooth_uw():
    u1 = FING['u_relaxed'][1]
    return box(u1 - 0.01, -0.75, u1 + FING['tooth_h'], 0.75)


# ---------------- gears ----------------
def inv(a):
    return m.tan(a) - a


def pinion_profile(z=NPIN, mod=MOD, pa=PA, backlash=BACKLASH):
    rp = mod * z / 2; rb = rp * m.cos(m.radians(pa)); ra = rp + mod; rf = rp - 1.25 * mod
    half = m.pi / (2 * z) + inv(m.radians(pa)) - (backlash / 2) / (2 * rp)   # thin each tooth by half the backlash
    pts = []
    for i in range(z):
        c = 2 * m.pi * i / z
        flank = []
        for k in range(14):
            r = rb + (ra - rb) * k / 13
            a = half - inv(m.acos(rb / r))
            flank.append((r, a))
        left = [(rf, half)] + flank
        for r, a in left: pts.append((r * m.cos(c - a), r * m.sin(c - a)))
        for r, a in reversed(left): pts.append((r * m.cos(c + a), r * m.sin(c + a)))
        cn = c + m.pi / z
        pts.append((rf * m.cos(cn), rf * m.sin(cn)))
    return Polygon(pts).buffer(0)


def rack_tooth(scale=1.0, backlash=BACKLASH):
    """crown tooth profile developed at SECT_RM, in (t = along the circle, z up from ROOT_Z); scaled for other radii"""
    p = m.pi * MOD
    s = p / 2 - backlash / 2
    ta = m.tan(m.radians(PA))
    ha, hf = MOD, 1.25 * MOD
    top = s / 2 - ha * ta; root = s / 2 + hf * ta
    pts = [(-root, 0), (root, 0), (top, hf + ha), (-top, hf + ha)]
    return [(x * scale, z) for x, z in pts]


# ---------------- spiral spring ----------------
def spiral_centreline(n=600):
    Phi = SP['turns'] * 2 * m.pi
    a0 = m.radians(SP['anchor']) + Phi       # inner end angle; spiral runs clockwise outward to the anchor
    pts = []
    for i in range(n + 1):
        t = i / n
        r = SP['r_in'] + (SP['r_out'] - SP['r_in']) * t
        a = a0 - Phi * t
        pts.append((r * m.cos(a), r * m.sin(a)))
    return pts, a0


def spiral_profile():
    pts, a0 = spiral_centreline()
    strip = LineString(pts).buffer(SP['t'] / 2, cap_style=2, join_style=1, resolution=24)
    # inner hook: short radial leg into the hub keyway
    ai = a0
    hook = LineString([pts[0], ((HUB_D / 2 - HUB_KEY[1] + 0.05) * m.cos(ai), (HUB_D / 2 - HUB_KEY[1] + 0.05) * m.sin(ai))]).buffer(SP['t'] / 2, cap_style=2)
    # outer tab: radial, into the vertical groove in the bay wall
    ao = m.radians(SP['anchor'])
    tab = LineString([pts[-1], ((SP['r_out'] + 1.1) * m.cos(ao), (SP['r_out'] + 1.1) * m.sin(ao))]).buffer(0.30, cap_style=2)
    return unary_union([strip, hook, tab]), a0


def spiral_length():
    pts, _ = spiral_centreline(2000)
    return LineString(pts).length


def spring_torque(theta):
    """N.mm for ONE spring wound theta rad beyond its free shape"""
    return E_PCTG * SP['b'] * SP['t'] ** 3 * theta / (12 * spiral_length())


def spring_stress(theta):
    return E_PCTG * SP['t'] * theta / (2 * spiral_length())


if __name__ == '__main__':
    print('spring length %.1f mm' % spiral_length())
    for name, th in (('open', SP['pre']), ('90deg', SP['pre'] + m.radians(TH_OPEN - 90)), ('stowed', SP['pre'] + m.radians(TH_OPEN))):
        print('%-7s torque/spring %.2f N.mm  per leg %.2f  stress %.1f MPa' % (name, spring_torque(th), 2 * spring_torque(th), spring_stress(th)))
    cav = sweep_cavity()
    print('cavity area', round(cav.area, 1), 'parts', len(getattr(cav, 'geoms', [cav])))
    # stop + seat check
    leg = leg_core()
    base_left = base_zone().difference(cav)
    lo = rot_cw(leg, TH_OPEN)
    print('open-pose gap to base', round(lo.distance(base_left), 3))
    for th in (20, 60, 100, 140, 149):
        print(' sweep', th, 'gap', round(rot_cw(leg, th).distance(base_left), 3))
    c = base_left.buffer(0.02).intersection(lo.exterior)
    for g in getattr(c, 'geoms', [c]):
        if g.length > 0.05:
            xs = [RP + p[0] for p in g.coords]; zs = [ZP + p[1] for p in g.coords]
            print(' contact r %.2f-%.2f  Z %.2f-%.2f  len %.2f' % (min(xs), max(xs), min(zs), max(zs), g.length))
    for a in (80, 100, 120, 140, 155):
        p = Point((KN_R + SEAT_CLR + 0.3) * m.cos(m.radians(a)), (KN_R + SEAT_CLR + 0.3) * m.sin(m.radians(a)))
        print(' seat material at', a, base_left.contains(p))
