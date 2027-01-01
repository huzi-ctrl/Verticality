"""
CanSat Team Verticality - Onboard Sensor Drivers (MicroPython / RP2040)
Target Hardware: Custom RP2040 CanSat Avionics & Bioluminescence Payload PCB
Sensors:
  - BMP280 Barometric Pressure & Temperature Sensor (SPI1, CS=GP11)
  - ADXL375 +-200g High-G MEMS Accelerometer (SPI1, CS=GP13, INT1=GP22)
  - 2x TSL2591 Ultra-High-Sensitivity Digital Light Sensors (I2C0 GP4/GP5 & I2C1 GP6/GP7)
  - 2x 10k NTC Thermistors (ADC1 GP27 & ADC2 GP28) + Battery Divider (ADC0 GP26)
Every driver checks that the right chip answers and reads its settings back. Whatever isn't right raises OSError, and parts.py deals with that.
The first two share their wires. The ADXL375 listens for I2C on them while it isn't selected (its data sheet, "Preventing Bus Traffic Errors"), so never
send 0x3A, 0x3B, 0xA6 or 0xA7 to the BMP280.
"""

import math
import struct
import time


class BMP280_SPI:
    """SPI driver for Bosch BMP280 barometric pressure/altitude sensor."""

    REG_ID = 0xD0
    REG_RESET = 0xE0
    REG_STATUS = 0xF3
    REG_CTRL_MEAS = 0xF4
    REG_CONFIG = 0xF5
    REG_PRESS_MSB = 0xF7
    REG_CALIB = 0x88
    CTRL_MEAS = 0x57    # normal mode, temperature oversampling x2, pressure oversampling x16
    CONFIG = 0x10       # standby 0.5 ms, IIR filter coefficient 16

    def __init__(self, spi, cs_pin, sea_level_hpa=1013.25):
        self.spi = spi
        self.cs = cs_pin
        self.cs.value(1)
        self.sea_level_hpa = sea_level_hpa
        self.t_fine = 0
        chip = self._read_regs(self.REG_ID, 1)[0]
        if chip not in (0x56, 0x57, 0x58, 0x60):  # BMP280 (samples, final) or BME280; 0x00 or 0xFF means nothing answered
            raise OSError("no BMP280 on this chip select (id 0x%02X)" % chip)
        self._write_reg(self.REG_RESET, 0xB6)
        time.sleep_ms(5)
        self._load_calibration()
        # The filter first, while the chip still sleeps: once it measures it may ignore this register (data sheet, 4.3.6)
        self._write_reg(self.REG_CONFIG, self.CONFIG)
        self._write_reg(self.REG_CTRL_MEAS, self.CTRL_MEAS)
        if not self.settings_ok():
            raise OSError("the BMP280 doesn't keep its settings")

    def _read_regs(self, reg, length):
        buf = bytearray(length)
        self.cs.value(0)
        self.spi.write(bytes([reg | 0x80]))
        self.spi.readinto(buf)
        self.cs.value(1)
        return buf

    def _write_reg(self, reg, val):
        self.cs.value(0)
        self.spi.write(bytes([reg & 0x7F, val & 0xFF]))
        self.cs.value(1)

    def settings_ok(self):
        return self._read_regs(self.REG_CTRL_MEAS, 2) == bytes([self.CTRL_MEAS, self.CONFIG])

    def _load_calibration(self):
        raw = self._read_regs(self.REG_CALIB, 24)
        (
            self.dig_T1,
            self.dig_T2,
            self.dig_T3,
            self.dig_P1,
            self.dig_P2,
            self.dig_P3,
            self.dig_P4,
            self.dig_P5,
            self.dig_P6,
            self.dig_P7,
            self.dig_P8,
            self.dig_P9,
        ) = struct.unpack("<HhhHhhhhhhhh", raw)

    def wait_ready(self, timeout_ms=500):
        """The first measurement takes about 40 ms after switch-on. Until then the chip returns a fixed value (0x80000),
        which reads as a height of more than 1 km, so nothing may use it."""
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < timeout_ms:
            d = self._read_regs(self.REG_PRESS_MSB, 6)
            if (d[0], d[1], d[2]) != (0x80, 0, 0) and (d[3], d[4], d[5]) != (0x80, 0, 0):
                return True
            time.sleep_ms(5)
        return False

    def read(self):
        """Return (temperature_c, pressure_hpa, altitude_m). Raises OSError if the reading can't be real."""
        data = self._read_regs(self.REG_PRESS_MSB, 6)
        if (data[0], data[1], data[2]) == (0x80, 0, 0):          # also what a chip shows that has lost its power for a moment
            raise OSError("BMP280 has no measurement")
        adc_p = (data[0] << 12) | (data[1] << 4) | (data[2] >> 4)
        adc_t = (data[3] << 12) | (data[4] << 4) | (data[5] >> 4)

        var1 = (adc_t / 16384.0 - self.dig_T1 / 1024.0) * self.dig_T2
        var2 = ((adc_t / 131072.0 - self.dig_T1 / 8192.0) ** 2) * self.dig_T3
        self.t_fine = int(var1 + var2)
        temp_c = (var1 + var2) / 5120.0

        var1 = (self.t_fine / 2.0) - 64000.0
        var2 = var1 * var1 * self.dig_P6 / 32768.0
        var2 = var2 + var1 * self.dig_P5 * 2.0
        var2 = (var2 / 4.0) + (self.dig_P4 * 65536.0)
        var1 = (self.dig_P3 * var1 * var1 / 524288.0 + self.dig_P2 * var1) / 524288.0
        var1 = (1.0 + var1 / 32768.0) * self.dig_P1
        if var1 == 0:
            raise OSError("BMP280 calibration is empty")
        p = 1048576.0 - adc_p
        p = ((p - (var2 / 4096.0)) * 6250.0) / var1
        var1 = self.dig_P9 * p * p / 2147483648.0
        var2 = p * self.dig_P8 / 32768.0
        p = p + (var1 + var2 + self.dig_P7) / 16.0
        press_hpa = p / 100.0
        if not 300.0 < press_hpa < 1200.0 or not -45.0 < temp_c < 90.0:
            raise OSError("BMP280 reading out of range")
        altitude_m = 44330.0 * (1.0 - (press_hpa / self.sea_level_hpa) ** 0.1903)
        return temp_c, press_hpa, altitude_m


class ADXL375_SPI:
    """SPI driver for Analog Devices ADXL375 +-200g 3-axis accelerometer."""

    REG_DEVID = 0x00
    REG_THRESH_ACT = 0x24
    REG_ACT_CTL = 0x27
    REG_BW_RATE = 0x2C
    REG_POWER_CTL = 0x2D
    REG_INT_ENABLE = 0x2E
    REG_INT_MAP = 0x2F
    REG_INT_SOURCE = 0x30
    REG_DATA_FORMAT = 0x31
    REG_DATAX0 = 0x32
    REG_FIFO_CTL = 0x38
    REG_FIFO_STATUS = 0x39

    SCALE_G_PER_LSB = 0.049  # 49 mg/LSB typical for ADXL375
    FULL_LSB = 4060          # 199 g on one axis: the chip stops at 200
    BEFORE = 8               # readings kept from before the knock, of the 32 the chip holds
    STEP_MS = 0.3125         # between two of them

    def __init__(self, spi, cs_pin, shock_threshold_g=15.0):
        self.spi = spi
        self.cs = cs_pin
        self.cs.value(1)
        self.off = (0.0, 0.0, 0.0)  # what each axis reads too much, see zero()
        self.last = None                    # after a new start it has to show two different readings before it counts as alive
        self.same = 1
        self.alive = False
        self.rate = 0x0F
        chip = self._read_regs(self.REG_DEVID, 1)[0]
        if chip != 0xE5:
            raise OSError("no ADXL375 on this chip select (id 0x%02X)" % chip)
        # The chip works in one of two ways.
        # listen(): for the flight. A landing knock is over in 3 to 5 ms and the main loop looks 5 times a second, so it would nearly always miss it.
        #   The chip records by itself instead: 3200 readings a second (needs SPI at 2 MHz or more), and when one axis passes
        #   shock_threshold_g it keeps 32 of them, 10 ms, until shock_raw() fetches them (datasheet: trigger mode)
        # watch(): for the pad and the launch. 100 readings a second without a gap; read_batch() fetches what has come in since (datasheet: stream mode)
        self._write_reg(self.REG_POWER_CTL, 0x00)     # standby while it is set up
        setup = (
            (self.REG_DATA_FORMAT, 0x0B),             # 4-wire SPI, active-high interrupt, right-justified
            (self.REG_BW_RATE, 0x0F),
            (self.REG_THRESH_ACT, max(1, min(255, int(shock_threshold_g / 0.78)))),  # 780 mg/LSB
            (self.REG_ACT_CTL, 0x70),                 # any of the three axes, compared directly
            (self.REG_INT_MAP, 0x00),                 # to INT1, which sets off the recorder
            (self.REG_INT_ENABLE, 0x10),              # ACTIVITY only
            (self.REG_POWER_CTL, 0x08),               # measure
        )
        for reg, val in setup:
            self._write_reg(reg, val)
        for reg, val in setup:
            if self._read_regs(reg, 1)[0] != val:
                raise OSError("the ADXL375 doesn't keep its settings (register 0x%02X)" % reg)
        self._arm()

    def settings_ok(self):
        """still there, and still set up? A chip that lost its power for a moment sleeps and shows zeros, which would look like weightlessness"""
        return self._read_regs(self.REG_DEVID, 1)[0] == 0xE5 and self._read_regs(self.REG_BW_RATE, 3) == bytes([self.rate, 0x08, 0x10])

    def listen(self):
        self.rate = 0x0F
        self._write_reg(self.REG_BW_RATE, self.rate)
        self._arm()

    def watch(self):
        self.rate = 0x0A
        self._write_reg(self.REG_BW_RATE, self.rate)
        self._write_reg(self.REG_FIFO_CTL, 0x00)
        self._write_reg(self.REG_FIFO_CTL, 0x80)

    def read_batch(self):
        """In watch() mode: every reading since the last call, in g, 10 ms apart, the oldest first. The chip keeps 32, so call it at least three times a second."""
        if not self.settings_ok():
            raise OSError("the ADXL375 doesn't answer")
        out, k, (ox, oy, oz), alike = [], self.SCALE_G_PER_LSB, self.off, True
        for _ in range(self._read_regs(self.REG_FIFO_STATUS, 1)[0] & 0x3F):
            raw = bytes(self._read_regs(self.REG_DATAX0, 6))
            alike = alike and (self.last is None or raw == self.last)
            self.alive = self.alive or not alike
            self.last = raw
            x, y, z = struct.unpack("<hhh", raw)
            x, y, z = x * k - ox, y * k - oy, z * k - oz
            out.append(math.sqrt(x * x + y * y + z * z))
        if alike and len(out) > 5:
            raise OSError("ADXL375 stuck")
        return out

    def _arm(self):
        self._read_regs(self.REG_INT_SOURCE, 1)  # clears the last knock
        self._write_reg(self.REG_FIFO_CTL, 0x00)
        self._write_reg(self.REG_FIFO_CTL, 0xC0 | self.BEFORE)

    def zero(self, n=64):
        """Call once at switch-on, with the can still and upright. Each axis may read up to 6 g too much or too little (datasheet), which is
        more than the 4 g that count as a push. This measures how much, and everything below takes it off from then on."""
        sums = [0, 0, 0]
        for _ in range(n):
            for i, v in enumerate(struct.unpack("<hhh", self._read_regs(self.REG_DATAX0, 6))):
                sums[i] += v
            time.sleep_ms(2)
        x, y, z = [s / n * self.SCALE_G_PER_LSB for s in sums]
        self.off = (x, y, z + 1.0)  # the chip hangs face down, so standing still its z axis should read -1 g
        return self.off

    def read_steady_g(self, n=8):
        """How hard it is pulled right now, in g: the mean of n readings, 3 ms or so, or 10 for 32. One reading alone flickers by about 0.25 g on each axis, too much to tell
        weightless from not. Raises OSError if the chip has gone, has forgotten its settings, or gives the same numbers again and again."""
        if not self.settings_ok():
            raise OSError("the ADXL375 doesn't answer")
        sx = sy = sz = 0
        alike = True
        for _ in range(n):
            if n > 8:
                time.sleep_us(150)          # a new one comes every 312 us. Eight are always waiting
            raw = bytes(self._read_regs(self.REG_DATAX0, 6))
            alike = alike and (self.last is None or raw == self.last)
            self.last = raw
            x, y, z = struct.unpack("<hhh", raw)
            sx += x
            sy += y
            sz += z
        self.same = self.same + 1 if alike else 0
        if self.same >= 2:
            raise OSError("ADXL375 stuck")
        k = self.SCALE_G_PER_LSB / n
        ax, ay, az = sx * k - self.off[0], sy * k - self.off[1], sz * k - self.off[2]
        return math.sqrt(ax * ax + ay * ay + az * az)

    def shock_raw(self):
        """The 32 readings round the last knock as 192 raw bytes, or None if there was none or it is still being recorded (7.5 ms). Starts listening again."""
        status = self._read_regs(self.REG_FIFO_STATUS, 1)[0]
        if not status & 0x80 or status & 0x3F < 32:
            return None
        buf = bytearray(192)
        view = memoryview(buf)
        ask = bytes([self.REG_DATAX0 | 0xC0])
        cs, write, read = self.cs.value, self.spi.write, self.spi.readinto
        for i in range(0, 192, 6):
            cs(0)
            write(ask)
            read(view[i:i + 6])
            cs(1)
        self._arm()
        return buf

    @classmethod
    def shock_g(cls, raw, off=(0.0, 0.0, 0.0)):
        """(32 readings in g, how many of them hit the chip's limit of 200 g on some axis). Raw bytes from shock_raw().
        A knock that hits the limit was harder than its highest number: its length then says how hard
        (average g = speed at touchdown / 9.81 / length in seconds)."""
        k, full, out = cls.SCALE_G_PER_LSB, 0, []
        for i in range(0, 192, 6):
            x, y, z = struct.unpack("<hhh", raw[i:i + 6])
            if max(abs(x), abs(y), abs(z)) >= cls.FULL_LSB:
                full += 1
            ax, ay, az = x * k - off[0], y * k - off[1], z * k - off[2]
            out.append(math.sqrt(ax * ax + ay * ay + az * az))
        return out, full

    def take_shock(self):
        """The same as a plain list of 32 readings in g, or None."""
        raw = self.shock_raw()
        return None if raw is None else self.shock_g(raw, self.off)[0]

    def _write_reg(self, reg, val):
        self.cs.value(0)
        self.spi.write(bytes([reg & 0x3F, val & 0xFF]))
        self.cs.value(1)

    def _read_regs(self, reg, length):
        buf = bytearray(length)
        cmd = (reg & 0x3F) | 0x80 | (0x40 if length > 1 else 0x00)
        self.cs.value(0)
        self.spi.write(bytes([cmd]))
        self.spi.readinto(buf)
        self.cs.value(1)
        return buf

    def read_accel_g(self):
        """Return (ax_g, ay_g, az_g, mag_g) of a single reading."""
        raw = self._read_regs(self.REG_DATAX0, 6)
        x, y, z = struct.unpack("<hhh", raw)
        ax = x * self.SCALE_G_PER_LSB - self.off[0]
        ay = y * self.SCALE_G_PER_LSB - self.off[1]
        az = z * self.SCALE_G_PER_LSB - self.off[2]
        mag = math.sqrt(ax * ax + ay * ay + az * az)
        return ax, ay, az, mag


class TSL2591_I2C:
    """I2C driver for AMS TSL2591 high-dynamic-range digital light sensor (bioluminescence)."""

    I2C_ADDR = 0x29
    CMD_BIT = 0xA0
    REG_ENABLE = 0x00
    REG_CONTROL = 0x01
    REG_ID = 0x12
    REG_STATUS = 0x13
    REG_C0DATAL = 0x14

    GAIN_LOW = 0x00   # 1x
    GAIN_MED = 0x10   # 25x
    GAIN_HIGH = 0x20  # 428x
    GAIN_MAX = 0x30   # 9876x (used for dark-chamber bioluminescence detection)

    ATIME_100MS = 0x00
    ATIME_200MS = 0x01
    ATIME_400MS = 0x03
    ATIME_600MS = 0x05

    def __init__(self, i2c, gain=GAIN_MAX, atime=ATIME_200MS):
        self.i2c = i2c
        self.gain = gain
        self.atime = atime
        if self._read_regs(self.REG_ID, 1)[0] != 0x50:
            raise OSError("no TSL2591 on these wires")
        self._write_reg(self.REG_ENABLE, 0x03)  # PON | AEN
        self._write_reg(self.REG_CONTROL, self.gain | self.atime)
        if not self.settings_ok():
            raise OSError("the TSL2591 doesn't keep its settings")

    def _write_reg(self, reg, val):
        self.i2c.writeto_mem(self.I2C_ADDR, self.CMD_BIT | reg, bytes([val]))

    def _read_regs(self, reg, length):
        return self.i2c.readfrom_mem(self.I2C_ADDR, self.CMD_BIT | reg, length)

    def settings_ok(self):
        """a chip that lost its power for a moment is off, and an off chip reads 0, just like darkness"""
        return self._read_regs(self.REG_ENABLE, 2) == bytes([0x03, self.gain | self.atime])

    def read(self):
        """Return (visible_counts, too_bright), or None while the first measurement isn't finished."""
        if not self.settings_ok():
            raise OSError("the TSL2591 has forgotten its settings")
        status, ch0, ch1 = struct.unpack("<BHH", self._read_regs(self.REG_STATUS, 5))
        if not status & 1:
            return None
        most = 36863 if self.atime == self.ATIME_100MS else 65535
        return max(0, ch0 - ch1), ch0 >= most or ch1 >= most

    def read_raw_and_lux(self):
        """Return (ch0_full, ch1_ir, visible_counts, millilux)."""
        buf = self._read_regs(self.REG_C0DATAL, 4)
        ch0, ch1 = struct.unpack("<HH", buf)
        visible = max(0, ch0 - ch1)

        atime_ms = (self.atime + 1) * 100.0
        gain_map = {0x00: 1.0, 0x10: 25.0, 0x20: 428.0, 0x30: 9876.0}
        again = gain_map.get(self.gain, 9876.0)
        cpl = (atime_ms * again) / 408.0
        if ch0 == 0xFFFF or ch1 == 0xFFFF or cpl <= 0:
            return ch0, ch1, visible, -1.0
        lux = (((ch0 - ch1)) * (1.0 - (ch1 / ch0 if ch0 > 0 else 0.0))) / cpl
        return ch0, ch1, visible, max(0.0, lux * 1000.0)


def read_ntc_temp_c(adc_obj, r_pullup=10000.0, r0=10000.0, beta=3950.0, t0_c=25.0):
    """
    Read 10k NTC thermistor connected between ADC pin and GND with 10k pull-up to +3V3.
    Schematic nets:
      - /NTC_A (GP27 / ADC1): R13 (10k pull-up), C23 (100nF filter), TH1 (10k NTC)
      - /NTC_B (GP28 / ADC2): R14 (10k pull-up), C24 (100nF filter), TH2 (10k NTC)
    Returns None if the thermistor is unplugged or shorted (outside about -35 to +100 C).
    """
    raw = adc_obj.read_u16()
    if not 4000 < raw < 62500:
        return None
    r_ntc = r_pullup * (raw / (65535.0 - raw))
    inv_t = (1.0 / (t0_c + 273.15)) + (1.0 / beta) * math.log(r_ntc / r0)
    return (1.0 / inv_t) - 273.15


def read_battery_voltage(adc_obj, vref=3.3, divider_ratio=2.0):
    """
    Read Li-Ion battery voltage via R15 (100k) / R16 (100k) 2:1 divider on GP26 (ADC0).
    The board's 3.3 V is the ruler. Once the battery is under about 3.4 V that ruler shrinks too, and the reading stays at about 3.4 to 3.5 V.
    """
    raw = adc_obj.read_u16()
    return (raw / 65535.0) * vref * divider_ratio
