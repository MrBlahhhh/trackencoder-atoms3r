# vtp1 (vendored)

The VTP/1 reference encoder, copied verbatim from
https://github.com/Lapsmith-app/VTP `reference/c/` at commit

    6a67515254950592585965c80536b3c65378e136   (2026-09-01, v0.9 RC)

Files: `vtp1.h`, `vtp1_generated.h`, `vtp1_encode.h`, `vtp1_encode.c`,
`LICENSE` (Apache-2.0). The decoder (`vtp1.c`) is deliberately not here: a
device links the encoder alone.

Do not edit these. When the spec moves, re-copy all four and bump the hash
here and in `src/05_vtp/vtp_device.h`. The conformance corpus at that commit
passes 163/163 against the Python reference on this machine (2026-09-01).

Why vendor rather than hand-roll: the encoder enforces the spec instead of
trusting the caller. A field whose validity bit is clear is written as zero
whatever the struct holds, an IMU triple whose presence flag is clear is
zeroed, and an Info that breaks the capability matrix is refused. That is
exactly the class of bug firmware ships.
