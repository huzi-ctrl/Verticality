# Verticality CanSat, Rev E

**About a 65 % chance of meeting all five of the team's goals in one flight, and about 90 % for the main mission.** That is for a can that has passed the tests in the report. So far everything has been tested on the computer and nothing for real.

![Rev E coming down on its legs](report/img/hero.webp)

**The full report is [`report/index.html`](report/index.html).** Download the folder and open that file in a browser. It has the chance of each thing going right, every test and simulation, the PLA tests, the build steps with pictures, a priced shopping list and a 3D model you can take apart. This page is the short version.

## Do these first

1. **Print files 1 to 5 in black PLA** (8 h 40 min, 91 g).
2. **Order what is missing,** about £55: vials, orange PCTG, nuts, washers and screws, parachute lines, and a Pico and antenna for the ground station. Links and prices are in the report.
3. **Measure the bought parts before printing the core and lid:** vials, light sensor boards, pressure board, servo, thermistors.
4. **Look at the servo when it arrives.** It has to be an MG90S that turns 180°, about 23 x 12 mm. The listing it was ordered from sells bigger ones too.
5. **Try one vial and one light sensor in a dark box.** Whether the algae flash is the biggest open question.
6. **Ask the launch provider in writing** which end leaves the rocket first, and whether live algae, a LiPo battery and opening legs are allowed.
7. **Find out which hot end the printer has.** PCTG prints at 250 to 275 °C, and a hot end with a PTFE liner should stay under about 240 °C.

## What it is

![Every part of the can](report/img/exploded_wide.webp)

| | |
|---|---|
| Size | 64.0 x 112.9 mm with the crumple cup, 100.0 mm without |
| Weight | about 285 g, or 325 g with the parachute and 19 g of steel nuts |
| Printed pieces | 32, none needs support |
| Changing the battery | hatch underneath, 2 screws, legs stay folded |
| Changing the vials | base off, 3 nuts |
| Parachute | cord looped round a steel bar under a 10 mm lid |
| Hard ground | a crumple cup under the base folds first |

One ring holds all three legs. Each leg has a hook that catches behind it, and the ring has three gaps. A peg on the servo arm stands in a slot in the ring, so when the arm swings, the gaps reach all three hooks at once and the legs' own springs push them out. It is all or nothing: if the servo or the ring jams, no leg opens.

![Locked](report/img/latch_shut.webp) ![Turned, legs free](report/img/latch_free.webp)

## Print files

They are in `stl`. Open one at a time and don't turn anything.

| File | What is in it | Final colour | PLA test | Final build |
|---|---|---|---|---|
| `1_small_leg_parts` | 5 legs, 9 springs, 5 lock fingers, 8 hubs (two spare legs) | bright | 1 h 2 min, 10 g | 1 h 19 min, 11 g |
| `2_base_ring_hatch` | base, latch ring, battery hatch | bright | 2 h 11 min, 21 g | 3 h 3 min, 27 g |
| `3_shell` | shell | bright | 3 h 28 min, 40 g | 4 h 16 min, 40 g |
| `4_fit_test` | a slice of the core for trying parts in, 4 servo arms with different shaft holes | black | 1 h 24 min, 15 g | 2 h 2 min, 19 g |
| `5_crumple_cup` | crumple cup | bright | 33 min, 5 g | 40 min, 5 g |
| `later_core` | core, once the bought parts are measured | black | 4 h 53 min, 52 g | 5 h 50 min, 52 g |
| `later_lid` | lid, same | bright | 1 h 56 min, 22 g | 3 h 49 min, 42 g |
| `later_black_small_parts` | 2 vial cups, 3 spacers, 3 packers, same | black | 16 min, 2 g | 19 min, 2 g |
| **All** | | | **15 h 43 min, 167 g** | **21 h 18 min, 198 g** |

**Cura, PLA tests:** layer 0.2 mm, first layer 0.3 mm, 4 walls, 20 % infill, supports off, adhesion on skirt. Never a brim, because it welds the spring coils together.

**Cura, final build:** the same, but 40 mm/s and 100 % infill for everything except the core. **The core stays at 20 %:** the air in it keeps vial A's heat in. PCTG at 250 to 275 °C, PETG at 240 to 245 °C, bed at 80 °C. Dry both reels first.

The thin round pads and the walls under some edges belong there. Peel and snap them off after printing.

**Plastic for the final build:** PCTG in orange, yellow or pink for the lid, shell, base, ring, hatch, cup, legs, springs, hubs and lock fingers (about 125 g, or 215 g with spares). PETG in solid black for the core, vial cups, spacers, packer and servo arm (about 75 g). If the hot end can't go above 240 °C, print everything in PETG. No TPU, no silk, and nothing filled with carbon, glow or metal.

## Putting it together

Pictures of each step are in the report, and the wiring is in [WIRING.md](WIRING.md).

1. **Rods.** Cut three 99 mm rods and one 35 mm bar. Glue a nyloc nut on each long rod with its lower face 11.4 mm from the end. Push the rods up through the core.
2. **Ring.** Stand the shell with its slots down and lower the ring in, fork down. It lies flat only when its gaps line up with the leg slots.
3. **Core.** Light sensors, thermistors, and the heater wrapped in foil that also lines the hole for vial A. Foil round vial B too, and **a hole of 7 x 13 mm in both where the light sensors look in.** Servo in upside down, two screws. Servo to 90°, arm on from below, pointing straight out.
4. **Main board.** Spacers on the rods, solder the wires, lower the board. Switch it on once and check every sensor.
5. **Lid.** Cord down one hole, round the bar, up the other. Press the bar into its clips. Switch and antenna in.
6. **Into the shell.** Servo to RELEASE. Lower the core so that the peg lands in the ring's fork. Lid, three washers, three nyloc nuts, snug plus a quarter turn.
7. **Legs.** Base upside down, seen from outside: lock finger in from the flat side, leg in fully open until it clicks, a spring in each side pocket tab first, the hub with the − slot on the left and the + slot on the right. Push each hub until 2 mm sticks out, twist it a sixth of a turn the way the leg folds, push it flush.
8. **Vials and base.** Vials up into the core with their caps at the top, black cups on their lower ends. Hold the legs nearly shut and push the base on over the rods. Three washers, three nuts. Fold the legs, lock them with the servo.
9. **Battery.** In through the hatch. Hatch on, crumple cup on, two countersunk screws.

To fold a leg again, push a straightened paperclip down the small slot beside the lock finger, lean it outwards and fold.

**Servo.** LOCK is 40° one way from the 90° position and RELEASE is 60° the other way. Which way the servo counts has to be measured: `firmware/servo_cal.py` explains how at the top of the file. The legs come free 75° into the 100° turn, so 25° are spare.

**Never force the battery.** It is a soft pack, and squeezing it can start a fire. The board has no protection against a battery that is the wrong way round, so check with a multimeter that red is + before the first plug-in.

## What the simulations say

| Question | Answer |
|---|---|
| Does it fit together? | Yes. No parts overlap, every step has a clear path, tools reach every nut. |
| Does it print? | Without supports. Longest bridge 8.6 mm. |
| Is it strong enough? | On grass no part gets past 62 % of its strength in 9 landings of 10. Tarmac, or no parachute over hard ground, breaks the base or the shell. |
| Does it stay up? | On grass at 11.5 m/s 85 of 100, in still air. With 1 m/s of drift 66, with 2 m/s 29, with 4 m/s none. On a typical March day that makes 11 of 100. None of the five goals needs it. |
| What breaks first? | Legs, then the crumple cup, then the body. |
| Crumple cup on or off? | Off on a wet, soft field: it stays up more often. On for dry or hard ground, where the base breaks without it. On normal grass keep it on until drop tests in the final plastic show that the base survives without it. |
| Do the legs open? | 1 failure in 200,000 tries. Jams from dirt or plastic strings aren't in that number. |
| How fast does it fall? | 10.6 to 13.0 m/s. The parachute's drag was never measured. |
| Does the heater hold 22 °C? | Down to about 4 °C outside on a fresh battery, 6 °C on a half-empty one. Always two 15 Ω resistors in a row, never one. |
| Battery | 4.1 h at −5 °C even if it holds half of what its label says |
| Radio | 45 dB spare at 1 km in the air with the whip antenna. Lying in grass at 400 m: 6 dB for normal packets, 16 dB for the beacon |
| Can the sensors see the algae? | They should: 3 to 675 counts for 100 cells, and 10 are enough. Whether the cells flash at all needs a bench test. |
| Does the flight code work? | All 27 test flights go right on a PC, and all but the longest on an emulated board with the real MicroPython. It hasn't run on the real board yet. |
| Will you find it again? | It sends a slow beacon after landing. From the launch point you should hear it in 99.5 of 100 landings with the whip antenna. The report says how to search. |

## What could still stop the build

- **Bought parts never measured.** Their sizes come from drawings and shop photos. A light sensor board with a big plug socket on it won't fit.
- **Nothing on order has been marked as arrived,** and the board has to work by 15 January.
- **Only one servo, accelerometer, pressure board and antenna lead.**
- **The algae** may be asleep, worn out or dead on the day. Bench test in January.
- **The servo runs below its rated voltage** (3.5 to 4.2 V instead of 4.8 to 6 V). Test it at 3.5 V and cold.
- **The 2026-27 rules** only go to registered teams. The new guide says 3 to 6 people in a team.
- **Sun on the shell** warms the control vial until both vials are the same. Keep the can in the shade.
- **Test T5** asks for a knock 50 % lower with the legs out. On grass that isn't possible, so its pass mark has to change.

The report has the full list, everything that was assumed, and how far to trust each number.

## Testing the flight code

```
cd src
python flight_sim.py                 # the flight code in firmware/ on pretend sensors
node emulator/fly.mjs                # the same on an emulated board with the real MicroPython, see emulator/board.mjs
node emulator/find.mjs               # does firmware/ground_station.py find the can in the grass? On a second emulated board
```

To change a part, open its STEP file in any CAD program. The scripts that draw the CAD and run the other simulations aren't in this repo.
