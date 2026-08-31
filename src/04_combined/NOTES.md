# 04_combined

Not written yet, and not to be written until the other three pass. A combined
sketch that fails tells you nothing about which third failed.

What `main.cpp` here has to do:

- All three subsystems on one 40 ms tick, driven off the GPS epoch rather than a
  free-running timer, because that is the plan for the carrier.
- Stamp `esp_timer_get_time()` at the top and bottom of the loop. Print
  p50 / p99 / max every ten seconds. Worst case under 40 ms is the pass mark.
- Count skipped GPS epochs. Any is a fail.
- Bring up whatever radio the production firmware runs. WiFi up is the normal
  state on this thing, and it is the whole reason the carrier's analog is all on
  ADC1.
- Free heap and minimum-ever free heap in the same status line, for the one hour
  soak (T7).

The thing being measured is not whether the three work. It is whether they work
at once, on one core, with a radio running.
