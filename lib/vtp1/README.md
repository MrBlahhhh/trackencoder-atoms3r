# vtp1 (vendored)

The VTP/1 reference encoder, copied verbatim from
https://github.com/Lapsmith-app/VTP `reference/c/` at commit

    57b08f734007d5d6d0ded61198545cc8333c9c66   (2026-09-05, main)

Files: `vtp1.h`, `vtp1_generated.h`, `vtp1_encode.h`, `vtp1_encode.c`,
`LICENSE` (Apache-2.0). The decoder (`vtp1.c`) is deliberately not here: a
device links the encoder alone.

Do not edit these. When the spec moves, re-copy all four and bump the hash
here and in `src/05_vtp/vtp_device.h`. At that commit, on this machine
(2026-10-08, MinGW gcc with `__USE_MINGW_ANSI_STDIO`): `encode_selftest`
passes, the decoder corpus is 172/172 (93 byte-identical through this
encoder), and producer conformance is 70/70. Moved from `6a67515` for §5.2's
scoped `num_sv` / `p_dop` refusals and §9.4's held response (BUGS V1, V2).

Why vendor rather than hand-roll: the encoder enforces the spec instead of
trusting the caller. A field whose validity bit is clear is written as zero
whatever the struct holds, an IMU triple whose presence flag is clear is
zeroed, and an Info that breaks the capability matrix is refused. That is
exactly the class of bug firmware ships.
