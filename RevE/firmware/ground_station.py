"""
CanSat Team Verticality - LoRa Ground Station Receiver (channel set by LORA_CHANNEL below)
Decodes the 34-byte little-endian binary telemetry frame (PDR Appendix D),
verifies the 16-bit CRC-CCITT checksum (skipping corrupted frames without crashing
per PDR Test T7), logs two redundant CSV copies, and streams decoded telemetry over USB serial.

Finding the can: after landing it also sends a slow beacon every 20 s, which can still be read when it is ten times weaker. A radio can only
listen to one of the two at a time. So once the can has been heard coming down and then goes quiet, this program takes turns between them by
itself. If it was never heard coming down, type f and Enter to start that. It never starts by itself before a flight, or it could miss part of the descent.
Lines that start with # FIND show how strong the can is and whether that got better or worse: turn the antenna and walk to where it gets
stronger. Every halving of the distance adds about 12 dB. Start this program again before another flight.
"""

import select
import struct
import sys
import time
from machine import Pin, SPI
from sx1278 import SX1278

PIN_RA_MISO = 16
PIN_RA_CS = 17
PIN_RA_SCLK = 18
PIN_RA_MOSI = 19
PIN_RA_RESET = 20
PIN_RA_DIO0 = 21
PIN_LED = 25

# Radio channel - must match LORA_CHANNEL in main.py (same table). Change both if Launch Access ask you to move.
LORA_CHANNELS_MHZ = (433.175, 433.475, 433.775, 434.075, 434.375)
LORA_CHANNEL = 0
LORA_FREQ_MHZ = LORA_CHANNELS_MHZ[LORA_CHANNEL]

TELEM_STRUCT_FULL = "<HBIIhhhIIHHHBH"
FRAME_LEN_BYTES = 34

FIND_AFTER_MS = 20_000                    # nothing heard for this long after it said it had landed: look for the slow beacon too
FIND_ANYWAY_MS = 60_000                   # the same if the last thing heard was from the air. Longer than the way down, so a gap doesn't cost live data
LISTEN_MS = {12: 24_000, 8: 6_000}        # and take turns: long enough for one beacon (every 20 s), then for one normal frame (every 4 s)
FAINTEST_DBM = {8: -126, 12: -136}        # about what the radio can still read

STATE_NAMES = {
    0: "SELF_TEST",
    1: "PAD",
    2: "BOOST",
    3: "DESCENT",
    4: "LANDED",
}


def crc16_ccitt(data_bytes, poly=0x1021, init_val=0xFFFF):
    """Compute 16-bit CRC-CCITT over bytes 0..31 of the 34-byte frame."""
    crc = init_val
    for b in data_bytes:
        crc ^= (b & 0xFF) << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ poly) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def decode_telemetry_frame(raw_bytes):
    """
    Unpack and validate a 34-byte binary telemetry frame.
    Returns (dict_of_fields, True) if CRC-16 is valid, or (None, False) if corrupted.
    """
    if len(raw_bytes) != FRAME_LEN_BYTES:
        return None, False
    calc_crc = crc16_ccitt(raw_bytes[:32])
    (
        pkt_num,
        state,
        mission_time_ms,
        pressure_pa,
        air_temp_c_x100,
        chamber_a_temp_x100,
        chamber_b_temp_x100,
        light_a,
        light_b,
        peak_accel_g_x10,
        rms_jerk_gps,
        battery_mv,
        heater_duty_pct,
        rx_crc16,
    ) = struct.unpack(TELEM_STRUCT_FULL, raw_bytes)
    if calc_crc != rx_crc16:
        return None, False
    return {
        "pkt_num": pkt_num,
        "state": state,
        "state_name": STATE_NAMES.get(state, f"UNK_{state}"),
        "mission_time_ms": mission_time_ms,
        "pressure_pa": pressure_pa,
        "air_temp_c": air_temp_c_x100 / 100.0,
        "chamber_a_c": chamber_a_temp_x100 / 100.0,
        "chamber_b_c": chamber_b_temp_x100 / 100.0,
        "light_a": light_a,
        "light_b": light_b,
        "peak_accel_g": peak_accel_g_x10 / 10.0,
        "rms_jerk_gps": rms_jerk_gps,
        "battery_mv": battery_mv,
        "heater_duty_pct": heater_duty_pct,
        "crc16": rx_crc16,
    }, True


def decode_beacon(raw_bytes):
    """(number, battery in mV, minutes since landing) of a 10-byte find-me beacon, or None."""
    if len(raw_bytes) != 10 or raw_bytes[:2] != b"VB":
        return None
    count, battery_mv, minutes, crc = struct.unpack("<HHHH", raw_bytes[2:])
    return (count, battery_mv, minutes) if crc == crc16_ccitt(raw_bytes[:8]) else None


class Finder:
    """Warmer or colder: how strong the can comes in, against the reading before."""

    def __init__(self):
        self.last = None
        self.best = None

    def line(self, rssi_dbm, snr_db, sf):
        dbm = rssi_dbm + min(0.0, snr_db)          # under the noise the chip reports the noise, and snr says how far under it is
        spare = int(round(dbm - FAINTEST_DBM[sf]))
        step = "" if self.last is None else "warmer" if dbm > self.last + 3 else "colder" if dbm < self.last - 3 else "same"
        self.best = dbm if self.best is None else max(self.best, dbm)
        self.last = dbm if self.last is None else (self.last + dbm) / 2       # two readings in the same place can differ by a few dB
        bar = "#" * max(0, min(40, int((dbm + 140) / 2)))
        return "# FIND %4d dBm  %-40s %-6s best %d, %d dB to spare" % (round(dbm), bar, step, round(self.best), spare)


def main():
    led = Pin(PIN_LED, Pin.OUT, value=0)
    spi0 = SPI(
        0,
        baudrate=4_000_000,
        polarity=0,
        phase=0,
        sck=Pin(PIN_RA_SCLK),
        mosi=Pin(PIN_RA_MOSI),
        miso=Pin(PIN_RA_MISO),
    )
    lora = SX1278(
        spi0,
        cs=Pin(PIN_RA_CS, Pin.OUT, value=1),
        rst=Pin(PIN_RA_RESET, Pin.OUT, value=1),
        dio0=Pin(PIN_RA_DIO0, Pin.IN),
        freq_mhz=LORA_FREQ_MHZ,
    )
    lora.start_rx_continuous()
    print("CanSat Ground Station listening on channel %d: %.3f MHz (SF8, BW125kHz, CR4/5, 34B binary+CRC16)..."
          % (LORA_CHANNEL, LORA_FREQ_MHZ))

    header = (
        "pkt_num,state,mission_time_ms,pressure_pa,air_temp_c,chamber_a_c,chamber_b_c,"
        "light_a,light_b,peak_accel_g,rms_jerk_gps,battery_mv,heater_duty_pct,rssi_dbm,snr_db\n"
    )
    log_primary = open("ground_log_primary.csv", "a")
    log_backup = open("ground_log_backup.csv", "a")
    log_primary.write(header)
    log_backup.write(header)

    crc_errors = 0
    finder = Finder()
    sf = 8
    last_state = None
    flown = False                              # heard coming down or after landing, since this program was started
    asked = False                              # somebody typed f
    hinted = False
    beacon_ms = None                           # when the last beacon came in
    keys = select.poll()
    keys.register(sys.stdin, select.POLLIN)
    heard_ms = turn_ms = time.ticks_ms()
    while True:
        if keys.poll(0) and sys.stdin.read(1) in ("f", "F") and not asked:
            asked = True
            print("# looking for the slow beacon too, whenever nothing else comes in")
        res = lora.receive_packet()
        now_ms = time.ticks_ms()
        quiet_ms = time.ticks_diff(now_ms, heard_ms)
        if quiet_ms > FIND_ANYWAY_MS and not (flown or asked or hinted):
            hinted = True
            print("# nothing heard for a minute. If it has flown already, type f and Enter to look for its slow beacon too")
        hunting = asked or (flown and quiet_ms > (FIND_AFTER_MS if last_state == 4 else FIND_ANYWAY_MS))
        if res is None and hunting and time.ticks_diff(now_ms, turn_ms) > LISTEN_MS[sf]:
            sf = 20 - sf                       # 8 <-> 12
            lora.set_spreading(sf)
            lora.start_rx_continuous()
            turn_ms = now_ms
            if sf == 12 and (beacon_ms is None or time.ticks_diff(now_ms, beacon_ms) > 30_000):
                print("# nothing heard for %d s, looking for the slow beacon" % ((quiet_ms if beacon_ms is None else min(quiet_ms, time.ticks_diff(now_ms, beacon_ms))) // 1000))
        if res is not None:
            raw_bytes, rssi_dbm, snr_db = res
            led.value(1)
            beacon = decode_beacon(raw_bytes)
            if beacon:
                print(finder.line(rssi_dbm, snr_db, sf))
                print("# beacon %d, battery %d mV, on the ground for %d min" % beacon)
                led.value(0)
                beacon_ms = now_ms
                turn_ms = time.ticks_add(now_ms, -LISTEN_MS[12] - 1)      # try the normal frames next: they come more often
                continue
            decoded, ok = decode_telemetry_frame(raw_bytes)
            if not ok:
                crc_errors += 1
                print(f"# CRC/LEN ERROR (count={crc_errors}, len={len(raw_bytes)}, RSSI={rssi_dbm})")
            else:
                line = (
                    f"{decoded['pkt_num']},{decoded['state_name']},{decoded['mission_time_ms']},"
                    f"{decoded['pressure_pa']},{decoded['air_temp_c']:.2f},"
                    f"{decoded['chamber_a_c']:.2f},{decoded['chamber_b_c']:.2f},"
                    f"{decoded['light_a']},{decoded['light_b']},"
                    f"{decoded['peak_accel_g']:.1f},{decoded['rms_jerk_gps']},"
                    f"{decoded['battery_mv']},{decoded['heater_duty_pct']},"
                    f"{rssi_dbm},{snr_db:.1f}"
                )
                print(line)
                heard_ms = turn_ms = now_ms
                hinted = False
                last_state = decoded["state"]
                flown = flown or last_state >= 3       # not 2: a knock while it is loaded into the rocket shows as BOOST for some seconds
                if asked or (flown and last_state not in (2, 3)):
                    print(finder.line(rssi_dbm, snr_db, sf))
                log_primary.write(line + "\n")
                log_backup.write(line + "\n")
                log_primary.flush()
                log_backup.flush()
            led.value(0)
        time.sleep_ms(10)


if __name__ == "__main__":
    main()
