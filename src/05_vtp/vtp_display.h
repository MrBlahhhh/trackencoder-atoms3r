#pragma once

// LCD boards only. All backlight/I2C setup happens before vtp_imu_begin().
void vtp_display_begin();
void vtp_display_boot_stage(const char* stage);
// Keep the ready logo visible for two seconds without blocking telemetry.
void vtp_display_ready();
// From loop(): bounded stats reads and a sprite pushed over SPI at 4 Hz.
void vtp_display_tick();
// Read-only bench diagnostic, including current view and mounting guide.
void vtp_display_print();
