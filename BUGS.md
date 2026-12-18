# Bugs & TODO — AtomS3R Ext VTP rig

## CAN OFFLINE on every board - fixed in b14 (2026-12-15), flashed

- [x] **The screen, the console and the shift-light telemetry reported the CAN bus down whenever
  the driver was up.** A listen-only controller is error-passive from its first instant, by the
  SDK's errata workaround, and `handle_alerts` treated that alert as a fault with no way back.
  b14 counts it and leaves `bus_ok` alone. Details in `src/05_vtp/NOTES.md`.
- [x] **CAN reception on the plug-in board (rev B): seen 2026-12-15.** R53 bench simulator
  (`r53_bench_sim` on a K-line + CAN bridge board, 500 kbit/s, NO_ACK) on the terminal, 120 ohm
  across the pair: `rx=539/s` against 540 sent, `shift r53` following the simulator's RPM sweep.

## A listen-only Atom at the wrong bus speed takes the transmitter off the bus - open, found 2026-12-15

- [ ] **At 1000 kbit/s on a 500 kbit/s bus the Atom is not silent.** Bench, simulator as the only
  transmitter: with the Atom running at 1000 the simulator went bus-off again and again (209 times
  in 74 s, `tx-err 4350`) and the Atom counted bus errors and no frames. With the Atom held in its
  ROM bootloader the simulator sent a clean 540 frames/s. With the Atom set to 500 (opcode 0x06
  over BLE) both ends were clean. So this controller puts dominant bits on the wire when it sees
  errors, listen-only mode and the SDK's errata workaround notwithstanding. Every note here that
  says a listen-only node at the wrong speed "hears nothing and raises no error" is wrong about
  the bus: on a car it would corrupt traffic until the speed is corrected. Not scoped yet. Ways
  to make it silent by construction: give TWAI no TX pin and hold G6 high, or drive the
  SN65HVD230's Rs pin high (R1 ties it to ground on rev B).
- [ ] **The saved speed was 1000 on an Atom that had not been on this board before.** The app
  sends the selected car's speed on every connect and the Atom keeps it. Check the speed on the
  boot line (`[can] TWAI listen-only, N kbps`) or the screen before wiring it to a bus.

## GPS off for a whole session after a power cycle - b13 (2026-12-13), flashed, retry path not yet seen on hardware

- [ ] **A GPS bring-up that fails at boot was final until the next reboot.** VIR,
  2026-12-12: supply off at 11:09:52, the Atom back and advertising by 11:10:01
  with `can,imu` only, and the 11:15 session ran with no GPS. This is TrackEncoder
  BUG-278 again, past b11's longer probe: the module answered and a later
  configuration step failed. b13 retries the whole bring-up in the background and
  drops the client once so it reads the new Info. Details and the bench check are in
  `src/05_vtp/NOTES.md`. Open until it has been seen to recover on the car.

## VTP main after the pin - FIXED in b7 (2026-10-08), unbuilt and unflashed

**b7 moves the pin to VTP `57b08f7` (main, 5 Sep 2026)** and fixes both gaps
below. `lib/vtp1/` is re-copied verbatim, `VTP_SCHEMA_COMMIT` and the Device
Information string say `57b08f7`, and the build is `05_vtp b7 vtp-main`. Host
regressions pass, including the new `gps_regression` (V1), which fails against
the old `vtp_gps.cpp`. V2 is in NimBLE code the harness cannot compile: Matt's
`pio run -e vtp` is its first compile.

Firmware was on VTP `6a67515` (1 Sep 2026), the contract named in the
09-29 desk read and in the Device Information string `vtp1@6a67515`.
`C:/Projects/VTP` is that same commit. Origin `main` moved through
`57b08f73` (5 Sep 2026). §6.8 is already in `vtp_can_subscribe`. There is
no OBD poller (`obd_poll_slots` is 0), so the §15 pending-frame rules and
the `truncated` bit have nothing to port. Two gaps remain.

- [x] *(fixed b7)* **V1 - A fix with no position still carries PDOP, and a no-fix still
  carries num_sv.** `vtp_gps.cpp` `build_and_queue` sets
  `VTP_GPS_VALIDITY_NUM_SV | VTP_GPS_VALIDITY_P_DOP` on every NAV-PVT.
  The b3 fix (G2) stopped claiming position and velocity on time-only
  (fix type 5). It left both of these bits set, including on `fix_type`
  none (0) and dead reckoning (1), which also have no position bit.
  SPEC.md §5.2 on current VTP `main` says `num_sv` counts the solution
  `fix_type` names: required on a time-only fix when the receiver has a
  count, illegal on none. `p_dop` is a position's geometry, so the bit
  is illegal unless the position bit is set. The vendored
  `lib/vtp1/vtp1_encode.c` still emits the bytes. Upstream
  `reference/c/vtp1_encode.c` returns -1 for both cases, and
  `build_and_queue` drops a refused fix (`[gps] encoder refused a fix`)
  instead of queueing it. A harness from current `main` fails
  `gps.solution_scoped_bits` on a cold start, which is mostly time-only
  for the first half minute.

  **Reproduce:** encode a NAV-PVT with `fixType` 5 and `gnssFixOK` set,
  and one with `fixType` 0. Both go out with the PDOP bit set. The
  no-fix also has the `num_sv` bit set. **Fix:** set `num_sv` on
  time-only and on any fix type that names a solution, clear it on none,
  and set `p_dop` only with the position bit. Vendor the new encoder in
  the same change. Vendoring it first makes those fixes stop encoding.

  **Fixed:** `build_and_queue` sets `num_sv` on every fix type but none, and
  `p_dop` beside the position bit only. `tests/host/gps_regression.cpp` runs
  fix types 0-5, plus 3D without `gnssFixOK`, through the real function and
  the new encoder, and checks all seven encode with the right bits.

- [x] *(fixed b7, compile on the device build)* **V2 - A control indication the stack will not take is dropped after
  2 s, and streams keep notifying ahead of it.** `vtp_ble.cpp`
  `ctrl_pump` calls `indicate()`. On failure it keeps the slot and
  retries until `now - since > 2000000`, then clears `pending` and, for
  the main slot, `owed`. `vtp_stream_send` does not look at that hold.
  GPS, CAN and IMU notifications keep going. SPEC.md §9.4 on current
  VTP `main` (the transmit-pool ruling, reported from this firmware's
  class of device): a hand-over the transport refuses is not delivery.
  The device must keep the response and offer it again, and must not
  queue a notification on any stream ahead of it. This firmware does
  not answer the write with an ATT error, which is the Zephyr case that
  ruling also forbids. The 2 s drop and the ungated streams are the
  part still open. It shows up when the notify pool is full, not on a
  quiet link.

  **Reproduce:** make `indicate()` fail while a GPS or IMU subscription
  is notifying, hold that for more than 2 s, then let the pool drain.
  The control response is gone, `owed` is clear, and the client can
  time out a request the device had already accepted. **Fix:** keep the
  response until `indicate()` accepts it, and do not call
  `vtp_stream_send` while a control response is held for that reason.

  **Fixed:** `ctrl_pump` no longer gives up after 2 s. A refused indication sets
  `g_ctrl.held`, and the response is offered again on every pump until the
  transport takes it. `vtp_stream_send` returns false while `held` is set, and
  the GPS, CAN and IMU senders all keep their data on false. One exception:
  a client that turns Control indications off with a response pending can
  never be answered, so the response is dropped and the streams released, as
  requests are already discarded while indications are off. **Check on the
  rig:** fill the notify pool (IMU at full rate) and send `TIME_SYNC`; the
  response must arrive, and the serial line `streams held until it goes`
  should appear at most once per refusal.

## Desk read 2026-10-06 - firmware ff6b729 - FIXED in b6

Read `05_vtp` after the b3 fixes: CAN bitrate opcode 0x06, the IMU low-pass,
and the boot path those two share. Not built with pio and not flashed.

All five findings confirmed against `eefe6d4` and fixed on 2026-10-06 in
`05_vtp b6 review`. Baseline host probes reproduced the loss inflation, NVS
write in the CAN worker, absent driver after rollback failure, zero/filter glide
and unrequested saved filtering. Both firmware environments and the new host
regressions pass. Hardware validation remains pending; see
[verification and bench checks](docs/review-2026-10-06.md).

- [x] **F1 — Setting the CAN speed already in force reports every driver miss
  since boot as new loss.** `apply_bitrate` returns immediately when
  `kbps == g_kbps` and does not reinstall the driver (`vtp_can.cpp`). The task
  then zeros `prev_missed` and `prev_overrun` and resets the census anyway, under
  the comment that a reinstalled driver counts from zero. The next 100 ms status
  pass subtracts zero from the driver's lifetime counters and, if a client is
  subscribed, adds that whole total to VTP `dropped`. A retry of the current
  speed while streaming does this. **Fix:** zero those baselines only after a
  driver install that actually reset the counters.

- [x] **F2 — A CAN speed change writes NVS from the receive task.** `kbps_save`
  runs inside `apply_bitrate`, on `can_task`, after the new driver is already
  up. A flash erase stalls that loop for longer than the 128-frame queue. The
  IMU filter saves from the main loop instead. **Fix:** set a flag and write
  NVS from `loop()`.

- [x] **F3 — If the new CAN speed fails and the old speed will not come back,
  the receive task spins.** Both `driver_start` calls fail, `bus_ok` stays
  false, and the loop keeps calling `twai_receive` with a 2 ms timeout on a
  driver it just uninstalled. That call returns at once, so the task does not
  block, and the idle task on that core gets nothing until the watchdog resets
  the chip. **Fix:** back off and keep retrying the last good speed.

- [x] **F4 — The IMU low-pass is not reseeded when the gyro zero changes.**
  `g_lp_primed` is cleared on a gap, a rate change, and a filter edit. Setting
  or clearing `g_gyr_bias` does not clear it. The next samples have the new
  bias removed, then the filter glides from the pre-zero output. At 80 ms that
  is a short glide. At 1000 ms the old rate is still a large fraction of itself
  after a second. **Fix:** clear `g_lp_primed` when `g_gyr_bias` changes.

- [x] **F5 — A saved filter is on the wire for a client that never sent 0x22.**
  Factory default is 0. After any successful set, `filter_load` restores
  `vtpimu/lpms` at boot and the samples are smoothed before this connection
  asks. Info has no field for it. TrackEncoder sends its slider on connect.
  Anything else decodes low-passed samples as the sensor values. S1 said other
  clients see no change until asked. The restore makes that false after the
  first set. **Fix:** keep the wire raw until this connection sets a non-zero
  time, and let the query still return the stored value.

Checked and holding: the filter math, the zero window still seeing raw gyro,
listen-only kept across a speed change, invalid speeds refused, opcodes 0x06
and 0x22 not colliding with an assigned VTP opcode, and the 2 s logo not
delaying advertising.

## From the R53, 2026-10-03 CMP

- [x] **S1 — Raw 400 Hz IMU bounces on the video.** The Atom picks up a 53 Hz
  vibration in the R53, and TrackEncoder's 30 fps overlay folds it into a
  ~7 Hz bounce: cornering G 0.49 g frame to frame against RaceCapture's
  0.08 g. Fixed 2026-10-04 (since built and run as b4/b5 on 2026-10-05, NOTES.md): a first-order low-pass on all
  six axes in `vtp_imu.cpp` `push_frame`, after the gyro zero (the zero window
  still sees raw), re-seeded after a gap, a rate change or a new setting; kept
  in NVS as `vtpimu/lpms`. Set by device-extension opcode **0x22
  `IMU_SET_FILTER`** beside 0x21: `ms:u16` sets (0 = raw, above 1000 is
  `bad_params`), no params asks, and the answer detail is the `ms:u16` in force.
  Default 0, so other clients see no change until asked. TrackEncoder sends its
  slider value (default 80 ms) on every connect. Full numbers: TrackEncoder
  `BUGS.md` BUG-231.
- [x] **S2 — CAN bus speed was fixed at build time.** The logger is moving from
  the R53 (500 kbit/s) to the red 135i's Haltech (1 Mbit/s); a listen-only node
  at the wrong speed hears nothing and raises no error. Fixed 2026-10-04
  (since built and run as b4/b5 on 2026-10-05, NOTES.md): device-extension opcode **0x06 `CAN_SET_BITRATE`**
  beside the CAN opcodes (0x05 skipped, SPEC.md keeps it unassigned).
  `kbps:u16` of 125, 250, 500 or 1000 sets it, anything else is `bad_params`;
  `vtp_can.cpp`'s receive task stops and reinstalls the TWAI driver at the new
  speed, answers once it runs (back to the old speed and `bad_params` if it
  cannot), and keeps it in NVS as `vtpcan/kbps`. No params asks, answered at
  once with `kbps:u16` in the detail. `VTP_CAN_BITRATE_KBPS` is now only the
  first-boot default. TrackEncoder will send the car's speed on every connect.

## Desk read 2026-09-29 — current firmware

Reviewed checkout `19866b8`, including the fixes in `86b0ca0` and `19866b8`.
Documentation only: no firmware, test, dependency or configuration fixes applied.
This repository had no bugs file; entries follow the severity, unchecked ID,
evidence and proposed-direction format used in the R53 logger/shift-light reviews.

**Fixed in `05_vtp b3` (2026-09-30):** all thirteen, C1 partly by design (see its note). Checked with host harnesses compiled from the changed sources. Since built and run as b4 and b5 on 2026-10-05 (NOTES.md).

Scope: the implemented `05_vtp` firmware, its shared pins and vendored encoder,
and the GPS bring-up code from which the runtime driver was lifted. References
to VTP requirements use the pinned `6a67515254950592585965c80536b3c65378e136`
contract, also available locally at `C:/Projects/VTP/SPEC.md`.

### MEDIUM

- [x] **R1 — Acknowledged rate requests can overwrite each other before the
  sensor task applies them.** `src/05_vtp/vtp_ble.cpp:149-166` returns `ok`
  immediately after parking GPS/IMU work. Each driver has one pending value
  and one flag (`vtp_gps.cpp:460-488, 556-559`;
  `vtp_imu.cpp:583-585, 624-627`), rather than an outstanding operation tied to
  its Control response. Once an indication is handed to the transport,
  `ctrl_pump` clears `owed`, permitting the next request even though the
  preceding sensor change has not happened.

  **Reproduce:** hold the GPS task busy, for example in its CFG-VALSET ACK
  wait, while a client sends rate changes, waiting for each Control response
  before sending the next. Intermediate requests receive success but are
  replaced in the pending slot. A failed module configuration also cannot
  revise the already-sent success response.

  **Checked:** compiled the unchanged BLE and GPS translation units together
  with transport/UART stubs. Serial requests for **10 Hz**, then **5 Hz**,
  each went through the Control callback and sender and received `ok`.
  Info still reported **25 Hz**, and the only pending request was **5 Hz**.
  The probe deliberately held the GPS worker; this is a scheduling/control
  reproduction, not a measurement of normal BLE timing.

  **Fix direction, not applied:** retain ownership of an accepted request
  until the sensor task completes it, then compose its response from the
  actual result. Prevent later acknowledged requests from replacing unapplied
  work. Apply the same completion rule to both sensor drivers.

  **Fixed in b3:** Rate requests are answered by the sensor task once the change is in effect (`vtp_ctrl_complete`). Control keeps the response owed until then, so a second request gets `busy` and cannot overwrite a parked one. A refused change answers `bad_params`.

- [x] **R2 — Rate changes and stops can send an entire backlog at the old
  rate after success.** `vtp_imu.cpp:581-610` closes the current batch and
  changes the sensor configuration without retiring queued `g_txr` batches;
  `pump()` can then send all eight. `vtp_gps.cpp:463-499` likewise leaves its
  eight-fix ring intact across a rate change or stop. The GPS ACK wait also
  queues old-rate fixes before the subsequent pump. VTP section 9.6 allows
  at most one old-rate notification after `ok`, and zero must stop the stream.

  **Reproduce:** let the radio stall until several batches/fixes are queued,
  request zero or a different rate, and restore transport capacity. The old
  backlog is sent even after Info reports the new rate or zero.

  **Checked:** the unchanged IMU task sent **eight queued old-period batches**
  after applying zero. The unchanged GPS path, with a successful module ACK
  for stopping, sent **eight queued fixes** after Info became zero. These are
  independent of R1's overwritten-request case.
  **Fix direction:** define the allowed final old-rate batch and retire the
  remaining backlog with appropriate loss accounting before completing the
  rate request. Gate production/delivery correctly when stopped.

  **Fixed in b3:** On a rate change or stop, what the radio will take goes out first, ahead of the ok. The IMU then keeps at most the newest old-rate batch and GPS keeps none; the rest count as dropped.

- [x] **R3 — Setting the current rate again restarts acquisition instead of
  being a no-op.** Neither rate worker checks whether the requested rate is
  already in effect. `vtp_imu.cpp:586-603` flushes/reconfigures the chip,
  invalidates its schedule and calibration window, and replaces the measured
  period with the nominal one. `vtp_gps.cpp:470-481` sends another VALSET and
  invalidates the PPS anchor. VTP sections 9.4 and 9.6 require retrying the
  existing rate to change nothing.

  **Reproduce:** while streaming at 1600 Hz IMU or 25 Hz GPS, request that
  same rate. A successful retry unnecessarily interrupts timing state; GPS
  falls back to arrival stamping until it obtains another anchor.

  **Checked:** a same-rate IMU request made **10 register writes**, changed a
  measured **622.5 us** period to **625 us**, and invalidated the completed
  gyro window. A same-rate GPS request with a successful ACK invalidated an
  existing anchor. **Fix direction:** return success without touching the
  hardware, pending batches or timing/calibration state when the applied rate
  already matches.

  **Fixed in b3:** The rate already in effect answers ok without touching the chip, the module, the queue, the schedule, the PPS anchor or the zero window.

- [x] **G1 — GPS configuration failures still publish a configured GPS,
  and a rejected stop is reported as stopped.**
  `vtp_gps.cpp:526-545` only logs a failed startup VALSET, then unconditionally
  advertises the GPS capability and 25 Hz. If the baud-change VALSET fails,
  the ESP UART is also moved anyway (`:530-535`), potentially losing the
  module. At runtime, the zero-rate branch ignores `valset`'s return value
  and writes zero into both rate fields (`:463-469`). Nonzero failures leave
  the previous rate in effect, despite the prior Control `ok` described in R1.

  **Reproduce:** use a responding u-blox receiver that NAKs configuration,
  or interrupt its command/ACK path. Startup can claim 25 Hz although that
  configuration was rejected. A NAK to disabling NAV-PVT still makes Info
  say zero, while the receiver can continue producing fixes; acquisition and
  delivery have no runtime zero-rate gate to compensate.

  **Checked:** a stub receiver answering MON-VER but NAKing startup VALSET
  still yielded **GPS capability on, Info 25 Hz**. A NAK to the runtime stop
  yielded **Info 0 Hz**. A timed-out 10 Hz change retained 25 Hz. No actual
  module fault or baud transition was exercised on hardware.
  **Fix direction:** commit capabilities and applied rates only after verified
  configuration; handle rejected stops and baud changes explicitly and
  communicate their failure through the outstanding Control operation.

  **Fixed in b3:** Boot: the capability goes on only after the VALSET is accepted (one retry). MON-VER at the new baud proves the change, falling back to the old baud; below 38400 the GPS stays inert. Runtime: a stop is enforced in firmware (nothing is queued at rate 0) whatever the module answers. A refused nonzero rate answers `bad_params` and the old rate stands.

- [x] **G2 — A time-only GPS fix is marked as a valid position/velocity
  solution.** `vtp_gps.cpp:336-356` uses `ok && fixType >= 2` to set position,
  velocity and accuracy validity bits. This includes `fixType == 5`, which
  means time only, with no position solution. Both VTP section 5.2 and the
  [u-blox M10 SPG 5.10 interface description, NAV-PVT section](https://content.u-blox.com/sites/default/files/u-blox-M10-SPG-5.10_InterfaceDescription_UBX-21035062.pdf)
  define that value as time only.

  **Reproduce:** process a NAV-PVT with fix type 5 and `gnssFixOK` set. A
  client receives `time_only` together with validity bits claiming position
  and motion measurements, potentially presenting unavailable coordinates
  as a usable fix.

  **Checked:** the unchanged builder encoded a synthetic type-5 NAV-PVT with
  the position validity bit **set**. This proves the mapping defect; it does
  not establish that the current MAX-M10S configuration normally emits it.
  **Fix direction:** qualify each measurement by the actual supported fix
  types, preserving time-only UTC information without claiming position or
  velocity validity.

  **Fixed in b3:** Position, velocity and accuracy need fix type 2, 3 or 4; altitude 3 or 4. A time-only fix keeps its UTC.

- [x] **I1 — FIFO recovery discards buffered IMU samples without counting
  them.** On the full-FIFO branch, `vtp_imu.cpp:493-506` estimates samples lost
  *before* the retained 170 frames, but then flushes those retained frames
  too, counting only the estimate. On a failed data read (`:514-535`), it
  flushes the unread remainder without adding any of those samples to
  `dropped`. VTP sections 7 and 8.3 require loss across a discontinuity to be
  reported; otherwise a clean sequence/drop display hides missing samples.

  **Reproduce:** delay the drain until its full-FIFO branch runs, or inject
  an I2C FIFO-data read failure after a successful length read. Resume normal
  streaming and compare the discarded FIFO contents with the next loss field.

  **Checked:** a **2040-byte / 170-sample** FIFO with no estimated earlier
  overflow was flushed while reporting **0 drops**. A failed read with **24
  bytes / 2 samples** waiting also flushed while reporting **0**. The host
  probe exercised the actual recovery branches, with simulated register
  reads; it did not measure real I2C error behavior.
  **Fix direction:** retain recoverable samples or account for every known
  discarded frame in addition to the estimated earlier overflow. Keep
  unknown losses distinct from known FIFO contents.

  **Fixed in b3:** The overflow flush counts the frames it discards on top of the estimate, and a failed read counts the frames it left. Only while streaming.

- [x] **I2 — The gyro-zero movement guard accepts steady rotation as a
  permanent sensor bias.** `vtp_imu.cpp:90-91, 725-732` rejects peak-to-peak
  variation over about 20 deg/s or a mean over about 50 deg/s. A constant
  turn below that mean limit has little variation and passes both checks.
  Its actual angular velocity is installed as bias and later persisted by
  `vtp_imu_poll`, subtracting it from all subsequent gyro measurements.

  **Reproduce:** request IMU_ZERO during a smooth turn, or rotate the mounted
  rig steadily at roughly 10 deg/s. The documented BUSY-on-movement guard
  returns success and can preserve that wrong zero across a key cycle.

  **Checked:** feeding the actual window accumulator **800 samples at 327
  raw LSB** on one axis (about **9.98 deg/s**) produced zero peak-to-peak
  variation. `vtp_imu_zero(0)` returned **ok** and installed **327 LSB** as
  bias. No rotating-board or NVS durability test was performed.
  **Fix direction:** use an appropriately constrained stationary check and
  realistic bias bounds, or require independently established stationarity.
  Low variation alone does not distinguish bias from constant rotation.

  **Fixed in b3:** The mean bound is 5 deg/s (README T1 wants under 1), and a current GPS fix at 1.8 km/h or more refuses the zero. A long, smooth bend with no GPS fix can still pass: the IMU alone cannot tell it from a bias.

- [x] **S1 — Changing the RPM decoder keeps the old decoder's cached RPM
  marked fresh.** `vtp_shift.cpp:351-359, 404-406, 430-450` replaces the
  live config without invalidating `g_rpm`/`g_rpm_ms`. The freshness checks
  (`:230-238, 463-465`) consider only age. Switching the ID, profile, byte
  offset/order, width or divisor can therefore drive the strip and telemetry
  from the preceding decoder for up to the remaining 500 ms stale window.

  **Reproduce:** receive an R53 RPM frame, then change to another car/ID or
  scaling before that reading expires, without receiving a frame under the
  new decoder. The new configuration is displayed alongside old RPM.

  **Checked:** an R53 frame decoded as **6400 RPM**; after accepting a config
  with ID **0x140**, and receiving no new frame, the API still returned
  **6400, fresh=true**. **Fix direction:** invalidate cached RPM on changes to
  its decode provenance, and accept freshness only from a frame decoded under
  the active configuration. Strip-only changes need not discard valid RPM.

  **Fixed in b3:** A decode generation, bumped when the id or field changes. A reading from an older generation is stale at once; strip-only edits keep it.

- [x] **S2 — Deferred shift-light writes are applied in flag order rather
  than receipt order.** `vtp_shiftble.cpp:38-47, 255-267` stores independent
  booleans and processes Defaults before a parked config write, regardless
  of which arrived last. Multiple config writes also share one pending blob.
  The current deferral avoids the earlier cross-core config/render problem,
  but does not preserve the order of accepted app actions.

  **Reproduce:** send a config write, then Defaults before the next poll,
  waiting for the ATT write acknowledgments. Defaults should be the last
  action; the poll instead resets first, then reapplies the older config.
  Identify's blocking animation increases the window in which work collects.

  **Checked:** a verified config write selecting **12 LEDs**, followed by
  Defaults before polling, ended at **12 LEDs**, rather than the default
  **8**. The source callbacks and poll were executed unchanged.
  **Fix direction:** preserve operation order and session identity in bounded
  deferred work, with explicit handling of exhaustion rather than unordered
  flags for actions whose order changes the result.

  **Fixed in b3:** Config, Defaults, Save, Identify and Reboot go through one ordered queue of eight. A ninth is refused whole and logged, never reordered.

- [x] **S3 — The legacy CAN sniffer removes records before knowing whether
  they can be delivered, and does not report transport discards.**
  `vtp_shiftble.cpp:332-339` drains the capture ring, then calls the
  no-argument `notify()`. In pinned NimBLE-Arduino 2.5.1,
  `NimBLECharacteristic::sendValue` uses `ble_gatts_chr_updated()` for this
  overload and returns true without transport feedback. No CAN-frame CCCD
  state gates the drain either. The telemetry `rxMissed` counts only driver
  losses, while the capture ring's own `g_ring_dropped` is not exposed.

  **Reproduce:** stream the sniffer while notifications are disabled or the
  BLE transmit path is saturated. Records leave the ring regardless of
  delivery, and the app can see gaps while its missed-frame counter stays zero.

  **Checked:** after inserting a record and simulating failed transport
  delivery with the no-argument overload's unconditional-success semantics,
  a poll left **0 held, 0 delivered, 0 capture drops**. This is a transport
  stub reproduction and library-source check, not an over-the-air stress run.
  The VTP ring retains refused batches correctly and is separate from this
  legacy path. **Fix direction:** track subscription state, retain/commit
  records around observable send acceptance, and expose capture/transport
  losses separately from TWAI driver overruns.

  **Fixed in b3:** Records are peeked, sent to the handle, and committed only once the stack takes them. Nothing is sent without the CAN CCCD. Ring drops show on the console as `sniffdrop=`; telemetry `rxMissed` stays the driver count, which is what the protocol defines it as.

- [x] **B1 — A live client subscribed only to the legacy CAN characteristic
  is disconnected when the stream is quiet.** `vtp_shiftble.cpp:180-184`
  notes the CAN CCCD write but stores no subscription flag;
  `vtp_shiftble_subscribed()` (`:247`) returns only telemetry's flag. The
  watchdog in `vtp_ble.cpp:550-567` therefore treats a CAN-only client as
  unsubscribed and skips its live-controller/RSSI check after 20 seconds.
  The legacy CAN notify path also never notes peer activity.

  **Reproduce:** enable only `SL_CANFRAME_UUID` notifications, with no VTP
  stream, Control indications or legacy telemetry subscription. Let the
  filtered CAN stream be quiet and make no further reads/writes for 20 seconds.
  The firmware disconnects the healthy link.

  **Checked:** the real CAN subscription callback left the watchdog's shift
  subscription API **false**. In a separate unchanged BLE-tick probe, a quiet
  connection with a controller/RSSI stub that would report it alive was
  nevertheless **disconnected once** after 21 seconds, because the check was
  skipped. **Fix direction:** represent both legacy CCCDs in the watchdog's
  subscription state and evaluate quiet subscribed links consistently.

  **Fixed in b3:** The CAN CCCD has its own flag, which the watchdog's subscription test includes, and an accepted sniffer notification notes the peer.

- [x] **V1 — Disabling GPS/IMU notifications silently clears already accepted
  queued data without recording its loss.** `vtp_gps.cpp:408-414` clears the
  fix ring when its CCCD is off. `vtp_imu.cpp:330, 340-344` likewise purges
  queued IMU batches. Neither adds their contents to `dropped`. These items
  were queued while subscribed; this is distinct from not accepting new
  samples while unsubscribed, and from resetting a new connection's counters.

  **Reproduce:** stall the radio until data is queued, disable notifications
  while keeping the connection open, let the owner task purge the queue, then
  re-enable notifications. The next loss field omits the discarded backlog.
  VTP section 8.3 requires accepted-then-discarded items to be counted.

  **Checked:** purging **3 accepted GPS fixes** and **3 IMU batches containing
  54 samples** after CCCD-off reported **0 drops** in each stream.
  **Fix direction:** account for accepted queued contents on a same-connection
  purge, while keeping new-connection resets and data never accepted for a
  subscriber out of its loss report.

  **Fixed in b3:** A purge on CCCD-off counts what was queued while the link is up. After a disconnect the new connection's reset clears it, as before.

- [x] **C1 — TWAI losses are reported as VTP losses even when VTP accepted
  no frames.** `vtp_can.cpp:464-475` adds every driver missed/overrun delta
  directly to `g_dev.can.dropped`, regardless of the subscription table or
  selected mode. The comment explicitly says this is intentional, but VTP
  sections 6.3 and 8.3 exclude traffic no subscription accepted. A separate
  whole-bus loss diagnostic is useful; presenting it as subscribed-stream
  loss is a different claim.

  **Reproduce:** overflow the driver's RX queue with unrelated bus traffic
  while connected with no VTP CAN subscriptions, then install a subscription
  and enable its stream. The next batch can report losses belonging to traffic
  the client never requested. Narrow subscriptions have the same ambiguity.

  **Checked:** one unchanged CAN-task iteration with no subscriptions and a
  simulated driver missed delta of **5** yielded **0 forwarded frames,
  5 VTP drops**. **Fix direction:** retain whole-bus RX-loss counts as separate
  diagnostics and avoid attributing unclassified driver losses to exact
  accepted-stream loss. Preserve the existing VTP ring's per-accepted-frame
  accounting.

  **Fixed in b3:** Partly, by design. Driver losses go into VTP `dropped` only while the client is subscribed and at least one subscription is installed, so the reproduction above reports 0. With narrow subscriptions they can still include frames nothing wanted; that is kept so a streaming client still sees a queue overflow. Always on the console's `miss=`.

### Earlier fixes reconciled

- `86b0ca0` already defers config/Defaults to the main loop, separates the
  telemetry subscription flag, clears stale bus-rate telemetry, and matches
  legacy IDs without the extended-format marker. Those original findings are
  not reopened here; S2 and B1 describe remaining ordering/CCCD coverage gaps.
- `19866b8` already adds the app handshake (since replaced by a keyless
  compatibility shim; nothing is verified), makes the sweep nonpersistent,
  republishes console config edits, checks console narrowing, excludes RTR
  payloads from RPM decoding, moves GPS parsing/configuration to one owner,
  qualifies PPS edges, locks gyro state, saturates bias subtraction, corrects
  the FIFO-length timestamp placement, avoids retry drop-total inflation,
  and initializes bus status after TWAI starts. The findings above concern
  behavior still present after those changes.
- The inert monitor-values ATT-error workaround and hardware timing/LED
  limitations are already described in NOTES/pins and are not counted as new
  findings. PLAN and the opening NOTES text still describe GPS as unimplemented
  or inert; the reviewed source now contains an active GPS driver. Historical
  bench measurements do not verify this current checkout on hardware.

### Validation

- `pio run -e vtp -e vtp-stress`: **both passed** with the repository's pinned
  platform/libraries. Production RAM 65,660 bytes, flash 982,095 bytes; stress
  RAM 65,676 bytes, flash 982,603 bytes.
- Five temporary host harnesses compiled the unchanged GPS, IMU, shift-light,
  BLE and CAN source with simulated external APIs and the real vendored
  encoder. All assertions passed, reproducing the faulty outcomes recorded
  above. Harnesses/results are under
  `<temp>/atoms3r-audit/`; no tests or source
  files were added to the repository.
- No firmware upload, device connection, live CAN traffic, sensor acquisition
  or over-the-air conformance run was performed. Host probes establish the
  code paths and boundary cases, not their frequency or physical timing.
