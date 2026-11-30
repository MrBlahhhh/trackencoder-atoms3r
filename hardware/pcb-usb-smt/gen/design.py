#!/usr/bin/env python3
"""TrackEncoder logger sender, fully surface-mounted ("option B").

The one place the circuit and the placement are written down. Everything else
in gen/ reads these tables: symbols, schematic, board, checks, BOM and CPL.

Top view, origin at the top-left board corner, x right, y down, millimetres.
The cable edge is the bottom edge (y = BOARD_H).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = 'trackencoder-smt'
REV = 'A'
BOARD_W, BOARD_H = 59.0, 50.0
HOLE_INSET = 3.5
ANT_KEEPOUT_Y = 6.9           # no copper above this line, both layers (the module's antenna area ends at 6.0, its first pads start at 7.04)

C0603 = 'Capacitor_SMD:C_0603_1608Metric'
C0805 = 'Capacitor_SMD:C_0805_2012Metric'
R0603 = 'Resistor_SMD:R_0603_1608Metric'
L0603 = 'Inductor_SMD:L_0603_1608Metric'
TP = 'TestPoint:TestPoint_Pad_D1.5mm'

PARTS = []
_count = {}


def add(prefix, value, fp, nets, at, rot=0, mpn='', lcsc='', names=None, types=None,
        sym=None, note='', jlc=True, bom=True, block='MCU', ref=None):
    if ref is None:
        _count[prefix] = _count.get(prefix, 0) + 1
        ref = f'{prefix}{_count[prefix]}'
    nets = {str(k): v for k, v in nets.items()}
    names = {str(k): v for k, v in (names or {}).items()}
    types = {str(k): v for k, v in (types or {}).items()}
    PARTS.append(dict(ref=ref, value=value, footprint=fp, nets=nets, x=at[0], y=at[1], rot=rot,
                      mpn=mpn or value, lcsc=lcsc, names=names, types=types,
                      sym=sym or value, note=note, jlc=jlc, bom=bom, block=block))
    return ref


def two(prefix, value, fp, a, b, at, rot, mpn, lcsc, block, note=''):
    return add(prefix, value, fp, {1: a, 2: b}, at, rot, mpn, lcsc, sym=prefix + '_2pin', block=block, note=note)


def r(value, a, b, at, rot=0, block='MCU', note=''):
    mpn, lcsc = {'5.1k': ('0603WAF5101T5E', 'C23186'), '10k': ('0603WAF1002T5E', 'C25804'),
                 '4.7k': ('0603WAF4701T5E', 'C23162'), '330R': ('0603WAF3300T5E', 'C23138'),
                 '0R': ('0603WAF0000T5E', 'C21189'), '10R': ('0603WAF100JT5E', 'C22859'),
                 '100R': ('0603WAF1000T5E', 'C22775')}[value]
    return two('R', value, R0603, a, b, at, rot, mpn, lcsc, block, note)


def c(value, a, b, at, rot=0, block='MCU', note=''):
    fp, mpn, lcsc = {'100nF': (C0603, 'CC0603KRX7R9BB104', 'C14663'),
                     '1uF': (C0603, 'CL10A105KB8NNNC', 'C15849'),
                     '10nF': (C0603, '0603B103K500NT', 'C57112'),
                     '10uF': (C0805, 'CL21A106KAYNNNE', 'C15850'),
                     '22uF': (C0805, 'CL21A226MAQNNNE', 'C45783')}[value]
    return two('C', value, fp, a, b, at, rot, mpn, lcsc, block, note)


# ---------------------------------------------------------------- MCU
ESP_NAMES = {1: 'GND', 2: '3V3', 3: 'EN', 4: 'IO4', 5: 'IO5', 6: 'IO6', 7: 'IO7', 8: 'IO15', 9: 'IO16',
             10: 'IO17', 11: 'IO18', 12: 'IO8', 13: 'IO19', 14: 'IO20', 15: 'IO3', 16: 'IO46', 17: 'IO9',
             18: 'IO10', 19: 'IO11', 20: 'IO12', 21: 'IO13', 22: 'IO14', 23: 'IO21', 24: 'IO47', 25: 'IO48',
             26: 'IO45', 27: 'IO0', 28: 'IO35', 29: 'IO36', 30: 'IO37', 31: 'IO38', 32: 'IO39', 33: 'IO40',
             34: 'IO41', 35: 'IO42', 36: 'RXD0', 37: 'TXD0', 38: 'IO2', 39: 'IO1', 40: 'GND', 41: 'GND'}
# The firmware pin map. GPIO number -> net. checks.py proves the copper against this.
GPIO = {0: 'BOOT', 1: 'I2C_SDA', 2: 'I2C_SCL', 4: 'IMU_INT1', 5: 'CAN_RX', 6: 'CAN_TX', 7: 'GPS_PPS',
        8: 'GPS_TXD', 14: 'LCD_CS', 15: 'LCD_SCK', 16: 'LCD_BL', 19: 'USB_DM', 20: 'USB_DP',
        21: 'LCD_MOSI', 38: 'GPS_RXD', 39: 'SPARE_G39', 41: 'BTN', 42: 'LCD_DC', 47: 'LED_DATA',
        48: 'LCD_RST'}
GPIO_UNUSED_MUST_BE_OPEN = (35, 36, 37)   # octal PSRAM inside the N8R8 module
esp = {1: 'GND', 2: '+3V3', 3: 'EN', 40: 'GND', 41: 'GND'}
for pad, name in ESP_NAMES.items():
    if name.startswith('IO') and int(name[2:]) in GPIO:
        esp[pad] = GPIO[int(name[2:])]
esp_types = {p: 'bidirectional' for p in ESP_NAMES}
esp_types.update({1: 'power_in', 2: 'power_in', 40: 'power_in', 41: 'power_in', 3: 'input'})
add('U', 'ESP32-S3-WROOM-1-N8R8', 'SMT:ESP32-S3-WROOM-1', esp, (20.0, 12.75), 0,
    lcsc='C2913201', names=ESP_NAMES, types=esp_types, sym='ESP32-S3-WROOM-1', block='MCU',
    note='8 MB flash, 8 MB octal PSRAM (GPIO35-37 left open). Antenna end on the top board edge', ref='U1')
c('100nF', '+3V3', 'GND', (8.85, 8.6), 180, 'MCU', 'at U1 pin 2')
c('22uF', '+3V3', 'GND', (5.4, 8.6), 0, 'MCU', 'module bulk, at U1 pin 2')
r('10k', '+3V3', 'EN', (4.0, 28.0), 0, 'MCU', 'EN pull-up')
c('1uF', 'EN', 'GND', (7.2, 28.0), 0, 'MCU', 'EN delay, with the 10k: 10 ms')
SW = 'Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A'
for label, net, y in (('RESET', 'EN', 12.6), ('USER', 'BTN', 18.4), ('BOOT', 'BOOT', 24.2)):
    add('SW', label, SW, {1: net, 2: 'GND'}, (5.3, y), 0, 'TS-1187A-B-A-B', 'C318884', sym='SW_2pin', block='MCU')

# ---------------------------------------------------------------- USB and power
usb = {a: 'VBUS' for a in ('A4', 'A9', 'B4', 'B9')}
usb.update({a: 'GND' for a in ('A1', 'A12', 'B1', 'B12', 'SH')})
usb.update({'A5': 'CC1', 'B5': 'CC2', 'A6': 'USB_DP_CONN', 'B6': 'USB_DP_CONN',
            'A7': 'USB_DM_CONN', 'B7': 'USB_DM_CONN'})
usb_names = {k: {'A6': 'D+', 'B6': 'D+', 'A7': 'D-', 'B7': 'D-', 'A8': 'SBU1', 'B8': 'SBU2', 'SH': 'SHIELD'}.get(k, v)
             for k, v in {**usb, 'A8': '', 'B8': ''}.items()}
USB_Y = BOARD_H - 3.35        # the footprint's body then overhangs the edge by 0.30 mm, as designed
USB_X = 21.9
add('J', 'USB-C', 'SMT:USB_C_Receptacle_HRO_TYPE-C-31-M-12-edge', usb, (USB_X, USB_Y), 0, 'TYPE-C-31-M-12',
    'C165948', names=usb_names, sym='USB_C_16P', block='Power',
    note='four through-hole shell stakes in plated slots, on GND', ref='J2')
r('5.1k', 'CC1', 'GND', (USB_X - 2.2, 39.0), 90, 'Power')
r('5.1k', 'CC2', 'GND', (USB_X + 1.2, 39.6), 90, 'Power')
add('U', 'USBLC6-2SC6', 'Package_TO_SOT_SMD:SOT-23-6',
    {1: 'USB_DP', 2: 'GND', 3: 'USB_DM', 4: 'USB_DM_CONN', 5: 'VBUS', 6: 'USB_DP_CONN'}, (16.5, 36.0), 0,
    lcsc='C7519', names={1: 'IO1', 2: 'GND', 3: 'IO2', 4: 'IO2', 5: 'VBUS', 6: 'IO1'},
    types={2: 'power_in', 5: 'power_in'}, block='Power',
    note='flow-through: pins 1/6 and 3/4 are joined inside the part', ref='U5')
add('F', '0.5A', 'Fuse:Fuse_1206_3216Metric', {1: 'VBUS', 2: '+5V'}, (27.7, 38.9), 0, 'JK-nSMD050-30', 'C720075',
    sym='F_2pin', block='Power', note='resettable, 0.5 A hold, 1 A trip, 30 V')
add('U', 'TLV76733DRVR', 'Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm',
    {1: '+3V3', 2: '+3V3', 3: 'GND', 4: '+5V', 5: 'GND', 6: '+5V', 7: 'GND'}, (14.4, 30.6), 0,
    lcsc='C2848334', names={1: 'OUT', 2: 'SNS', 3: 'GND', 4: 'EN', 5: 'GND', 6: 'IN', 7: 'EP'},
    types={1: 'power_out', 2: 'input', 3: 'power_in', 4: 'input', 5: 'power_in', 6: 'power_in', 7: 'power_in'},
    block='Power', note='1 A LDO; SNS to OUT, EN to IN', ref='U3')
c('10uF', '+5V', 'GND', (17.5, 30.6), 90, 'Power', 'LDO input')
c('22uF', '+3V3', 'GND', (11.8, 30.6), 270, 'Power', 'LDO output')

# ---------------------------------------------------------------- CAN
add('U', 'SN65HVD230DR', 'Package_SO:SOIC-8_3.9x4.9mm_P1.27mm',
    {1: 'CAN_TX', 2: 'GND', 3: '+3V3', 4: 'CAN_RX', 6: 'CANL', 7: 'CANH', 8: 'CAN_RS'}, (4.9, 33.6), 270,
    lcsc='C12084', names={1: 'D', 2: 'GND', 3: 'VCC', 4: 'R', 5: 'Vref', 6: 'CANL', 7: 'CANH', 8: 'Rs'},
    types={1: 'input', 2: 'power_in', 3: 'power_in', 4: 'output', 5: 'passive', 8: 'input'}, block='CAN',
    note='listen-only is set in firmware (TWAI); Rs to ground = high speed', ref='U2')
c('100nF', '+3V3', 'GND', (8.4, 30.9), 90, 'CAN', 'at U2 pin 3')
r('0R', 'CAN_RS', 'GND', (8.4, 35.6), 90, 'CAN', 'Rs = 0 ohm: high-speed mode. 10k here slew-limits')
add('D', 'PESD1CAN', 'Package_TO_SOT_SMD:SOT-23', {1: 'CANH', 2: 'CANL', 3: 'GND'}, (4.6, 39.9), 0,
    lcsc='C2687121', names={1: 'CANH', 2: 'CANL', 3: 'GND'}, block='CAN',
    note='pins 1 and 2 are the bus lines, pin 3 the common node (Nexperia table 2)')
TERM = 'TerminalBlock:TerminalBlock_Xinya_XY308-2.54-3P_1x03_P2.54mm_Horizontal'
TERM_Y = BOARD_H - 4.3
add('J', 'CAN', TERM, {1: 'CANH', 2: 'CANL', 3: 'GND'}, (9.3, TERM_Y), 0, 'XY308-2.54-3P', 'C557686',
    names={1: 'CANH', 2: 'CANL', 3: 'GND'}, sym='TERM_CAN', block='CAN',
    note='THROUGH-HOLE screw terminal: JLC hand-solder (THT) line', ref='J1')

# ---------------------------------------------------------------- GPS
GPS_X, GPS_Y = 36.8, 35.5
SMA_X = GPS_X - 3.3            # the SMA centre pin sits straight under RF_IN (pin 11)
gps = {1: 'GND', 2: 'GPS_TXD', 3: 'GPS_RXD', 4: 'GPS_PPS', 6: 'GPS_VBCKP', 7: '+3V3', 8: '+3V3',
       9: 'GPS_RESET_N', 10: 'GND', 11: 'GPS_RF', 12: 'GND', 14: 'GPS_VCC_RF', 18: 'GPS_SAFEBOOT_N'}
add('U', 'MAX-M10S-00B', 'RF_GPS:ublox_MAX', gps, (GPS_X, GPS_Y), 270, lcsc='C4153167',
    names={1: 'GND', 2: 'TXD', 3: 'RXD', 4: 'TIMEPULSE', 5: 'EXTINT', 6: 'V_BCKP', 7: 'V_IO', 8: 'VCC',
           9: 'RESET_N', 10: 'GND', 11: 'RF_IN', 12: 'GND', 13: 'LNA_EN', 14: 'VCC_RF', 15: 'VIO_SEL',
           16: 'SDA', 17: 'SCL', 18: 'SAFEBOOT_N'},
    types={1: 'power_in', 10: 'power_in', 12: 'power_in', 7: 'power_in', 8: 'power_in', 2: 'output',
           3: 'input', 4: 'output', 5: 'input', 6: 'passive', 9: 'input', 11: 'passive', 13: 'output',
           14: 'passive', 15: 'input', 16: 'bidirectional', 17: 'input', 18: 'input'},
    block='GPS', note='VIO_SEL open = 3.3 V I/O. V_BCKP open (no backup supply fitted), on a test pad',
    ref='U4')
c('100nF', '+3V3', 'GND', (33.5, 28.75), 0, 'GPS', 'at U4 VCC / V_IO')
c('10uF', '+3V3', 'GND', (33.3, 26.8), 0, 'GPS', 'GPS supply bulk')
add('J', 'SMA', 'SMT:SMA_EdgeLaunch_BWSMA-KE-P001', {1: 'GND', 2: 'GND', 3: 'GND', 4: 'GND', 5: 'GPS_RF'},
    (SMA_X, BOARD_H), 0, 'BWSMA-KE-P001', 'C496550',
    names={1: 'GND', 2: 'GND', 3: 'GND', 4: 'GND', 5: 'SIG'}, sym='SMA_EDGE', block='GPS',
    note='edge-launch SMA jack, legs soldered on BOTH faces of the 1.6 mm board (pads 3, 4 are on the back): '
         'JLC hand-solder line', ref='J3')
BIAS_Y1, BIAS_Y2 = 42.28, 43.85
add('L', '27nH', L0603, {1: 'GPS_RF', 2: 'ANT_BIAS'}, (SMA_X + 0.787, BIAS_Y2), 0, 'LQW18AN27NJ00D', 'C98072',
    sym='L_2pin', block='GPS', note='bias-T inductor (u-blox L3), pad 1 sits on the RF track')
r('10R', 'ANT_BIAS', 'GPS_VCC_RF', (GPS_X - 0.3, BIAS_Y1), 0, 'GPS', 'antenna supply limiter (u-blox R8)')
c('10nF', 'ANT_BIAS', 'GND', (SMA_X + 3.95, BIAS_Y2), 0, 'GPS', 'bias-T RF bypass (u-blox C14)')

# ---------------------------------------------------------------- IMU
IMU_X, IMU_Y = 28.0, 30.2
add('U', 'BMI270', 'Package_LGA:Bosch_LGA-14_3x2.5mm_P0.5mm',
    {1: 'GND', 4: 'IMU_INT1', 5: '+3V3', 6: 'GND', 7: 'GND', 8: '+3V3', 12: '+3V3', 13: 'I2C_SCL', 14: 'I2C_SDA'},
    (IMU_X, IMU_Y), 0, lcsc='C2836813',
    names={1: 'SDO', 2: 'ASDx', 3: 'ASCx', 4: 'INT1', 5: 'VDDIO', 6: 'GNDIO', 7: 'GND', 8: 'VDD', 9: 'INT2',
           10: 'OCSB', 11: 'OSDO', 12: 'CSB', 13: 'SCx', 14: 'SDx'},
    types={1: 'input', 4: 'output', 5: 'power_in', 6: 'power_in', 7: 'power_in', 8: 'power_in', 12: 'input',
           13: 'input', 14: 'bidirectional'},
    block='IMU', note='I2C 0x68: SDO to GND, CSB to VDDIO. ASDx, ASCx, OCSB, OSDO, INT2 open (datasheet table 22)',
    ref='U6')
c('100nF', '+3V3', 'GND', (26.4, 33.3), 180, 'IMU', 'BMI270 VDDIO')
c('100nF', '+3V3', 'GND', (29.6, 33.3), 180, 'IMU', 'BMI270 VDD')
r('4.7k', '+3V3', 'I2C_SDA', (26.3, 27.1), 0, 'IMU', 'I2C pull-up')
r('4.7k', '+3V3', 'I2C_SCL', (29.5, 27.1), 180, 'IMU', 'I2C pull-up')

# ---------------------------------------------------------------- status LED, LCD
COL = 32.6      # the column of small parts between the module and the display
add('D', 'WS2812B-2020', 'LED_SMD:LED_WS2812B-2020_PLCC4_2.0x2.0mm',
    {2: 'GND', 3: 'LED_DIN', 4: '+5V'}, (COL, 21.6), 0, 'WS2812B-2020-V6', 'C52917434',
    names={1: 'DOUT', 2: 'VSS', 3: 'DIN', 4: 'VDD'}, types={2: 'power_in', 4: 'power_in', 3: 'input', 1: 'output'},
    block='LED', note='status LED on +5V, 3.3 V data through 330R')
c('100nF', '+5V', 'GND', (COL, 19.3), 0, 'LED', 'at the WS2812B')
r('330R', 'LED_DATA', 'LED_DIN', (COL, 23.9), 0, 'LED', 'series resistor at the MCU end of DIN')
LCD_X, LCD_Y = 45.2, 18.6     # centre of the panel seat (17.58 x 20.82 mm)
lcd_names = {1: 'GND', 2: 'LEDK', 3: 'LEDA', 4: 'VDD', 5: 'GND', 6: 'GND', 7: 'D/C', 8: 'CS', 9: 'SCL',
             10: 'SDA', 11: 'RESET', 12: 'GND'}
add('LCD', 'N085-1212TBWIG41-H12', 'SMT:LCD_N085-1212TBWIG41-H12',
    {1: 'GND', 2: 'LCD_LEDK', 3: 'LCD_LEDA', 4: '+3V3', 5: 'GND', 6: 'GND', 7: 'LCD_DC', 8: 'LCD_CS',
     9: 'LCD_SCK', 10: 'LCD_MOSI', 11: 'LCD_RST', 12: 'GND'}, (LCD_X, LCD_Y), 0, 'N085-1212TBWIG41-H12',
    'C5123573', names=lcd_names,
    types={1: 'power_in', 5: 'power_in', 6: 'power_in', 12: 'power_in', 4: 'power_in', 2: 'passive',
           3: 'passive', 7: 'input', 8: 'input', 9: 'input', 10: 'input', 11: 'input'},
    sym='LCD_GC9107_12P', block='LCD', jlc=False,
    note='HAND-FITTED: 0.85 in 128x128 IPS, GC9107. Solder its 12-way 0.7 mm FPC tail to these pads, '
         'then fold the panel up over them onto foam tape', ref='LCD1')
c('100nF', '+3V3', 'GND', (COL, 9.0), 0, 'LCD', 'panel VDD')
r('100R', '+5V', 'LCD_LEDA', (COL, 11.0), 0, 'LCD', 'backlight: (5 V - 3.0 V) / 100R = 20 mA')
add('Q', 'AO3400A', 'Package_TO_SOT_SMD:SOT-23', {1: 'LCD_BL', 2: 'GND', 3: 'LCD_LEDK'}, (COL, 13.9), 0,
    lcsc='C20917', names={1: 'G', 2: 'S', 3: 'D'}, types={1: 'input'}, block='LCD',
    note='backlight low-side switch, PWM from GPIO16')
r('10k', 'LCD_BL', 'GND', (COL, 16.8), 0, 'LCD', 'gate pull-down: backlight off through reset')

# ---------------------------------------------------------------- spare terminal, probe pads, holes
add('J', 'SPARE', TERM, {1: '+3V3', 2: 'SPARE_G39', 3: 'GND'}, (44.3, TERM_Y), 0, 'XY308-2.54-3P', 'C557686',
    names={1: '3V3', 2: 'G39', 3: 'GND'}, sym='TERM_SPARE', block='IO',
    note='THROUGH-HOLE screw terminal: JLC hand-solder (THT) line. G39 is a 3.3 V GPIO', ref='J4')
PROBES = [('5V', '+5V'), ('3V3', '+3V3'), ('GND', 'GND'), ('CANH', 'CANH'), ('CANL', 'CANL'),
          ('PPS', 'GPS_PPS'), ('G39', 'SPARE_G39'), ('GTX', 'GPS_TXD'), ('GRX', 'GPS_RXD'),
          ('GRST', 'GPS_RESET_N'), ('SAFE', 'GPS_SAFEBOOT_N'), ('VBCK', 'GPS_VBCKP')]
PROBE_AT = {}
for i, (label, net) in enumerate(PROBES):
    at = (45.4 + 3.3 * (i % 4), 31.6 + 3.0 * (i // 4))
    PROBE_AT[label] = at
    add('TP', label, TP, {1: net}, at, 0, sym='TP_1pin', block='IO', jlc=False, bom=False)
HOLES = [(HOLE_INSET, HOLE_INSET), (BOARD_W - HOLE_INSET, HOLE_INSET),
         (HOLE_INSET, BOARD_H - HOLE_INSET), (BOARD_W - HOLE_INSET, BOARD_H - HOLE_INSET)]
for at in HOLES:
    add('H', 'M3', 'MountingHole:MountingHole_3.2mm_M3', {}, at, 0, sym='HOLE', block='IO', jlc=False, bom=False)

BY_REF = {p['ref']: p for p in PARTS}

# ---------------------------------------------------------------- net classes
NETCLASS = {
    'Default': dict(track=0.25, clearance=0.2, via=0.6, drill=0.3),
    'Power': dict(track=0.6, clearance=0.2, via=0.6, drill=0.3),
    'CAN': dict(track=0.3, clearance=0.25, via=0.6, drill=0.3),
    'USB': dict(track=0.25, clearance=0.2, via=0.6, drill=0.3),
    'RF': dict(track=0.8, clearance=0.2, via=0.6, drill=0.3),
    'Fine': dict(track=0.2, clearance=0.2, via=0.5, drill=0.25),
}
NET_CLASS = {'+5V': 'Power', '+3V3': 'Power', 'GND': 'Power', 'VBUS': 'Power',
             'CANH': 'CAN', 'CANL': 'CAN',
             'USB_DP': 'USB', 'USB_DM': 'USB', 'USB_DP_CONN': 'USB', 'USB_DM_CONN': 'USB',
             'GPS_RF': 'RF'}
BOARD_MIN = dict(track=0.2, clearance=0.2, edge=0.5, hole_clearance=0.25, text=0.8, via_annulus=0.13,
                 hole=0.3, hole_to_hole=0.25)

# What JLC cannot place: bought and fitted by hand.
HAND_FIT = [dict(ref='LCD1', what='0.85 in 128 x 128 IPS TFT, GC9107, 4-wire SPI, 12-way 0.7 mm solder-tail FPC',
                 mpn='N085-1212TBWIG41-H12 (Wisevision / Newvisio)', source='LCSC C5123573, or displaymodule.com DM-TFT085-483')]

if __name__ == '__main__':
    for p in PARTS:
        print(p['ref'], p['value'], p['footprint'], p['x'], p['y'], p['rot'])
