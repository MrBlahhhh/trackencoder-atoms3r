# Firmware host regressions

Run `python tests/host/run.py`. Uses `CXX`, `g++` on PATH, or PlatformIO's
bundled Windows host compiler. Build outputs live in a temporary directory.

The harnesses compile the actual CAN and IMU translation units plus the vendored
VTP encoder. The small stubs replace only hardware, NVS and scheduling APIs.
Tests cover same-speed retries after counted losses, successful/rollback driver
counter resets, deferred/coalesced persistence, recovery and persistent driver
failure, explicit per-connection smoothing, and the first sample after gyro zero
is set or cleared. The TWAI stub also checks that installs remain listen-only.

These establish software behavior with simulated task boundaries and failures.
They do not measure flash stalls, BLE delivery timing or sensor/CAN hardware.
