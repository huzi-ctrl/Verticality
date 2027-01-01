"""
CanSat Team Verticality - flight code for Rev E (MicroPython on the board's RP2040)

Goes on the board: main.py, parts.py, sensors.py, sx1278.py, settings.py. Every number you may want to change is in settings.py.
Tested on a PC against pretend chips and pretend flights, and with the real MicroPython 1.29 on an emulated RP2040 (firmware/tests). NOT yet on the real board.

Before every flight: read the log out, then delete flight_log.csv and flew from the board. Hold the three legs shut, switch on, and keep the can upright and
still until the servo has turned (about 3 s after the green light comes on). The light blinks slowly if all is well and quickly if something is wrong. The ground
station says what.

What it does
  - Keeps vial A at 22 C and leaves vial B alone. Heater off if its thermistor is loose, the battery is low, or HEATER_OHMS doesn't look like two resistors.
  - Reads pressure, air temperature, both vials' temperatures and light, and the accelerometer, 5 times a second. Knocks over SHOCK_G are recorded
    by the accelerometer itself, 3200 readings a second.
  - Sends a 34-byte packet every 2 s on the pad, every 0.8 s from launch to landing and every 4 s after that, plus a slow beacon to find the can by.
  - Logs every reading from launch to landing, and the 5 s before the launch.
  - Opens the three legs on the way down, below 150 m or 15 s after the top, whichever comes first.

When may the legs open? Never on one sensor's word if there are two. All of this has to be true:
  1. A real flight: 50 m up within seconds of a push, AND the accelerometer has felt a rocket: a push no hand can give (30 m/s), or more than a second of
     weightlessness. The push has to fit the height: one that gives it 14 m/s can't carry it 60 m up, whatever the pressure says.
  2. The top is behind it by at least 3 s.
  3. It is falling steadily, at least 5 m in each of three seconds.
With one sensor dead the other has to show a whole flight. The accelerometer: a push to 30 m/s or more, and then at least two seconds of weightlessness, or
no rest if the rocket spins too fast to feel weightless.
The pressure sensor: 150 m up, over the top in the curve of a thrown stone, and down at a steady speed.
Without a pressure sensor nobody knows the height. How long it was weightless on the way up then says how high it went, and so when to open the legs.
Anything else, a knock, a gust, a pressure sensor that drifts, jumps or sticks, and they stay locked.

When the power fails for a moment, the can carries on where it was: the file "flew" holds the flight's phase, the air pressure at the pad and the
accelerometer's zero. The record only counts if the battery and the vials are still as in the last line of the log: otherwise it is from another day. It
never makes the legs move by itself. First the can has to fall AND hang from its parachute, which the accelerometer sees, because a can that hangs is never
quite still and one that stands is. In the same way the servo locks the legs only once the can is known to stand, so never in the air. If the pressure
sensor is dead as well, nobody knows whether it still flies: then the legs are neither opened nor locked.
"""

import gc
import math
import struct
import time
from machine import ADC, I2C, PWM, SPI, WDT, Pin, UART, reset
from parts import (Accel, Baro, FlightLog, FlightRadio, LegServo, Light, knock_line, pack_beacon, pack_telemetry_frame, read_record, write_record)
from sensors import read_battery_voltage, read_ntc_temp_c
from settings import *

LOG_HEAD = ("pkt_num,state,mission_time_ms,pressure_pa,air_temp_c,chamber_a_c,chamber_b_c,light_a,light_b,peak_accel_g,rms_jerk_gps,battery_mv,"
            "heater_duty_pct,rel_alt_m,legs_told,accel_g,flashes_a,flashes_b,health")
ARC = ((950, 1.5, 12.0), (1950, 13.5, 31.0), (2950, 38.0, 61.0), (3950, 69.0, 101.0))      # ms before the top, and how much lower a stone then is: 4.9, 19.6, 44 and 78 m, more with drag
ARC_HIGH = ARC + ((4950, 108.0, 160.0),)      # over 150 m up it was still climbing freely 5 s before the top: 122 m
LAG_S = 300.0              # thermistor A's difference from the water (NTC_A_LAG_C) takes about this long to build up


class HeaterPID:
    """
    PI thermal controller for the Chamber A heater. Flat out until about 1.5 C below the target, then just enough to hold it.
    Target setpoint: 22.0 +/- 1.0 C (PDR Section 2.1 & Requirement S2).
    Safety cut-outs: Chamber A >= 30.0 C, or battery < HEATER_OFF_V, and then on again only above HEATER_ON_V, or it would switch on and off all the time.
    kp: % of full power per C, ki: % per C and second. The vial takes a quarter of an hour to follow, hence the slow ki.
    """

    def __init__(self, setpoint_c=22.0, kp=60.0, ki=0.04):
        self.setpoint = setpoint_c
        self.kp = kp
        self.ki = ki
        self.integral = 0.0        # % of full power
        self.low = False           # battery too low

    def update(self, temp_c, dt_s, vbat_v):
        self.low = vbat_v < (HEATER_ON_V if self.low else HEATER_OFF_V)
        if temp_c is None or self.low or temp_c >= 30.0:
            self.integral = 0.0
            return 0.0
        err = self.setpoint - temp_c
        out = self.kp * err + self.integral
        # the slow part only learns while the heater isn't already flat out or off, or it would overshoot
        if 0.0 < out < HEATER_MAX_PCT or out * err < 0.0:
            self.integral = max(0.0, min(HEATER_MAX_PCT, self.integral + self.ki * err * dt_s))
        return max(0.0, min(HEATER_MAX_PCT, self.kp * err + self.integral))


def height_m(pressure_pa, pad_pa):
    return 44330.0 * (1.0 - (pressure_pa / pad_pa) ** 0.1903)


def number(v, form):
    """a number for the log. A value that couldn't be measured leaves its place empty"""
    return "" if v is None else form % v


class Flight:
    def __init__(self):
        self.led = Pin(PIN_STATUS_LED, Pin.OUT, value=1)
        self.servo = LegServo()
        self.heater = PWM(Pin(PIN_HEATER_PWM))
        self.heater.freq(1000)
        self.heater.duty_u16(0)
        self.uart = UART(0, baudrate=115200, tx=Pin(PIN_UART_TX), rx=Pin(PIN_UART_RX))
        self.adc_vbat, self.adc_ntc_a, self.adc_ntc_b = ADC(Pin(PIN_BATT_SENSE)), ADC(Pin(PIN_NTC_A)), ADC(Pin(PIN_NTC_B))

        cs_press, cs_imu = Pin(PIN_PRESS_CS, Pin.OUT, value=1), Pin(PIN_IMU_CS, Pin.OUT, value=1)       # both off before anything uses their shared wires
        spi1 = SPI(1, baudrate=2_000_000, polarity=1, phase=1, sck=Pin(PIN_SPI1_SCLK), mosi=Pin(PIN_SPI1_MOSI), miso=Pin(PIN_SPI1_MISO))
        self.baro, self.accel = Baro(spi1, cs_press), Accel(spi1, cs_imu)
        # 100 kHz: the light sensors hang on 10 cm of wire, and their boards pull the lines up too weakly for 400. timeout: a missing one may cost 5 ms, not 50
        self.light_a = Light(I2C(0, scl=Pin(PIN_I2C0_SCL), sda=Pin(PIN_I2C0_SDA), freq=100_000, timeout=5_000), "A", NO_LIGHT_A, FULL_LIGHT_A)
        self.light_b = Light(I2C(1, scl=Pin(PIN_I2C1_SCL), sda=Pin(PIN_I2C1_SDA), freq=100_000, timeout=5_000), "B", NO_LIGHT_B, FULL_LIGHT_B)
        self.radio = FlightRadio(SPI(0, baudrate=4_000_000, polarity=0, phase=0, sck=Pin(PIN_RA_SCLK), mosi=Pin(PIN_RA_MOSI), miso=Pin(PIN_RA_MISO)))

        self.state = STATE_SELF_TEST
        self.boot_ms = self.now = self.beat_ms = self.last_height_ms = self.last_pull_ms = time.ticks_ms()
        self.pad_pa = None                 # air pressure at the pad: height 0
        self.pressure_pa = self.air_c = self.pull_g = self.ntc_a = self.ntc_b = None
        self.vbat = 0.0
        self.height = 0.0                  # the last good one, in m above the pad
        self.height_ok = False
        self.recent, self.seen = [], []    # heights of the last 3 s, and what the last look round saw
        self.falling = self.steady = self.still = False
        self.arc, self.track = False, []   # over the top in the curve of a thrown stone. The heights of the last 5 s
        self.high_at = self.back_at = None # when it was first 50 m up, and when the pressure sensor last came back
        self.gap_at = None                 # the same, also after short gaps
        self.alone = False                 # only the pressure sensor has shown the flight
        self.climb_n = self.sink_n = self.low_n = self.high_n = self.still_n = 0      # readings in a row
        self.push_ms = self.coast_ms = self.stand_ms = 0               # for how long without a break
        self.top_m, self.top_at = 0.0, self.now

        self.locked = False                # the legs have been locked since this switch-on
        self.confirmed = False             # it has really flown
        self.told = False                  # the servo has been told to open the legs. Where the legs really are, nothing on board can tell
        self.tries = 0                     # how often it has been told since this switch-on
        self.restarted = False             # the power came back in mid-air
        self.pushed = self.coasted = self.fell = False
        self.kick = None                   # how fast the strongest push must have made it, in m/s. None: the accelerometer didn't see all of it
        self.shove = 0.0                   # the same, but of what it has seen: it was at least this much
        self.burst, self.lull = 0.0, 0     # the push that is going on, and for how long it has paused
        self.rested = False                # it has been watching since before the push
        self.held_ms = self.boot_ms        # when the watch on the pad began
        self.noted = False                 # the rocket's push is in the record
        self.early = False                 # the pressure said it was high before anything had pushed it there
        self.floated_at = None             # when it was last weightless for a while
        self.zeroed = False                # the accelerometer knows what 1 g looks like. Until then it proves nothing: each axis can be 6 g off
        self.calm_ms = 0                   # for how long the pull hasn't changed
        self.level, self.part, self.part_n = [], 0.0, 0         # the pull over the last 3 s, averaged over 0.2 s each
        self.quiet = False                 # it stands dead still, says the accelerometer
        self.hung = False                  # since the restart it has hung from something: about 1 g, but never still
        self.fresh = False                 # the record is from this very flight
        self.unsure = False                # both sensors dead after a flight: nobody knows whether it still flies
        self.hard = 0                      # how many of the last look round's readings were hard pushes
        self.few = False                   # it had a pressure, but too few readings to tell how fast that changes
        self.light_s, self.light_at = 0.0, None        # how long it has been weightless since the launch, and when last
        self.knock_ms = None               # the last recorded knock
        self.boost_ms = self.top_ms = self.told_ms = 0
        self.landed_s = 0.0

        self.pid = HeaterPID(setpoint_c=HEAT_TO_C)
        self.heater_pct = self.heater_mean = 0.0
        self.old_flight = False            # the file "flew" is from an earlier flight, or from one that has just ended with a jolt
        self.find_ms = self.beacon_ms = None
        self.beacons = 0
        self.resting = False
        self.wdt = None

        self.peak_g, self.past_200, self.hardest_g = None, False, 0.0
        self.last_pull, self.jerk_sum, self.jerk_n = None, 0.0, 0
        self.ring = []                     # the last 5 s of lines on the pad
        self.pkt_num, self.last_tx_ms = 0, self.boot_ms
        self.unsaved, self.quick, self.knocks_left = 0, True, 200
        self.waiting = []                  # knocks that still have to go into the log
        self.saved_pa = None               # the pad's pressure as it is in the file
        self.log = FlightLog()
        self.headed, self.pad_log_ms = False, None

    # ==========================================================================
    # Switch-on: standing still, or has the power come back in mid-air?
    # ==========================================================================
    def switch_on(self):
        phase, old_pa, zero = read_record()
        self.old_flight = phase in ("B", "F", "R", "L", "?")
        if zero:
            self.accel.off, self.zeroed = zero, True
        tail, rounds, stood = self.log.tail(), 0, False
        while True:
            speed, pa, weightless = self.look_round()
            rounds += 1
            stood = stood or self.quiet
            self.fresh = phase in ("B", "F", "R") and self.same_flight(phase, tail, height_m(pa, old_pa) if pa and old_pa else None)
            weightless = weightless and zero is not None           # a chip that has never been zeroed can read 0 g while it stands
            moving = abs(speed) > MOVING_MPS or weightless or self.hard >= 3 and zero is not None      # or it has just been pushed: look again, it may be on its way up
            if self.quiet and (self.accel.watching or (pa and not moving and not self.few)):
                break                      # dead still: it stands, even if the pressure says something else
            if self.pull_g is None and not pa:                     # nothing to go by at all. In the middle of a flight better not touch the legs
                self.unsure = self.fresh
                break
            if not moving and pa and not self.quiet:
                if self.few and rounds < 6:
                    continue               # the pressure sensor has only just come back: nobody knows yet whether it moves
                if rounds > 1 or not old_pa or abs(pa - old_pa) < 150.0:
                    break                  # restless, but its height stays the same: in somebody's hands
                continue                   # 12 m or more off the last pad's pressure: other weather, or right at the top of a flight. Two more seconds tell
            if self.pull_g is not None and not weightless and not self.accel.watching and (self.quiet or not pa):
                self.accel.watch()         # the pressure says it moves, or says nothing, and the accelerometer isn't sure: look more closely
                continue
            if rounds > 5:
                break                      # thrown about for ten seconds: then take it from here
            if stood and not pa:
                return self.wait_until_still()                     # it kept still a moment ago, so it is in somebody's hands
            up = height_m(pa, old_pa) if pa and old_pa else None
            if self.fresh and (up is None or up > 20.0):
                return self.carry_on(phase, old_pa or pa, speed)
            if speed > MOVING_MPS or weightless or (up is not None and up > REAL_FLIGHT_M):
                return self.carry_on("", old_pa or pa, speed)      # it was switched off before the flight was confirmed. It has to show that it really flies
            if not pa:
                return self.wait_until_still()
        if self.unsure:
            return self.wait_until_still()
        if self.fresh and phase != "B" and (not pa or old_pa and abs(pa - old_pa) < 150.0):
            # it stands where it took off (within 12 m of height, if that can be told): it has just come down, and the power failed on the way or as it landed
            self.accel.watch(False)
            self.pad_pa, self.locked, self.confirmed, self.told = old_pa, True, True, phase == "R"
            self.recover_knocks()
            self.log.write("RESTART,%d,on the ground after a flight. Readings are missing before this line" % self.ms(), flush=True)
            self.land()
            return
        # it stands, before a flight: lock the legs, take this pressure as height 0 and this pull as 1 g
        if self.old_flight:
            print("this can has flown: beacon on. Before a new flight delete flight_log.csv and flew")
        self.accel.watch(False)
        if not self.lifting():             # the rocket may go off at this very moment. Then leave the legs as they are and get on with it
            self.locked = True
            self.swing(SERVO_LOCK_DEG)
            time.sleep_ms(SERVO_MS)
            self.servo.off()
        if not self.lifting():
            self.zeroed = self.accel.zero() or self.zeroed
        if zero and max(abs(a - b) for a, b in zip(zero, self.accel.off)) > 0.5:
            print("the accelerometer's zero can't have moved that far: the can wasn't upright, or not still. The old zero counts. If that is wrong, delete flew")
            self.accel.use_zero(zero)
        self.pad_pa = pa
        self.state = STATE_PAD
        self.level = []
        self.held_up()
        self.accel.watch()
        self.recover_knocks()
        if self.old_flight:
            self.log.write("RESTART,%d,switched on again without clearing the last flight" % self.ms(), flush=True)
        self.record("L" if self.old_flight else "P")

    def lifting(self):
        """pushed or weightless right now? Only an accelerometer that knows its zero can tell"""
        g = self.accel.pull() if self.zeroed else None
        return g is not None and not COAST_G < g < 2.0

    def held_up(self):
        """does it stand or hang at about 1 g as the watch on the pad begins? Then no push can have been missed"""
        g = self.accel.pull(32) if self.zeroed else None
        self.rested, self.held_ms = g is not None and 0.7 < g < 1.3, time.ticks_ms()
        self.kick = 0.0 if self.rested else None

    def same_flight(self, phase, tail, up):
        """is the record from a moment ago? Then the battery and the vials are as the log's last line says, and it can't be much lower than it was there.
        After a day in a drawer they aren't"""
        if tail is None:
            return False
        if phase == "R" and tail[4] != b"DESCENT":       # the legs are only ever told on the way down, and the log is saved once a second
            return False
        if up is not None and tail[3] is not None and up > 20.0 and tail[3] - up > LOST_M:
            return False
        near = [-far < a - b < far + more for a, b, far, more in ((tail[0], self.vbat * 1000.0, 80.0, 0.0), (tail[1], self.ntc_a, 0.7, NTC_A_LAG_C), (tail[2], self.ntc_b, 0.7, 0.0)) if a is not None and b is not None]
        return len(near) > 1 and all(near)

    def wait_until_still(self):
        """no telling whether it stands or flies. So neither lock the legs nor open them. Once it is dead still it stands, see follow()"""
        self.state = STATE_PAD
        self.held_up()
        self.accel.watch()
        self.recover_knocks()
        self.log.write("RESTART,%d,no telling whether it stands or flies. The legs are left as they are until it is still" % self.ms(), flush=True)

    def look_round(self):
        """two seconds of readings: (speed in m/s, up is plus; mean pressure or None; weightless?), and self.quiet. Packets go out meanwhile"""
        seen, light, pulls, self.hard = [], 0, [], 0
        for i in range(32 if self.accel.watching else 20):          # to look closely takes three seconds
            self.now = time.ticks_ms()
            self.read_slow()
            r = self.baro.read()
            if r:
                self.air_c, self.pressure_pa = r[0] - AIR_WARM_C, r[1]
                seen.append((self.now, r[1]))
            else:
                self.air_c = self.pressure_pa = None
            if self.accel.watching:
                q = self.accel.batch()
                g = None if q is None else sum(q) / len(q) if q else self.pull_g
                self.feel(q or ())
            else:
                self.fetch_knock()
                g = self.accel.pull(32)
                pulls.append(g)
            self.pull_g = g
            if g is not None and g > KNOCK_G:
                self.hard += 1
            if g is not None and g < COAST_G:
                light += 1
                if light * 100 >= FLOAT_MS:
                    self.floated_at = self.now
            if i % 8 == 2:
                self.send_packet()
            time.sleep_ms(max(0, 100 - time.ticks_diff(time.ticks_ms(), self.now)))
        if not self.accel.watching:
            self.fetch_knock()             # before the recorder may be switched off
        pulls = [g for g in pulls if g is not None]
        if pulls:                          # the recorder for knocks is on, so there are only single looks: good enough for a first impression
            self.quiet, hangs = self.calm(pulls, ROUGH_STILL_G) if len(pulls) > 15 else (False, False)
            self.hung = self.hung or hangs
        self.seen, self.few = seen, 0 < len(seen) < 12
        if len(seen) < 12:
            return 0.0, (sum(p for _, p in seen) / len(seen) if seen and not self.baro.fault else None), light > 12       # one that sticks gives four numbers first
        k, start = len(seen) // 3, seen[0][0]                   # the first third of the two seconds against the last
        t0, t1 = [sum(time.ticks_diff(t, start) for t, _ in part) / k for part in (seen[:k], seen[-k:])]
        p0, p1 = [sum(p for _, p in part) / k for part in (seen[:k], seen[-k:])]
        return -height_m(p0, p1) / (t1 - t0) * 1000.0, sum(p for _, p in seen) / len(seen), light > 12

    @staticmethod
    def calm(q, limit):
        """(does it stand dead still?, does it hang and swing at about 1 g?)"""
        m = sum(q) / len(q)
        still = math.sqrt(sum((v - m) ** 2 for v in q) / len(q)) < limit
        return still and m > 0.6, not still and min(q) > 0.4 and max(q) < 1.7

    def feel(self, q):
        """the same from every reading of the last 3 s, 100 a second: five times as sharp"""
        for v in q:
            self.part += v
            self.part_n += 1
            if self.part_n == 20:
                self.level.append(self.part / 20)
                self.part, self.part_n = 0.0, 0
        while len(self.level) > 15:
            self.level.pop(0)
        self.quiet, hangs = self.calm(self.level, STILL_G) if len(self.level) == 15 else (False, False)
        self.hung = self.hung or hangs
        self.calm_ms = 0 if hangs or len(self.level) < 15 or max(self.level) - min(self.level) > 5 * STILL_G else self.calm_ms + 10 * len(q)
        self.quiet = self.quiet or self.calm_ms > 12_000        # nothing floats that long: then the accelerometer's zero is wrong, and it stands

    def carry_on(self, phase, pad_pa, speed):
        """back in mid-air. Same height 0 as before, and never lock the legs up here. The record alone moves nothing: see may_open()"""
        self.pad_pa, self.restarted, self.kick = pad_pa, True, None
        self.confirmed = phase in ("F", "R")
        now = time.ticks_ms()
        falls = speed < -MOVING_MPS
        self.boost_ms, self.top_ms = now, time.ticks_add(now, -1500) if falls else now      # to be that fast by now, it must have been at the top 1.5 s ago or more
        self.state = STATE_BOOST if speed > 0.0 or not self.confirmed else STATE_DESCENT
        if pad_pa and self.pressure_pa:
            self.recent = [(t, height_m(p, pad_pa)) for t, p in self.seen[::2]]             # what it has just seen counts too
        low = self.pressure_pa is None or falls and height_m(self.pressure_pa, pad_pa) < WATCH_M
        self.accel.watch(not low)          # it only has to see whether it hangs if the legs may still open. Otherwise it had better record the landing
        self.recover_knocks()
        self.log.write("RESTART,%d,in mid-air, was %s. Readings are missing before this line" % (self.ms(), phase or "?"), flush=True)
        self.start_watchdog()

    def record(self, phase):
        if write_record(phase, self.pad_pa or 0.0, self.accel.off if self.zeroed else None):
            self.saved_pa = self.pad_pa

    def recover_knocks(self):
        """knocks that were saved in a hurry before the power went: into the log with them"""
        old = self.log.left_over()
        if old and self.log.write(*[knock_line(t_ms, raw, self.accel.off)[0] for t_ms, raw in old], flush=True):
            self.log.forget()

    # ==========================================================================
    # One turn of the loop, five times a second
    # ==========================================================================
    def turn(self):
        last = self.now
        self.now = time.ticks_ms()
        self.dt = max(0.02, time.ticks_diff(self.now, last) / 1000.0)
        self.read_slow()
        self.read_height()
        self.read_pull()
        self.light_a.look()
        self.light_b.look()
        self.heat()
        if self.servo.since is not None and time.ticks_diff(self.now, self.servo.since) >= SERVO_MS:
            self.servo.off()
        self.follow()
        self.find()
        self.report()
        self.blink()
        if self.wdt is not None:
            self.wdt.feed()
        self.wait()

    def ms(self):
        return time.ticks_diff(time.ticks_ms(), self.boot_ms)

    def read_slow(self):
        self.vbat = read_battery_voltage(self.adc_vbat) * (BATTERY_SCALE or 1.0)
        self.ntc_a, self.ntc_b = read_ntc_temp_c(self.adc_ntc_a), read_ntc_temp_c(self.adc_ntc_b)

    def read_height(self):
        """Height above the pad, and what it is doing. Every decision needs several readings in a row, so that one odd one (a gust, or the rocket's
        ejection charge) decides nothing"""
        self.height_ok = self.falling = self.steady = self.still = False
        was_still, self.still_n = self.still_n, 0
        r = self.baro.read()
        if r is None:                      # a gap decides nothing either way: the counts below wait for the next reading
            self.air_c = self.pressure_pa = None
            return
        self.air_c, self.pressure_pa = r[0] - AIR_WARM_C, r[1]
        if self.pad_pa is None:            # there was no reading at switch-on. On the pad this one will do. In the air nobody knows the height
            if self.state != STATE_PAD:
                return
            self.pad_pa = r[1]
        before, self.height = self.height, height_m(r[1], self.pad_pa)
        h = self.height
        if time.ticks_diff(self.now, self.last_height_ms) > 1_000:
            self.back_at = self.now            # after a gap nobody knows when it passed 50 m
        if time.ticks_diff(self.now, self.last_height_ms) > 500:
            self.gap_at = self.now
        self.height_ok, self.last_height_ms = True, self.now
        if min(h, before) > self.top_m:                     # a height only counts as reached if two readings in a row say so
            self.top_m, self.top_at = min(h, before), self.now
            self.early = self.early or self.state == STATE_BOOST and not self.fits()
            self.arc = all(lo <= self.top_m - next((v for t, v in reversed(self.track) if time.ticks_diff(self.now, t) >= ms), -1e9) <= hi for ms, lo, hi in (ARC_HIGH if self.top_m >= NO_ACC_M else ARC))
        self.climb_n = self.climb_n + 1 if h > CLIMB_M else 0
        self.high_n = self.high_n + 1 if h > REAL_FLIGHT_M else 0
        self.sink_n = self.sink_n + 1 if h < self.top_m - 5.0 else 0
        self.low_n = self.low_n + 1 if h < RELEASE_M else 0
        self.track.append((self.now, h))
        if len(self.track) > 27:
            self.track.pop(0)
        if self.high_n == 3 and self.high_at is None:
            self.high_at = self.now
        q = self.recent
        q.append((self.now, h))
        while len(q) > 1 and time.ticks_diff(self.now, q[0][0]) > 3200:
            q.pop(0)
        if time.ticks_diff(self.now, q[0][0]) > 2600:
            k = len(q) // 3
            steps = q[0][1] - q[k][1], q[k][1] - q[2 * k][1], q[2 * k][1] - q[-1][1]
            self.falling = FALL_STEP_M < min(steps) and max(steps) < 60.0
            self.steady = self.falling and max(steps) < min(20.0, 1.6 * min(steps))          # as on a parachute
            self.still = abs(sum(h for _, h in q[:k]) - sum(h for _, h in q[-k:])) < STILL_M * k
            self.still_n = was_still + 1 if self.still else 0

    def read_pull(self):
        """How hard it is pulled, and since when. On the pad and during the launch from every one of the 100 readings a second, in flight from one look a turn"""
        self.fetch_knock()
        if self.accel.watching:
            q, step = self.accel.batch(), 10
            self.feel(q or ())
            g = sum(q[-8:]) / len(q[-8:]) if q else None
        else:
            g, step = self.accel.pull(), LOOP_MS
            q = None if g is None else [g]
            self.quiet = self.rested = False
        if q is None:
            self.quiet = False
            if time.ticks_diff(self.now, self.held_ms) > 300:            # in the first moment it only has to show two different readings first
                self.rested = False
                if not self.confirmed and not self.coasted and (self.push_ms or not self.pushed):
                    self.kick = None       # it missed a part of the push, or all of it
            self.pull_g = self.last_pull = None
            self.push_ms = self.coast_ms = self.stand_ms = 0
            return
        if step == 10 and len(q) > 30 and self.burst and q[0] > 2.0:       # the chip keeps 32. If the memory held us up during the push, the oldest are lost: fill them in
            self.burst += (q[0] - 1.0) * 0.00981 * max(0, time.ticks_diff(self.now, self.last_pull_ms) - 10 * len(q))
        self.last_pull_ms = self.now
        if not q:                          # none has come in since the last turn
            return
        self.pull_g = g
        for v in q:
            # a motor shakes, and a can that floats bumps into the wall now and then: a short break costs three times its length, it doesn't start the count again
            self.push_ms = self.push_ms + step if v > KNOCK_G else max(0, self.push_ms - 3 * step)
            self.coast_ms = min(5_000, self.coast_ms + step) if v < COAST_G else max(0, self.coast_ms - 3 * step)
            self.stand_ms = self.stand_ms + step if 0.7 < v < 1.3 else 0
            self.pushed = self.pushed or self.push_ms >= PUSH_MS
            if self.coast_ms >= FLOAT_MS:
                self.floated_at = self.now
            if step == 10:
                self.lull = 0 if v > 2.0 else self.lull + step
                self.rested = self.rested or self.lull >= 100
                if self.state == STATE_PAD and self.lull >= 1_000 and len(self.level) >= 5 and 0.8 < sum(self.level[-5:]) / 5 < 1.25:
                    self.kick, self.shove, self.pushed = 0.0, 0.0, False         # no push for a second, and it is held up by something: none is going on, start afresh.
                                                                                 # Without the second half it would forget a launch that it has only seen the end of
                if v > 2.0 and not self.rested:
                    self.kick = None       # switched on in the middle of it: nobody knows how long it has pushed already
                self.burst = self.burst + (v - 1.0) * 0.0981 if v > 2.0 else self.burst if self.lull <= 20 else 0.0      # a motor shakes: one or two low readings don't end a push
                self.shove = max(self.shove, self.burst)
                if self.kick is not None:
                    self.kick = max(self.kick, self.burst)
            self.coasted = self.coasted or self.coast_ms >= COAST_MS
        if not self.zeroed:
            self.pushed = self.coasted = self.hung = False
            self.floated_at = None
        if self.quiet and not self.confirmed and not self.restarted:
            self.pushed, self.kick, self.shove = False, 0.0, 0.0         # it stands, so that push was something else. A rocket that spins can feel like 1 g too, but never as still
        top = max(q)
        self.peak_g = top if self.peak_g is None else max(self.peak_g, top)
        if self.last_pull is not None:
            self.jerk_sum += ((g - self.last_pull) / self.dt) ** 2      # from readings 0.2 s apart: shows shaking. The jerk of a knock is in its own line of the log
            self.jerk_n += 1
        self.last_pull = g
        if g < COAST_G and self.state == STATE_BOOST:
            self.light_s, self.light_at = self.light_s + self.dt, self.now

    def fetch_knock(self):
        """a knock the accelerometer has recorded: into the small file at once, into the log at the next turn"""
        raw = self.accel.fetch()
        if raw is None and self.accel.knocked():       # it takes 7.5 ms to record one. Reading anything else from the chip meanwhile would take pieces out of it
            for _ in range(15):
                time.sleep_ms(1)
                raw = self.accel.fetch()
                if raw:
                    break
            else:
                self.accel.again()         # it never finished: start listening afresh, or it would miss the next one
        if raw:
            t_ms = self.ms()
            self.log.hurry(t_ms, raw)
            self.waiting.append((t_ms, raw))
            self.knock_ms = time.ticks_ms()

    def swing(self, deg):
        """every move of the servo goes through here: the heater goes off first, so that the two never pull on the battery together. heat() keeps it off until the servo is done"""
        self.heater.duty_u16(0)
        self.heater_pct = 0.0
        time.sleep_us(1100)                # the PWM only takes the 0 over at the end of its period, 1 ms
        self.servo.to(deg)

    def heat(self):
        """vial A. The code adds what the thermistor reads too little (NTC_A_LAG_C) with the heater's power over the last minutes"""
        if self.ntc_a is not None:
            self.ntc_a += NTC_A_LAG_C * self.heater_mean / 100.0
        pct = self.pid.update(self.ntc_a, self.dt, self.vbat)
        if self.resting or self.servo.since is not None or (self.state == STATE_DESCENT and self.height_ok and self.height < SAVE_ALL_M):
            pct = 0.0                      # also while the servo moves, see swing()
        self.heater_mean += (pct - self.heater_mean) * min(1.0, self.dt / LAG_S)
        if pct != self.heater_pct:
            self.heater.duty_u16(int(pct / 100.0 * 65535))
        self.heater_pct = pct

    # ==========================================================================
    # PDR flight state machine (Appendix A)
    # ==========================================================================
    def follow(self):
        now = self.now
        no_height = time.ticks_diff(now, self.last_height_ms) > 2000        # no pressure sensor, or it has stopped answering
        no_pull = time.ticks_diff(now, self.last_pull_ms) > 2000

        if self.restarted and not self.told and self.quiet and self.knock_ms is None and self.state in (STATE_BOOST, STATE_DESCENT):
            self.back_on_the_pad()               # dead still for three seconds: it stands. It was the pressure that moved, or the record was an old one

        if self.state == STATE_PAD:
            if not self.locked and (self.still or self.quiet or (no_height and no_pull and not self.unsure)):       # it wasn't clear before whether it stands
                self.locked = True
                self.swing(SERVO_LOCK_DEG)
                self.record("L" if self.old_flight else "P")
            if not self.zeroed and self.calm_ms > 3_000 and not self.climb_n:
                self.zeroed = self.accel.zero()                    # it wasn't there at switch-on, or somebody was moving the can
                if self.zeroed:
                    self.record("L" if self.old_flight else "P")
            if self.height_ok and self.climb_n == 0:
                self.pad_pa += (self.pressure_pa - self.pad_pa) * min(1.0, self.dt / 30.0)      # follow the weather, and a walk to the pad
                if self.saved_pa and abs(self.pad_pa - self.saved_pa) > 36.0 and not self.old_flight:       # 3 m
                    self.record("P")
            if self.climb_n >= 3 and self.height_ok or self.push_ms >= KNOCK_FOR_MS:
                self.state, self.boost_ms = STATE_BOOST, now
                self.top_m, self.top_at = max(0.0, self.height if self.height_ok else 0.0), now
                self.pushed, self.coasted = self.push_ms >= PUSH_MS, False
                self.light_s, self.light_at, self.high_at, self.early, self.noted = 0.0, None, None, False, False
                self.light_a.flashes = self.light_b.flashes = 0
                self.head()
                self.log.write(*self.ring, flush=True)
                self.ring = []

        elif self.state == STATE_BOOST:
            since = time.ticks_diff(now, self.boost_ms)
            if self.pushed:
                self.start_watchdog()                    # no hand pushes like that: from here on every second counts
            if not self.confirmed and not self.noted and self.shove >= KICK_MPS:
                self.noted = True
                self.record("B")                         # a rocket's push. If the power goes now, that is the proof of the launch
            if not self.confirmed and self.really_flies(no_height, no_pull):
                self.confirmed = True
                if not self.restarted:
                    self.accel.watch(False)              # from here on it records knocks
                self.record("F")
                self.start_watchdog()
            elif since >= KNOCK_MS and not self.restarted:
                self.accel.watch(False)                  # whatever this is, record its landing
            if self.confirmed:
                if not self.fits():
                    self.back_on_the_pad()               # the pressure says it is higher than its push could ever have carried it: then it is the pressure that is wrong
                elif self.sink_n >= 3 or (since >= BOOST_MAX_MS and not DROP_TEST):
                    self.state, self.top_ms = STATE_DESCENT, self.when_top()
                elif no_height:
                    # the last weightless moment was about the top. If there was none, its push says how long it went up: a tenth of a second for every m/s, a little less with drag
                    top = self.light_at if self.light_at is not None else time.ticks_add(self.boost_ms, min(BLIND_MS, int(90 * (self.shove or 1000.0))))
                    if time.ticks_diff(now, top) >= CLEAR_MS and since >= 70 * self.shove + CLEAR_MS:
                        self.state, self.top_ms = STATE_DESCENT, top
            elif (since >= KNOCK_MS and (self.climb_n == 0 or self.still_n >= 15)) or since >= BOOST_MAX_MS:
                self.back_on_the_pad()                   # only a knock, or a pressure sensor that has shifted: back at the pad's height, or 6 s without moving at another

        elif self.state == STATE_DESCENT:
            since = time.ticks_diff(now, self.top_ms)
            self.fell = self.fell or self.falling
            if self.told or since >= 12_000:
                self.log.get_ready()
            down = no_height and self.knock_ms is not None and time.ticks_diff(self.knock_ms, self.top_ms) > 5_000 and self.stand_ms >= 1_000      # a knock, and now it lies still
            if not self.told and not down:
                low = self.low_n >= 5 and since >= CLEAR_MS
                if ((no_height and since >= self.blind_wait()) or (self.height_ok and self.fell and (low or since >= RELEASE_MS))) and self.may_open(no_height, no_pull):
                    self.open_legs()
                    self.record("R")
                elif self.accel.watching and self.hung and (no_height or self.falling and self.height < WATCH_M):
                    self.accel.watch(False)              # too late for the legs, or no telling when. Then at least record the landing
            elif 0 < self.tries < 3 and time.ticks_diff(now, self.told_ms) >= AGAIN_MS * self.tries:
                self.tries += 1
                self.swing(SERVO_RELEASE_DEG)
            # Touchdown: near the ground, and the height has stopped changing for 5 s. Gusts make single readings jump by metres
            if since >= (max(BLIND_LANDED_MS, int(130 * self.guess_top())) if no_height else LANDED_MS) or (down and self.stand_ms >= 8_000):       # 130 ms for every metre: 8 m/s
                self.land()
            elif self.still and self.height < 30.0:
                self.landed_s += self.dt
                if self.landed_s >= 5.0:
                    self.land()
            elif self.height_ok:
                self.landed_s = 0.0

    def fits(self):
        """can the push it felt have carried it that high? At most v squared / 2g, and here twice that, because no reading is perfect"""
        return DROP_TEST or self.kick is None or not self.early and self.top_m <= self.kick ** 2 / 9.81 + 20.0

    def when_top(self):
        """when was the highest point? If the pressure sensor was silent right after the last height that still went up, the top was somewhere in that gap:
        then at its last weightless moment, or at the latest when the sensor came back. Too late costs nothing, because below 150 m the height decides"""
        if self.gap_at is None or time.ticks_diff(self.gap_at, self.top_at) <= 0:
            return self.top_at
        return self.light_at if self.light_at is not None and time.ticks_diff(self.light_at, self.top_at) > 0 else self.gap_at

    def rocket(self, n):
        """has it felt a rocket's push, more than 4 g for 0.3 s and 30 m/s in all, and none since for n times 0.2 s? No hand can push like that"""
        return self.pushed and self.shove >= KICK_MPS and len(self.level) >= n and max(self.level[-n:]) < 2.5

    def really_flies(self, no_height, no_pull):
        """One sensor alone may be broken, so two have to agree, unless one is known to be dead. Then the other has to show a whole flight, which no pad ever does"""
        high = self.high_n >= 3
        if DROP_TEST:
            return high
        if no_height:                                    # a real push, and then weightless for as long as a throw that fast lasts at the very least. If it spins too fast for that
                                                         # to show: a rocket's push, and three seconds later it is still not at rest
            return self.shove >= KICK_MPS and self.light_s >= max(2.0, 0.04 * self.shove) or self.rocket(15) and not self.quiet
        if self.restarted:                               # the power was gone at the launch. The record knows of the push, or it has just been weightless, and now it hangs and falls
            return high and self.falling and self.hung and (self.fresh or self.floated_at is not None and time.ticks_diff(self.now, self.floated_at) < 8_000)
        if high and (self.coasted or self.rocket(3)):    # a rocket is 50 m up within two seconds of its push. Weightless comes a little later, at the latest at the top
            soon = self.high_at is not None and (time.ticks_diff(self.high_at, self.boost_ms) < SOON_MS or self.back_at is not None and time.ticks_diff(self.high_at, self.back_at) < 1_000)
            return soon and self.fits() and (self.kick is not None or self.arc)       # it can't have seen the whole push: then the climb has to end like a thrown stone's
        self.alone = no_pull and high and self.top_m >= NO_ACC_M and self.arc and self.steady
        return self.alone

    def may_open(self, no_height, no_pull):
        """the last question before the legs open: does what the accelerometer knows speak against it?"""
        if self.quiet or not self.fits():                # it stands
            return False
        if self.alone:                                   # the pressure alone: only if it comes down like something on a parachute
            return self.steady
        if self.restarted:                               # without a pressure sensor nobody knows any more whether it still flies. Then the legs stay as they are
            return not no_height and (self.steady and self.fresh if no_pull else self.hung or self.fresh and len(self.level) == 15)
        return True

    def back_on_the_pad(self):
        self.state, self.pad_log_ms = STATE_PAD, None
        self.climb_n = 0
        self.accel.watch()
        if self.top_m >= 2 * REAL_FLIGHT_M or self.noted or self.restarted or not self.height_ok or self.pull_g is None:
            self.find_ms = self.beacon_ms = self.now     # it may have flown after all, with a sensor that died. Then the beacon has to be on
        if self.confirmed or self.restarted or self.noted:
            self.confirmed = self.restarted = self.fresh = self.fell = self.pushed = self.coasted = self.hung = self.alone = False
            self.floated_at = None
            self.record("L" if self.old_flight else "P")
        if self.height_ok:
            self.pad_pa, self.recent = self.pressure_pa, []

    def guess_top(self):
        """m: the highest it has seen, or what the weightless time and the push say. A rocket that spins feels less weightless, and one with much drag comes to 60 % of
        what its push is good for"""
        return max(self.top_m, 4.9 * self.light_s ** 2, 0.03 * self.shove ** 2)

    def blind_wait(self):
        """ms from the top until the legs open if nobody knows the height: 15 s, or less if it didn't go high enough for that. Then when it should be 80 m up"""
        return max(CLEAR_MS, min(RELEASE_MS, int((self.guess_top() - 80.0) / 11.5 * 1000.0)))

    def open_legs(self):
        """Swings the arm 100 deg, LOCK -> RELEASE, which turns the ring until its three gaps reach the leg hooks. The loop carries on meanwhile"""
        self.swing(SERVO_RELEASE_DEG)
        self.told, self.tries, self.told_ms = True, 1, time.ticks_ms()
        self.accel.watch(False)            # after a restart it was still watching. The landing comes next

    def land(self):
        self.state = STATE_LANDED
        self.accel.watch(False)
        self.find_ms = self.now
        self.beacon_ms = time.ticks_add(self.now, 2_000 - BEACON_MS)       # the first beacon soon
        self.record("L")

    def start_watchdog(self):
        if self.wdt is None:
            self.wdt = WDT(timeout=3000)       # from here on a program that hangs restarts itself; it can't be switched off again

    # ==========================================================================
    # Finding it afterwards
    # ==========================================================================
    def find(self):
        now = self.now
        if self.find_ms is None:
            if self.old_flight and self.state == STATE_PAD and self.ms() > 30_000:
                self.find_ms = self.beacon_ms = now
            return
        if self.state in (STATE_BOOST, STATE_DESCENT):
            self.find_ms = None                 # a new flight
            return
        if not self.resting and self.state == STATE_LANDED and time.ticks_diff(now, self.find_ms) > REST_AFTER_MS:
            self.resting = True
            self.log.write(flush=True)
        # The chirp, only after a landing. If this run has let the legs go it moves where they are free. If not, where they are held: then nothing can open,
        # not even if this is only an old record that was never cleared and the can is on its way into the next rocket
        if self.state == STATE_LANDED and self.tries in (0, 3):
            beat = time.ticks_diff(now, self.find_ms) // LOOP_MS % (CHIRP_MS // LOOP_MS * (3 if self.resting else 1))
            if 20 <= beat < 26 and self.vbat > 3.4:
                rest = SERVO_RELEASE_DEG if self.tries else SERVO_LOCK_DEG
                back = -SERVO_DIR if self.tries else SERVO_DIR
                self.swing(rest + (back * CHIRP_DEG if beat % 2 else 0.0))
            elif self.servo.since is not None:
                self.servo.off()
        elif self.state == STATE_LANDED and self.tries < 3:
            self.tries = 3

    # ==========================================================================
    # Log and radio
    # ==========================================================================
    def health(self):
        h = self.baro.fault | self.accel.fault | self.light_a.fault | self.light_b.fault | self.light_a.glare | self.light_b.glare | self.log.fault | self.radio.fault
        if self.past_200:
            h |= PAST_200
        if self.ntc_a is None:
            h |= NO_NTC_A
        if self.ntc_b is None:
            h |= NO_NTC_B
        if self.old_flight and self.state == STATE_PAD:
            h |= OLD_FLIGHT
        if HEATER_MAX_PCT == 0.0 or self.pid.low:
            h |= NO_HEATER
        if DROP_TEST:
            h |= TEST_MODE
        return h

    def rms_jerk(self):
        return math.sqrt(self.jerk_sum / self.jerk_n) if self.jerk_n else (None if self.pull_g is None else 0.0)

    def line(self):
        n = number
        return ",".join((
            str(self.pkt_num), STATE_NAMES[self.state], str(time.ticks_diff(self.now, self.boot_ms)), n(self.pressure_pa, "%.0f"), n(self.air_c, "%.2f"),
            n(self.ntc_a, "%.2f"), n(self.ntc_b, "%.2f"), n(self.light_a.counts, "%d"), n(self.light_b.counts, "%d"), n(self.peak_g, "%.1f"),
            n(self.rms_jerk(), "%.0f"), "%.0f" % (self.vbat * 1000.0), "%.0f" % self.heater_pct, n(self.height if self.height_ok else None, "%.1f"),
            str(int(self.told)), n(self.pull_g, "%.2f"), str(self.light_a.flashes), str(self.light_b.flashes), str(self.health())))

    def send_packet(self):
        """False if the radio is still busy with the one before, or has sent enough for this hour"""
        s = self.state | (LOCKED if self.locked and not self.told else 0) | (RESTARTED if self.restarted else 0) | (CONFIRMED if self.confirmed else 0) | (LEGS_TOLD if self.told else 0)
        peak = self.peak_g
        if self.state == STATE_LANDED and self.hardest_g:
            peak = self.hardest_g               # after landing the hardest knock of the whole flight, in case its own packet was lost
        ok = self.radio.send(pack_telemetry_frame(
            self.pkt_num, s, time.ticks_diff(self.now, self.boot_ms), self.pressure_pa, self.air_c, self.ntc_a, self.ntc_b, self.light_a.peak, self.light_b.peak,
            self.health(), self.light_a.flashes, self.light_b.flashes, peak, self.rms_jerk(), self.vbat, self.heater_pct))
        self.last_tx_ms = self.now
        self.pkt_num = (self.pkt_num + 1) & 0xFFFF
        self.light_a.sent()
        self.light_b.sent()
        self.peak_g, self.past_200, self.jerk_sum, self.jerk_n = self.pull_g, False, 0.0, 0
        return ok

    def report(self):
        now, state, knocks = self.now, self.state, []
        for t_ms, raw in self.waiting:
            text, top, full = knock_line(t_ms, raw, self.accel.off)
            self.peak_g = max(self.peak_g or 0.0, top)
            self.hardest_g = max(self.hardest_g, top)
            self.past_200 = self.past_200 or full > 0
            if self.knocks_left and state != STATE_PAD:       # rough handling can't fill the memory
                self.knocks_left -= 1
                knocks.append(text)
        self.waiting = []

        # one look at 8 m already means packets as in flight: with a dead accelerometer the launch only counts after a second. If it was the wind, that costs a packet or two
        quick = state in (STATE_BOOST, STATE_DESCENT) or state == STATE_PAD and self.height_ok and self.height > QUICK_M
        period = TX_PERIOD_FLIGHT_MS if quick else TX_PERIOD_LANDED_MS if self.find_ms is not None else TX_PERIOD_GROUND_MS
        send = time.ticks_diff(now, self.last_tx_ms) >= period - LOOP_MS // 2 and not self.radio.busy()      # the turn of the loop nearest to the period
        line = self.line()
        if send:                                               # first the radio, which then sends on its own, then the flash, which keeps the program waiting
            self.uart.write(line + "\r\n")
            self.send_packet()
        elif self.find_ms is not None and time.ticks_diff(now, self.beacon_ms) >= BEACON_MS and not self.radio.busy():
            self.beacon_ms = now
            self.beacons += 1
            self.radio.send(pack_beacon(self.beacons, self.vbat, time.ticks_diff(now, self.find_ms) // 60_000), slow=True)

        if state in (STATE_PAD, STATE_LANDED):
            self.radio.air.keep()
        if knocks:
            self.log.write(*knocks, flush=True)
        elif state == STATE_LANDED:
            self.log.done()
        if state == STATE_PAD:
            if self.pad_log_ms is None or time.ticks_diff(now, self.pad_log_ms) >= PAD_LOG_MS:       # shows afterwards how warm vial A was while it waited
                self.pad_log_ms = now
                self.head()
                self.log.write(line, flush=True)
            else:
                self.ring.append(line)
            if len(self.ring) > 5000 // LOOP_MS:
                self.ring.pop(0)
        elif state != STATE_LANDED or (send and not self.resting):      # after landing one line per packet is plenty
            self.unsaved += 1
            near = state == STATE_DESCENT and (self.height < SAVE_ALL_M or not self.height_ok)
            save = self.unsaved >= 5 or state == STATE_LANDED or (self.quick and near)
            t0 = time.ticks_ms()
            self.log.write(line, flush=save)
            if save:
                self.unsaved = 0
                self.quick = time.ticks_diff(time.ticks_ms(), t0) < LOOP_MS // 2      # a slow memory chip may only save once a second

    def head(self):
        """the names of the columns, once after every switch-on"""
        if not self.headed:
            self.headed = self.log.write(LOG_HEAD)

    def blink(self):
        """dark in flight: the light sensors count single photons"""
        up = self.ms()
        if up < LED_MS or (self.find_ms is not None and time.ticks_diff(self.now, self.find_ms) > LED_MS):
            wrong = self.health() & ~PAST_200
            self.led.value(up // (LOOP_MS if wrong else 1000) % 2)
        else:
            self.led.value(0)

    def wait(self):
        """until the next turn. A turn that took too long is made up for in the next ones. A knock is fetched and saved the moment it is recorded"""
        self.beat_ms = time.ticks_add(self.beat_ms, LOOP_MS)
        left = time.ticks_diff(self.beat_ms, time.ticks_ms())
        if left < -1000:
            self.beat_ms = time.ticks_ms()
        if left > 60:
            gc.collect()
        while True:
            if self.accel.knocked():
                self.fetch_knock()
            left = time.ticks_diff(self.beat_ms, time.ticks_ms())
            if left <= 0:
                return
            time.sleep_ms(min(left, 2))


def main():
    flight = Flight()
    flight.switch_on()
    flight.beat_ms = time.ticks_ms()
    while True:
        flight.turn()


def run():
    """main(), but whatever stops it (a fault, or Ctrl-C on the bench) switches the heater and the servo off. After a fault the board restarts."""
    try:
        main()
    except Exception as e:
        print("restarting after:", repr(e))
        Pin(PIN_HEATER_PWM, Pin.OUT, value=0)
        Pin(PIN_SERVO_PWM, Pin.IN, None)
        Pin(PIN_SERVO_PWR, Pin.OUT, value=0)
        time.sleep_ms(1000)
        reset()
    finally:
        Pin(PIN_HEATER_PWM, Pin.OUT, value=0)
        Pin(PIN_SERVO_PWM, Pin.IN, None)
        Pin(PIN_SERVO_PWR, Pin.OUT, value=0)


if __name__ == "__main__":
    run()
