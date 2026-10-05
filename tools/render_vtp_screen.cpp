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

int main(int argc, char** argv) {
  if (argc != 3) { fprintf(stderr, "usage: render_vtp_screen boot|waiting|live|fault|stale image.ppm\n"); return 2; }
  Surface surface;
  vtp_screen::State state;
  state.imu_present = true;
  state.imu_hz = 1600;
  state.can_present = true;
  state.can_ok = true;
  if (!strcmp(argv[1], "boot")) vtp_screen::boot(surface, "STARTING LOGGER");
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
