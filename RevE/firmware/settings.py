"""
Settings of the CanSat and its ground station (Team Verticality, Rev E). The same file goes on both boards.
Everything that changes from can to can or from day to day is in part 1. Leave the rest alone unless you repeat the flight tests (firmware/tests).
"""

# ==============================================================================
# 1. Fill these in for your can
# ==============================================================================
LORA_CHANNEL = 0           # 0 to 4, see LORA_CHANNELS_MHZ. The can and the ground station need the same number
SERVO_OUT_DEG = 90.0       # servo angle at which the arm points straight out at the ring. Measure it with servo_cal.py
SERVO_DIR = -1             # +1 if the angle has to go UP to let the legs go, -1 if it has to go down. servo_cal.py again
HEATER_OHMS = 0.0          # measure across the heater's two wires with a multimeter and type it in. Two 15 ohm resistors in a row read about 30.
                           # Below 28 or above 31 the heater stays off: a single resistor gets hot enough to soften the core, and with
                           # more ohms vial A gets too cold on a cold day. Then take two others out of the ten. Measure again after every repair
BATTERY_SCALE = 0.0        # what your multimeter says between TP3 and TP2, divided by what the board says at the same moment. Bench test 1 works it out.
                           # 0: not measured. The heater then goes off 0.09 V earlier, to be on the safe side
NTC_A_LAG_C = 2.0          # thermistor A sits against the outside of its vial, away from the heater. With the heater flat out it reads this much
                           # below the water's average (simulated). Measure it: thermometer in a vial of water, fridge test, then correct this
AIR_WARM_C = 0.0           # how much too warm the pressure chip's thermometer reads (test T8). It is taken off the air temperature
DROP_TEST = False          # True ONLY for a drop from a drone at 100 m or more: the legs then open by height alone, without a rocket's push. NEVER in a rocket.
                           # REAL_FLIGHT_M (80) and RELEASE_M (60) further down have to be lower than the drop. They still wait for 3 s of steady falling

# ==============================================================================
# 2. Radio
# ==============================================================================
# Most CanSats start on 433.0 MHz, so on launch day you may be asked to move. All five channels sit inside the UK 433.05-434.79 MHz
# licence-exempt band, 300 kHz apart, and more than 63 kHz in from its edges (half of the 125 kHz LoRa bandwidth).
LORA_CHANNELS_MHZ = (433.175, 433.475, 433.775, 434.075, 434.375)
LORA_FREQ_MHZ = LORA_CHANNELS_MHZ[LORA_CHANNEL]
# UK limit in this band (Ofcom IR 2030 / CEPT ERC 70-03): 10 mW e.r.p. and 10 % of the time on the air.
# The Ra-02 can do +17 dBm (50 mW), too much. +10 dBm into the helical antenna stays under 10 mW e.r.p.
LORA_TX_DBM = 10
AIR_MS_PER_HOUR = 342_000  # 9.5 % of an hour. Whatever goes wrong, the can never sends for longer than this in any hour
TX_PERIOD_GROUND_MS = 2000 # one 34-byte packet is 134 ms on the air: 6.7 % of the time on the pad
TX_PERIOD_FLIGHT_MS = 800  # from launch to landing. The mission asks for one a second: this leaves room for a turn of the loop that comes late
TX_PERIOD_LANDED_MS = 4000 # after landing, to make room for the beacon: 3.4 % + 5.0 %
BEACON_MS = 20_000         # the find-me beacon: 10 bytes at SF12, 0.99 s on the air, still read when it is ten times weaker

# ==============================================================================
# 3. Flight limits
# ==============================================================================
LOOP_MS = 200              # one turn of the main loop. All the periods here are whole numbers of turns
QUICK_M = 8.0              # this far above the pad, a single reading: packets as in flight from now on
CLIMB_M = 25.0             # this far above the pad, 3 readings in a row: perhaps launched
KNOCK_G = 4.0              # a pull harder than this for ...
KNOCK_FOR_MS = 100         # ... this long: perhaps launched. And without a break for ...
PUSH_MS = 300              # ... this long: a rocket's push. Nobody can shake or knock a can like that
KNOCK_MS = 10_000          # without a confirmed flight after this long it was only a knock, back to the pad
COAST_G = 0.5              # weightless ...
COAST_MS = 1_200           # ... for this long: only a can that flies does that. On the ground it would need a fall of 7 m
REAL_FLIGHT_M = 50.0       # the legs stay locked until the can has been this high AND weightless, after a push that fits
SOON_MS = 6_000            # ... within this long after the launch
NO_ACC_M = 150.0           # ... or, if the accelerometer is broken, until it has been this high, and over the top like a thrown stone
KICK_MPS = 30.0            # ... or, if the pressure sensor is broken, until it has felt a push to this speed, and then long weightlessness or no rest
RELEASE_M = 150.0          # open the legs below this height, 5 readings in a row ...
RELEASE_MS = 15_000        # ... or this long after the top, whichever comes first
CLEAR_MS = 3_200           # but never sooner than this after the top, so the can is out of the rocket, and only when it falls steadily (3 s, and one turn
                           # of the loop because the top can be noticed that much too early):
FALL_STEP_M = 5.0          # at least this much in each of three seconds
BLIND_MS = 10_000          # no pressure sensor and no way to tell when it was at the top: it was there at the latest this long after the launch
AGAIN_MS = 2_000           # the servo is told to open the legs three times, this far apart, in case the first try was cut short
BOOST_MAX_MS = 60_000      # still going up after this long: something is wrong with the readings
STILL_M = 5.0              # landed: the height, averaged over a second, changes by less than this in two seconds, for 5 s. Falling, it changes by 20 m
LANDED_MS = 180_000        # this long after the top it must be down, whatever the pressure sensor says ...
BLIND_LANDED_MS = 60_000   # ... and this long after it if the sensor says nothing at all, or longer if it must have gone very high
FLOAT_MS = 600             # after a restart: weightless for this long shows that it flies
STILL_G = 0.02             # it stands: the pull, averaged over 0.2 s, has changed by less than this for 3 s. Under a parachute it never keeps that still
ZERO_G = 0.35              # switched on: four looks at each axis within 0.3 s have to agree this well, or it is being moved and the zero has to wait. The chip's
                           # own noise makes them differ by 0.1, and by 0.2 once in 40 times
ROUGH_STILL_G = 0.075      # the same from single looks, while the accelerometer is recording knocks
WATCH_M = 60.0             # restarted in mid-air below this height: the accelerometer records the landing instead of watching how the can hangs
LOST_M = 200.0             # after a restart: this much lower than in the log's last line, and the record is from another flight. Under the parachute that takes 16 s
MOVING_MPS = 5.0           # switched on while going up or down faster than this: the power came back in mid-air
SHOCK_G = 30.0             # a knock harder than this is recorded in full. Above the launch (20 g at most), well below any landing
SAVE_ALL_M = 50.0          # coming down below this height every line of the log is saved at once, before that once a second. The heater goes off too:
                           # the big capacitor C22 then carries the board through a 1.7 ms gap in the power, with the heater on only 0.5 ms
PAD_LOG_MS = 10_000        # one line of the log this often on the pad
FLASH_COUNTS = 10          # a light reading this far above the dark level counts as a flash
HEAT_TO_C = 22.0           # vial A
CHIRP_MS = 10_000          # after landing the servo makes a second of noise this often, to find the can by ear. A third as often once it is resting
CHIRP_DEG = 20.0           # by swinging this far back and forth. The hooks stay as they are: they only come free from 75 deg on
REST_AFTER_MS = 1_800_000  # this long after landing the heater and the log stop. What is left in the battery is for the beacon
LED_MS = 60_000            # the green light blinks for this long after switch-on (slow: all well, quick: something is wrong) and again from this long
                           # after landing. In between it is dark, because the light sensors look for flashes

# Rev E latch ring: an arm on the servo's shaft, with a peg in the ring's slot. Seen from above the arm swings CLOCKWISE from LOCK to RELEASE:
# LOCK is 40 deg one side of "arm pointing straight out at the ring", RELEASE 60 deg the other side (the hooks are free from about 35 deg on).
SERVO_LOCK_DEG = SERVO_OUT_DEG - SERVO_DIR * 40.0      # 130 as it stands
SERVO_RELEASE_DEG = SERVO_OUT_DEG + SERVO_DIR * 60.0   # 30 as it stands
assert 0.0 <= SERVO_LOCK_DEG <= 180.0 and 0.0 <= SERVO_RELEASE_DEG <= 180.0, "servo angles outside MG90S travel"
SERVO_MS = 700             # how long the servo gets power for one swing
HEATER_OHMS_MIN, HEATER_OHMS_MAX = 28.0, 31.0
HEATER_MAX_PCT = 100.0 if HEATER_OHMS_MIN <= HEATER_OHMS <= HEATER_OHMS_MAX else 0.0
HEATER_OFF_V = 3.52 if BATTERY_SCALE else 3.61         # heater off below this, so that the cell stays above 3.50 V. R15 and R16 can be 1 % off and the 3.3 V, the
HEATER_ON_V = HEATER_OFF_V + 0.10                      # board's ruler, 2 %: together 0.11 V, unless the scale has been measured. On again only above this

# ==============================================================================
# 4. What a packet can say is wrong: one bit each, lowest first. 0 = all well
# ==============================================================================
HEALTH = (
    "pressure sensor: no answer", "pressure sensor: stuck at one number", "accelerometer: no answer", "accelerometer: stuck at one number",
    "a knock went past 200 g", "light A: no answer", "light A: too bright to measure", "light B: no answer", "light B: too bright to measure",
    "thermistor A: loose", "thermistor B: loose", "log: not saving", "radio: a packet didn't get out", "last flight not cleared", "heater: not allowed",
    "DROP_TEST is on")
(NO_PRESS, STUCK_PRESS, NO_ACC, STUCK_ACC, PAST_200, NO_LIGHT_A, FULL_LIGHT_A, NO_LIGHT_B, FULL_LIGHT_B, NO_NTC_A, NO_NTC_B, NO_LOG, NO_RADIO, OLD_FLIGHT,
 NO_HEATER, TEST_MODE) = (1 << _i for _i in range(16))
# and four marks in the upper bits of the state byte
LOCKED, RESTARTED, CONFIRMED, LEGS_TOLD = 0x10, 0x20, 0x40, 0x80      # the servo has locked the legs | power came back in mid-air | real flight confirmed |
                                                        # the servo has been told to open the legs. Where the legs really are nobody on board can see

STATE_SELF_TEST, STATE_PAD, STATE_BOOST, STATE_DESCENT, STATE_LANDED = range(5)
STATE_NAMES = ("SELF_TEST", "PAD", "BOOST", "DESCENT", "LANDED")

# ==============================================================================
# 5. Pins (CanSat.kicad_sch)
# ==============================================================================
PIN_UART_TX = 0       # GP0 -> /RX (TP4 UART debug, MCU TX)
PIN_UART_RX = 1       # GP1 -> /TX (TP5 UART debug, MCU RX)
PIN_INT_A = 2         # GP2 -> /INT_A (U7 TSL2591 Chamber A interrupt, not used)
PIN_INT_B = 3         # GP3 -> /INT_B (U8 TSL2591 Chamber B interrupt, not used)
PIN_I2C0_SDA = 4      # GP4 -> /SDA0  (U7 TSL2591 Chamber A)
PIN_I2C0_SCL = 5      # GP5 -> /SCL0  (U7 TSL2591 Chamber A)
PIN_I2C1_SDA = 6      # GP6 -> /SDA1  (U8 TSL2591 Chamber B)
PIN_I2C1_SCL = 7      # GP7 -> /SCL1  (U8 TSL2591 Chamber B)
PIN_HEATER_PWM = 8    # GP8 -> /HEATER (R7 -> Q1 AO3400A gate -> the heater on R8)
PIN_SERVO_PWR = 9     # GP9 -> /SERVO_P (R10 -> Q2 AO3400A gate -> J6 servo ground)
PIN_SERVO_PWM = 10    # GP10 -> /SERVO_S (J6.3 MG90S signal)
PIN_PRESS_CS = 11     # GP11 -> /PRESS_CS (U6 BMP280 CSB)
PIN_SPI1_MISO = 12    # GP12 -> /IMU_MISO (U4 ADXL375 & U6 BMP280 SDO)
PIN_IMU_CS = 13       # GP13 -> /IMU_CS   (U4 ADXL375 CS)
PIN_SPI1_SCLK = 14    # GP14 -> /IMU_SCLK (U4 ADXL375 & U6 BMP280 SCL/SCK)
PIN_SPI1_MOSI = 15    # GP15 -> /IMU_MOSI (U4 ADXL375 & U6 BMP280 SDA/SDI)
PIN_RA_MISO = 16      # GP16 -> /RA_MISO  (U5 Ra-02 SX1278 MISO)
PIN_RA_CS = 17        # GP17 -> /RA_CS    (U5 Ra-02 SX1278 NSS)
PIN_RA_SCLK = 18      # GP18 -> /RA_SCLK  (U5 Ra-02 SX1278 SCK)
PIN_RA_MOSI = 19      # GP19 -> /RA_MOSI  (U5 Ra-02 SX1278 MOSI)
PIN_RA_RESET = 20     # GP20 -> /RA_RESET (U5 Ra-02 SX1278 RESET)
PIN_RA_DIO0 = 21      # GP21 -> /RA_DIO0  (U5 Ra-02 SX1278 DIO0)
PIN_IMU_INT1 = 22     # GP22 -> /IMU_INT1 (U4 ADXL375: a knock is being recorded)
PIN_STATUS_LED = 25   # GP25 -> /LED      (R12 -> D1 green light)
PIN_BATT_SENSE = 26   # GP26 / ADC0 -> /BATT_SENSE (R15/R16 100k/100k divider)
PIN_NTC_A = 27        # GP27 / ADC1 -> /NTC_A      (TH1 Chamber A 10k NTC)
PIN_NTC_B = 28        # GP28 / ADC2 -> /NTC_B      (TH2 Chamber B 10k NTC)
