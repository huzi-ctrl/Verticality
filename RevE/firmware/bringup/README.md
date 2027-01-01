# Bench tests

One test for each stage of the build, so a fault shows up right after the joint that caused it. None of them needs a ground station.
The build guide (`RevE/docs/Build_guide.pdf`) says when to run which.

| Run | After soldering | Takes | Asks you to |
|---|---|---|---|
| `test_1_processor.py` | regulator, big capacitor, battery, switch, USB lead | 1 min | read the meter once, look at the green light |
| `test_5b_switch.py` | nothing more: **before and after** test 1b, and at the very end | 3 min | push three spare resistors into R8, read the meter twice, tap the switch |
| `test_1b_starts.py` | nothing more. Run it **twice** | 8 min, and an hour in the fridge | switch on 80 times on the table and 20 times in the fridge |
| `test_2_accelerometer.py` | accelerometer, U4 | 1 min | turn the board over, knock on the table |
| `test_3_pressure.py` | pressure sensor, U6 | 3 min | lift the board by a metre |
| `test_4_radio.py` | radio, U5, **spring antenna on** | 1 min | say that the antenna is on |
| `test_5_heater.py` | thermistors and heater | 5 min | measure R8 first, hold thermistor A |
| `test_6_light.py` | light sensors, U7 and U8 | 3 min | use a torch, then make it dark |
| `test_7_servo.py` | servo, J6, **arm off or legs tied**. Again with a nearly empty battery | 2 min | read the meter twice, watch it move |
| `test_8_everything.py` | all of it | 4 min | say that nobody has soldered on the heater since |
| `test_9_flight.py` | flight code on the board, **arm off or legs tied** | 16 min | leave it alone |
| `test_9b_watchdog_knock.py` | the same. Run it **twice** | 4 min | knock three times, let the servo move twice, bridge a thermistor with tweezers, then run it again |
| `test_10_long_run.py` | the whole board on the table, later the closed can. No PC | 3.5 h | leave it alone, put it in the fridge, or shake it |
| `test_9_flight.py` with `MODE = "motion"` | the finished can **with its legs** | 3 min | film it and say what the legs did |
| `test_11_launch_day.py` | the can before you close it | 2 min | say whether anybody has touched the heater or the legs' lock, read GO or NO GO |

## How to run them

1. In Thonny, open `bench.py` and save a copy **on the board** under the same name. Once is enough, until the file changes. `AttributeError: 'module' object has no attribute ...` means that an old one is on the board: save it again.
2. Open a test from this folder and press the green Run button. It runs from the PC. Only test 10 has to be saved on the board, as `main.py`.
3. Read the lines. Every FAIL has a hint under it. `RESULT ... PART` means that nothing failed but something was left out or stopped. PART doesn't count: run it again.

The board gets its power from the battery. The USB lead only carries data. Its red wire is never connected.

## Logs

| File on the board | From | What |
|---|---|---|
| `results.csv` | every test | one line when a test begins and one when it ends: when, which, PASS, PART or FAIL, made with which flight code and which of your own numbers, on which board |
| `accel_fast_N.csv`, `light_fast_N.csv`, `all_fast_N.csv` | tests 2, 6, 8 | **intense**: every single reading, up to 800 a second |
| `pressure_N.csv`, `heater_N.csv`, `servo_N.csv`, `long_N.csv` | tests 3, 5, 7, 10 | **interval**: one line every few seconds with average, lowest and highest |
| `seconds_N.csv` | test 10 | one line a second: both vials, battery, heater |
| `restarts.csv` | test 10 | every switch-on or restart |
| `knocks.csv`, `knock_N.csv` | test 10 | every knock over 5 g: force, direction, length, speed. And its whole curve, 1600 readings a second on three axes |
| `starts.csv` | test 1b | one line for every switch-on: chip temperature, battery, how long the crystal took |
| `switch.csv` | test 5b | what the switch loses at 0.8 A, every time it was measured, and how many switch-ons and servo tests lay behind it |
| `capture_N.csv` | test 9b | **intense**: heater, servo power, 3.3 V, battery and the current through the switch, from the moment the servo gets its power |
| `battery_scale.txt` | test 1 | your meter divided by the board. The same number belongs into `settings.py` |
| `heater_ohms.txt` | test 5 | the number from your meter and when. Without it no test heats. Any soldering on the heater makes it worthless |

Copy them to the PC with Thonny and run `python read_log.py long_1.csv`. It makes a page with graphs and needs nothing but Python.
The logs stop while 200 KB are still free, so the flight log always has room. Delete old ones before a flight, but keep `results.csv`, `starts.csv`, `switch.csv`, `battery_scale.txt` and `heater_ohms.txt`: the launch-day test reads them.

## The flight code has to be the right one

Tests 9, 9b and 11 know the checksums of the five flight files. A wrong, old or changed file is a FAIL. Your own numbers in `settings.py` (channel, servo, heater, battery scale, corrections) may be anything sensible.
After a change of the flight code somebody has to make `RevE/firmware/manifest.txt` new and then run `python stamp.py` here. Until then all three tests say no.

A PASS only counts for what it was made with, and launch day looks at that:

| You have changed | Run again |
|---|---|
| the flight code | 9, 9b, and 9 with `MODE = "motion"` |
| `SERVO_OUT_DEG` or `SERVO_DIR`, or the servo, its arm, the latch ring, the base or the shell | 9 with `MODE = "motion"` |
| `BATTERY_SCALE` | 9b |
| the heater, its wires or R8 | 5, and the new ohms into `settings.py` |
| the switch | 5b, 1b, 5b, and 5b once more at the very end |
| the whole board | everything. Results that were copied over from another board don't count |

A test that began and never came to its end doesn't count either, whatever it said the time before.

## How far to trust them

They have run on an emulated RP2040 with the real MicroPython 1.29 and good pretend parts, in three ways:

- With 55 built-in faults: shorted pins, dead, frozen and swapped sensors, a radio that never finishes, a weak battery, a stuck heater, a worn switch. Every fault was found by the right line.
- With 39 cases that must not get through: a test that somebody stopped or that a dead battery ended, the wrong program on the board, servo numbers that were changed afterwards, legs that open too early or never, a flight code that heats without a thermistor. None did.
- All of them in the order of the guide on one and the same board, each as long as it really takes, with GO at the end. Only the long run was cut from 3.5 hours to 2 minutes there, and ran for 20 minutes by itself.

They haven't run on the real board yet. If a limit turns out too tight on a part that works, change the number and write down why.
One thing no program can find is a single heater resistor instead of two. That is what the meter reading in test 5 is for.
Two things only an oscilloscope could show: the surge through the switch in the moment it is switched on, and spikes on the 3.3 V that are shorter than 10 millionths of a second.
