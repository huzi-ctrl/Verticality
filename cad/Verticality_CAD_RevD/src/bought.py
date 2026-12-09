"""Stand-ins for BOM-verified bought parts (envelopes, for fit and interference checks; not for printing)."""
import math as m
from shapely.geometry import Point, box as sbox
from shapely.ops import unary_union
from shapely import affinity
from params import *
from cqh import *
import parts_body as pb
import parts_legs as pl

BOUGHT_MASS = {  # grams (BOM-verified nominal masses; weigh actual cell & hardware before potting ballast)
    'battery': 38.0, 'servo': 13.4, 'pcb': 9.0, 'ra02': 3.2, 'c22': 0.4, 'u3': 0.3, 'j1': 0.6, 'bmp': 1.0,
    'adxl': 2.1, 'tsl': 1.1, 'heater': 0.8, 'ntc': 0.1, 'switch': 0.5, 'antenna': 1.8, 'rod': 3.6, 'nut': 0.45,
    'eyebolt': 2.6, 'vial': 3.2, 'wires': 6.0, 'parachute': 20.0, 'horn': 0.3, 'servo_screw': 0.2,
    'csk_screw': 0.5, 'hexnut': 0.35, 'washer': 0.1,    # Rev D shell screws (M3 x 8 ISO 10642, ISO 4032 nut)
}


def battery():
    b = BATT
    return box(-b['x'] / 2, b['x'] / 2, -b['y'] / 2, b['y'] / 2, b['z0'], b['z1'])


def servo():
    sv = SERVO
    body = box(sv['x0'], sv['x1'], sv['y0'], sv['y1'], sv['z0'], sv['z1'])
    tabs = box(sv['tab_x'][0], sv['tab_x'][1], sv['tab_y'][0], sv['tab_y'][1], sv['z0'], sv['z1'])
    for hy in sv['hole_y']:
        tabs = tabs.cut(cyl_x(sv['hole_d'] / 2, sv['tab_x'][0] - 1, sv['tab_x'][1] + 1, y=hy, z=PIN_ZA))
    shaft = cyl_x(sv['shaft_d'] / 2, sv['x1'] - 0.01, HUB_X[0] - 0.05, z=PIN_ZA)
    return union([body, tabs, shaft])


def horn_stub():
    hp = HORN_POCKET
    st = unary_union([sbox(-hp['l'] / 2 + hp['w'] / 2, -hp['w'] / 2 + 0.1, hp['l'] / 2 - hp['w'] / 2, hp['w'] / 2 - 0.1),
                      Point(-hp['l'] / 2 + hp['w'] / 2, 0).buffer(hp['w'] / 2 - 0.1, resolution=24),
                      Point(hp['l'] / 2 - hp['w'] / 2, 0).buffer(hp['w'] / 2 - 0.1, resolution=24)])
    st = affinity.translate(st, 0, PIN_ZA)
    s = poly_yz(st, HUB_X[0] + 0.3, HUB_X[0] + hp['d'] - 0.1)
    return s.cut(cyl_x(HORN_SCREW / 2, HUB_X[0], HUB_X[0] + 3, z=PIN_ZA))


def pcb():
    s = cyl_z(PCB_R, PCB_Z[0], PCB_Z[1])
    for a in RODS:
        s = s.cut(rotz(cyl_z(1.6, PCB_Z[0] - 1, PCB_Z[1] + 1, x=ROD_R), a))
    return s


def pcb_parts():
    """tall BOM-verified board parts as boxes / cylinders: name -> solid"""
    t = PCB_Z[1]
    out = {}
    # Ai-Thinker Ra-02 (LCSC C90039) + mated IPEX/U.FL pigtail plug (2.5 mm mated above 0.8 mm substrate = 3.3 mm)
    x, y = pb.pcb_xy(100, 86)
    ra_mod = box(x - 8.5, x + 8.5, y - 8, y + 8, t, t + 3.2)
    ufl_plug = cyl_z(1.6, t, t + 3.5, x=x - 5.5, y=y - 6.5)
    out['ra02'] = ra_mod.fuse(ufl_plug)
    # Chengx KS107M016D07RR0VH2FP0 100uF 16V radial cap (LCSC C43803: D5.0 x L7.0 mm)
    x, y = pb.pcb_xy(107.2, 112.8); out['c22'] = cyl_z(2.5, t, t + C22_H, x=x, y=y)
    # Microchip MCP1700-3302E/TO TO-92 LDO (LCSC C511277)
    x, y = pb.pcb_xy(87.5, 110.6); out['u3'] = box(x - 2.4, x + 2.4, y - 1.9, y + 1.9, t, t + 5.0)
    # JST B2B-PH-K-S 2-pin shrouded header (LCSC C131337: 6.0 mm height; with mated plug ~7.8 mm)
    x, y = pb.pcb_xy(90.5, 118.5); out['j1'] = box(x - 3.0, x + 3.0, y - 2.3, y + 2.3, t, t + 7.5)
    # GY-BMP280-3.3 (11.5 x 15.0 mm, asymmetric 6-pin header 1.3 mm from edge), mounted component-side DOWN (inward overhang)
    x, y = pb.pcb_xy(120.2, 102.0)
    out['bmp'] = box(x - 1.3, x + 10.2, y - 7.5, y + 7.5, t + 3.8, t + 5.2)
    # RP2040 QFN-56 (U1) & W25Q128JVSIQ SOIC-8 (U2)
    x, y = pb.pcb_xy(100.0, 102.5); out['u1'] = box(x - 3.5, x + 3.5, y - 3.5, y + 3.5, t, t + 0.9)
    x, y = pb.pcb_xy(89.8, 103.1); out['u2'] = box(x - 2.7, x + 2.7, y - 2.7, y + 2.7, t, t + 2.0)
    # through-hole leads under the board
    for k, (kx, ky) in (('u3', (87.5, 110.6)), ('c22', (107.2, 112.8)), ('j1', (90.5, 118.5))):
        x, y = pb.pcb_xy(kx, ky)
        out[k + '_leads'] = box(x - 2.5, x + 2.5, y - 1.0, y + 1.0, PCB_Z[0] - 1.6, PCB_Z[0])
    return out


def adxl():
    """Adafruit ADXL375 #5374 (25.6 x 17.7 x 1.6 mm PCB + two 3.0 mm tall STEMMA QT connectors at +-X ends)"""
    ax, ay = ADXL['xy']; z1 = UB_Z[1] - 0.2
    b = box(ax - ADXL['x'] / 2, ax + ADXL['x'] / 2, ay - ADXL['y'] / 2, ay + ADXL['y'] / 2, z1 - ADXL['t'], z1)
    ic = box(ax - 3.0, ax + 3.0, ay - 3.0, ay + 3.0, z1, z1 + 1.2)
    qt_l = box(ax - ADXL['x'] / 2, ax - ADXL['x'] / 2 + 4.3, ay - 2.1, ay + 2.1, z1, z1 + ADXL['comp'])
    qt_r = box(ax + ADXL['x'] / 2 - 4.3, ax + ADXL['x'] / 2, ay - 2.1, ay + 2.1, z1, z1 + ADXL['comp'])
    return union([b, ic, qt_l, qt_r])


def rods():
    return [rotz(cyl_z(ROD_D / 2, LB_Z[0] - NYLOC['h'], CAP_Z[2] - 0.2, x=ROD_R), a) for a in RODS]


def nuts():
    out = []
    for a in RODS:
        x, y = ROD_R * m.cos(m.radians(a)), ROD_R * m.sin(m.radians(a))
        out.append(hexagon_z(NYLOC['af'], LB_Z[0] - NYLOC['h'], LB_Z[0], x=x, y=y, rot=a).cut(cyl_z(1.5, 0, 200, x=x, y=y)))
        out.append(hexagon_z(NYLOC['af'], CAP_Z[2] - NYLOC['h'] - 0.2, CAP_Z[2] - 0.2, x=x, y=y, rot=a).cut(cyl_z(1.5, 0, 200, x=x, y=y)))
    return out


def eyebolt():
    """Commercial M3 A2 Stainless Mini Lifting Eye Bolt, Rev D: collar straight on the 5 mm floor (Z103.8),
    M3 washer + nyloc under the floor (Z98.8), shank cut to 10.5 mm so the tip sits at Z93.3 over U1 (Z92.3)"""
    e = EYE
    pf = e['pocket_floor']
    shank = cyl_z(1.5, pf - e['shank_l'], pf + 0.8)
    collar = cyl_z(6.5, pf + 0.05, pf + 1.4)
    # forged eye: the ring runs down into the collar, so keep only the part above the seat (8.85 mm above the floor)
    eye = cq.Solid.makeTorus(3.5, 1.15, pnt=cq.Vector(0, 0, pf + 4.2), dir=cq.Vector(0, 1, 0)).intersect(cyl_z(6.0, pf + 0.6, pf + 12))
    zu = pf - e['floor_t']
    washer = cyl_z(3.5, zu - e['washer_t'], zu - 0.02).cut(cyl_z(1.6, 0, 200))
    nut = hexagon_z(NYLOC['af'], zu - e['washer_t'] - NYLOC['h'], zu - e['washer_t'] - 0.02).cut(cyl_z(1.5, 0, 200))
    return union([shank, collar, eye, washer, nut])


def shell_screw(ang, z):
    """M3 x 8 countersunk screw (ISO 10642 / DIN 7991): head top face at R31.75, 90 deg head, length includes head"""
    c = CSK
    h = (c['dk'] - c['d']) / 2
    head = cq.Solid.makeCone(c['d'] / 2, c['dk'] / 2, h, pnt=cq.Vector(c['top_r'] - h, 0, z), dir=cq.Vector(1, 0, 0))
    shank = cyl_x(c['d'] / 2, c['top_r'] - c['l'], c['top_r'] - h + 0.01, z=z)
    return rotz(head.fuse(shank), ang)


def shell_nut(ang, z, corners_up):
    """ISO 4032 M3 hex nut on the radial screw, pulled out against the outer face of its trap"""
    r0, r1 = NUT_R
    s = hex_yz(HEXNUT['af'], r0 - 0.02, r1 - 0.02, z=z, corners_up=corners_up).cut(cyl_x(1.53, r0 - 1, r1 + 1, z=z))
    return rotz(s, ang)


def vial(i):
    vx, vy = VIAL_XY[i]
    body = cyl_z(VIAL['d'] / 2, VIAL_Z0, VIAL_Z0 + VIAL['l'] - VIAL['cap_l'] + 0.01, x=vx, y=vy)
    capv = cyl_z(VIAL['cap_d'] / 2, VIAL_Z0 + VIAL['l'] - VIAL['cap_l'], VIAL_Z0 + VIAL['l'], x=vx, y=vy)
    return body.fuse(capv)


def tsl(i):
    vx, vy = VIAL_XY[i]
    x0, x1, y0, y1 = pb.tsl_pocket_xy(vx, vy)
    return box(vx - TSL['x'] / 2, vx + TSL['x'] / 2, y0 + 0.05, y0 + 0.05 + TSL['y'], TSL_Z - TSL['z'] / 2, TSL_Z + TSL['z'] / 2)


def heater():
    hx, hy = pb.heater_xy()
    return cyl_z(HEATER['d'] / 2, TSL_Z - HEATER['l'] / 2, TSL_Z + HEATER['l'] / 2, x=hx, y=hy)


def ntc(i):
    nx, ny = pb.ntc_xy(i)
    return cyl_z(0.95, TSL_Z - 1.5, TSL_Z + 2.0, x=nx, y=ny)


def switch():
    """SOFNG SS-12D00-G3 (LCSC C22355741): 8.8x3.9x4.2 mm body, 3.0 mm knob, 3.5 mm rear solder terminals"""
    s = SW
    r_front = s['seat_r'] - 0.05
    r_back = r_front - s['h']
    body = radial_block(r_back, r_front, s['l'] / 2, s['z'] - s['w'] / 2, s['z'] + s['w'] / 2, SWITCH_ANG)
    act = radial_block(r_front - 0.1, r_front + s['knob_l'], 0.75, s['z'] - 0.75, s['z'] + 0.75, SWITCH_ANG)
    pins = radial_block(r_back - s['pin_l'], r_back + 0.1, 2.8, s['z'] - 0.4, s['z'] + 0.4, SWITCH_ANG)
    return union([body, act, pins])


def radial_block(r0, r1, hw, z0, z1, ang):
    return rotz(box(r0, r1, -hw, hw, z0, z1), ang)


def antenna():
    return cyl_x(ANT['d'] / 2, -ANT['l'] / 2, ANT['l'] / 2, y=ANT['y'], z=ANT['z'])


def hinge_pin():
    return cyl_y(PIN_D / 2, -PIN_Y, PIN_Y, x=RP, z=ZP)


def foot_pin():
    s = cyl_x(XPIN_D / 2, RP + X_IN + 0.05, RP + X_OUT, y=pl.XPIN_Y, z=ZP + FOOT_PIN_W)
    return s.intersect(cyl_z(RO - 0.1, -5, 120))


def shell_pin(ang, z, r0):
    return rotz(cyl_x(XPIN_D / 2, r0, RO - 0.1, y=0, z=z), ang)


def ballast():
    bl = BALLAST
    s = cyl_z(bl['r'] - 0.1, 0.1, bl['z1'] - 0.05)
    for a in bl['lobes']:
        s = s.fuse(rotz(cyl_z(bl['lobe_r'] - 0.1, 0.1, bl['z1'] - 0.05, x=bl['lobe_c']), a))
    return s
