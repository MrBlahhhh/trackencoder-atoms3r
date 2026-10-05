// Pixel preview of the same renderer used on the Atom. Build/run instructions
// are in src/05_vtp/NOTES.md. Font comes from the pinned M5GFX dependency.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cstdint>
#define PROGMEM
namespace preview_font {
#include "lgfx/Fonts/glcdfont.h"
}
#include "../src/05_vtp/vtp_display_ui.h"

struct Surface {
  uint16_t pixels[128 * 128]{};
  void pixel(int x, int y, uint16_t c) {
    if (x >= 0 && x < 128 && y >= 0 && y < 128) pixels[y * 128 + x] = c;
  }
  void fillRect(int x, int y, int w, int h, uint16_t c) {
    for (int row = y; row < y + h; ++row)
      for (int col = x; col < x + w; ++col) pixel(col, row, c);
  }
  void fillCircle(int x, int y, int r, uint16_t c) {
    for (int row = -r; row <= r; ++row)
      for (int col = -r; col <= r; ++col)
        if (col * col + row * row <= r * r) pixel(x + col, y + row, c);
  }
  void drawCircle(int x, int y, int r, uint16_t c) {
    int dx = r, dy = 0, error = 1 - r;
    while (dx >= dy) {
      pixel(x + dx, y + dy, c); pixel(x + dy, y + dx, c);
      pixel(x - dy, y + dx, c); pixel(x - dx, y + dy, c);
      pixel(x - dx, y - dy, c); pixel(x - dy, y - dx, c);
      pixel(x + dy, y - dx, c); pixel(x + dx, y - dy, c);
      ++dy;
      if (error < 0) error += 2 * dy + 1;
      else { --dx; error += 2 * (dy - dx) + 1; }
    }
  }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t c) {
    for (int row = 0; row < h; ++row) for (int col = 0; col < w; ++col) {
      int dx = std::max(r - col, col - (w - 1 - r));
      int dy = std::max(r - row, row - (h - 1 - r));
      if (dx <= 0 || dy <= 0 || dx * dx + dy * dy <= r * r) pixel(x + col, y + row, c);
    }
  }
  void drawLine(int x, int y, int x2, int y2, uint16_t c) {
    int dx = std::abs(x2 - x), sx = x < x2 ? 1 : -1;
    int dy = -std::abs(y2 - y), sy = y < y2 ? 1 : -1, err = dx + dy;
    for (;;) {
      pixel(x, y, c);
      if (x == x2 && y == y2) break;
      int e2 = 2 * err;
      if (e2 >= dy) { err += dy; x += sx; }
      if (e2 <= dx) { err += dx; y += sy; }
    }
  }
  void pushImage(int x, int y, int w, int h, const uint16_t* image) {
    for (int row = 0; row < h; ++row)
      for (int col = 0; col < w; ++col) pixel(x + col, y + row, image[row * w + col]);
  }
  void text(int x, int y, const char* text, int scale, uint16_t c) {
    // Font0: five bitmap columns plus spacing, eight pixel line height.
    for (const unsigned char* p = (const unsigned char*)text; *p; ++p, x += 6 * scale) {
      for (int col = 0; col < 5; ++col) {
        const uint8_t bits = preview_font::font[*p * 5 + col];
        for (int row = 0; row < 8; ++row)
          if (bits & (1 << row)) fillRect(x + col * scale, y + row * scale, scale, scale, c);
      }
    }
  }
  bool save(const char* path) {
    FILE* out = fopen(path, "wb");
    if (!out) return false;
    fprintf(out, "P6\n128 128\n255\n");
    for (uint16_t p : pixels) {
      const unsigned r = (p >> 11) & 31, g = (p >> 5) & 63, b = p & 31;
      const unsigned char rgb[] = {(unsigned char)((r << 3) | (r >> 2)),
                                   (unsigned char)((g << 2) | (g >> 4)),
                                   (unsigned char)((b << 3) | (b >> 2))};
      fwrite(rgb, 1, 3, out);
    }
    return fclose(out) == 0;
  }
};

int test_mount_math() {
  const auto make = [](float x, float y, float z, float gyro = 0) {
    return vtp_screen::mount_state(x, y, z, gyro, true, false, false);
  };
  const auto level = make(0, 0, 1);
  const auto x20 = make(0.34202014f, 0, 0.93969262f);
  const auto y30 = make(0, -0.5f, 0.8660254f);
  const auto down = make(0, 0, -1);
  const bool okay = level.valid && !level.moving && !level.face_down &&
    std::fabs(level.x_deg) < 0.001f && std::fabs(level.y_deg) < 0.001f &&
    std::fabs(x20.x_deg - 20) < 0.001f && std::fabs(x20.y_deg) < 0.001f &&
    std::fabs(y30.y_deg + 30) < 0.001f && std::fabs(y30.x_deg) < 0.001f &&
    down.face_down && !make(0, 0, 0).valid && make(0, 0, 1, 3).moving &&
    make(0, 0, 1.3f).moving &&
    !vtp_screen::mount_state(0, 0, 1, 0, false, false, false).valid &&
    vtp_screen::mount_state(0, 0, 1, 0, true, true, false).saturated &&
    vtp_screen::mount_state(0, 0, 1, 0, true, false, true).moving;
  puts(okay ? "mount math: level, signed tilt, inverted, stale, clipped and motion checks passed"
            : "mount math: FAILED");
  return okay ? 0 : 1;
}

int main(int argc, char** argv) {
  if (argc == 2 && !strcmp(argv[1], "--test")) return test_mount_math();
  if (argc != 3) { fprintf(stderr, "usage: render_vtp_screen boot|waiting|live|fault|stale|level|tilted|moving|no-imu|clipped image.ppm\n"); return 2; }
  Surface surface;
  vtp_screen::State state;
  state.imu_present = true;
  state.imu_hz = 1600;
  state.can_present = true;
  state.can_ok = true;
  if (!strcmp(argv[1], "boot")) vtp_screen::boot(surface, "STARTING LOGGER");
  else if (!strcmp(argv[1], "level") || !strcmp(argv[1], "tilted") ||
           !strcmp(argv[1], "moving") || !strcmp(argv[1], "no-imu") || !strcmp(argv[1], "clipped")) {
    auto mount = vtp_screen::mount_state(0, 0, 1, 0.3f, true, false, false);
    if (!strcmp(argv[1], "tilted")) mount = vtp_screen::mount_state(0.34202014f, -0.258819f, 0.903f, 0.4f, true, false, false);
    if (!strcmp(argv[1], "moving")) mount = vtp_screen::mount_state(0.34202014f, 0, 0.93969262f, 42.5f, true, false, false);
    if (!strcmp(argv[1], "no-imu")) mount.valid = false;
    if (!strcmp(argv[1], "clipped")) mount.saturated = true;
    vtp_screen::mount(surface, mount);
  }
  else {
    if (!strcmp(argv[1], "live") || !strcmp(argv[1], "fault") || !strcmp(argv[1], "stale")) {
      state.connected = true;
      state.gps_present = state.gps_fresh = state.gps_valid = true;
      state.satellites = 12;
      state.can_fps = 284;
      state.rpm_fresh = true;
      state.rpm = 3840;
    }
    if (!strcmp(argv[1], "fault")) { state.imu_fault = true; state.can_ok = false; }
    if (!strcmp(argv[1], "stale")) { state.gps_fresh = false; state.rpm_fresh = false; }
    vtp_screen::status(surface, state);
  }
  return surface.save(argv[2]) ? 0 : 1;
}
