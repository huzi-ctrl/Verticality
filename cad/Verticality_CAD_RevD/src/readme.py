"""Write README.md into the delivery folder from the audit results (called by package.py)."""
import os, json


def write_readme(pkg, R):
    M = R['mass']; E = R['envelope']; me = R['mech']; fi = R['finger']
    sw = R['sweep']
    run = sw.get('running_clearance_L1', [])
    run_min = min(r[1] for r in run if r[0] <= 145.0) if run else float('nan')
    mat = me.get('material', 'PETG')
    mod_gpa = me.get('modulus_MPa', 1950.0) / 1000.0
    J = R.get('joints', {})
    txt = f"""# Team Verticality CanSat - build CAD, Rev D (Rev C + UK CanSat 2026-27 launch rules)

Every 3D-printed part of the CanSat as STEP (for SolidWorks / Fusion / Onshape) and print-ready STL,
plus both assembly states, the parametric source and the build audit. Rev D replaces Rev C: print only from this package.

## What changed from Rev C (Launch Access webinar notes, 2026-27)
- **Steel screws instead of plastic pins.** The six 1.75 mm filament cross-pins that held the cap and base to the shell
  are now M3 x 8 countersunk steel screws into captive M3 nuts ("steel won't shear, little plastic pins will").
  Heads sit flush inside D64. Cap joint moved from Z105 to Z104 so both joints have 4 mm of shell beyond the hole.
  At a 90 g opening shock each cap screw carries about {J.get('per_cap_screw_N', 0):.0f} N; the old pins sheared at about
  {J.get('revc_pin_shear_capacity_N', 0):.0f} N ({J.get('revc_pin_margin', 0)}x margin), the screws move the weak point to the
  shell tearing out, about {J.get('tearout_capacity_cap_N', [0, 0])[0]:.0f}-{J.get('tearout_capacity_cap_N', [0, 0])[1]:.0f} N ({J.get('revd_margin', [0, 0])[0]}-{J.get('revd_margin', [0, 0])[1]}x).
- **5 mm parachute floor, solid cap.** The eyebolt floor is 5.0 mm (was 2.2) and `VT-16` prints at 100% infill
  ("parachute attachment: MINIMUM 5 mm thick with close to 100% infill"). The underside stays at Z98.8 so nothing
  moves closer to the board; the eye now stands 1.65 mm above the top face (112.7 mm overall, limit 115).
- **Bright colours.** Shell, base, legs, feet and cap in fluorescent orange / pink / yellow, never black or green.
  Only the light-tight inside parts (`VT-11`, `VT-12A/B`, `VT-13`) stay black.

Units mm. Datum Z0 = underside of the base. Angles CCW from +X seen from above.
Legs at 30/150/270 deg, tie-rods at 90/210/330 deg (r 22.5), pinion at 0 deg.
The main board sits turned 180 deg from its KiCad frame so H1-H3 land on the rods.

## Folders
- `step/`      one STEP per printed part, in its assembly position (import them all = the assembly)
- `stl/`       the same parts, already turned to their print orientation and sitting on the bed
               (note separate `VT-12A` heated Chamber A sleeve and `VT-12B` unheated Chamber B sleeve)
- `assembly/`  `..._flight.step` (legs stowed, ring locked) and `..._deployed.step` (legs at 150 deg, ring released 22 deg)
- `parts_list.csv` has a Colour column: fluorescent for everything on the outside
- `src/`       CadQuery source. `params.py` holds every dimension.
               `python assembly.py` rebuilds every part and assembly, `python audit.py` re-runs every check,
               `python render.py set` and `python render.py parts` redraw the images, `python package.py` remakes this folder.
               Needs: `pip install cadquery shapely trimesh manifold3d pillow`.
               Delete `out/cache/*.brep` (or set REBUILD=1) after changing params.py.
- `renders/`   outside view (`ext_flight_0`), screw-joint and eyebolt-floor sections (`joints_sheet`), assembly
               (shell and cap hidden), section, exploded and parts-sheet images
- `audit/`     `audit.json` (every check result) and the full log
- `parts_list.csv`, `hardware_list.csv`

## Headline numbers (100% {mat} build — zero TPU or PCTG required; PLA optional on VT-09/14/15)
- Envelope with legs stowed: D{E['diameter']:.1f} x {E['height']:.1f} mm to the top of the eyebolt (can limit 66 x 115). Nothing proud of the shell
  (3.0 mm SS-12D00-G3 switch knob recessed to R31.8 mm, countersunk screw heads at R31.75).
- Interference: none in either state, except the planned press fits: the lock-finger roots (0.03 mm3 each) and the 60-deg-staggered vial-sleeve retention pads.
- Parachute load path at 90 g: {J.get('eyebolt_N', 0):.0f} N on the eyebolt (tug-test: hang {J.get('tug_test_kg', 0):.0f} kg from the base), {J.get('per_cap_screw_N', 0):.0f} N per cap screw,
  {J.get('per_base_screw_N', 0):.0f} N per base screw, {J.get('shell_bearing_MPa', 0)} MPa bearing on the 2 mm shell. Capacities are estimates (printed PETG
  shear taken as {J.get('tau_assumed_MPa', [15, 25])[0]:.0f}-{J.get('tau_assumed_MPa', [15, 25])[1]:.0f} MPa) - the tug-test is the real check.
- Legs swing 0-150 deg clear; running gap {run_min:.2f} mm to the base up to 145 deg, then the stop face closes evenly to 150 deg.
- Mass: {M['can_mass_g']:.1f} g can + {M['parachute_g']:.0f} g parachute = {M['total_with_parachute_g']:.1f} g (window 300-350), with {M['ballast_used_g']:.0f} g steel ballast.
  Weigh your printed parts and the 103450 LiPo cell before potting ballast so total mass stays comfortably above 300 g.
- Centre of mass {M['com_z']} mm above the base. Tips at {M['tip_on_base']} deg on the base, {M['tip_on_legs']} deg on the legs ({M['tip_on_legs_crushed']} deg once the feet crush).
- Feet on a D{M['foot_circle_d']:.0f} circle, {M['ground_clearance']} mm below the base.
- Springs ({mat}): {me['spring_torque_leg_open']} N.mm per leg at open, {me['spring_torque_leg_stowed']} stowed, {me['spring_stress_stowed']} MPa peak ({mat} ~{me['spring_stress_limit']:.0f} MPa).
  Store the CanSat with legs DEPLOYED prior to launch day so {mat} springs do not creep under stowed preload.
- Lock finger: {fi['max_deflection']} mm deflection, {fi['strain_pct']}% strain, {fi['friction_torque_Nmm']} N.mm drag on the knuckle.
- Servo needs about {me['servo_torque_needed_Nmm']} N.mm at the pinion; an MG90S gives ~130.
  **CRITICAL FIRMWARE SETTING**: LOCK -> RELEASE is exactly **88.0 deg (+/- 5.0 deg)** of MG90S shaft rotation (22.0 deg latch-ring turn at 4:1 gear ratio). Do NOT command 120 deg or the latch ring will overshoot the 9.2 mm notches and re-trap the legs!
  Seat the servo horn at **90 deg** mid-stroke (`c.go(90)` in `firmware/servo_cal.py`) with the latch ring halfway between LOCK and RELEASE (or at 134 deg for CW / 46 deg for reversed servos at RELEASE) so the 88 deg stroke (`46 <-> 134 deg` nominal) sits centred in `[0, 180]` with `+/-46 deg` margin for any 1-tooth (`30 deg`) pinion mesh offset, then calibrate `SERVO_RELEASE_DEG` and `SERVO_DIR` on the bench (assembly step 9).

## Critical BOM & PCB fit notes
- **Vial sleeves (`VT-12A` vs `VT-12B`, rigid black PETG)**: Sized with `+0.35 mm` body (`11.15 mm` ID) and `+0.40 mm` cap (`12.80 mm` ID) slip-fit clearances so rigid black PETG works without TPU. Short `1.8 mm` 45-deg-tapered retention pads at top and bottom bands (clear of all mid-height windows) are **staggered 60 deg** between the 3 inner pads (`0.075 mm` radial bite on a `D10.8` vial) and 3 outer pads (`0.065 mm` radial bite in the `D14.7` bore), letting the `1.5 mm` PETG ring flex elastically (`~20-30 N` smooth thumb press in and out, zero rattle, no pre-launch shear shock when loading *Pyrocystis* vials). `VT-12A` has the 300 deg NTC slot and -X heater window for Chamber A; `VT-12B` has the 240 deg NTC slot and NO heater cutout so Chamber B stays thermally isolated and light-tight. Do not swap them.
- **`GY-BMP280-3.3` (`U6`) orientation**: Solder `GY-BMP280-3.3` **component-side DOWN (inverted)** onto `U6` so its asymmetric 10.2 mm body overhangs **inward** toward the board centre (if mounted component-side up, it overhangs outward past R30 and hits the shell bore).
- **M3 Lifting Eyebolt (`eBay 323003622859`)**: The top-cap Ø15.6 mm pocket floor is now 5.0 mm thick (Z98.8-103.8, 100% infill). The collar sits straight on the floor (no washers on top); an M3 washer and the nyloc go underneath. Cut the shank to `10.5 mm` below the collar so it ends at Z93.3, `1.0 mm` over `U1` (`RP2040` at Z92.3 mm) with one thread through the nyloc. If your shank is shorter than 10.5 mm, use a plain M3 nut (2.4 mm) plus thread-locker instead of the nyloc. Never 3D-print a loop for the parachute: it hangs on this steel eye only.
- **Shell screws (Rev D)**: M3 x 8 countersunk (ISO 10642 / DIN 7991), length including the head. Base nuts drop into slots from the top face of `VT-02` (flats against the slot walls). Cap nuts push into hex traps from the inside of `VT-16` - pull each one home with a spare M3 screw from outside before the cap goes into the shell, and a dab of glue keeps it there if your trap prints loose. Tighten snug only: the heads seat in 2 mm PETG.
- **Block infill & CoM tuning (`VT-11`)**: `18%` gyroid infill puts total mass at `{M['total_with_parachute_g']:.1f} g` (`CoM = {M['com_z']} mm`) with the ballast pocket full; if your prints weigh in heavy, printing `VT-11` at `10%` gyroid saves `~8.5 g` and lowers `CoM` by `~0.5 mm`. Heavier is fine up to 350 g and helps reach the 10 m/s minimum descent rate.
- **`Adafruit ADXL375` (`U4`, #5374)**: Pocket is sized for `25.6 x 17.7 mm` with `3.0 mm` tall STEMMA QT connectors (`2.0 mm` below main PCB with `4.8 mm` lower spacers). Keep `J5` (`RUN`) solder joints flush on the bottom of the main PCB.
- **Landing load**: The lock finger holds an open leg in position (~50 N.mm); it is not a structural lock. With feet outboard of the hinges, the legs stand as a tripod while ground friction >= 0.39 (tan 21 deg). Spiked feet bite into soil/turf; drop-test on grass and hard ground before flight.

## Measure before you print
- MG90S body and tab holes (`22.8 x 12.2 mm`, hole centres `27.7 mm`, pinion at R24 Z26.6)
- 103450 cell including its protection board (must fit 34.8 x 50.8; 0.3 mm to the 270 deg leg, 0.77 mm to the gear sector)
- Vials (`D10.8 x 40`, cap `D12.4`, 1.5/2.0 mL screw-cap lab vials; the staggered pads assume D10.8 - if yours are under 10.65 mm, wrap one turn of black tape) - AliExpress TSL2591 (`19.0 x 16.0 x 1.0 mm`) - Adafruit ADXL375 (`25.6 x 17.7 mm`)
- Your {mat} filament's modulus and yield (spring numbers assume {mod_gpa:.2f} GPa / {me['spring_stress_limit']:.0f} MPa)

## Assembly order
1. Weigh all printed parts and bought electronics first; pot about {M['ballast_used_g']:.0f} g of scrap steel (or M8 washers / steel shot) in epoxy, flush, in the pocket under the base so total flight mass with parachute is 320-345 g. Let it cure.
   Drop an M3 nut into each of the 3 slots in the top face of the base (flats against the slot walls).
2. Push a crush foot onto each leg tongue; fit a 1.75 mm filament cross-pin and trim it flush both sides.
3. At each leg station drop a spiral spring into each bay from below (outer tab into its groove, every spring
   the same face up). Push a lock finger down into its slot from the top of the base.
4. Hold the finger tooth back with a pick down the tooth slot, put the leg into its pocket at the open stop,
   and let the tooth drop into the knuckle notch.
5. Wind each spring's inner hook about 57 deg and slide a hub-axle in from the side until its D-stub seats in
   the knuckle (plain hub on the +y side, mirror hub on the -y side). The leg should now spring open.
6. Clip the `SS-12D00-G3` slide switch (`C22355741`) into the shell holder at 180 deg. Drop the latch ring into the shell from the top onto its 3 ledges, turned to RELEASE.
7. Build the stack on the 3 M3 rods (`80.8 mm`): nyloc nuts, lower bulkhead with the MG90S servo (2 screws; command `c.go(134)` via `firmware/servo_cal.py` - or `c.go(46)` if your MG90S turns CCW on increasing angle - before pressing the pinion + horn stub on, so the `88 deg` stroke sits centred around `90 deg` mid-travel), the bio-chamber block (press `VT-12A` sleeve into Chamber A `-X` with `15R 2W` heater + thermal paste and `VT-12B` sleeve into Chamber B `+X`, both `TSL2591` boards and `10k` NTCs; slide the `D10.8` vials gently past the staggered compliant pads until they bottom), upper bulkhead with the `Adafruit ADXL375`, 4.8 spacers, main board (with `GY-BMP280-3.3` mounted component-side DOWN overhanging inward, and `Ra-02` U.FL pigtail routed to the `21 mm` helical antenna), 10.6 spacers, cap (M3 nuts pulled into its 3 traps; eyebolt collar on the floor, washer + nyloc under it), and nyloc nuts in the cap. Seal wire channels with black RTV silicone / putty.
8. Lower the stack into the shell from the top with the latch ring at RELEASE; fix the cap with 3 M3 x 8 countersunk screws (snug, heads flush).
   Check the gear mesh by hand: about 0.15 mm backlash.
   Tight mesh, or the ring binds under the hold tabs = the stack is long and the pinion sits too deep:
   sand the 10.6 spacers. Loose mesh = the pinion sits too high: shim under the cap's rod bosses.
9. Calibrate the servo (base still out, cell plugged in on its lead): load `firmware/servo_cal.py` on the Pico,
   stop main.py with Ctrl-C and run `c.go(134)` (or `c.go(46)` if `SERVO_DIR = -1`), then step a few degrees at a time
   until the three ring notches sit centred on the leg slots - that angle is RELEASE. `c.check(<angle>)` shows LOCK and back:
   seen from below, the ring must turn anticlockwise going to RELEASE (else pass `direction=-1`). Put `SERVO_RELEASE_DEG` and `SERVO_DIR` in `main.py`.
10. Plug the cell into the J1 extension and sit it on the base. With the servo at RELEASE, fold each leg
   (pick the finger tooth out of the notch first), hold them shut and push the base up into the shell so
   the hooks pass through the ring notches. Fit the 3 base screws (M3 x 8 countersunk). Drive the servo to LOCK (`lock_landing_legs()`).
11. Check: nothing proud of D64 (it must drop through a 70 mm hole in card), legs locked, the release works on the bench three times.
12. Tug-test (Launch Access): on a spare printed shell, cap and base, hang the can by the eyebolt and load the base in steps up to
    {J.get('tug_test_kg', 0):.0f} kg (the 90 g opening shock). Watch the screw holes and the cap floor; anything that cracks gets thicker before flight.
"""
    open(os.path.join(pkg, 'README.md'), 'w', encoding='utf-8').write(txt)
    return len(txt)
