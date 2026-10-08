// Pin map for the AtomS3R Ext mock-up rig.
//
// This is the only file that changes when the Socketed Autosports carrier
// boards land. Every constant carries the carrier's GPIO next to it, so the
// diff at that point is this file and nothing else.
//
// Carrier numbers are from its README pin map, which comes from Espressif's
// own J1/J3 tables for the ESP32-S3-DevKitC-1 v1.1.

#pragma once

// ---------------------------------------------------------------------------
// CAN1 - native TWAI, SN65HVD230 on the bottom pins
// ---------------------------------------------------------------------------
// G5/G6 because that is where the M5Stack Atomic CANBus Base lands CAN if you
// stack one under the Atom instead of wiring a bare transceiver.

#define PIN_CAN1_TX 6   // carrier: GPIO21
#define PIN_CAN1_RX 5   // carrier: GPIO39

// ---------------------------------------------------------------------------
// GPS
// ---------------------------------------------------------------------------
// RX and TX below are the ESP32's names. The module's silkscreen uses its own,
// so PIN_GPS_TX goes to the module's RX pad.
//
// Default is a MAX-M10S breakout on the bottom header, which keeps everything
// on one connector and leaves the Grove port unplugged. That matters: Grove
// carries 5 V and the MAX-M10S is a 1.76-3.6 V part.
//
// Set GPS_ON_GROVE to 1 for a Matek M10Q-5883 instead. It takes 4-9 V, so the
// Grove port suits it, and G1/G2 are the only pins on that connector.

#define GPS_ON_GROVE 0

#if GPS_ON_GROVE
  #define PIN_GPS_TX 2    // Grove yellow -> module RX. carrier: GPIO17
  #define PIN_GPS_RX 1    // Grove white  <- module TX. carrier: GPIO18
#else
  #define PIN_GPS_TX 38   // bottom -> module RX. carrier: GPIO17
  #define PIN_GPS_RX 8    // bottom <- module TX. carrier: GPIO18
#endif

#define GPS_BAUD   115200

// Only if the module breaks PPS out, which the -5883 modules do not and a
// MAX-M10S breakout does. The carrier's GPIO2 is reserved for exactly this and
// is its only spare pin.
#define PIN_GPS_PPS 7   // carrier: GPIO2

// ---------------------------------------------------------------------------
// QMC5883L compass, on the GPS module's CL/DA pads
// ---------------------------------------------------------------------------
// Its own bus here. On the carrier this shares I2C with the IMU; on the Atom
// the IMU bus is G0/G45, which is internal, has the LED driver on it and uses
// a strapping pin as the clock. Not somewhere to hang a flying lead.

// Only reachable with GPS_ON_GROVE == 1. A MAX-M10S has no compass, and G38 is
// its UART otherwise.
#define PIN_MAG_SCL 39  // carrier: GPIO16 (shared with the IMU)
#define PIN_MAG_SDA 38  // carrier: GPIO15 (shared with the IMU)
#define MAG_I2C_ADDR 0x0D

// ---------------------------------------------------------------------------
// IMU - BMI270 + BMM150, internal
// ---------------------------------------------------------------------------
// Nothing to wire and nothing to define. M5Unified owns G0/G45. Listed only so
// nobody goes looking for the pins.
//
//   G0  SYS_SCL
//   G45 SYS_SDA
//
// The carrier's IMU is a BNO055 on a Qwiic lead off GPIO15/16 instead, and it
// fuses on-chip. This one does not. See README §1.

// ---------------------------------------------------------------------------
// Optional stage 2 - CAN2, bare MCP2515 + 16 MHz + SN65HVD230 on the proto area
// ---------------------------------------------------------------------------

#define PIN_CAN2_SCK  12  // carrier: GPIO40
#define PIN_CAN2_MOSI 11  // carrier: GPIO41
#define PIN_CAN2_MISO 13  // carrier: GPIO42
#define PIN_CAN2_CS   10  // carrier: GPIO47
#define PIN_CAN2_INT   9  // carrier: GPIO8

// ---------------------------------------------------------------------------
// Optional K-line - L9637D on the AtomS3R carrier, AtomS3R Ext only
// ---------------------------------------------------------------------------
// Flying leads from the Ext's top proto grid down to the carrier's KTX / KRX
// wire pads; the bottom header has no pins to spare, and G5/G6 stay CAN's.
// G17 and G21 sit side by side on the Ext's header and nothing else here
// takes them. Only wired, and only meaningful, when the L9637D is fitted.
// RX arrives at 3.3 V through the carrier's 10k / 20k divider; TX drives the
// L9637's TTL input push-pull, with the carrier's 4.7k pull-up to 3V3 (not
// 5 V: G17 is not 5 V tolerant) holding it idle while the pin is floating.

#define PIN_KLINE_TX 17   // Ext proto G17 -> carrier KTX -> L9637D pin 4
#define PIN_KLINE_RX 21   // Ext proto G21 <- carrier KRX <- L9637D pin 1 (divided)

// ---------------------------------------------------------------------------
// Do not use
// ---------------------------------------------------------------------------
// G0 G45 G47 G41   internal I2C, IR, LED driver
// G35 G36 G37      octal PSRAM, same loss as the carrier's N16R8
// G19 G20          native USB, the only console and the only way to flash
// G43 G44          UART0
// G3 G46           strapping. Being on the proto header does not make them free
//
// Free and unallocated: G39, the Grove port, and the proto area apart from
// CAN2's five pins and the K-line's G17 / G21.
//
// The bottom header has one 3V3 and one GND socket and two things needing both.
// Solder a header into the proto area and bus the rails there.

// ---------------------------------------------------------------------------
// Timing: for the 01-04 bring-up sketches ONLY
// ---------------------------------------------------------------------------
// 05_vtp uses none of these. It has no shared tick, runs the IMU at 1600 Hz,
// and takes its bit rate from VTP_CAN_BITRATE_KBPS in src/05_vtp/vtp_device.h:
// 500 for the R53 by default, -D VTP_CAN_BITRATE_KBPS=1000 for a Haltech.
//
// Left here because 01-04 still reference them. The 500000 below matching the
// 05_vtp default is a coincidence, not a link: change the bit rate in
// vtp_device.h, and a listen-only node at the wrong rate hears nothing and
// reports no error while it fails to.

#define SAMPLE_INTERVAL_MS 40   // 25 Hz, 1:1 with a GPS epoch
#define IMU_RATE_HZ        200
#define CAN_BITRATE        500000

// ---------------------------------------------------------------------------
// Shift light - WS2812B strip
// ---------------------------------------------------------------------------
// The Grove port, because it is the only connector on the Atom carrying data,
// 5 V and ground together, and with GPS_ON_GROVE at 0 it is sitting empty.
// G2 is the yellow pin. G39, the one spare bottom pin, is the alternative, but
// then power and ground come off a header that already has one 3V3 socket and
// one GND socket serving two loads.
//
// Two things the bench forgives and a car does not:
//
//   Logic level. A WS2812B at 5 V wants 0.7 x VDD = 3.5 V to read a one, and
//   this pin swings 3.3. It works on a short lead at room temperature and goes
//   intermittent on a long warm one. Either a 74AHCT125 in the path, or run
//   the strip off ~4.4 V through a series diode so the threshold comes down to
//   meet the pin. The S3-Zero in the car today has the same 200 mV shortfall,
//   so this is a risk the project already carries rather than a new one.
//
//   Current. Grove 5 V is the USB input, shared with the S3, the GPS and the
//   transceiver. Eight pixels at full white is about 480 mA on their own. At
//   brightness 75 with a few slots lit it is nearer 60 mA and bench sweeps are
//   fine; a car install gets its own 5 V supply with the grounds tied.
//
// 330-470 ohm in series at the MCU end, bulk cap across the strip at its end.

#ifndef PIN_SHIFT_LED
#define PIN_SHIFT_LED 2   // Grove yellow
#endif

#if GPS_ON_GROVE && PIN_SHIFT_LED == 2
#error "Grove cannot carry both a Matek GPS and the strip: move PIN_SHIFT_LED to 39"
#endif
