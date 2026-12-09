"""Leg system parts: leg, hubs, crush foot, spiral spring, lock finger, base.
All built in the station frame (station on +X, hinge axis along Y at x=RP, z=ZP), stowed pose.
"""
import math as m
from shapely.geometry import Polygon, Point, LineString, box as sbox
from shapely.ops import unary_union
from shapely import affinity
import cadquery as cq
from params import *
import geo2d as g
from cqh import *


def uw(poly):
    """move a (u, w) polygon into station (x, z)"""
    return affinity.translate(poly, RP, ZP)


def r32_trim(solid):
    """trim the outer face to the shell OD (R32 about the can axis)"""
    return solid.intersect(cyl_z(RO, -5, 120))


# ---------------- leg ----------------
def leg():
    core = poly_xz(uw(g.leg_core()), -KN_W / 2, KN_W / 2)
    tongue = poly_xz(uw(g.tongue()), TONGUE['y'][0], TONGUE['y'][1])
    hk = poly_xz(uw(g.hook()), -HOOK_Y / 2, HOOK_Y / 2)
    s = union([core, tongue, hk])
    s = r32_trim(s)
    # hook tip curved to R(ring ID - 0.2) so its corners stay inside the lips
    s = s.cut(ring(RING_RI - 0.20, RO - LEG_T - 0.05, ZP + TIP[2] - 0.1, ZP + TIP[3] + 0.01))
    # D-counterbores in both knuckle faces: the solid hub-axles key in here (no through pin)
    dd = HUB_DSTUB['depth'] + 0.10
    for sgn in (1, -1):
        d = hub_dstub_profile(clear=0.06)
        y0, y1 = (KN_W / 2 - dd, KN_W / 2 + 0.1) if sgn > 0 else (-KN_W / 2 - 0.1, -KN_W / 2 + dd)
        s = s.cut(poly_xz(uw(d), y0, y1))
    # lock notch and stowed detent (only over the finger-tooth band of the width)
    s = s.cut(poly_xz(uw(g.lock_notch()), NOTCH_Y[0], NOTCH_Y[1] + 0.2))
    s = s.cut(poly_xz(uw(g.stowed_detent()), NOTCH_Y[0], NOTCH_Y[1] + 0.2))
    # foot cross-pin hole (radial, through the tongue)
    s = s.cut(cyl_x(XPIN_HOLE / 2, RP + X_IN - 1, RP + X_OUT + 1, y=XPIN_Y, z=ZP + FOOT_PIN_W))
    return s.clean()


def hub_dstub_profile(clear=0.0):
    """D-shaped stub (u, w) that keys the hub into the knuckle; flat faces the +w side"""
    r = HUB_DSTUB['r'] + clear
    flat = HUB_DSTUB['flat'] + clear
    return Point(0, 0).buffer(r, resolution=64).intersection(sbox(-3, -3, 3, flat))


def hub(side=+1):
    """solid hub-axle: D-stub keys into the knuckle, journals in the cheek and outer wall, carries the spring in the bay.
    Slid in from the base's side surface after the leg and spring are in; the shell wall then holds it in."""
    y_face = KN_W / 2
    body = cyl_y(HUB_D / 2, y_face, HUB_Y[1], x=RP, z=ZP)
    stub = poly_xz(uw(hub_dstub_profile()), y_face - HUB_DSTUB['depth'], y_face + 0.01)
    s = body.fuse(stub)
    # keyway for the spring's inner hook, open at the inner end so the hook slides in as the hub is pushed home
    _, a0 = g.spiral_centreline()
    k = m.degrees(a0) + m.degrees(SP['pre']) + TH_OPEN          # local angle of the keyway on the leg (stowed)
    kw = Polygon([(HUB_D / 2 - HUB_KEY[1], -HUB_KEY[0] / 2), (HUB_D / 2 + 0.5, -HUB_KEY[0] / 2),
                  (HUB_D / 2 + 0.5, HUB_KEY[0] / 2), (HUB_D / 2 - HUB_KEY[1], HUB_KEY[0] / 2)])
    kw = affinity.rotate(kw, k, origin=(0, 0))
    s = s.cut(poly_xz(uw(kw), y_face - 0.01, BAY[1] + 0.5))
    s = s.clean()
    if side < 0:
        s = s.mirror('XZ')
    return s


# ---------------- crush foot ----------------
def foot():
    body = poly_xz(uw(sbox(X_IN, FOOT_W[0], X_OUT, FOOT_W[1])), -LEG_W / 2, LEG_W / 2)
    uc = (X_IN + X_OUT) / 2
    spikes = unary_union([Polygon([(uc + d - 0.9, FOOT_W[1] - 0.01), (uc + d + 0.9, FOOT_W[1] - 0.01), (uc + d, FOOT_W[1] + SPIKE_H)])
                          for d in (-1.0, 1.0)])
    sp = poly_xz(uw(spikes), -LEG_W / 2, LEG_W / 2)
    sp = sp.cut(box(0, 60, -10, 10, ZP + FOOT_W[1] + SPIKE_H - 0.6, 200))   # 0.6 flat on each spike tip (prints clean, still bites)
    s = r32_trim(body.fuse(sp))
    u0 = X_IN + (LEG_T - TONGUE['u']) / 2
    sock = sbox(u0 - SOCKET_CLR, FOOT_W[0] - 0.2, u0 + TONGUE['u'] + SOCKET_CLR, TONGUE['w'][1] + 0.25)
    s = s.cut(poly_xz(uw(sock), TONGUE['y'][0] - 1.0, TONGUE['y'][1] + SOCKET_CLR))
    s = s.cut(cyl_x(XPIN_HOLE / 2, RP + X_IN - 1, RP + X_OUT + 1, y=XPIN_Y, z=ZP + FOOT_PIN_W))
    return s.clean()


# ---------------- spiral spring (as printed = free shape) ----------------
def spring(side=+1):
    prof, _ = g.spiral_profile()
    y0 = (BAY[0] + BAY[1]) / 2 - SP['b'] / 2
    s = poly_xz(uw(prof), y0, y0 + SP['b'], simplify=0.002)
    if side < 0:
        s = s.mirror('XZ')
    return s.clean()


def spring_envelope(side=+1):
    """annulus the spring occupies in any state (for clearance checks)"""
    y0 = (BAY[0] + BAY[1]) / 2 - SP['b'] / 2
    s = cyl_y(SP['r_out'] + SP['t'] / 2, y0, y0 + SP['b'], x=RP, z=ZP).cut(cyl_y(HUB_D / 2, y0 - 1, y0 + SP['b'] + 1, x=RP, z=ZP))
    if side < 0:
        s = s.mirror('XZ')
    return s


def spring_installed(side=+1, opened=False):
    """spring as it sits in the bay (wound): coil annulus + outer tab fixed in the base groove + inner hook in the hub keyway"""
    y0 = (BAY[0] + BAY[1]) / 2 - SP['b'] / 2
    ri, ro = SP['r_in'] - SP['t'] / 2, SP['r_out'] + SP['t'] / 2
    ann = Point(0, 0).buffer(ro, resolution=96).difference(Point(0, 0).buffer(ri, resolution=96))
    ao = m.radians(SP['anchor'])
    tab = LineString([(SP['r_out'] * m.cos(ao), SP['r_out'] * m.sin(ao)), ((SP['r_out'] + 1.1) * m.cos(ao), (SP['r_out'] + 1.1) * m.sin(ao))]).buffer(0.30, cap_style=2)
    _, a0 = g.spiral_centreline()
    k = m.degrees(a0) + m.degrees(SP['pre']) + TH_OPEN            # keyway angle on the leg (stowed)
    ka = m.radians(k - (TH_OPEN if opened else 0.0))
    hook = LineString([(SP['r_in'] * m.cos(ka), SP['r_in'] * m.sin(ka)), (1.30 * m.cos(ka), 1.30 * m.sin(ka))]).buffer(SP['t'] / 2, cap_style=2)
    s = poly_xz(uw(unary_union([ann, tab, hook])), y0, y0 + SP['b'])
    if side < 0:
        s = s.mirror('XZ')
    return s


# ---------------- lock finger (push-fit insert) ----------------
XPIN_Y = (TONGUE['y'][0] + TONGUE['y'][1]) / 2
FROOT_U = (FING['u_relaxed'][0], -2.4)
FROOT_W = (-FING['h'] / 2, BASE_T - ZP - 0.1)


def finger():
    root = poly_xz(uw(sbox(FROOT_U[0], FROOT_W[0], FROOT_U[1], FROOT_W[1])), FING['y_root'], FING['y_clamp'] + 0.01)
    beam = poly_xz(uw(g.finger_beam_uw()), FING['y_clamp'], FING['tooth_y'][1])
    tooth = poly_xz(uw(g.finger_tooth_uw()), FING['tooth_y'][0], FING['tooth_y'][1])
    return union([root, beam, tooth])


# ---------------- base ----------------
def hinge_pocket_cuts():
    """all hinge-pocket cavities for one station (station frame)"""
    cuts = []
    cuts.append(poly_xz(uw(g.sweep_cavity()), -CHEEK[0], CHEEK[0]))
    for sgn in (1, -1):
        y0, y1 = (BAY[0], BAY[1]) if sgn > 0 else (-BAY[1], -BAY[0])
        cuts.append(poly_xz(uw(g.bay_profile()), y0, y1))
    # hub journal: closed hole through both cheeks and outer walls, out to the spigot surface (hub goes in from there)
    cuts.append(cyl_y(HUB_HOLE_R, -HUB_Y[1] - 3, HUB_Y[1] + 3, x=RP, z=ZP))
    # finger insert: root pocket through the -y cheek, beam pocket with room to deflect 0.9 + 0.3; both open to the top
    rp = sbox(FROOT_U[0], FROOT_W[0], FROOT_U[1], BASE_T - ZP + 1)
    cuts.append(poly_xz(uw(rp), FING['y_root'] - 0.01, FING['y_clamp']))
    # beam pocket at the beam's working height: relaxed beam + 0.9 deflection + 0.3, merged into the seat gap (no sliver)
    hb = FING['h'] / 2 + 0.10
    bp = sbox(FING['u_relaxed'][0] - 0.9 - 0.4, -hb, -KN_R + 0.02, hb)
    cuts.append(poly_xz(uw(bp), FING['y_clamp'] - 0.01, FING['tooth_y'][1] + 0.3))
    # insertion slot above it, only as wide as the relaxed beam, so the knuckle seat keeps its backing
    bi = sbox(FING['u_relaxed'][0] - 0.10, hb - 0.01, FING['u_relaxed'][1] + 0.10, BASE_T - ZP + 1)
    cuts.append(poly_xz(uw(bi), FING['y_clamp'] - 0.01, FING['tooth_y'][1] + 0.3))
    # tooth slot: only over the tooth band, so the knuckle seat stays full over the rest of the width
    ts = sbox(FING['u_relaxed'][1] - 0.05, -0.95, FING['u_relaxed'][1] + FING['tooth_h'] + 0.10, BASE_T - ZP + 1)
    cuts.append(poly_xz(uw(ts), FING['tooth_y'][0] - 0.1, FING['tooth_y'][1] + 0.3))
    return cuts


def base():
    s = cyl_z(RO, 0, FLANGE_T).fuse(cyl_z(SPIGOT_R, FLANGE_T - 0.01, BASE_T))
    allcuts = []
    for a in LEGS:
        for c in hinge_pocket_cuts():
            allcuts.append(rotz(c, a))
    # ballast pocket, open to the underside: scrap steel potted flush in epoxy (no bridge when printed top-down)
    bl = BALLAST
    allcuts.append(cyl_z(bl['r'], -1, bl['z1']))
    for a in bl['lobes']:
        allcuts.append(rotz(cyl_z(bl['lobe_r'], -1, bl['z1'], x=bl['lobe_c']), a))
    # Rev D: base -> shell M3 countersunk screws into hex nuts dropped into slots from the top face
    # (flats against the slot walls so the nut cannot turn; the battery sits over the slots)
    for a in BASE_PINS:
        allcuts.append(rotz(cyl_x(CSK['hole'] / 2, NUT_R[0] - 1.6, RO + 1, y=0, z=BASE_PIN_Z), a))
        rc = HEXNUT['af'] / 2 / m.cos(m.radians(30))
        hw = (HEXNUT['af'] + 0.20) / 2
        allcuts.append(rotz(box(NUT_POCKET['r'][0], NUT_POCKET['r'][1], -hw, hw, BASE_PIN_Z - rc - 0.15, BASE_T + 1), a))
    big = union(allcuts)
    return s.cut(big).clean()


def place(s, ang):
    return rotz(s, ang)


def open_leg(s, th=TH_OPEN):
    """rotate a station-frame leg-side solid about the hinge axis by th (opening)"""
    return roty(s, th, c=(RP, 0, ZP))


if __name__ == '__main__':
    import time
    t = time.time()
    for name, f in (('leg', leg), ('hub', hub), ('foot', foot), ('spring', spring), ('finger', finger), ('base', base)):
        t0 = time.time(); s = f()
        print('%-7s vol %8.1f mm3  valid %s  bbox %s  %.1fs' % (name, s.Volume(), s.isValid(), tuple(round(v, 2) for v in bbox(s)), time.time() - t0))
