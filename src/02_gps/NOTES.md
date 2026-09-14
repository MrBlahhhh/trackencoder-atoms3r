# 02_gps

Written 2026-09-13, not yet run against a module. What `main.cpp` does:

- Open UART1 on `PIN_GPS_TX` / `PIN_GPS_RX`. Probe 115200, then 38400, then
  9600, because the Matek ships configured for a flight controller.
- Push the `CFG-VALSET` block from the README §5 table, so any module that gets
  swapped in configures itself and the bench state is never a mystery.
  Check the key hex against the u-blox M10 interface description first.
- Parse `UBX-NAV-PVT` with a real Fletcher checksum. Own parser. TinyGPSPlus is
  NMEA-only and is not coming to the carrier either.
- CSV out: `micros, iTOW, fixType, numSV, pDOP, lat, lon, hMSL, gSpeed, headMot`.
- Histogram the interval between epochs. 40 ms, p99 jitter under 5 ms (T2).
- Count checksum failures and framing errors separately. Both want to be zero.
- Report time to first 3D fix from cold (T3).

If NMEA is still enabled you will see it in the jitter long before you see it in
the parser: ~500 bytes an epoch against ~100 does not fit at 115200. The `nmea=`
counter in the ten-second report counts the dollar signs, so it says so outright.

Two things beyond the list above, both cheap and both there for what comes next:

- **`UBX-MON-VER` before anything else.** A real M10 reports SPG 5.x. Nothing
  else on the bus is worth configuring, and the probe loop says so rather than
  failing silently at the parser.
- **`CFG-VALGET` readback after the VALSET.** The ACK says the message parsed,
  not that a key took the value you meant. The `[cfg]` lines print what the
  module actually holds, flagged where it disagrees.
- **PPS is sampled.** Not needed for T2 or T3; the last CSV column is the offset
  from the PPS edge to the arrival of the epoch sharing its second, which is the
  number that decides how `05_vtp` stamps the solution epoch.
