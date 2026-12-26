"""
CanSat Team Verticality - Flight Controller & Bioluminescence Payload Firmware

Changed for CAD Rev E on 26 Dec 2026. Tested on a PC against pretend chips and pretend flights (cad/Verticality_CAD_RevE/src/flight_sim.py)
and with the real MicroPython 1.29 on an emulated RP2040, NOT yet on the real board. What is different from the version before:
  - ground level: waits for the pressure sensor's first real measurement, averages 2 s, then follows slow changes on the pad
  - the legs stay locked until the can has really climbed REAL_FLIGHT_M, so a knock on the ground can't open them
  - one odd pressure reading can't open them either: it takes several in a row, and 3 s of coming down
  - power lost and back in mid-air: the fall itself is noticed and the legs open. No working pressure sensor: they open on a timer
  - a broken or loose sensor costs its own readings, not the whole program; a watchdog restarts a program that hangs in flight
  - heater: off if its thermistor is unplugged, with a limit (HEATER_MAX_PCT) in case only one resistor is fitted. It really holds 22 C
    now: before, it eased off too early and settled up to 2 C low
  - servo angles for Rev E's arm and peg, and the legs lock by themselves at switch-on (hold them shut)
  - the accelerometer is zeroed at switch-on: keep the can still and upright for the first 3 s
  - it notices the landing in gusty wind too, where single height readings jump about by metres
  - after landing it logs once every radio frame instead of five times a second, and a full log can't stop the program
  - finding it: after landing it also sends a slow beacon every 20 s, which can still be read when it is ten times weaker, and the servo
    makes a noise every 10 s. Half an hour after landing the heater and the log stop, so that what is left in the battery goes to the beacon.
    The beacon also starts if the landing knocked the power out for a moment (the file "flew" remembers the flight: delete it with the log)
  - the radio is checked before every packet and set up again if a knock made it forget its settings, or if it wasn't there at switch-on
  - a steady beat of 5 turns a second, also while the servo moves, so a frame goes out every second (it was one every 1.2 s)
  - the log is saved every second in flight and with every line near the ground (it was one second out of five), so a crash that kills the power
    costs next to nothing
  - knocks: the accelerometer records them by itself, 3200 readings a second. The loop looks 5 times a second and missed nearly every landing.
    Each knock over SHOCK_G is a line in the log: SHOCK, time in ms, then 32 readings in g, 0.3125 ms apart
Target MCU: Raspberry Pi RP2040 (U1) + W25Q128JVS 16MB QSPI Flash (U2)
Reference Documents:
  - LUSoM Team Verticality PDR (Updated v2)
  - CanSat PCB Design Guide (Team Verticality Rev 2)
Mission Summary:
  - Maintain Chamber A (warmed experimental Pyrocystis fusiformis dinoflagellate culture;
    UK backup species Pyrocystis lunula) at 22.0 +/- 1.0 C using closed-loop PID control
    on an off-board 15 Ohm 2W axial resistor (R8 via Q1 AO3400A on GP8), while Chamber B
    remains an unheated ambient flight control.
  - Measure bioluminescence emission intensity in both dark chambers using dual TSL2591
    sensors (U7 on I2C0 GP4/GP5, U8 on I2C1 GP6/GP7) at 9876x gain.
  - Track ascent, apogee, descent rate, and high-g shock/jerk via BMP280 (SPI1 CS=GP11)
    and ADXL375 +-200g accelerometer (SPI1 CS=GP13, INT1=GP22).
  - Execute the 5-state flight machine (0=SELF_TEST, 1=PAD, 2=BOOST, 3=DESCENT, 4=LANDED):
      * 5 s RAM ring buffer in PAD, flushed to flash upon BOOST trigger (>25 m or >4 g).
      * Pre-touchdown landing leg release in DESCENT via MG90S servo (Q2 on GP9, PWM on GP10)
        when altitude drops below 150.0 m above pad OR 15.0 s after apogee, whichever comes first
        (locked out in SELF_TEST, PAD, and BOOST).
  - Log full-rate CSV telemetry to onboard 16 MB QSPI flash and transmit 34-byte little-endian
    binary LoRa frames with CRC-16-CCITT (SF8, BW125, CR4/5) on LORA_FREQ_MHZ (433.175 MHz by default):
    1 Hz from launch to landing, every 2 s on the pad, every 4 s and a slow beacon every 20 s after landing (UK 10 mW / 10% duty limit).
"""

import math
import struct
import time
from machine import ADC, I2C, PWM, SPI, WDT, Pin, UART, reset
from sensors import ADXL375_SPI, BMP280_SPI, TSL2591_I2C, read_battery_voltage, read_ntc_temp_c
from sx1278 import SX1278

# ==============================================================================
# 1. Exact Schematic Pin Definitions (CanSat.kicad_sch)
# ==============================================================================
PIN_UART_TX = 0       # GP0 -> /RX (TP4 UART debug, MCU TX)
PIN_UART_RX = 1       # GP1 -> /TX (TP5 UART debug, MCU RX)

PIN_INT_A = 2         # GP2 -> /INT_A (U7 TSL2591 Chamber A interrupt)
PIN_INT_B = 3         # GP3 -> /INT_B (U8 TSL2591 Chamber B interrupt)
PIN_I2C0_SDA = 4      # GP4 -> /SDA0  (U7 TSL2591 Chamber A)
PIN_I2C0_SCL = 5      # GP5 -> /SCL0  (U7 TSL2591 Chamber A)
PIN_I2C1_SDA = 6      # GP6 -> /SDA1  (U8 TSL2591 Chamber B)
PIN_I2C1_SCL = 7      # GP7 -> /SCL1  (U8 TSL2591 Chamber B)

PIN_HEATER_PWM = 8    # GP8 -> /HEATER (R7 -> Q1 AO3400A gate -> R8 15R 2W heater)
PIN_SERVO_PWR = 9     # GP9 -> /SERVO_P (R10 -> Q2 AO3400A gate -> J6 Servo GND switch)
PIN_SERVO_PWM = 10    # GP10 -> /SERVO_S (J6.3 MG90S PWM signal)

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

PIN_IMU_INT1 = 22     # GP22 -> /IMU_INT1 (U4 ADXL375 Shock Interrupt)
PIN_STATUS_LED = 25   # GP25 -> /LED      (R12 -> D1 Green Status LED)

PIN_BATT_SENSE = 26   # GP26 / ADC0 -> /BATT_SENSE (R15/R16 100k/100k divider)
PIN_NTC_A = 27        # GP27 / ADC1 -> /NTC_A      (TH1 Chamber A 10k NTC)
PIN_NTC_B = 28        # GP28 / ADC2 -> /NTC_B      (TH2 Chamber B 10k NTC)

# ==============================================================================
# 1b. Radio channel, power and send rate  (Launch Access 2026-27: be ready to change channel)
# ==============================================================================
# Most CanSats default to 433.0 MHz, so on launch day you may be asked to move. To change channel, set the
# SAME LORA_CHANNEL here and in ground_station.py, copy both files to their boards, and check the start-up line.
# All five sit inside the UK 433.05-434.79 MHz licence-exempt band, 300 kHz apart, and more than 63 kHz in
# from the band edges (half of the 125 kHz LoRa bandwidth).
LORA_CHANNELS_MHZ = (433.175, 433.475, 433.775, 434.075, 434.375)
LORA_CHANNEL = 0
LORA_FREQ_MHZ = LORA_CHANNELS_MHZ[LORA_CHANNEL]
# UK limit in this band (Ofcom IR 2030 / CEPT ERC 70-03): 10 mW e.r.p. with <= 10 % duty cycle.
# The Ra-02 can do +17 dBm (50 mW) - too much. +10 dBm into the helical antenna stays under 10 mW e.r.p.
LORA_TX_DBM = 10
# One 34-byte SF8 / BW125 / CR4/5 frame is ~134 ms on air, so sending every second would be 13 % duty.
# Send every 2 s on the pad (6.7 %), every 1 s from BOOST to touchdown (the mission rule is at least one frame a second
# during descent), and every 4 s after landing, to make room for the beacon: 3.4 % + 5.0 % = 8.4 %. The peak-g and jerk
# windows in each frame follow the send period.
TX_PERIOD_GROUND_MS = 2000
TX_PERIOD_FLIGHT_MS = 1000
TX_PERIOD_LANDED_MS = 4000
BEACON_MS = 20_000         # the find-me beacon: 10 bytes at SF12, 0.99 s on air. ground_station.py looks for it by itself when it hears nothing else
CHIRP_MS = 10_000          # after landing the servo makes a second of noise this often, to find the can by ear. A third as often once it is resting
CHIRP_DEG = 20.0           # by swinging this far back and forth. The hooks stay free: they only catch from 25 deg on
SAVE_ALL_M = 50.0          # coming down below this height every line of the log is saved at once, before that once a second. So if a hard landing kills
                           # the power for good, no more than about the last quarter of a second is missing
REST_AFTER_MS = 1_800_000  # this long after landing the heater and the log stop. What is left in the battery is for the beacon
LOOP_MS = 200              # the main loop's beat. All the periods above have to be whole numbers of beats

# ==============================================================================
# 1c. Flight limits
# ==============================================================================
CLIMB_M = 25.0             # this far above the pad, 3 readings in a row: launched
KNOCK_G = 4.0              # starts the fast log at once; without a climb within KNOCK_MS it was only a knock, back to PAD
KNOCK_MS = 10_000
SHOCK_G = 30.0             # a knock harder than this is recorded in full. Above the launch (20 g at most), well below any landing
REAL_FLIGHT_M = 50.0       # the legs stay locked until the can has been this high. Lower it for a drop test from a building
RELEASE_M = 150.0          # open the legs below this height, 5 readings in a row ...
RELEASE_MS = 15_000        # ... or this long after the top, whichever comes first
CLEAR_MS = 3_000           # but never sooner than this after the top, so the can is out of the rocket
FALL_STEP_M = 5.0          # sinking at least this much in each of the last 3 s, without a launch: the power came back in mid-air
STILL_M = 5.0              # landed: the height, averaged over a second, changes by less than this in two seconds, for 5 s. Falling, it changes by 20 m
LANDED_MS = 180_000        # this long after the top it must be down, whatever the pressure sensor says ...
BLIND_LANDED_MS = 60_000   # ... and this long after it if the sensor says nothing at all
BLIND_MS = 25_000          # back-up timer, for when the height says nothing: open the legs this long after a launch the accelerometer felt
NTC_A_LAG_C = 2.0          # thermistor A sits against the outside of its vial, on the side away from the heater. With the heater flat out it reads this
                           # much below the water's average (simulated). Measure it: thermometer in a vial of water, fridge test, then correct this
LAG_S = 300.0              # ... and the difference takes about this long to build up
HEATER_MAX_PCT = 100.0     # Rev E has TWO 15 ohm resistors in series: at most 0.6 W, safe even if it sticks fully on. With only ONE fitted this must be 30

# ==============================================================================
# 2. PDR Flight States (Appendix A & Appendix D)
# ==============================================================================
STATE_SELF_TEST = 0
STATE_PAD = 1
STATE_BOOST = 2
STATE_DESCENT = 3
STATE_LANDED = 4

STATE_NAMES = {
    STATE_SELF_TEST: "SELF_TEST",
    STATE_PAD: "PAD",
    STATE_BOOST: "BOOST",
    STATE_DESCENT: "DESCENT",
    STATE_LANDED: "LANDED",
}

# 34-byte little-endian binary telemetry frame format (PDR Appendix D):
#   0..1   pkt_num            uint16 (H)
#   2      state              uint8  (B)
#   3..6   mission_time_ms    uint32 (I)
#   7..10  pressure_pa        uint32 (I)
#   11..12 air_temp_c_x100    int16  (h)
#   13..14 chamber_a_temp_x100 int16 (h)
#   15..16 chamber_b_temp_x100 int16 (h)
#   17..20 light_a            uint32 (I)
#   21..24 light_b            uint32 (I)
#   25..26 peak_accel_g_x10   uint16 (H)
#   27..28 rms_jerk_gps       uint16 (H)
#   29..30 battery_mv         uint16 (H)
#   31     heater_duty_pct    uint8  (B)
#   32..33 crc16              uint16 (H)
TELEM_STRUCT_NO_CRC = "<HBIIhhhIIHHHB"
TELEM_STRUCT_FULL = "<HBIIhhhIIHHHBH"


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


def pack_telemetry_frame(
    pkt_num,
    state,
    mission_time_ms,
    pressure_pa,
    air_temp_c,
    chamber_a_c,
    chamber_b_c,
    light_a_counts,
    light_b_counts,
    peak_accel_g,
    rms_jerk_gps,
    vbat_v,
    heater_pct,
):
    """Pack the 34-byte little-endian binary telemetry frame with CRC-16 (PDR Appendix D)."""
    body = struct.pack(
        TELEM_STRUCT_NO_CRC,
        pkt_num & 0xFFFF,
        state & 0xFF,
        mission_time_ms & 0xFFFFFFFF,
        max(0, int(round(pressure_pa))),
        max(-32768, min(32767, int(round(air_temp_c * 100.0)))),
        max(-32768, min(32767, int(round(chamber_a_c * 100.0)))),
        max(-32768, min(32767, int(round(chamber_b_c * 100.0)))),
        max(0, int(light_a_counts)) & 0xFFFFFFFF,
        max(0, int(light_b_counts)) & 0xFFFFFFFF,
        max(0, min(65535, int(round(peak_accel_g * 10.0)))),
        max(0, min(65535, int(round(rms_jerk_gps)))),
        max(0, min(65535, int(round(vbat_v * 1000.0)))),
        max(0, min(100, int(round(heater_pct)))),
    )
    crc = crc16_ccitt(body)
    return body + struct.pack("<H", crc)


def pack_beacon(count, vbat_v, minutes):
    """The 10-byte find-me beacon: b"VB", number, battery in mV, minutes since landing, CRC-16."""
    body = b"VB" + struct.pack("<HHH", count & 0xFFFF, max(0, min(65535, int(vbat_v * 1000.0))), min(65535, minutes))
    return body + struct.pack("<H", crc16_ccitt(body))


def flew_before(mark=False):
    """True if this can has flown since the file "flew" was last deleted. mark=True: it is flying now."""
    try:
        with open("flew", "w" if mark else "r"):
            return True
    except OSError:
        return False


class HeaterPID:
    """
    PI thermal controller for the Chamber A heater. Flat out until about 1.5 C below the target, then just enough to hold it.
    Target setpoint: 22.0 +/- 1.0 C (PDR Section 2.1 & Requirement S2).
    Safety cut-outs: battery < 3.50 V or Chamber A >= 30.0 C.
    kp: % of full power per C, ki: % per C and second. The vial takes a quarter of an hour to follow, hence the slow ki.
    """

    def __init__(self, setpoint_c=22.0, kp=60.0, ki=0.04):
        self.setpoint = setpoint_c
        self.kp = kp
        self.ki = ki
        self.integral = 0.0        # % of full power

    def update(self, temp_c, dt_s, vbat_v):
        if temp_c is None or vbat_v < 3.50 or temp_c >= 30.0:
            self.integral = 0.0
            return 0.0
        err = self.setpoint - temp_c
        out = self.kp * err + self.integral
        # the slow part only learns while the heater isn't already flat out or off, or it would overshoot
        if 0.0 < out < HEATER_MAX_PCT or out * err < 0.0:
            self.integral = max(0.0, min(HEATER_MAX_PCT, self.integral + self.ki * err * dt_s))
        return max(0.0, min(HEATER_MAX_PCT, self.kp * err + self.integral))


# Rev E latch ring: an arm on the servo's shaft, with a peg in the ring's slot. Seen from above the arm swings CLOCKWISE from LOCK to RELEASE:
# LOCK is 40 deg one side of "arm pointing straight out at the ring", RELEASE 60 deg the other side (the hooks are free from about 35 deg on).
# Measure both numbers on the bench with servo_cal.py:
#   SERVO_OUT_DEG = servo angle at which the arm points straight out (the shaft's teeth are 17 deg apart, so it can be off by up to 9)
#   SERVO_DIR     = +1 if the angle has to go UP to swing from LOCK to RELEASE, -1 if it has to go down
SERVO_OUT_DEG = 90.0
SERVO_DIR = -1
SERVO_LOCK_DEG = SERVO_OUT_DEG - SERVO_DIR * 40.0      # 130 as it stands
SERVO_RELEASE_DEG = SERVO_OUT_DEG + SERVO_DIR * 60.0   # 30 as it stands
assert 0.0 <= SERVO_LOCK_DEG <= 180.0 and 0.0 <= SERVO_RELEASE_DEG <= 180.0, "servo angles outside MG90S travel"


SERVO_MS = 700             # how long the servo gets power for one swing


def servo_on(servo_pwr_pin, servo_pwm, angle_deg):
    """Power MG90S via Q2 AO3400A low-side switch and send it to angle_deg."""
    duty_us = int(500 + (max(0.0, min(180.0, angle_deg)) / 180.0) * 2000)
    servo_pwr_pin.value(1)
    servo_pwm.duty_ns(duty_us * 1000)


def servo_off(servo_pwr_pin, servo_pwm):
    """Cut its power (0 mA idle)."""
    servo_pwm.duty_ns(0)
    servo_pwr_pin.value(0)


def lock_landing_legs(servo_pwr_pin, servo_pwm):
    """Turn the latch ring to LOCK. Runs at every switch-on: hold the three legs shut and switch on. Harmless if they are locked already, or out."""
    servo_on(servo_pwr_pin, servo_pwm, SERVO_LOCK_DEG)
    time.sleep_ms(SERVO_MS)
    servo_off(servo_pwr_pin, servo_pwm)


def release_landing_legs(servo_pwr_pin, servo_pwm):
    """
    Release the 3 spring-loaded landing legs in DESCENT before touchdown
    (at 150 m above pad or 15 s post-apogee). Swings the MG90S arm 100 deg (LOCK -> RELEASE), which turns the ring
    until its three gaps reach the leg hooks. Doesn't wait for it: the main loop carries on and cuts the power SERVO_MS later.
    """
    servo_on(servo_pwr_pin, servo_pwm, SERVO_RELEASE_DEG)


class LightSensor:
    """A TSL2591 that is allowed to fail: a loose wire costs its readings, not the flight. Tried again every 2 s."""

    def __init__(self, i2c, name):
        self.i2c, self.name, self.dev, self.next_ms = i2c, name, None, time.ticks_ms()

    def counts(self):
        now = time.ticks_ms()
        try:
            if self.dev is None:
                if time.ticks_diff(now, self.next_ms) < 0:
                    return 0
                self.dev = TSL2591_I2C(self.i2c)
            return self.dev.read_raw_and_lux()[2]
        except Exception as e:
            print("TSL2591 chamber", self.name, "not answering:", e)
            self.dev, self.next_ms = None, time.ticks_add(now, 2000)
            return 0


class FlightRadio:
    """The Ra-02. After landing it is the only way to find the can, so it is checked before every packet and set up again if need be."""

    def __init__(self, spi):
        self.spi = spi
        self.dev = None
        self.start()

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
            print("SX1278 LoRa init warning:", e)

    def send(self, packet, slow=False):
        """slow: SF12, for the beacon. If anything goes wrong the next packet starts with a fresh set-up."""
        try:
            if self.dev is None or not self.dev.settings_ok():
                self.start()
            if self.dev is not None:
                if slow:
                    self.dev.set_spreading(12)
                self.dev.send_packet(packet, timeout_ms=3000 if slow else 500)
                if slow:
                    self.dev.set_spreading(8)
        except Exception as e:
            print("radio failed:", e)
            self.dev = None


class FlightLog:
    """flight_log.csv. If the flash is full or fails, logging stops and the flight goes on."""

    def __init__(self):
        self.f = None
        try:
            self.f = open("flight_log.csv", "a")
        except OSError as e:
            print("no log file:", e)

    def write(self, *lines, flush=False):
        if self.f is None:
            return
        try:
            for line in lines:
                self.f.write(line + "\n")
            if flush:
                self.f.flush()
        except OSError as e:
            print("logging stopped:", e)
            self.f = None


def main():
    led = Pin(PIN_STATUS_LED, Pin.OUT, value=1)
    uart = UART(0, baudrate=115200, tx=Pin(PIN_UART_TX), rx=Pin(PIN_UART_RX))

    # Heater PWM on GP8 (1 kHz)
    heater_pwm = PWM(Pin(PIN_HEATER_PWM))
    heater_pwm.freq(1000)
    heater_pwm.duty_u16(0)

    # Servo power gate (GP9) & 50 Hz PWM (GP10) - strictly OFF at boot
    servo_pwr = Pin(PIN_SERVO_PWR, Pin.OUT, value=0)
    servo_pwm = PWM(Pin(PIN_SERVO_PWM))
    servo_pwm.freq(50)
    servo_pwm.duty_ns(0)
    lock_landing_legs(servo_pwr, servo_pwm)

    # Analog channels (ADC0=VBAT, ADC1=NTC_A, ADC2=NTC_B)
    adc_vbat = ADC(Pin(PIN_BATT_SENSE))
    adc_ntc_a = ADC(Pin(PIN_NTC_A))
    adc_ntc_b = ADC(Pin(PIN_NTC_B))

    # SPI1 for BMP280 (U6) and ADXL375 (U4)
    cs_press = Pin(PIN_PRESS_CS, Pin.OUT, value=1)
    cs_imu = Pin(PIN_IMU_CS, Pin.OUT, value=1)
    Pin(PIN_IMU_INT1, Pin.IN, Pin.PULL_DOWN)
    spi1 = SPI(
        1,
        baudrate=2_000_000,
        polarity=1,
        phase=1,
        sck=Pin(PIN_SPI1_SCLK),
        mosi=Pin(PIN_SPI1_MOSI),
        miso=Pin(PIN_SPI1_MISO),
    )

    # State 0: SELF_TEST
    state = STATE_SELF_TEST
    bmp = None
    imu = None
    try:
        bmp = BMP280_SPI(spi1, cs_press)
    except Exception as e:
        print("BMP280 init warning:", e)

    try:
        imu = ADXL375_SPI(spi1, cs_imu, shock_threshold_g=SHOCK_G)
        imu.zero()
    except Exception as e:
        print("ADXL375 init warning:", e)

    # I2C0 (Chamber A TSL2591 U7) & I2C1 (Chamber B TSL2591 U8)
    i2c0 = I2C(0, scl=Pin(PIN_I2C0_SCL), sda=Pin(PIN_I2C0_SDA), freq=400_000)
    i2c1 = I2C(1, scl=Pin(PIN_I2C1_SCL), sda=Pin(PIN_I2C1_SDA), freq=400_000)
    Pin(PIN_INT_A, Pin.IN, Pin.PULL_UP)
    Pin(PIN_INT_B, Pin.IN, Pin.PULL_UP)

    lux_a = LightSensor(i2c0, "A")
    lux_b = LightSensor(i2c1, "B")

    # SPI0 for Ai-Thinker Ra-02 SX1278 LoRa (U5) on LORA_FREQ_MHZ (SF8, BW125, CR4/5) at LORA_TX_DBM
    spi0 = SPI(
        0,
        baudrate=4_000_000,
        polarity=0,
        phase=0,
        sck=Pin(PIN_RA_SCLK),
        mosi=Pin(PIN_RA_MOSI),
        miso=Pin(PIN_RA_MISO),
    )
    lora = FlightRadio(spi0)

    # Ground level: wait for the first real measurement, then average 2 s
    ground_alt_m = 0.0
    if bmp is not None:
        heights = []
        if bmp.wait_ready():
            for _ in range(20):
                try:
                    heights.append(bmp.read()[2])
                except Exception:
                    pass
                time.sleep_ms(100)
        if heights:
            ground_alt_m = sum(heights) / len(heights)
        else:
            print("BMP280 gives no readings: flying without it")
            bmp = None

    pid = HeaterPID(setpoint_c=22.0)
    heater_avg_pct = 0.0       # heater power over the last few minutes, for NTC_A_LAG_C
    # Self-test complete -> transition to State 1: PAD
    state = STATE_PAD

    alt_max_m = 0.0
    prev_alt_m = 0.0
    rel_alt_m, temp_bmp_c, pressure_pa = 0.0, 0.0, 101325.0
    recent = []                # heights of the last 3 s
    climb_n = sink_n = low_n = felt_n = 0
    flew = False               # has really been up REAL_FLIGHT_M
    felt = False               # the accelerometer felt a push that lasted, so a launch and not a knock
    t_boost_ms = 0
    t_apogee_ms = 0
    wdt = None
    legs_deployed = False
    servo_since_ms = None      # when the legs' servo was switched on, until it is switched off again
    old_flight = flew_before()  # it was flying before this switch-on, so perhaps it lies in the grass after a knock
    find_since_ms = None       # when it started to call for help
    beacons = 0
    resting = False            # landed a while ago: nothing but the beacon now
    if old_flight:
        print("this can has flown: beacon on. Before a new flight delete flight_log.csv and flew")
    landed_stable_s = 0.0

    # 5-second RAM ring buffer (25 entries at 5 Hz loop rate) for pre-launch capture
    ring_buffer = []
    RING_BUFFER_MAX = 25

    pkt_num = 0
    boot_ms = time.ticks_ms()
    prev_ms = boot_ms
    last_height_ms = boot_ms
    last_tx_ms = boot_ms
    beat_ms = boot_ms
    prev_amag_g = 1.0
    window_peak_g = 1.0
    jerk_sq_sum = 0.0
    jerk_samples = 0
    unsaved = 0                # lines written since the log was last saved
    quick = True               # the last save fitted into its turn of the loop. A slow memory chip may only save once a second, or radio frames come late
    shocks_left = 200          # SHOCK lines written at most, so rough handling can't fill the memory

    log = FlightLog()
    log.write(
        "pkt_num,state,mission_time_ms,pressure_pa,air_temp_c,chamber_a_c,chamber_b_c,"
        "light_a,light_b,peak_accel_g,rms_jerk_gps,battery_mv,heater_duty_pct,"
        "rel_alt_m,legs_deployed,crc16_hex"
    )

    while True:
        now_ms = time.ticks_ms()
        mission_time_ms = time.ticks_diff(now_ms, boot_ms)
        dt_s = max(0.02, time.ticks_diff(now_ms, prev_ms) / 1000.0)
        prev_ms = now_ms

        vbat_v = read_battery_voltage(adc_vbat)
        ntc_a_c = read_ntc_temp_c(adc_ntc_a)
        ntc_b_c = read_ntc_temp_c(adc_ntc_b)

        height_ok = False
        if bmp is not None:
            try:
                temp_bmp_c, press_hpa, abs_alt_m = bmp.read()
                pressure_pa = press_hpa * 100.0
                rel_alt_m = abs_alt_m - ground_alt_m
                height_ok = True
                last_height_ms = now_ms
            except Exception as e:      # keep the last good numbers
                print("BMP280 read failed:", e)

        held_m = min(rel_alt_m, prev_alt_m)      # a height only counts as reached if two readings in a row say so
        prev_alt_m = rel_alt_m

        amag_g = 1.0
        if imu is not None:
            try:
                knock = imu.take_shock()
                if knock:
                    window_peak_g = max(window_peak_g, max(knock))
                    if shocks_left:
                        shocks_left -= 1
                        log.write("SHOCK,%d,%s" % (mission_time_ms, " ".join("%.0f" % g for g in knock)), flush=True)
                _, _, _, amag_g = imu.read_accel_g()
            except Exception as e:
                print("ADXL375 read failed:", e)

        if amag_g > window_peak_g:
            window_peak_g = amag_g
        jerk_gps = abs(amag_g - prev_amag_g) / dt_s
        prev_amag_g = amag_g
        jerk_sq_sum += jerk_gps * jerk_gps
        jerk_samples += 1
        rms_jerk_gps = math.sqrt(jerk_sq_sum / max(1, jerk_samples))

        light_a_counts = lux_a.counts()
        light_b_counts = lux_b.counts()

        # Update Chamber A thermal PID (22.0 +/- 1.0 C, cut-out at <3.5 V, >30 C or a faulty thermistor)
        if ntc_a_c is not None:
            ntc_a_c += NTC_A_LAG_C * heater_avg_pct / 100.0
        heater_pct = pid.update(ntc_a_c, dt_s, vbat_v)
        if resting:
            heater_pct = 0.0
        elif state == STATE_LANDED and time.ticks_diff(now_ms, find_since_ms) > REST_AFTER_MS:
            resting = True
            log.write(flush=True)
        heater_avg_pct += (heater_pct - heater_avg_pct) * min(1.0, dt_s / LAG_S)
        heater_pwm.duty_u16(int((heater_pct / 100.0) * 65535))

        # ======================================================================
        # What the height is doing. Every decision needs several readings in a row, so that one odd pressure reading
        # (a gust, or the rocket's ejection charge) can't open the legs
        # ======================================================================
        falling = still = False
        if height_ok:
            alt_max_m = max(alt_max_m, held_m)
            climb_n = climb_n + 1 if rel_alt_m > CLIMB_M else 0
            sink_n = sink_n + 1 if rel_alt_m < alt_max_m - 5.0 else 0
            low_n = low_n + 1 if rel_alt_m < RELEASE_M else 0
            recent.append((now_ms, rel_alt_m))
            while len(recent) > 1 and time.ticks_diff(now_ms, recent[0][0]) > 3200:
                recent.pop(0)
            if time.ticks_diff(now_ms, recent[0][0]) > 2600:
                k = len(recent) // 3
                steps = (recent[0][1] - recent[k][1], recent[k][1] - recent[2 * k][1], recent[2 * k][1] - recent[-1][1])
                falling = min(steps) > FALL_STEP_M
                still = abs(sum(h for _, h in recent[:k]) - sum(h for _, h in recent[-k:])) < STILL_M * k
        felt_n = felt_n + 1 if amag_g > KNOCK_G else 0
        blind = time.ticks_diff(now_ms, last_height_ms) > 2000      # no pressure sensor, or it has stopped answering

        if servo_since_ms is not None and time.ticks_diff(now_ms, servo_since_ms) >= SERVO_MS:
            servo_off(servo_pwr, servo_pwm)
            servo_since_ms = None

        # ======================================================================
        # PDR Flight State Machine Transitions (Appendix A)
        # ======================================================================
        if state in (STATE_PAD, STATE_BOOST) and falling and not flew:
            # Coming down fast without having seen a launch: the power was lost and came back in mid-air
            state = STATE_DESCENT
            t_apogee_ms = now_ms

        elif state == STATE_PAD:
            # Servo strictly locked out on PAD
            servo_pwr.value(0)
            if height_ok and climb_n == 0:
                ground_alt_m += rel_alt_m * min(1.0, dt_s / 30.0)      # follow the weather, and a walk to the pad
            if climb_n >= 3 or amag_g > KNOCK_G:
                state = STATE_BOOST
                t_boost_ms = now_ms
                alt_max_m = max(0.0, held_m)
                felt = False
                # Flush 5-second pre-launch RAM ring buffer to flash
                log.write(*ring_buffer, flush=True)
                ring_buffer.clear()

        elif state == STATE_BOOST:
            # Servo strictly locked out during BOOST
            servo_pwr.value(0)
            since_ms = time.ticks_diff(now_ms, t_boost_ms)
            felt = felt or felt_n >= 2
            if not flew and alt_max_m >= REAL_FLIGHT_M and climb_n >= 3:
                flew = True
                flew_before(mark=True)
            if wdt is None and (flew or felt):
                wdt = WDT(timeout=8000)          # from here on a program that hangs restarts itself; it can't be switched off again
            if flew and sink_n >= 3:
                state = STATE_DESCENT
                t_apogee_ms = now_ms
            elif felt and (flew or blind) and since_ms >= BLIND_MS:
                state = STATE_DESCENT
                t_apogee_ms = time.ticks_add(now_ms, -RELEASE_MS)
            elif not flew and climb_n == 0 and not (felt and blind) and since_ms >= KNOCK_MS:
                state = STATE_PAD                # only a knock

        elif state == STATE_DESCENT:
            # Pre-touchdown leg release: < 150 m above pad OR >= 15 s after apogee
            if not legs_deployed:
                post_apogee_ms = time.ticks_diff(now_ms, t_apogee_ms)
                if (low_n >= 5 and post_apogee_ms >= CLEAR_MS) or post_apogee_ms >= RELEASE_MS:
                    release_landing_legs(servo_pwr, servo_pwm)
                    servo_since_ms = now_ms
                    legs_deployed = True

            # Touchdown: near the ground, and the height has stopped changing for 5 s. Gusts make single readings jump by metres
            if time.ticks_diff(now_ms, t_apogee_ms) >= (BLIND_LANDED_MS if blind else LANDED_MS):
                state = STATE_LANDED
            elif still and rel_alt_m < 30.0:
                landed_stable_s += dt_s
                if landed_stable_s >= 5.0:
                    state = STATE_LANDED
            else:
                landed_stable_s = 0.0

        elif state == STATE_LANDED:
            # Ensure legs are deployed if DESCENT was very brief in a low-altitude drop test
            if not legs_deployed:
                release_landing_legs(servo_pwr, servo_pwm)
                servo_since_ms = now_ms
                legs_deployed = True

        # Help people find it: after landing, and after a restart on the ground when it has been flying
        if find_since_ms is None and (state == STATE_LANDED or (old_flight and state == STATE_PAD and mission_time_ms > 30_000)):
            find_since_ms = last_beacon_ms = now_ms
        elif find_since_ms is not None and state not in (STATE_LANDED, STATE_PAD):
            find_since_ms = None                 # a new flight
        # The chirp turns the ring in the range where the legs are free. So only after a landing that this run has seen, when they are out
        # anyway. NEVER on the pad: it would open the legs inside the rocket
        if state == STATE_LANDED and legs_deployed and servo_since_ms is None:
            beat = time.ticks_diff(now_ms, find_since_ms) // LOOP_MS % (CHIRP_MS // LOOP_MS * (3 if resting else 1))
            if 20 <= beat < 26 and vbat_v > 3.4:
                servo_on(servo_pwr, servo_pwm, SERVO_RELEASE_DEG - (SERVO_DIR * CHIRP_DEG if beat % 2 else 0.0))
            else:
                servo_off(servo_pwr, servo_pwm)

        # A thermistor that is unplugged goes out as -99
        ntc_a_c = -99.0 if ntc_a_c is None else ntc_a_c
        ntc_b_c = -99.0 if ntc_b_c is None else ntc_b_c

        # Pack 34-byte binary frame with CRC-16
        frame_bytes = pack_telemetry_frame(
            pkt_num,
            state,
            mission_time_ms,
            pressure_pa,
            temp_bmp_c,
            ntc_a_c,
            ntc_b_c,
            light_a_counts,
            light_b_counts,
            window_peak_g,
            rms_jerk_gps,
            vbat_v,
            heater_pct,
        )
        crc_val = struct.unpack_from("<H", frame_bytes, 32)[0]

        csv_line = (
            f"{pkt_num},{STATE_NAMES[state]},{mission_time_ms},{int(round(pressure_pa))},"
            f"{temp_bmp_c:.2f},{ntc_a_c:.2f},{ntc_b_c:.2f},"
            f"{light_a_counts},{light_b_counts},{window_peak_g:.1f},{int(round(rms_jerk_gps))},"
            f"{int(round(vbat_v * 1000.0))},{int(round(heater_pct))},"
            f"{rel_alt_m:.1f},{int(legs_deployed)},0x{crc_val:04X}"
        )

        # 1 Hz in flight, every 2 s on the pad, every 4 s and a beacon after landing
        tx_period_ms = TX_PERIOD_FLIGHT_MS if state in (STATE_BOOST, STATE_DESCENT) else TX_PERIOD_LANDED_MS if find_since_ms is not None else TX_PERIOD_GROUND_MS
        tx_now = time.ticks_diff(now_ms, last_tx_ms) >= tx_period_ms - LOOP_MS // 2      # the turn of the loop nearest to the period

        if state == STATE_PAD:
            ring_buffer.append(csv_line)
            if len(ring_buffer) > RING_BUFFER_MAX:
                ring_buffer.pop(0)
        elif state != STATE_LANDED or (tx_now and not resting):      # after landing one line per radio frame is plenty
            unsaved += 1
            save = unsaved >= 5 or state == STATE_LANDED or (quick and state == STATE_DESCENT and rel_alt_m < SAVE_ALL_M)
            log.write(csv_line, flush=save)
            if save:
                unsaved = 0
                quick = time.ticks_diff(time.ticks_ms(), now_ms) < LOOP_MS

        # Transmit the 34-byte binary LoRa frame (PDR Section 2.1)
        if tx_now:
            last_tx_ms = now_ms
            pkt_num = (pkt_num + 1) & 0xFFFF
            uart.write(csv_line + "\r\n")
            lora.send(frame_bytes)
            window_peak_g = amag_g
            jerk_sq_sum = 0.0
            jerk_samples = 0
        elif find_since_ms is not None and time.ticks_diff(now_ms, last_beacon_ms) >= BEACON_MS:
            last_beacon_ms = now_ms
            beacons += 1
            lora.send(pack_beacon(beacons, vbat_v, time.ticks_diff(now_ms, find_since_ms) // 60_000), slow=True)

        led.toggle()
        if wdt is not None:
            wdt.feed()
        # Wait for the next beat. A turn that took too long (radio, flash) is made up for in the next ones
        beat_ms = time.ticks_add(beat_ms, LOOP_MS)
        wait_ms = time.ticks_diff(beat_ms, time.ticks_ms())
        if wait_ms > 0:
            time.sleep_ms(wait_ms)
        elif wait_ms < -1000:
            beat_ms = time.ticks_ms()


def run():
    """main(), but whatever stops it (a fault, or Ctrl-C on the bench) switches the heater and the servo off. After a fault the board restarts."""
    try:
        main()
    except Exception as e:
        print("restarting after:", repr(e))
        Pin(PIN_HEATER_PWM, Pin.OUT, value=0)
        time.sleep_ms(1500)
        reset()
    finally:
        Pin(PIN_HEATER_PWM, Pin.OUT, value=0)
        Pin(PIN_SERVO_PWR, Pin.OUT, value=0)


if __name__ == "__main__":
    run()
