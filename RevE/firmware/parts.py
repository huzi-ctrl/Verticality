"""
The can's parts as the flight code sees them. Any of them may fail: one that doesn't answer, or keeps repeating itself, costs its own readings and never
the flight, is set up again every second or two, and shows up as a bit of "health" (settings.py) in every packet and every line of the log.
"""

import os
import struct
import time
from machine import PWM, Pin
from sensors import ADXL375_SPI, BMP280_SPI, TSL2591_I2C
from settings import *
from sx1278 import SX1278


# ---------------- sensors ----------------
class Baro:
    """Pressure sensor. read() gives (temperature in C, pressure in Pa), or None if there is nothing fresh and real."""

    SAME = 5            # this many times exactly the same number: it is stuck. Air never holds that still, the last digits always flicker

    def __init__(self, spi, cs):
        self.spi, self.cs, self.dev = spi, cs, None
        self.fault = NO_PRESS
        self.next_ms = time.ticks_ms()
        self.last, self.same, self.bad = None, 0, 0

    def read(self):
        now = time.ticks_ms()
        if self.dev is None:
            if time.ticks_diff(now, self.next_ms) < 0:
                return None
            self.next_ms = time.ticks_add(now, 1000)
            try:
                dev = BMP280_SPI(self.spi, self.cs)
                if not dev.wait_ready(120):
                    raise OSError("BMP280 doesn't measure")
                self.dev, self.bad = dev, 0
            except Exception as e:
                print("pressure sensor:", e)
                self.fault = NO_PRESS
                return None
        try:
            temp_c, hpa, _ = self.dev.read()
        except Exception as e:
            self.fault = NO_PRESS
            self.bad += 1
            if self.bad >= 3:           # not just one bad reading: set it up again
                print("pressure sensor:", e)
                self.dev = None
            return None
        self.bad = 0
        self.same = self.same + 1 if (temp_c, hpa) == self.last else 0
        self.last = (temp_c, hpa)
        if self.same >= self.SAME - 1:
            if self.same % 5 == 4:
                print("pressure sensor stuck at", self.last)
                self.dev = None
            self.fault = STUCK_PRESS
            return None
        self.fault = 0
        return temp_c, hpa * 100.0


class Accel:
    """Accelerometer. On the pad and during the launch it watches: batch() gives every reading since the last turn, 100 a second, without a gap.
    In flight it listens for knocks, which it records by itself: knocked() and fetch(). pull() then gives how hard it is pulled right now, in g.
    None: no answer."""

    def __init__(self, spi, cs):
        self.spi, self.cs, self.dev = spi, cs, None
        self.off = (0.0, 0.0, 0.0)
        self.int1 = Pin(PIN_IMU_INT1, Pin.IN, Pin.PULL_DOWN)
        self.fault = NO_ACC
        self.next_ms = time.ticks_ms()
        self.watching = False

    def watch(self, on=True):
        """True: the pad and the launch. False: the flight"""
        if on != self.watching:
            self.watching = on
            if self.dev is not None:
                try:
                    self.dev.watch() if on else self.dev.listen()
                except Exception as e:
                    self.failed(e)

    def ready(self):
        if self.dev is None:
            now = time.ticks_ms()
            if time.ticks_diff(now, self.next_ms) < 0:
                return False
            self.next_ms = time.ticks_add(now, 1000)
            try:
                dev = ADXL375_SPI(self.spi, self.cs, shock_threshold_g=SHOCK_G)
                dev.off = self.off
                if self.watching:
                    dev.watch()
                self.dev = dev
            except Exception as e:
                print("accelerometer:", e)
                self.fault = NO_ACC
        return self.dev is not None

    def failed(self, e):
        print("accelerometer:", e)
        self.fault = STUCK_ACC if "stuck" in str(e) else NO_ACC
        self.dev = None
        return None

    def zero(self):
        """still and upright: call this only then. True if it worked. It looks four times within 0.3 s: if that doesn't agree, somebody is moving the can, and a zero
        taken then would make standing still feel like floating later on. Then the old zero stays"""
        if self.ready():
            try:
                old, looks = self.off, []
                for _ in range(4):
                    looks.append(self.dev.zero(32))
                if max(max(q) - min(q) for q in zip(*looks)) > ZERO_G:
                    self.use_zero(old)
                    print("the can is being moved: the accelerometer's zero has to wait until it is still")
                    return False
                self.use_zero(tuple(sum(q) / 4 for q in zip(*looks)))
                print("accelerometer reads %.1f, %.1f, %.1f g too much on x, y, z. Taken off" % self.off)
                return True
            except Exception as e:
                self.failed(e)
        return False

    def use_zero(self, off):
        self.off = off
        if self.dev is not None:
            self.dev.off = off

    def pull(self, n=8):
        """the mean of n readings. 32 take 10 ms and are good enough to tell whether it stands still"""
        if not self.ready():
            return None
        try:
            g = self.dev.read_steady_g(n)
            self.fault = 0
            return g
        except Exception as e:
            return self.failed(e)

    def batch(self):
        if not self.ready():
            return None
        try:
            q = self.dev.read_batch()
            if not self.dev.alive:          # it has to show two different readings first
                return None
            self.fault = 0
            return q
        except Exception as e:
            return self.failed(e)

    def knocked(self):
        return self.dev is not None and not self.watching and self.int1.value() == 1

    def again(self):
        """forget what is being recorded and listen for the next knock"""
        try:
            self.dev.listen()
        except Exception as e:
            self.failed(e)

    def fetch(self):
        """192 raw bytes once a knock is recorded in full, else None"""
        if self.dev is None or self.watching:
            return None
        try:
            return self.dev.shock_raw()
        except Exception as e:
            return self.failed(e)


class Light:
    """One light sensor. look() once a turn: counts is what it sees now, or None. peak: the most since the last packet. flashes: how often it saw one.
    Too bright to measure is neither a peak nor a flash. glare says so, and stays until the next packet has carried it to the ground."""

    def __init__(self, i2c, name, no_answer, too_bright):
        self.i2c, self.name, self.dev = i2c, name, None
        self.no_answer, self.too_bright = no_answer, too_bright
        self.fault = no_answer
        self.next_ms = time.ticks_ms()
        self.counts = self.peak = self.dark = None
        self.flashes, self.lit, self.glare = 0, False, 0

    def sent(self):
        """a packet has taken the peak along"""
        self.peak, self.glare = None, 0

    def look(self):
        now = time.ticks_ms()
        self.counts = None
        try:
            if self.dev is None:
                if time.ticks_diff(now, self.next_ms) < 0:
                    return
                self.dev = TSL2591_I2C(self.i2c)
            seen = self.dev.read()
        except Exception as e:
            print("light sensor", self.name + ":", e)
            self.dev, self.fault, self.next_ms = None, self.no_answer, time.ticks_add(now, 2000)
            return
        if seen is None:                # its first measurement isn't finished
            return
        n, full = seen
        self.fault = self.too_bright if full else 0
        self.glare |= self.fault
        if full:                        # both halves of the sensor stop at the same number, so their difference would look like darkness
            return
        self.counts = n
        self.peak = n if self.peak is None else max(self.peak, n)
        # a flash is a reading well above the dark level, which is followed slowly
        if self.dark is None:
            self.dark = min(n, 100)
        if n >= self.dark + FLASH_COUNTS:
            if not self.lit:
                self.flashes = min(255, self.flashes + 1)
            self.lit = True
        else:
            self.lit = self.lit and n >= self.dark + FLASH_COUNTS // 2
            self.dark += (n - self.dark) * 0.05


# ---------------- the servo that lets the legs go ----------------
class LegServo:
    """Between moves its power is cut (Q2 opens its ground wire) and its signal pin is left open, or its electronics would feed themselves through that wire."""

    def __init__(self):
        self.pwr = Pin(PIN_SERVO_PWR, Pin.OUT, value=0)
        self.pwm = None
        Pin(PIN_SERVO_PWM, Pin.IN, None)
        self.since = None

    def to(self, angle_deg):
        us = int(500 + max(0.0, min(180.0, angle_deg)) / 180.0 * 2000)
        self.pwr.value(1)
        if self.pwm is None:
            self.pwm = PWM(Pin(PIN_SERVO_PWM))      # a new one each time: PWM.init() doesn't take the pin back
            self.pwm.freq(50)
        self.pwm.duty_ns(us * 1000)
        self.since = time.ticks_ms()

    def off(self):
        if self.pwm is not None:
            self.pwm.deinit()
            self.pwm = None
        Pin(PIN_SERVO_PWM, Pin.IN, None)
        self.pwr.value(0)
        self.since = None


# ---------------- radio ----------------
class AirTime:
    """How long the radio has sent in the last hour, in 13 slices of five minutes. No fault may push it over the legal limit, and no restart either: once a
    minute the slices go into the small file "air". Nobody knows how long the power was off, so none of that is taken off."""

    FILE = "air"

    def __init__(self):
        self.slices, self.turn_ms = self.load(), time.ticks_ms()
        self.saved_ms = self.turn_ms

    def load(self):
        try:
            with open(self.FILE) as f:
                q = [int(v) for v in f.read().split()]
        except OSError:
            return [0] * 13                 # a new board
        except ValueError:
            q = []
        if len(q) != 14 or sum(q[:13]) != q[13] or min(q) < 0:
            return [20_000] * 13            # can't be read: then it may have been sending for an hour, as on the pad
        q[12] += 5_000                      # the last minute wasn't saved
        return q[:13]

    def keep(self):
        """call it often. Not in flight, where a slow memory chip could hold up a packet"""
        now = time.ticks_ms()
        if time.ticks_diff(now, self.saved_ms) < 60_000:
            return
        self.saved_ms = now
        try:
            with open(self.FILE, "w") as f:
                f.write(" ".join(str(v) for v in self.slices + [sum(self.slices)]))
        except OSError as e:
            print("air time not saved:", e)

    def free(self, ms):
        while time.ticks_diff(time.ticks_ms(), self.turn_ms) >= 300_000:
            self.turn_ms = time.ticks_add(self.turn_ms, 300_000)
            self.slices.pop(0)
            self.slices.append(0)
        return sum(self.slices) + ms <= AIR_MS_PER_HOUR

    def add(self, ms):
        self.slices[-1] += ms


class FlightRadio:
    """The Ra-02. After landing it is the only way to find the can, so it is checked before every packet and set up again if need be.
    A packet goes out while the program carries on: busy() asks the chip whether it is through."""

    MS = {False: 134, True: 992}        # on the air: a packet, a beacon

    def __init__(self, spi):
        self.spi, self.dev, self.air = spi, None, AirTime()
        self.until, self.good, self.bad = None, 0, 0
        self.start()
        self.fault = 0 if self.dev else NO_RADIO

    def start(self):
        self.dev = None
        try:
            self.dev = SX1278(
                self.spi,
                cs=Pin(PIN_RA_CS, Pin.OUT, value=1),
                rst=Pin(PIN_RA_RESET, Pin.OUT, value=1),
                dio0=Pin(PIN_RA_DIO0, Pin.IN),
                freq_mhz=LORA_FREQ_MHZ,
                tx_power_dbm=LORA_TX_DBM,
            )
            print("LoRa channel %d: %.3f MHz, %+d dBm" % (LORA_CHANNEL, LORA_FREQ_MHZ, LORA_TX_DBM))
        except Exception as e:
            print("radio:", e)

    def busy(self):
        """True while a packet is going out. Once it is over: did the chip say that it went? If not, it is set up again before the next one"""
        if self.until is None:
            return False
        try:
            done = self.dev.tx_done()
        except Exception:
            done = False
        if not done and time.ticks_diff(self.until, time.ticks_ms()) > 0:
            return True
        self.until = None
        if done:
            self.good += 1
            self.fault = 0
        else:
            self.bad += 1
            self.fault = NO_RADIO
            self.dev = None
            print("radio: packet not confirmed, %d so far" % self.bad)
        return False

    def send(self, packet, slow=False):
        """slow: SF12, for the beacon. False if it didn't even start."""
        ms = self.MS[slow]
        if self.busy() or not self.air.free(ms):
            return False
        try:
            for again in (False, True):
                if self.dev is None or not self.dev.settings_ok():
                    self.fault = NO_RADIO
                    self.start()
                if self.dev is None or not self.dev.may_send():   # a few kHz off can still be heard, and silence can't. But never outside the band, and never too strong
                    if again:
                        return False
                    self.dev = None
                    continue
                self.dev.set_spreading(12 if slow else 8)
                self.dev.start_packet(packet)
                if again or self.dev.settings_ok():
                    break
                self.dev.sleep()               # it lost its settings between the check and the packet: stop within milliseconds, and once more
                self.dev = None
            self.until = time.ticks_add(time.ticks_ms(), ms * 3 // 2 + 60)
            self.air.add(ms)
            return True
        except Exception as e:
            print("radio:", e)
            self.dev, self.fault = None, NO_RADIO
            return False


# ---------------- memory ----------------
class FlightLog:
    """flight_log.csv. If the flash is full or fails, logging stops and the flight goes on.
    A line takes about 60 ms to save. A knock is saved on its own first, in the small file knock.bin, which takes 2 or 3."""

    def __init__(self):
        self.f = self.k = None
        self.fault = NO_LOG
        self.slots = 0
        self.open()

    def open(self):
        try:
            self.f = open("flight_log.csv", "a")
            self.fault = 0
        except OSError as e:
            print("no log file:", e)

    def write(self, *lines, flush=False):
        if self.f is None:
            return False
        try:
            for line in lines:
                self.f.write(line + "\n")
            if flush:
                self.f.flush()
            return True
        except OSError as e:
            print("logging stopped:", e)
            self.f, self.fault = None, NO_LOG
            return False

    def tail(self):
        """battery in mV, vial A and vial B in C and the height in m as in the last line of the log, and the state it was in. Or None"""
        try:
            with open("flight_log.csv", "rb") as f:
                f.seek(max(0, f.seek(0, 2) - 2_000))
                lines = f.read().split(b"\n")[1:-1]
        except (OSError, ValueError):
            return None
        while lines:
            q = lines.pop().split(b",")
            if len(q) > 18 and q[1] in (b"PAD", b"BOOST", b"DESCENT"):
                try:
                    return [float(q[i]) if q[i] else None for i in (11, 5, 6, 13)] + [q[1]]
                except ValueError:
                    return None
            if q[0] not in (b"SHOCK", b"RESTART"):       # the power can go a second time before a line of readings is saved
                return None

    def get_ready(self):
        """creates the small file before the landing, so that saving a knock into it is a single short write"""
        if self.k is None:
            self.k = False
            try:
                self.k = open("knock.bin", "wb")
                self.k.flush()
                self.slots = 2          # a third one wouldn't fit into the part of the flash that needs no erasing first
            except OSError as e:
                print("knock.bin:", e)

    def hurry(self, t_ms, raw):
        if not self.k or self.slots == 0:
            return
        self.slots -= 1
        try:
            self.k.write(struct.pack("<I", t_ms) + raw)
            self.k.flush()
        except OSError as e:
            print("knock.bin:", e)

    def done(self):
        """the knocks are in the log now, so the small file can go. Without a working log it stays"""
        if self.k and self.f is not None:
            try:
                self.k.close()
            except OSError:
                pass
            self.forget()
        self.k = False

    @staticmethod
    def forget():
        try:
            os.remove("knock.bin")
        except OSError:
            pass

    @staticmethod
    def left_over():
        """[(time in ms, raw bytes)] of knocks that were saved just before the power went"""
        try:
            with open("knock.bin", "rb") as f:
                q = f.read()
        except OSError:
            return []
        return [(struct.unpack("<I", q[i:i + 4])[0], q[i + 4:i + 196]) for i in range(0, len(q) - 195, 196)]


def knock_line(t_ms, raw, off):
    """One knock as a line of the log: SHOCK, time in ms, highest reading, how many readings hit the chip's 200 g limit (then the real peak was higher),
    ms above SHOCK_G, speed lost in m/s, steepest rise in g per ms, and the 32 readings, 0.3125 ms apart. If any reading hit the limit, the highest one and the
    speed are only lower limits, and a > in front says so. Returns (line, highest reading, readings at the limit)"""
    g, full = ADXL375_SPI.shock_g(raw, off)
    step = ADXL375_SPI.STEP_MS
    top = max(g)
    lost = sum(v for v in g if v > 10.0) * 9.81 * step / 1000.0
    rise = max(abs(b - a) for a, b in zip(g, g[1:])) / step
    more = ">" if full else ""
    return "SHOCK,%d,%s%.0f,%d,%.1f,%s%.1f,%.0f,%s" % (t_ms, more, top, full, sum(v > SHOCK_G for v in g) * step, more, lost, rise, " ".join("%.0f" % v for v in g)), top, full


RECORD = "flew"


def read_record():
    """What the can was doing when it was last switched off: (phase, air pressure at the pad in Pa, zero of the accelerometer).
    Phases: "" nothing known, "P" on the pad, "B" has felt a rocket's push, "F" in flight, "R" in flight with the legs let go, "L" landed,
    "?" there is a record but it can't be read"""
    try:
        with open(RECORD) as f:
            text = f.read()
    except (OSError, UnicodeError):
        return "", None, None
    try:
        body, seal = text.rsplit(" ", 1)
        q = body.split()
        if int(seal, 16) != crc16_ccitt(body.encode()) or q[0] not in ("P", "B", "F", "R", "L"):
            raise ValueError
        return q[0], float(q[1]) or None, None if q[2] == "-" else (float(q[2]), float(q[3]), float(q[4]))
    except (IndexError, ValueError):
        return "?", None, None


def write_record(phase, pad_pa, off):
    """saved in one go: after a power cut there is either the old record or the new one. The checksum at its end proves it"""
    body = "%s %.0f %s" % (phase, pad_pa, "- - -" if off is None else "%.2f %.2f %.2f" % off)      # off None: the zero isn't known yet
    try:
        with open(RECORD, "w") as f:
            f.write("%s %04X" % (body, crc16_ccitt(body.encode())))
        return True
    except OSError as e:
        print("record not saved:", e)
        return False


# ---------------- packets ----------------
# 34-byte little-endian binary telemetry frame (PDR Appendix D). The two light counts never need more than 16 of their 32 bits, so the upper halves carry
# what is wrong and how many flashes there were. A value that couldn't be measured is sent as a number that can't be real: 0 Pa, -99 C, 65535.
#   0..1   pkt_num             uint16 (H)
#   2      state (bits 0-2), LOCKED, RESTARTED, CONFIRMED, LEGS_TOLD (settings.py)  uint8 (B)
#   3..6   mission_time_ms     uint32 (I)
#   7..10  pressure_pa         uint32 (I)
#   11..12 air_temp_c_x100     int16  (h)
#   13..14 chamber_a_temp_x100 int16  (h)
#   15..16 chamber_b_temp_x100 int16  (h)
#   17..18 light_a, the most since the last packet  uint16 (H)
#   19..20 health              uint16 (H)
#   21..22 light_b             uint16 (H)
#   23, 24 flashes_a, flashes_b, counted since launch  uint8 (B)
#   25..26 peak_accel_g_x10    uint16 (H)
#   27..28 rms_jerk_gps        uint16 (H)
#   29..30 battery_mv          uint16 (H)
#   31     heater_duty_pct     uint8  (B)
#   32..33 crc16               uint16 (H)
TELEM_STRUCT_NO_CRC = "<HBIIhhhHHHBBHHHB"


def crc16_ccitt(data_bytes, poly=0x1021, init_val=0xFFFF):
    """Compute 16-bit CRC-CCITT over data_bytes (bytes 0..31 of the 34-byte frame)."""
    crc = init_val
    for b in data_bytes:
        crc ^= (b & 0xFF) << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ poly) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def whole(v, lowest, highest, missing):
    """a number as it goes into a packet. None: it couldn't be measured"""
    return missing if v is None else max(lowest, min(highest, int(round(v))))


def pack_telemetry_frame(pkt_num, state, mission_time_ms, pressure_pa, air_temp_c, chamber_a_c, chamber_b_c, light_a, light_b, health, flashes_a, flashes_b,
                         peak_accel_g, rms_jerk_gps, vbat_v, heater_pct):
    """Pack the 34-byte frame with CRC-16. None stands for a value that couldn't be measured."""
    cent = lambda c: whole(None if c is None else c * 100.0, -9800, 32767, -9900)
    body = struct.pack(
        TELEM_STRUCT_NO_CRC,
        pkt_num & 0xFFFF,
        state & 0xFF,
        mission_time_ms & 0xFFFFFFFF,
        whole(pressure_pa, 1, 200_000, 0),
        cent(air_temp_c), cent(chamber_a_c), cent(chamber_b_c),
        whole(light_a, 0, 65534, 65535),
        health & 0xFFFF,
        whole(light_b, 0, 65534, 65535),
        flashes_a & 0xFF, flashes_b & 0xFF,
        whole(None if peak_accel_g is None else peak_accel_g * 10.0, 0, 65534, 65535),
        whole(rms_jerk_gps, 0, 65534, 65535),
        whole(vbat_v * 1000.0, 0, 65535, 0),
        whole(heater_pct, 0, 100, 0),
    )
    return body + struct.pack("<H", crc16_ccitt(body))


def pack_beacon(count, vbat_v, minutes):
    """The 10-byte find-me beacon: b"VB", number, battery in mV, minutes since landing, CRC-16."""
    body = b"VB" + struct.pack("<HHH", count & 0xFFFF, max(0, min(65535, int(vbat_v * 1000.0))), min(65535, minutes))
    return body + struct.pack("<H", crc16_ccitt(body))
