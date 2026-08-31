# 02_gps

Not written yet. What `main.cpp` here has to do:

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
the parser: ~500 bytes an epoch against ~100 does not fit at 115200.
