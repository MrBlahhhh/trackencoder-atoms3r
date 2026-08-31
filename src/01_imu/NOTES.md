# 01_imu

Not written yet. What `main.cpp` here has to do:

- M5Unified, BMI270 at 200 Hz, raw accel and gyro straight out, no filtering.
- CSV to USB CDC serial: `micros, ax, ay, az, gx, gy, gz`.
- Count I2C errors and print the running total. Zero is the pass mark (T1).
- Still-calibration on boot: 5 s stationary, report gyro bias. Under 1 °/s.
- **Six-position sign check.** Lay the Atom on each of its six faces, record
  which axis reads +1 g, and write the remap matrix down in this file. That
  matrix is the answer to the carrier's `setAxisRemap()` question, which is
  the bug documented in the carrier repo's `docs/enclosure-and-mounting.md` §2.

The BMM150 hangs off the BMI270's auxiliary I2C hub, so magnetometer data comes
through the BMI270 rather than as its own device. Worth confirming it reads at
all, but the carrier gets its 9th axis from the GPS module's QMC5883L instead.
