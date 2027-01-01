# Verticality CanSat

A 64 mm CanSat that lands on three spring-out legs and carries two small vials of glowing algae. Team Verticality, Lancaster University School of Mathematics, UK CanSat Competition 2026-27.

![Rev E coming down on its legs](RevE/docs/report/img/hero.webp)

On the way down it sends air pressure and temperature to the ground every second. That is the main mission. The second one is the algae: *Pyrocystis* flashes blue when it is shaken. One vial is kept at 22 °C and the other stays cold, and the can records every flash together with the knock that caused it. Just below 150 m a servo turns one ring, and three legs swing out.

**Where it stands, 1 January 2027.** The design is finished and has only been tested on a computer. Nothing is soldered or put together yet. For a can that has passed the tests in the test guide, the calculated chance is about 89 % for the main mission, 90 % for at least four of the team's five goals and 74 % for all five in one flight.

## Where to find what

Everything is in the folder [`RevE`](RevE).

| You want | Open |
|---|---|
| **To get going:** the whole way in twelve steps, with links to the right page of everything below | **[Basic guide](RevE/docs/Basic_guide.pdf)** (6 pages) |
| To build it: print, solder, wire, antennas, put together | [Build guide](RevE/docs/Build_guide.pdf) (PDF, 50 pages) |
| To test it: from the first solder joint to launch day, with tables to fill in | [Test guide](RevE/docs/Test_guide.pdf) (41 pages) |
| The odds, the simulations, the parts list, the risks | [Test report](RevE/docs/Rev_E_test_report.pdf) (46 pages). `RevE/docs/report/index.html` is the same with a 3D model: download the folder and open it in a browser. |
| One number: a size, a pin, a setting, a rule | [Technical specification](RevE/docs/Rev_E_technical_specification.pdf) (24 pages) |
| A drawing with sizes | [13 drawings](RevE/docs/Rev_E_drawings.pdf) |
| Every wire, with colour and length | [Wiring](RevE/docs/Wiring.md) |
| What was checked on the circuit board | [Board audit](RevE/docs/Board_audit.pdf) |
| Something to print | [`RevE/stl`](RevE/stl) |
| To change a part in your own CAD program | [`RevE/step`](RevE/step), the whole can and every part on its own |
| The circuit board | [`RevE/board`](RevE/board), or [look at it in the browser](https://kicanvas.org/?github=https%3A%2F%2Fgithub.com%2Fhuzi-ctrl%2FVerticality%2Fblob%2Fmain%2FRevE%2Fboard%2FCanSat.kicad_pcb) |
| The flight code, the bench tests and the simulated flights | [`RevE/firmware`](RevE/firmware) |
| The review that was handed in, and how the board was designed | [Preliminary design review](RevE/docs/Preliminary_design_review.pdf), [Board design guide](RevE/docs/Board_design_guide.pdf). Both are older than Rev E. Where they differ, the specification counts. |

`BOM.csv` (what is soldered on the board) and `JOURNAL.md` (the build diary) stay at the top because Hack Club's site writes them there.

## Do these first

1. **Print everything once in black PLA** (15 h 8 min, 158 g), and the stand-ins for the metal parts (3 h 30 min, 36 g). Then the legs can be tested before the rods are here.
2. **Solder stages 1 to 5** of the main board. Everything for them is here.
3. **Ask at school for M3 nuts, washers and screws.** Then only the vials and the nylon line are left to buy, £6.70 together. Without the school it is £14.30 for everything: see [Parts](#parts).
4. **Try out one swivel** with a bucket of water. The parachute hangs on one, and it has to hold 30 kg.
5. **Measure the bought parts:** vials, light sensor boards, pressure board, servo, thermistors. Their sizes come from drawings and shop photos, and the core and lid are made to fit them.
6. **Try one vial and one light sensor in a dark box.** Whether the algae flash is the biggest open question.
7. **Ask the launch provider in writing** which end leaves the rocket first, and whether live algae, a LiPo battery and opening legs are allowed.
8. **Find out which hot end the printer has.** PCTG prints at 250 to 275 °C, and a hot end with a PTFE liner should stay under about 240 °C.

**The board has no protection against a battery that is the wrong way round.** Check with a multimeter that red is + before the first plug-in, and never force the battery into the can.

## The can

![Every part of the can](RevE/docs/report/img/exploded_wide.webp)

| | |
|---|---|
| Size | 64.0 × 112.9 mm, or 100.0 mm without the crumple cup |
| Weight | about 316 g ready to fly, with 52 leftover nuts in its side pockets |
| Printed parts | 32 pieces, none needs support |
| Falls at | 10.6 to 13.0 m/s, to be measured |
| Runs for | at least 4 h, even at −5 °C with half a battery |
| Radio | LoRa, 433.175 MHz, 10 mW, a packet every 0.8 s in flight |
| On grass | stands up in 86 of 100 landings in still air. Wind pushes it over: on a typical March day it stands in 11 of 100. No goal depends on it. |
| On tarmac | the worst case. The base breaks and usually the shell too, but the data should survive. |

## Print files

Open one at a time and don't turn anything. Settings and clean-up are in the build guide.

| File | What is in it | PLA test | Final build |
|---|---|---|---|
| `1_small_leg_parts` | 5 legs, 9 springs, 5 lock fingers, 8 hubs. Two spare legs | 1 h 2 min, 10 g | PCTG, 1 h 18 min, 11 g |
| `2_base_ring_hatch` | base, latch ring, battery hatch | 2 h 10 min, 21 g | PCTG, 3 h 2 min, 27 g |
| `3_shell` | shell | 3 h 29 min, 40 g | PCTG, 4 h 17 min, 40 g |
| `4_fit_test` | A slice of the core for trying parts in, and 4 servo arms with different shaft holes | 1 h 23 min, 15 g | black PETG, 2 h, 19 g |
| `5_crumple_cup` | crumple cup | 35 min, 4 g | PCTG, 42 min, 4 g |
| `later_core` | core. The final one waits for the measurements | 4 h 17 min, 43 g | black PETG, 5 h 9 min, 43 g |
| `later_lid` | lid. Try switch and antenna in the PLA one first | 1 h 56 min, 22 g | PCTG, 3 h 49 min, 42 g |
| `later_black_small_parts` | 2 vial cups, 3 spacers, 3 packers. The final cups wait for the vials | 16 min, 2 g | black PETG, 19 min, 2 g |

**Three things that go wrong:** a brim welds the spring coils together, so skirt only. The core gets 3 walls and 10 % infill, everything else 100 % in the final build. Outside only bright colours, never black or green.

[`RevE/stl/for_testing_only`](RevE/stl/for_testing_only) has plastic copies of the rods, nuts, screws, light sensors and vials, and a hand servo that works the legs without electronics. **For tests by hand only: never drop the can with them inside, hang a weight on it or fly it.**

## Parts

The can costs about £147. The rules allow £400. £132 is spent, and this is still to buy:

| Part | Which | Shop | Price |
|---|---|---|---|
| Vials | 2 ml screw-cap tubes with an O-ring, clear, ten of them. The cap may be 12.9 mm wide at most. | [eBay](https://www.ebay.co.uk/itm/172501784359) | £3.23 |
| Lock nuts | M3 nyloc, steel. 9 needed. | [CPC](https://cpc.farnell.com/unbranded/nylocm3/nylon-locking-nut-m3-100pk/dp/FNNYLOCM3) | £2.57 |
| Washers | M3, 7 mm across, 0.5 mm thick. 6 needed. | [CPC](https://cpc.farnell.com/unbranded/m3-stainless-form-a/m3-stainless-form-a-washers/dp/FN00784) | £1.87 |
| Plain nuts | M3. 2 needed, and 52 of the rest bring the can to its weight. | [CPC](https://cpc.farnell.com/unbranded/nutm3/nut-full-m3/dp/FNNUTM3) | £1.76 |
| Screws | M3 × 10, countersunk. 2 needed. | [CPC](https://cpc.farnell.com/multicomp-pro/mp006521/screw-flat-csk-head-pozidriv-m3/dp/FN05307) | £1.40 |
| Parachute lines | 10 m of braided nylon, 1 mm, for the 8 lines | [eBay](https://www.ebay.co.uk/itm/154103560941) | £3.47 |
| **Together** | | | **£14.30** |

The ground station is the second main board with the second radio. It needs a second antenna lead ([eBay](https://www.ebay.co.uk/itm/283186629071), about £3.40), and it doesn't count for the £400.

<details><summary>Bought already</summary>

| Part | There are | Needed | Paid |
|---|---|---|---|
| Main board, 2 with their small parts on, 3 bare. The second one becomes the ground station. | 5 | 1 | £21.39 |
| Radio, Ra-02. The second one goes into the ground station. | 2 | 1 | £10.65 |
| Regulator, U3, still to be soldered on | 2 | 1 | £1.63 |
| Big capacitor, 100 µF, C22, still to be soldered on | 50 | 1 | £0.73 |
| Slide switch | 2 | 1 | £0.07 |
| Battery plugs | 20 | 1 | £0.54 |
| Antenna springs, 433 MHz | 5 | 1 | £0.55 |
| Antenna lead | 1 | 1 | £3.39 |
| Heater resistors, 15 Ω, 2 W | 10 | 2 | £0.42 |
| Thermistors **Not here yet.** | 2 | 2 | £1.99 |
| Light sensors, TSL2591 boards **Not here yet.** | 2 | 2 | £7.25 |
| Accelerometer, ADXL375 board | 1 | 1 | £20.39 |
| Pressure board, BMP280, 6 pins | 1 | 1 | £1.78 |
| Servo, MG90S. A second one is there to test with. **Not here yet.** | 1 | 1 | £3.31 |
| Batteries, LiPo, 34 × 52.5 × 10 mm | 4 | 1 | £0.99 |
| Battery charger | 1 | 1 | £1.70 |
| M3 rods, 300 mm, for the three rods and the parachute bar **Not here yet.** | 2 | 2 | £3.70 |
| Parachute cloth, 0.5 × 1.5 m | 1 | 1 | £3.15 |
| Swivels | 10 | 1 | £3.39 |
| Algae | 1 | 1 | £17.85 |
| Growth medium | 1 | 1 | £7.15 |
| Eyebolt, bought, but this design doesn’t need it | 1 | 0 | £2.15 |
| Postage and VAT | | | £18.14 |
| **Together** | | | **£132.31** |

</details>

Free, from school or home: PCTG and PETG, thin wire and heat-shrink (not here yet), half a metre of paracord, kitchen foil, black putty, glue, solder, two old USB cables, wood and rod for the ground antenna, and sea salt, distilled water, a lamp and a timer for the algae.

## Testing the flight code

```
cd RevE/firmware/tests
python flight_sim.py                 # 83 flights and pad scenes with something different going wrong each time, on a PC
python flight_sim.py pad 1000        # random troubles on the pad: the legs must stay shut
python flight_sim.py hard 1000       # the same, two to four at once and nastier
python flight_sim.py cuts            # the power fails, from 8 s before the launch until after the landing
python flight_sim.py fine            # 1,200 finer power cuts round the launch, one or two in a row
python flight_sim.py storm 600       # random flights with one random trouble each
python flight_sim.py two 300         # random flights with two troubles each
python ground_test.py                # the ground station, the laptop file and check_flight.py
python manifest.py check             # are these the files that have passed the tests?
node emulator/fly.mjs                # the same code on an emulated board with the real MicroPython: emulator/board.mjs says how to set it up
node emulator/find.mjs               # does the ground station find the can in the grass?
```

The tests for the real board are in [`RevE/firmware/bringup`](RevE/firmware/bringup). The test guide says when to run which. After a flight, `python RevE/firmware/check_flight.py flight_log.csv ground_….csv` says which goals its data prove.

## Licence

[MIT](LICENSE)
