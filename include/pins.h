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
// Do not use
// ---------------------------------------------------------------------------
// G0 G45 G47 G41   internal I2C, IR, LED driver
// G35 G36 G37      octal PSRAM, same loss as the carrier's N16R8
// G19 G20          native USB, the only console and the only way to flash
// G43 G44          UART0
// G3 G46           strapping. Being on the proto header does not make them free
//
// Free and unallocated: G39, the Grove port, and the proto area.
//
// The bottom header has one 3V3 and one GND socket and two things needing both.
// Solder a header into the proto area and bus the rails there.

// ---------------------------------------------------------------------------
// Timing — for the 01-04 bring-up sketches ONLY
// ---------------------------------------------------------------------------
// 05_vtp uses none of these. It has no shared tick, runs the IMU at 1600 Hz,
// and takes its bit rate from VTP_CAN_BITRATE_KBPS in src/05_vtp/vtp_device.h,
// which is 1000 because that is what a Haltech broadcasts.
//
// Left here because 01-04 still reference them. Do not read the 500000 below
// as this rig's CAN speed: change the bit rate in vtp_device.h, and a
// listen-only node at the wrong rate hears nothing and reports no error while
// it fails to.

#define SAMPLE_INTERVAL_MS 40   // 25 Hz, 1:1 with a GPS epoch
#define IMU_RATE_HZ        200
#define CAN_BITRATE        500000
