"""
CanSat Team Verticality - Onboard Sensor Drivers (MicroPython / RP2040)
Target Hardware: Custom RP2040 CanSat Avionics & Bioluminescence Payload PCB
Sensors:
  - BMP280 Barometric Pressure & Temperature Sensor (SPI1, CS=GP11)
  - ADXL375 +-200g High-G MEMS Accelerometer (SPI1, CS=GP13, INT1=GP22)
  - 2x TSL2591 Ultra-High-Sensitivity Digital Light Sensors (I2C0 GP4/GP5 & I2C1 GP6/GP7)
  - 2x 10k NTC Thermistors (ADC1 GP27 & ADC2 GP28) + Battery Divider (ADC0 GP26)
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

    def __init__(self, spi, cs_pin, sea_level_hpa=1013.25):
        self.spi = spi
        self.cs = cs_pin
        self.cs.value(1)
        self.sea_level_hpa = sea_level_hpa
        self.t_fine = 0
        chip = self._read_regs(self.REG_ID, 1)[0]
        if chip not in (0x56, 0x57, 0x58, 0x60):  # BMP280 (samples, final) or BME280; 0x00 or 0xFF means nothing answered
            raise OSError("no BMP280 on this chip select (id 0x%02X)" % chip)
        self._load_calibration()
        # Normal mode, Temp oversampling x2, Pressure oversampling x16
        self._write_reg(self.REG_CTRL_MEAS, 0x57)
        # Standby 0.5 ms, IIR filter coeff 16
        self._write_reg(self.REG_CONFIG, 0x10)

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
        if (data[0], data[1], data[2]) == (0x80, 0, 0):
            raise OSError("BMP280 has no measurement yet")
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
        if not 300.0 < press_hpa < 1200.0:
            raise OSError("BMP280 pressure out of range")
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
    BEFORE = 8               # readings kept from before the knock, of the 32 the chip holds

    def __init__(self, spi, cs_pin, shock_threshold_g=15.0):
        self.spi = spi
        self.cs = cs_pin
        self.cs.value(1)
        self.off = (0.0, 0.0, 0.0)  # what each axis reads too much, see zero()
        # 4-wire SPI, active-high interrupt, right-justified
        self._write_reg(self.REG_DATA_FORMAT, 0x0B)
        # A landing knock is over in 3 to 5 ms and the main loop looks about 5 times a second, so it would nearly always miss it.
        # The chip records by itself instead: 3200 readings a second (needs SPI at 2 MHz or more), and when one axis passes
        # shock_threshold_g it keeps 32 of them, 10 ms, until take_shock() fetches them (datasheet: trigger mode)
        self._write_reg(self.REG_BW_RATE, 0x0F)
        self._write_reg(self.REG_THRESH_ACT, max(1, min(255, int(shock_threshold_g / 0.78))))  # 780 mg/LSB
        self._write_reg(self.REG_ACT_CTL, 0x70)  # any of the three axes, compared directly
        self._write_reg(self.REG_INT_MAP, 0x00)  # to INT1, which sets off the recorder
        self._write_reg(self.REG_INT_ENABLE, 0x10)  # ACTIVITY only
        # Enter measurement mode
        self._write_reg(self.REG_POWER_CTL, 0x08)
        self._arm()

    def _arm(self):
        self._read_regs(self.REG_INT_SOURCE, 1)  # clears the last knock
        self._write_reg(self.REG_FIFO_CTL, 0x00)
        self._write_reg(self.REG_FIFO_CTL, 0xC0 | self.BEFORE)

    def zero(self, n=20):
        """Call once at switch-on, with the can still and upright. Each axis may read up to 6 g too much or too little (datasheet), which is
        more than the 4 g that count as a knock. This measures how much, and read_accel_g() takes it off from then on."""
        sums = [0, 0, 0]
        for _ in range(n):
            for i, v in enumerate(struct.unpack("<hhh", self._read_regs(self.REG_DATAX0, 6))):
                sums[i] += v
            time.sleep_ms(5)
        x, y, z = [s / n * self.SCALE_G_PER_LSB for s in sums]
        self.off = (x, y, z + 1.0)  # the chip hangs face down, so standing still its z axis should read -1 g

    def take_shock(self):
        """The 32 readings round the last knock, in g and 0.3125 ms apart, or None if there was none. Starts listening again.
        The chip stops at 200 g on each axis, so a harder knock shows as a flat top: its length then says how hard it was
        (average g = speed at touchdown / 9.81 / length in seconds)."""
        status = self._read_regs(self.REG_FIFO_STATUS, 1)[0]
        if not status & 0x80:
            return None
        n = status & 0x3F
        if n < 32:          # still filling up: 10 ms at most, fetched next time round
            return None
        rows = [self.read_accel_g()[3] for _ in range(n)]
        self._arm()
        return rows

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
        """Return (ax_g, ay_g, az_g, mag_g)."""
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
        self._write_reg(self.REG_ENABLE, 0x03)  # PON | AEN
        self._write_reg(self.REG_CONTROL, self.gain | self.atime)

    def _write_reg(self, reg, val):
        self.i2c.writeto_mem(self.I2C_ADDR, self.CMD_BIT | reg, bytes([val]))

    def read_raw_and_lux(self):
        """Return (ch0_full, ch1_ir, visible_counts, millilux)."""
        buf = self.i2c.readfrom_mem(self.I2C_ADDR, self.CMD_BIT | self.REG_C0DATAL, 4)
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
    """
    raw = adc_obj.read_u16()
    return (raw / 65535.0) * vref * divider_ratio
