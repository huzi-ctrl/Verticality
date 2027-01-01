"""
Test T7, broken packets: sends 20 packets, every second one broken on purpose, so that you can see the ground station skip them and carry on.

A packet that breaks in the air never gets this far: the radio chip drops it by itself. These ones look fine to the radio and are wrong inside.

Open this file in Thonny and press the green Run button. It runs on the CAN's board, antenna on, flight code stopped, with the ground station running beside it.
The board needs settings.py, parts.py, sensors.py and sx1278.py, which are on it anyway. It saves nothing.
The ground station has to show 10 lines with numbers (packets 9000, 9002 ... 9018) and 10 times "# CRC/LEN ERROR". Then start the flight code again: its packets have to come in.
"""
import time

from machine import SPI, Pin
from parts import pack_telemetry_frame
from settings import LORA_FREQ_MHZ, LORA_TX_DBM, PIN_RA_CS, PIN_RA_DIO0, PIN_RA_MISO, PIN_RA_MOSI, PIN_RA_RESET, PIN_RA_SCLK
from sx1278 import SX1278


def frames():
    """(bytes, what is wrong with it)"""
    for i in range(20):
        f = bytearray(pack_telemetry_frame(9000 + i, 1, 1000 * i, 100000.0 + i, 20.0, 22.0, 9.0, 5, 6, 0, 0, 0, 1.0, 0, 3.9, 50))
        if i % 2 == 0:
            yield bytes(f), "good"
        elif i % 4 == 1:
            f[(7 * i) % 34] ^= 1 << (i % 8)
            yield bytes(f), "one bit wrong"
        else:
            yield bytes(f[:34 - i]), "%d bytes too short" % i


def main():
    spi = SPI(0, baudrate=4_000_000, polarity=0, phase=0, sck=Pin(PIN_RA_SCLK), mosi=Pin(PIN_RA_MOSI), miso=Pin(PIN_RA_MISO))
    radio = SX1278(spi, cs=Pin(PIN_RA_CS, Pin.OUT, value=1), rst=Pin(PIN_RA_RESET, Pin.OUT, value=1), dio0=Pin(PIN_RA_DIO0, Pin.IN), freq_mhz=LORA_FREQ_MHZ, tx_power_dbm=LORA_TX_DBM)
    for k, (f, what) in enumerate(frames()):
        print("packet %d, %s: %s" % (9000 + k, what, "sent" if radio.send_packet(f) else "NOT SENT"))
        time.sleep_ms(1000)
    print("20 sent. The ground station should have shown 10 lines and 10 errors")


if __name__ == "__main__":
    main()
