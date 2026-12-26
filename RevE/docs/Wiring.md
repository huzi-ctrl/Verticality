# Boards and wiring, Rev E

![The main board from above](report/img/boards.webp) ![The vials' side with every wire](report/img/wiring_vials.webp)

The same pictures with numbers on them are in the report, `report/index.html`.
The computer found all 25 wires a path in the closed can, clear of every part and of each other. The wires, slack included, fill about 5 % of the space between the core and the main board.

## Where each board goes

| Board | Place on the main board | How it is fixed |
|---|---|---|
| Accelerometer, ADXL375 (9 pins) | **U4**, hanging **under** the board | pin strip, chip facing down |
| Pressure sensor, BMP280 (6 pins) | **U6**, standing **on top** | pin strip, printed packer between the pins, chip facing down |
| Light sensor A, TSL2591 (heated vial) | **U7**, by 4 wires | stands in its slot in the core beside vial A, chip facing the vial |
| Light sensor B, TSL2591 (control vial) | **U8**, by 4 wires | stands in its slot in the core beside vial B, chip facing the vial |
| Radio, Ra-02 | **U5** | soldered flat on the board |

The main board sits on three 11 mm printed spacers. That leaves **11 mm under it** and **16 mm above it**. The tallest things in there are the accelerometer on its pins (5.4 mm still free below its chip) and the pressure board on its pins (3.2 mm still free above the pin ends).

- The accelerometer can't go on top: it would hit the radio and the big capacitor C22.
- The pressure board must be the **6-pin** kind (VCC GND SCL SDA CSB SDO). The 4-pin kind has no chip-select and can't share the wires with the accelerometer.
- Match pins by the **names printed on the boards**, not by position. The light sensors' order is different from the holes on the main board.

## Soldering order

1. C22 (the big capacitor) and U3 (the regulator) on the main board. Cut their legs to 1.6 mm or less underneath: the accelerometer sits just below them.
2. **Accelerometer.** Push the *short* ends of a 9-pin strip up into U4 from below and solder. Put the sensor board on the long ends, chip facing **down**, the GND end nearest the radio. Solder. The long pins can stay as they are.
3. **Pressure board.** Short ends of a 6-pin strip down into U6 from above and solder. Slide the printed packer between the pins, comb side first. Put the sensor board on, chip facing **down**, and solder. The packer keeps its metal chip 2 mm clear of the accelerometer's pins. Without it they could touch and short out.
4. Put a dab of hot glue or foam under the free edge of both boards, so they can't shake.
5. Radio on U5, antenna lead clipped on (cut the big SMA plug off, solder the inner wire to the antenna spring). After the range test, hold the small plug down with a dab of hot glue: after landing the radio is how you find the can.
6. **Heater: two 15 Ω resistors in a row,** 5 mm apart, never one alone. Put heat-shrink over every bare leg.
7. Wires. No pin strip on the light sensors: solder the wires straight on, joints no taller than 1 mm.
8. Hot glue where each wire leaves the board. That is where wires break in a landing.

## Wire list

Thin stranded wire (28 AWG or so), red and black for the battery a bit thicker (24 to 26 AWG). The lengths leave about 6 cm spare, so the board can lie beside the core while you solder.

| From | Wire | Colour | Hole on the main board | Cut to |
|---|---|---|---|---|
| thermistor A | either leg | green | TH1 1 | 100 mm |
| thermistor A | either leg | green | TH1 2 | 105 mm |
| thermistor B | either leg | green | TH2 1 | 100 mm |
| thermistor B | either leg | green | TH2 2 | 105 mm |
| heater | top lead of the upper resistor | orange | R8 2 | 85 mm |
| heater | bottom lead of the lower resistor | orange | R8 1 | 115 mm |
| battery | + | red | J1 + | 120 mm |
| battery | - | black | J1 GND | 125 mm |
| USB lead | GND | black | J4 GND | 100 mm |
| USB lead | D- | white | J4 D- | 105 mm |
| USB lead | D+ | green | J4 D+ | 100 mm |
| light sensor B | VIN | red | U8 3V3 | 100 mm |
| light sensor B | GND | black | U8 GND | 100 mm |
| light sensor B | SCL | yellow | U8 SCL | 100 mm |
| light sensor B | SDA | blue | U8 SDA | 100 mm |
| light sensor A | VIN | red | U7 3V3 | 100 mm |
| light sensor A | GND | black | U7 GND | 95 mm |
| light sensor A | SCL | yellow | U7 SCL | 95 mm |
| light sensor A | SDA | blue | U7 SDA | 95 mm |
| servo | GND | brown | J6 1 | 75 mm |
| servo | + | red | J6 2 | 80 mm |
| servo | signal | orange | J6 3 | 75 mm |
| switch | middle leg | violet | SW1 2 | 70 mm |
| switch | an outer leg | violet | SW1 1 | 65 mm |
| antenna | plug on the radio | grey | antenna spring | 80 mm |

J2, J3 and J5 stay empty. INT on the light sensors is not used.

## Things that go wrong easily

- **Battery polarity.** Check with a multimeter that red really is + *before* the first plug-in. The board has no protection against a swapped battery.
- **J1 gets wires, not a socket.** The socket goes on the end of those wires, down in the base next to the hatch, so the battery can be changed without opening the can.
- **USB lead.** Cut the plug off the servo's lead and use it as a 3-wire lead from J4 (GND, D-, D+) down to the hatch. It is the only way to load code or read the log once the can is closed. **Never connect the red 5 V wire** while the battery is in.
- **Servo.** Brown is -, red is +, orange is signal: J6 pins 1, 2, 3.
- **Heater.** Always two 15 Ω resistors in a row. One on its own reaches 73 °C in its hole, or 136 °C without foil, and PETG goes soft at about 72 °C. The code can't prevent that, because it watches the *vial*. Two in a row stay under 40 °C.
- **Bare legs.** Foil touching a bare leg is a short circuit, so sleeve all four legs and the joint in the middle before wrapping.
- **Foil.** Wrap the heater in kitchen foil and lead the end of the same piece through the slot beside it, so that it lines the hole for vial A. Line the hole for vial B too. **Cut a hole of 7 x 13 mm in both linings where the light sensor looks in,** or it sees nothing. Shiny or dull side doesn't matter.
- **Thermistor A** goes inside the foil, right against the vial. With the heater flat out it reads 2 °C below the water's average there, and the code adds that back (`NTC_A_LAG_C` in `main.py`). Check it once with a thermometer in the water.
- Slide the wires for the light sensors, battery and USB down the middle groove **before** the battery goes in.

## Pins, for checking with a multimeter

| Part | Main board holes, in order |
|---|---|
| U4 accelerometer | GND, 3V3, 3V3, SCLK, MOSI, MISO, CS, INT1, INT2 |
| U6 pressure | 3V3, GND, SCLK, MOSI, CS, MISO |
| U7, U8 light sensors | SCL, SDA, INT, (empty), GND, 3V3 |
| J6 servo | -, +, signal |
| J4 USB | GND, D-, D+ |
