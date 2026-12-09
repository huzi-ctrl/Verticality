"""Team Verticality CanSat - master parameters, Rev D (Rev C build CAD + UK CanSat 2026-27 launch rules).

Units mm, degrees. Datum Z0 = underside of the base. Angles are CCW from +X seen from above.
Every printed part reads its sizes from here, so change a number once and rebuild.

Rev C = Rev B drawings (150 deg crush-strut legs, R24 hinge) plus build-audit & verified-BOM updates:
  * base 7 -> 10 mm thick (hinge axis Z3.6 -> Z5.0) so a printable spring fits; whole stack +3 mm
  * spiral spring strip 0.30 -> 0.45 mm (one 0.45 line from a 0.4 nozzle), 2.5 turns, R3.9
  * knuckle seat clearance 0.05 -> 0.20, knuckle pin bore 1.9 -> 2.4 so the seat (not the pin) takes landing load
  * bosses become separate keyed hubs so the leg prints flat on its side with no supports
  * lock finger longer/softer, stowed detent so it is relaxed in flight
  * leg and foot outer faces follow the R32 shell (Rev B flat face stood 0.25 proud at the edges)
  * shell/base/cap joined by filament cross-pins; stack clamped by 3 M3 rods from lower bulkhead to cap
  * BOM updates: PETG + TPU 95A (school stock), separate VT-12A/VT-12B vial sleeves, SOFNG SS-12D00-G3
    8.8x3.9x4.2 mm switch with recessed 3.0 mm knob, Adafruit ADXL375 25.6x17.7 mm + 3.0 mm STEMMA QT,
    AliExpress TSL2591 19.0x16.0x1.0 mm, Yageo MFR2WSJT-73-15R D4.5x11.5 mm heater, BAT Wireless
    BW433SNX21-5W2 D5.0x21.0 mm helical antenna, Chengx C43803 D5x7 mm bulk cap, Ra-02 + U.FL pigtail,
    inward-mounted GY-BMP280-3.3, and raised Ø16 mm eyebolt boss clearing U1 (RP2040) for M3 eye bolts.

Rev D = Rev C checked against the Launch Access UK CanSat 2026-27 webinar notes:
  * the six 1.75 mm filament cross-pins (cap->shell, shell->base) become M3 x 8 countersunk steel screws
    through the shell into captive M3 nuts ("steel won't shear, little plastic pins will"); heads sit flush
    inside D64, cap joint moved down to Z104 and base joint kept at Z6 so both have 4 mm edge distance
  * eyebolt floor 2.2 -> 5.0 mm and the cap printed at 100% infill ("parachute attachment: MINIMUM 5 mm
    thick with close to 100% infill"); underside kept at Z98.8 so the nut still clears U1, eye now stands
    1.65 mm above the top face (112.7 mm overall, limit 115)
  * outer parts (shell, base, legs, feet, cap) printed in fluorescent colours, not black
"""
import math as m

REV = "D"
# ---------------- envelope ----------------
CAN_D, CAN_H = 66.0, 115.0          # competition envelope (parachute excluded)
OD, ID = 64.0, 60.0
RO, RI = OD / 2, ID / 2
BORE_FIT = 0.30                     # radial clearance for parts sliding inside the shell bore
R_IN = RI - BORE_FIT                # 29.7: OD radius of bulkheads, block, spigots

# ---------------- stations ----------------
LEGS = [30.0, 150.0, 270.0]
RODS = [90.0, 210.0, 330.0]; ROD_R = 22.5; ROD_D = 3.0; ROD_HOLE = 3.4
LEDGES = [90.0, 210.0, 300.0]       # ring supports (300 not 330: the gear sector sweeps 321..39 deg)
BASE_PINS = [90.0, 210.0, 330.0]    # base -> shell M3 countersunk screws (Rev C: filament cross-pins)
CAP_PINS = [30.0, 150.0, 270.0]     # cap -> shell M3 countersunk screws (Rev C: filament cross-pins)
RISERS = [120.0, 240.0]             # wire grooves up the outside of the internal stack
SWITCH_ANG = 180.0
PIN_ANG = 0.0                       # pinion / servo station

# ---------------- Z stack ----------------
BASE_T = 10.0; FLANGE_T = 2.0       # base: flange Z0-2 (D64), spigot Z2-10 inside the shell
SPIGOT_R = RI - 0.20                # 29.8
TUBE_Z = (FLANGE_T, 108.0)          # shell tube Z2 -> Z108
BATT = dict(x=34.0, y=50.0, z0=BASE_T, z1=BASE_T + 10.0)   # 103450 cell, long side along Y
BATT_RELIEF = 0.40                  # clearance round the cell in the shell-bore corner reliefs
LB_Z = (34.0, 36.0)                 # lower bulkhead
BLOCK_Z = (36.0, 82.0)              # bio-chamber block
UB_Z = (82.0, 85.0)                 # upper bulkhead (holds the ADXL375 board)
PCB_Z = (89.8, 91.4)                # 52 mm round main board (+0.8 mm gives 2.0 mm over ADXL375 STEMMA QT)
CAP_Z = (102.0, 108.0, 111.0)       # cap spigot bottom, flange underside (= tube top), top face
TOTAL_H = CAP_Z[2]

# ---------------- leg + hinge (station frame: station on +X; local u = radial from axis, w = up from axis) ----------------
RP, ZP = 24.0, 5.0                  # hinge axis radius and height (tangential axis)
TH_OPEN = 150.0                     # open angle (30 deg splay)
KN_R = 3.0; KN_W = 8.0              # knuckle
END_CLR = 0.30                      # running gap on the leg's outer face over the last degrees before the stop
SEAT_CLR = 0.20                     # knuckle-to-seat radial gap: the seat takes the landing load
LEG_W = 8.0; LEG_T = 3.5
X_OUT = RO - RP; X_IN = X_OUT - LEG_T          # 8.0 / 4.5
WEB_H = BASE_T - ZP - 0.30          # 4.7: web top 0.3 below the battery floor
L = 48.0                            # hinge axis to spike tips
FOOT_W = (29.0, 44.0)               # crush foot body along the leg
SPIKE_H = 4.0
TONGUE = dict(w=(29.0, 34.0), y=(-KN_W / 2, 0.0), u=1.6)   # tongue flush with the leg's print-bed face
FOOT_PIN_W = 31.5; XPIN_D = 1.75; XPIN_HOLE = 1.95; PIN_D = 1.75
SOCKET_CLR = 0.15
HOOK_R = 25.6; HOOK_Y = LEG_W       # full-width hook prints flat with the leg
STEM = (HOOK_R - RP, X_IN, 26.3, 28.3)          # u0,u1,w0,w1  -> Z31.3-33.3
TIP = (HOOK_R - RP, HOOK_R - RP + 1.0, 23.8, 26.3)  # -> Z28.8-31.3 (0.4 higher than Rev B for band clearance)
LEG_TOP_Z = ZP + L                  # 53.0
SLOT_W = 8.6; SLOT_Z1 = LEG_TOP_Z + 0.6

# lock notch + stowed detent on the knuckle (local angle CCW from +u in the u-w plane)
NOTCH_ANG = (180.0 + TH_OPEN) % 360.0     # 330: faces the finger when open
DETENT_ANG = 180.0                         # faces the finger when stowed (finger relaxed in flight)
NOTCH_CW = 1.70; NOTCH_R0 = 2.0; NOTCH_Y = (2.3, KN_W / 2)
DETENT_RAMP = 40.0                         # deg of ramp on the opening side of the detent

# hubs (separate parts, keyed to the knuckle), springs, pocket layout along the hinge axis (y)
HUB_D = 3.2; HUB_KEY = (0.6, 0.35)
HUB_DSTUB = dict(r=1.20, flat=0.85, depth=1.5)   # D-stub that keys the hub into the knuckle
CHEEK = (4.3, 6.3); BAY = (6.3, 10.3)
HUB_HOLE_R = 1.85                   # journal holes in cheek + outer wall: 0.25 radial gap (> SEAT_CLR, so the seat takes the landing)
BAY_R = 4.40
HUB_Y = (KN_W / 2, (SPIGOT_R ** 2 - (RP + HUB_D / 2) ** 2) ** 0.5 - 0.05)   # hub runs out to just inside the spigot surface
SP = dict(r_in=1.90, r_out=3.90, turns=2.5, t=0.45, b=3.0, pre=1.0, anchor=160.0)  # spiral spring (PETG)
FING = dict(y_root=-6.3, y_clamp=-4.3, tooth_y=(2.5, 3.8), t=0.7, h=2.6, tooth_h=1.30,
            u_relaxed=(-4.1, -3.4))     # finger insert (relaxed); rides the rim deflected 0.9
CRUSH_N = (120.0, 160.0)

# ---------------- latch ring + gear ----------------
R_ID, R_OD = 53.6, 56.4
RING_RI, RING_RO = R_ID / 2, R_OD / 2          # 26.8 / 28.2
PIN_ZA = 26.6                                  # pinion axis Z (servo centre)
MOD = 1.0; NPIN = 12; PA = 20.0
PITCH_Z = PIN_ZA - MOD * NPIN / 2              # 20.6
ROOT_Z = PITCH_Z - 1.25 * MOD; TIPZ = PITCH_Z + MOD
SHELF_T = 1.85; SHELF_Z = (ROOT_Z - SHELF_T, ROOT_Z)   # 17.5-19.35
BAND_Z = (PITCH_Z + 6.2, PITCH_Z + 7.4)                # 26.8-28.0
LIP_Z = (BAND_Z[1], BAND_Z[1] + 3.0)                   # 28.0-31.0
SECT_RM = 24.0; TOOTH_R = (22.7, 25.3); SHELF_R = (22.4, RING_RI)
APITCH = 360.0 / (2 * SECT_RM / MOD); NTEETH = 7
SECT_C = 11.25; SECT_A = (SECT_C - NTEETH * APITCH / 2, SECT_C + NTEETH * APITCH / 2)   # -15..37.5 locked
REL = 22.0                          # ring turns -22 deg (clockwise from above) to release
NOTCH_CH = 9.2; LEADIN = 1.0       # chord at the ring ID: 8.0 hook + 0.6 each side
BACKLASH = 0.15
PIN_FACE = (22.7, 25.3); HUB_X = (18.5, 22.7); PHUB_D = 10.0
HORN_POCKET = dict(l=9.2, w=5.2, d=1.9); HORN_SCREW = 2.2
PIN_ROT = m.degrees(SECT_RM * m.radians(REL) / (MOD * NPIN / 2))   # 88.0 deg servo turn
LEDGE = dict(r=(26.9, RI), w=6.0, z_top=BAND_Z[0], h=3.0)       # ledge top = band underside
GUIDE = dict(r=(RING_RO + 0.30, RI), z=(BAND_Z[0], BAND_Z[0] + 2.7))
HOLD = dict(r=(26.9, RING_RO), w=6.0, gap=0.30)                 # bulkhead tabs over the lips

# ---------------- slide switch (SOFNG SS-12D00-G3, LCSC C22355741) ----------------
# Body 8.8 x 3.9 x 4.2 mm, actuator G=3.0 mm (recessed to seat_r=28.8 -> tip at R31.8 inside D64), 3.5 mm rear pins
SW = dict(l=8.8, w=3.9, h=4.2, knob_l=3.0, pin_l=3.5, seat_r=28.8, act=(4.6, 2.2), z=23.0, clr=0.15)

# ---------------- servo (TowerPro MG90S on its side, shaft along +X, eBay itm/188944133546) ----------------
SERVO = dict(x0=-9.6, x1=12.9, y0=-6.1, y1=16.7, z0=PIN_ZA - 6.1, z1=PIN_ZA + 6.1,
             tab_x=(5.05, 7.55), tab_y=(-10.95, 21.35), hole_y=(-8.65, 19.05), hole_d=2.2,
             shaft_d=5.0, mass=13.4)
SCREW_PILOT = 1.6                   # servo self-tappers into the cradle posts

# ---------------- middle tier (BOM-verified sensors & heater) ----------------
VIAL = dict(d=10.8, l=40.0, cap_d=12.4, cap_l=6.0)  # 1.5/2.0 mL screw-cap vial (school biology lab stock)
VIAL_XY = [(-11.0, -4.0), (11.0, -4.0)]             # A (heated, -X) and B (control, +X)
VIAL_Z0 = BLOCK_Z[0] + 2.5
# Rigid PETG vial sleeves (no TPU needed): +0.35 mm body & +0.40 mm cap diametral slip-fit clearance
SLEEVE = dict(od=14.2, id=VIAL['d'] + 0.35, id_cap=VIAL['cap_d'] + 0.40, floor=1.0)
VBORE_R = SLEEVE['od'] / 2 + 0.25
# Short 60-deg-staggered top & bottom retention pads so the 1.5 mm PETG sleeve flexes as a 3-lobe ring (~20-30 N thumb fit, zero rattle):
# 3 inner pads (0.075 mm radial bite on D10.8 vial) offset 60 deg from 3 outer pads (0.065 mm radial bite in D14.7 bore), at 2 Z bands clear of all windows
SLEEVE_RIB = dict(n=3, r=0.5, inner=0.25, outer=0.315, pad_l=1.8, z_bands=(2.5, 27.0))
TSL = dict(x=19.0, y=1.2, pocket_y=2.2, z=16.0, win_d=3.0)   # AliExpress TSL2591 module (19.0 x 16.0 x 1.0 mm)
TSL_Z = VIAL_Z0 + 14.0                               # sensor centre height (liquid centre)
HEATER = dict(d=4.5, l=11.5, bore=5.0)               # Yageo MFR2WSJT-73-15R 15R 2W axial (LCSC C176558: D4.5 x L11.5)
NTC_HOLE = 2.2
ADXL = dict(x=25.6, y=17.7, t=1.6, comp=3.0, clr=0.30, xy=(0.0, -2.0))  # Adafruit ADXL375 #5374 (25.6x17.7 + 3.0mm STEMMA QT)
RISER = dict(r=(26.5, R_IN), w=4.0)

# ---------------- top tier (BOM-verified PCB parts, antenna, eyebolt) ----------------
PCB_R = 26.0; PCB_ROT = 180.0       # board turned 180 deg from KiCad so H1-H3 sit on the 90/210/330 rods
SPACER_D = 6.0
# M3 A2 Stainless Lifting Eye Bolt (eBay itm/323003622859): Ø15.6 pocket. Rev D: 5.0 mm floor (Z98.8-103.8, 100% infill),
# collar straight on the floor (no washers on top), washer + nyloc underneath, shank cut to 10.5 mm below the collar
# so the tip (Z93.3) clears U1 (RP2040 top Z92.3). The eye stands 1.65 mm above the Z111 top face.
EYE = dict(pocket_d=15.6, pocket_floor=CAP_Z[2] - 10.0 + 2.8, boss_r=9.5, floor_t=5.0, shank_l=10.5, washer_t=0.5)
NYLOC = dict(af=5.5, h=4.0)
ANT = dict(d=5.0, l=21.0, y=-17.5, z=CAP_Z[0] + 2.65)  # BAT Wireless BW433SNX21-5W2 (LCSC C496554: D5.0 x L21.0 mm)
C22_H = 7.0                         # Chengx KS107M016D07RR0VH2FP0 100uF 16V (LCSC C43803: D5.0 x L7.0 mm)

# ---------------- joints (Rev D: steel screws through the sides, per Launch Access) ----------------
# ISO 10642 / DIN 7991 M3 x 8 countersunk screws (length includes the head) into ISO 4032 M3 nuts held in printed traps.
# The head's top face sits at R31.75 so its rim (r 3.0) stays inside the R32 shell surface; 90 deg countersink.
CSK = dict(d=3.0, hole=3.4, dk=6.0, sink_d=6.4, top_r=31.75, l=8.0)
HEXNUT = dict(af=5.5, t=2.4)
NUT_R = (CSK['top_r'] - CSK['l'] + 0.8, CSK['top_r'] - CSK['l'] + 0.8 + HEXNUT['t'])   # 24.55-26.95: screw 0.8 past the nut
NUT_POCKET = dict(af=HEXNUT['af'] + 0.15, r=(NUT_R[0] - 0.30, NUT_R[1]))             # 0.3 mm room to start the thread
BASE_PIN_Z = 6.0                    # base screw axis: 4 mm above the shell's bottom edge (Z2)
CAP_PIN_Z = 104.0                   # cap screw axis: 4 mm below the shell's top edge (Z108); Rev C pin was Z105
CAP_BOSS = dict(r0=23.0, hw=4.5, z0=CAP_PIN_Z - 3.6)   # screw bosses under the cap ring hold the nut traps
XPIN_HOLE_SHELL = 2.0               # (Rev C filament cross-pins, kept for reference)
XPIN_DEPTH = 6.0
BALLAST = dict(r=15.0, lobe_r=6.0, lobe_c=16.0, lobes=[90.0, 210.0, 330.0], z1=BASE_T - 1.2, packing=0.60)

# ---------------- print colours (Launch Access: "don't make the CanSat black or green") ----------------
COLOUR_OUT = "fluorescent orange (or pink / yellow)"
COLOUR_FEET = "fluorescent yellow (or any bright colour)"

# ---------------- materials (BOM: School PETG + TPU 95A) ----------------
MAT_MAIN = "PETG"
RHO = dict(PETG=1.27, PCTG=1.23, TPU=1.21, steel=7.85)   # g/cm3
E_PCTG = 1950.0; YIELD_PCTG = 45.0                       # PETG flexural modulus / yield MPa (kept alias for geo2d/audit)
