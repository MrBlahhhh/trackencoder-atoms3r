# Case for the TrackEncoder USB carrier rev B

Snap-fit two-part printed case for the 39.0 x 31.7 board with the AtomS3R, the GPS breakout and the
CAN terminal fitted. Built in SolidCraft from `build_case.py`. **Not printed yet**: every number below
comes from the CAD model, the exported files or arithmetic, and several board heights are estimates.

Same construction as the K-line carrier case (`kline-kdcan-case-v2`): the board drops onto pegs in the
base and the lid's posts lock it down, snap arms hang from the lid into grooves in the base, and
connector openings are notches open at the rim that the lid's filler tabs close.

![assembled](renders/assembled.png)

## 2026-12-15: rebuilt for the measured Atom height

On the first built board the Atom's top is **16.8 mm** above the board's top face (calipers), not the
15.4 in `../mech/board-mech.json`: the pin headers' plastic stands 1.4 mm off the board, so the Atom, its
USB-C port and its Grove port all sit 1.4 mm higher. `ATOM_LIFT = 1.4` in `build_case.py` raises the rim,
the lid and the USB opening by that much and moves the Atom in the model. The shell is now 26.8 tall.
The JSON and the board STEP keep the nominal height, for a board whose headers sit flush.

Rebuilt with SolidCraft 0.65.0, 0 checks failed. Still not printed. The GPS board's height was not
measured; the lid is now 2.7 mm over its antenna plug if the 14.5 estimate holds. Numbers further down
that depend on the lid height (snap arm length, SMA hole to rim) are in `check-results.json` as rebuilt.

## Size

| | mm |
|---|---|
| Shell | **44.8 x 50.0 x 26.8** (x, along the cable edge; y; height) |
| With the two mounting ears | 68.3 wide (holes 56.3 apart) |
| With the tie tab on the cable edge | 59.5 long |
| SMA thread | stands about 9 mm out of the top-edge wall, plus the antenna cable's plug |

The 50.0 is 11 mm of antenna bay above the board's top edge, 31.7 of board, 2.5 on the cable edge for
the snap arms and two 2.4 walls. The bay is what makes it longer than the board needs (see "SMA").

## Files

| File | What |
|---|---|
| `build_case.py` | The build script. Every size is a constant at the top. Writes `build/case-build.json`, runs it with `solidcraft-cli run --param-check strict`, saves the design |
| `export_case.py` | Exports and renders from the saved design |
| `verify_case.py` | Every check below; prints them and writes `check-results.json` and the manifest |
| `trackencoder-usb-case.sc` | The SolidCraft design: `case base`, `case lid`, the board (19 solids from `../mech/trackencoder-usb-modules.step`) and two reference envelopes (`REF SMA bulkhead`, `REF pigtail coil`) |
| `trackencoder-usb-case-base.step` / `.stl` | Base, floor on the bed (Z = 0) |
| `trackencoder-usb-case-lid.step` / `.stl` | Lid, turned over so its plate is on the bed (Z = 0) |
| `trackencoder-usb-case-assembly.step` | Base, lid, board and the two reference envelopes as assembled (23 solids) |
| `renders/` | `assembled`, `assembled-cable-edge`, `assembled-top-lid-clear`, `exploded`, `print-base`, `print-lid`, and the sections `section-atom-window-x12.4`, `section-peg-post-H1-H2`, `section-sma-x8.0`, `section-terminal-x29.51`, `section-sma-terminal-z14` |
| `check-results.json`, `build/verify.log` | The checks as last run |
| `trackencoder-usb-case_manifest.json` | Size, time and SHA-256 of each file, and the tool version |

Regenerate: `python3 build_case.py && python3 export_case.py && python3 verify_case.py` (about 8 minutes).
The numbers are baked into the command script by the Python generator; the `.sc` holds no SolidCraft
parameters, so change a constant and run again rather than editing the `.sc`.

Frame: the design uses the board STEP's own frame lifted 6.0 mm: X = board x, Y = minus board y,
Z = 0 at the case's underside. The STEP is inserted with a pure Z translation.

## How it goes together

1. **SMA first, into the empty base.** Push the bulkhead's thread out through the D-hole in the
   top-edge wall from inside (flat up), fit washer and nut outside. The connector is longer than the
   11 mm bay, so it will not go in once the board is there.
2. **Board.** Drop it onto the three pegs. It sits on the three standoffs and on the pad under the Atom.
   Plug in the Atom and the GPS board if they are not already.
3. **Pigtail.** From the SMA's rear turn the coax back between posts H1 and H2 into the bay, coil the
   spare (about 57 mm, one turn of 16 mm) standing against the top-edge wall on the GPS side, and press
   the u.FL plug onto the GPS board from above, cable leaving over the top edge.
4. **CAN wires.** Lay the three wires down into the slot from above, into the terminal, tighten the
   screws. Cable-tie them to the tab outside the slot.
5. **Lid.** Straight down: posts onto the pegs, tongue inside the wall, four arms click into their
   grooves. The filler tabs close the USB and CAN notches.
6. **USB-C** plugs in through the opening on the cable edge.

To open: a flat blade in a pry slot (left or right wall at the seam).
The terminal screws are only reachable with the lid off.

## Printing (Bambu Lab H2S, 0.4 mm nozzle, PETG or ASA)

- Base as exported, floor on the bed. Lid as exported, plate on the bed. **No supports.**
- 0.2 mm layers, 3 walls, 4 top and bottom layers, 15 to 25 % infill. With 3 walls the 1.4 mm arms, the
  1.2 mm tongue and the pegs print solid.
- These settings are a suggestion: nothing was sliced or printed.
- Overhangs, measured on the exported STLs: base, nothing past 45 degrees except the top of the SMA
  hole (two strips 0.49 mm wide reaching 55 degrees, and its 3.62 x 2.4 mm flat, which bridges 3.62 mm).
  Lid, nothing past 45 degrees; the floors of the debossed letters bridge their 0.65 mm strokes.
  Grooves, hooks and every chamfer are at 45 degrees.
- The SMA hole is 6.5 mm as drawn and prints lying on its side, so expect it a little tight for the
  6.35 mm thread: ream it or raise `SMA_HOLE_D`.

## What changed from the K-line case's constants, and why

| Constant | K-line | Here | Why |
|---|---|---|---|
| Top-edge clearance (`CL_TOP`) | 2.5 | **11.0** | The antenna bay: 10 mm SMA body + 1.0 before the board edge |
| Rim height | board top + tallest + 1.4 | board top + 16.8 + 0.4 = 24.8 | Set by the Atom: the lid underside is 0.4 above its bezel |
| Tongue | all round | **left out beside the Atom and beside the GPS board**, trimmed behind the USB opening | The Atom is 0.9 mm and the GPS board 0.93 mm from the side walls; a 1.2 mm tongue needs 1.4 |
| Post root round | 1.5 | 1.0 | H1 and H3 are 3.8 mm from a wall |
| Snap arms | 4 x 8 wide | 4.0, 5.0 (cable edge), 6.0, 6.0 (top edge) | What fits between the openings; tongue cut back 0.6 a side (was 1.0) |
| Lid top edge | R1.5 round | 1.0 x 45 degree chamfer | The round was the K-line lid's one overhang on the bed |
| Peg tops, rims, tongue lead-in, sockets | rounds 0.5 / 0.4 / 0.6 / 0.5 / 0.3 | chamfers 0.4 / 0.4 / 0.6 / 0.5 / 0.3 | Same job, prints cleaner |
| Rounds on standoff roots, post tips, ear and tab roots, filler tab corners | 0.8 / 0.4 / 1.5 / 1.5 | none | Left out; filler corners square so the openings have no corner gaps |
| Ears | 16 x 13 with 7 x 4.5 slots | 12 wide, round end, 4.5 mm round hole | The brief's 4.5 mm holes |
| Base underside | sharp | 0.5 chamfer | Elephant foot; the underside stays flat for tape |

Unchanged: wall 2.4, floor 2.0, lid 2.0, outside corners R4, side clearance 0.5, cable-edge clearance
2.5, standoffs 6.5 x 4.0, pegs 2.8 standing 1.2 above the board, posts 6.0 with 3.4 x 2.0 sockets,
tongue 1.2 x 3.0 at 0.2, filler clearance 0.15, arms 1.4 thick with the tip 4.0 above the bed, hooks
0.9 with 0.1 preload, notch corners R1.5, pry slots 10 x 1.2 x 1.2.

## SMA: on the top-edge wall, not the cable edge

The first choice (cable-edge wall above the CAN terminal) does not fit cleanly:

- Over the terminal the axis has to be at least 13.0 mm above the board, and the base rim then at
  least 19.1 against 15.8 now: the case grows about 3.3 mm taller and the lid needs a 3.3 mm ring down
  to the Atom. Left of the terminal the Atom fills the wall to full height; right of it there is 5.9 mm.
- The 10 mm body would lie over the terminal screws (board y 24.2 to 34.2, screws at 26.6), so the
  wires could not be changed with the SMA fitted.
- The spare pigtail would have to lie on the GPS board: 1.3 mm between its antenna plug and the lid is
  the only room there for a 10 mm loop.

So it is on the wall nearest the u.FL, at board x 8.0, 14.0 mm above the bed (6.4 above the board top),
between posts H1 and H2, and the case has an 11 mm bay behind that wall for the connector body and the
spare coax. The antenna cable therefore leaves on the opposite side from USB and CAN.

- D-hole 6.5 mm, 5.95 across the flat, flat on top. Wall under the nut 2.4 mm, inside the 1.5 to 3
  wanted, so the wall is neither thinned nor bossed. 6.7 mm of wall above the hole, 8.75 to the floor.
- An 8 mm hex (9.24 across corners) on the inside has 3.88 mm to the left wall, 1.38 to arm T1 and 1.78
  under the lid's tongue. Outside the wall is flat and clear.
- Pigtail at its 5 mm minimum bend radius: U-turn from the body's rear (1.0 mm short of the board edge)
  between the posts, quarter turn into the bay. Coax surface 1.12 mm from the posts, 2.53 from the Atom,
  2.84 from arm T1. Bends 23.6 mm + about 19.9 to the u.FL = 43.4 of 100 mm, leaving about 57 mm.
- Reserved for the spare: a ring of 16 mm mean diameter, 2.4 mm thick (two turns), standing in the bay
  at board x 17.8 to 36.2, y -5.8 to -3.4, 3.3 to 21.7 above the bed. It is in the design as
  `REF pigtail coil`: 1.30 mm from the base, 1.70 from the lid, 3.94 from the u.FL, 4.00 from the GPS board.
- The u.FL faces up and is reached from above with the lid off.

## Checks (as run by `verify_case.py`; 0 failed)

**Kinds.** *SolidCraft*: measured on the saved design. *Mesh*: measured on the exported STL.
*Calc*: arithmetic on the parameters and `../mech/board-mech.json`.

### Board placement (SolidCraft)

- 19 solids from the STEP (the JSON says 18), bounds x 0 to 39.0, y -31.7 to 0, z 6.0 to 22.995 = the
  file's 0 to 16.995 lifted 6.0. The Atom block lands at x 0.4 to 24.4, y -31.1 to -7.1, z 10.095 to
  22.995 against the JSON's 10.1 to 23.0 (0.005 apart).
- The STEP's PCB solid is 1.51 thick, not 1.6; parts start 1.595 above its underside. The case is
  built to the JSON (board top 7.6 above the bed).
- The board numbers in `build_case.py` match the JSON: 0 differences.

### Interference (SolidCraft, exact, 23 bodies, 52 candidate pairs, none unchecked)

| Pair | Result |
|---|---|
| base vs board | 0 overlaps |
| lid vs board | 0 overlaps |
| base vs lid | 1 overlap, **1.470 mm3**, z 5.40 to 6.20: the hooks. Designed preload 0.1 x 0.7 x 21 mm of hook = 1.470 mm3 |
| reference SMA and coil vs base, lid, board | 0 overlaps |

### Fits and clearances

| What | Value | Kind |
|---|---|---|
| Pegs | 2.800 mm, on H1 (3.30, 3.25), H2 (21.70, 3.25), H3 (35.70, 20.05) | SolidCraft |
| Sockets | 3.400 mm, same axes | SolidCraft |
| Standoffs / posts / support pad / ear holes / SMA hole | 6.500 / 6.000 / 8.000 / 4.500 / 6.500 mm | SolidCraft |
| Peg in the board's 3.2 hole / in its socket | 0.20 / 0.30 radial; socket 0.8 deeper than the peg | Calc |
| Standoff top vs pins | top at 6.0 = board underside; deepest pin tip 4.0; floor 2.0: 2.0 mm under the pins | Calc |
| Base to PCB | 0.000 (standoffs and pad touch the underside) | SolidCraft |
| Post bottom vs board top | 0.00 by design; 0.090 to the STEP's thinner PCB solid | Calc / SolidCraft |
| Lid to Atom top | **0.40** under the flat underside; 0.386 at the nearest point, the round at post H2's root | Calc / SolidCraft |
| Lid to GPS antenna plug / GPS top estimate | 2.70 / 3.20 | Calc |
| Lid to GPS board edge | **0.50**, post H2 beside it | SolidCraft |
| Lid to terminal | 1.58 (post H3); 7.3 from the lid underside to the screws | SolidCraft / Calc |
| Side walls to Atom / GPS board | 0.90 / 0.93 (board to wall 0.5) | SolidCraft |
| Support pad to the nearest pin | 3.12 mm (J2 pin 2); standoff H3 1.69 (J3 pin 2), pins taken as 1.0 mm circles | Calc |

### Stack-up (above the bed)

Floor 2.0, standoff 4.0, board underside 6.0, board top 7.6, Atom top 24.4, lid underside 24.8, lid
top 26.8.

### Window

18.0 x 18.0, corners R1.5, centred on (12.4, 19.1): board x 3.40 to 21.40, y 10.10 to 28.10. The
16.5 mm screen opening has 0.75 mm margin a side. The lid overlaps the Atom's top by 3.0 mm on all
four sides. Top edge chamfered 1.0 x 45 degrees, leaving a 1.0 mm land. No ring: the flat lid
underside is the stop.

### Support under the Atom

Round pad 8.0 mm on the floor at the button centre (12.4, 19.1), top at the board underside, between
the header rows (pins at x 4.78 and 20.02), on the logo.

### Cable edge

- **USB-C:** opening 13.0 x 7.5, board x 5.90 to 18.90, 6.125 to 13.625 above the board, centred on the
  port's centre (12.4, 9.875) to 0.000. A 12 x 6.5 plug has 0.5 a side. The lid's filler closes the
  notch above it.
- **Grove:** covered by the wall, except that its top 1.475 mm shows through the USB opening (the Grove
  cut-out reaches 7.6 above the board, the USB opening starts at 6.125). It is 3.1 mm behind the wall.
- **CAN:** slot board x 25.25 to 33.77, 0.70 to 4.30 above the board. Three 2.5 mm wires at x 26.97,
  29.51, 32.05 and 2.5 up have 0.47 each side and 0.55 under and over.
- **Tie tab:** 17 x 9.5 x 3 at floor level outside the slot, two 2.4 x 5 slots 11 mm apart.

### Snap arms (Calc)

1.4 thick, 18.2 mm from the root to the hook's crest, deflection 0.70 mm to pass the hook: strain
1.5 t d / L^2 = **0.44 %** (limit 2 %). Room to deflect on the cable edge: 0.90 mm to the board edge.
Tip force at an assumed E of 2000 MPa: 0.64, 0.80, 0.96, 0.96 N, 3.3 N together. The arms are 2.6 mm
longer than the K-line case's because this case is taller, so the lid holds less firmly: thicken
`ARM_T` (and `CL_CABLE` with it) if it proves loose.

### Bodies and files

| What | Result | Kind |
|---|---|---|
| `case base` | closed, 1 shell, 14928.80 mm3, 68.3 x 59.5 x 24.8 | SolidCraft |
| `case lid` | closed, 1 shell, 6164.96 mm3, 44.8 x 50.0 x 21.4 | SolidCraft |
| Timeline | 96 features, 0 errors or warnings; 20 sketches, all at dof 0 | SolidCraft |
| Base STL | 97672 triangles, every edge shared by 2, 1 shell, 14367.87 mm3 (0.006 % from the design), same size, lowest z 0 | Mesh |
| Lid STL | 113056 triangles, every edge shared by 2, 1 shell, 6164.16 mm3 (0.013 %), same size, lowest z 0 | Mesh |
| Base and lid STEP opened again in SolidCraft | 1 closed body each, 14368.78 and 6164.96 mm3, same sizes as the design, lowest z 0 | SolidCraft |
| Assembly STEP opened again in SolidCraft | 23 closed bodies, base and lid volumes match, PCB underside at z 6.000 | SolidCraft |
| All exports | written after the design, which was saved after the last script edit | Calc |

### Thickness

Designed (Calc): floor 2.0, wall 2.4, lid 2.0, tongue 1.2, arm 1.4, wall behind a groove 1.5, wall
behind a pry slot 1.2, post wall round its socket 1.3, lid under the deboss 1.6, ear ring 3.75, tie tab
1.8 beside and 2.0 outside its slots, wall between the USB and CAN notches 6.35.

Thinnest found by casting 5000 rays into each part (Mesh): base **1.0 mm**, the lip behind each pry
slot where the rim chamfer meets it; then 1.5 behind the grooves. Lid **0.78 mm** at the tongue's
chamfered lower edge, then 0.95. Inside the debossed letters there are islands down to 0.09 mm wide,
0.4 mm tall: cosmetic, they may not print.

## Parameters (`build_case.py`)

| Name | Value | |
|---|---|---|
| `WALL`, `FLOOR`, `LID_T`, `R_OUT` | 2.4, 2.0, 2.0, 4.0 | shell |
| `CL_X`, `CL_CABLE`, `CL_TOP` | 0.5, 2.5, 11.0 | board to wall: sides, cable edge, top edge (`SMA_BODY_IN` 10.0 + `SMA_BODY_MARGIN` 1.0) |
| `STANDOFF_H`, `STANDOFF_D` | 4.0, 6.5 | |
| `PEG_D`, `PEG_UP`, `PEG_CHAMFER` | 2.8, 1.2, 0.4 | |
| `POST_D`, `SOCKET_D`, `SOCKET_DEPTH`, `POST_ROOT_R`, `SOCKET_CHAMFER` | 6.0, 3.4, 2.0, 1.0, 0.3 | |
| `ATOM_GAP` | 0.4 | lid underside above the Atom |
| `FIT`, `FILL_CL` | 0.2, 0.15 | tongue to wall, filler to notch |
| `TONGUE_W`, `TONGUE_H`, `TONGUE_LEAD` | 1.2, 3.0, 0.5 | |
| `RIM_CHAMFER_IN`, `SEAM_CHAMFER`, `LID_TOP_CHAMFER`, `FOOT_CHAMFER` | 0.6, 0.4, 1.0, 0.5 | |
| `ARM_T`, `ARM_TIP`, `HOOK`, `HOOK_H`, `PRELOAD`, `ARM_GAP`, `ARM_ROOT_R` | 1.4, 4.0, 0.9, 2.4, 0.1, 0.6, 1.0 | |
| `ARMS` | C1 cable x 3.3 w 4.0; C2 cable x 22.1 w 5.0; T1 top x 17.0 w 6.0; T2 top x 34.0 w 6.0 | |
| `USB_W`, `USB_H`, `NOTCH_R` | 13.0, 7.5, 1.5 | |
| `CAN_SIDE`, `CAN_HALF_H`, `CAN_WIRE_OD` | 0.47, 1.8, 2.5 | |
| `WIN`, `WIN_R`, `WIN_CHAMFER` | 18.0, 1.5, 1.0 | |
| `PAD_D`, `PAD_GAP` | 8.0, 0.0 | support under the Atom |
| `SMA_X`, `SMA_Z`, `SMA_HOLE_D`, `SMA_FLAT`, `SMA_HEX_AF`, `SMA_THREAD_OUT` | 8.0, 14.0, 6.5, 5.95, 8.0, 9.0 | |
| `COAX_OD`, `COAX_BEND_R`, `PIGTAIL_LEN` | 1.13, 5.0, 100 | |
| `COIL_C`, `COIL_Z`, `COIL_R`, `COIL_TUBE_R` | (27.0, -4.6), 12.5, 8.0, 1.2 | reserved coil |
| `EAR_HOLE_D`, `EAR_R`, `EAR_HOLE_OUT`, `EAR_T`, `EAR_YB` | 4.5, 6.0, 5.75, 3.0, 11.6 | |
| `TIE_X0`, `TIE_X1`, `TIE_OUT`, `TIE_SLOT_W`, `TIE_SLOT_L`, `TIE_SLOT_X`, `TIE_SLOT_FROM_WALL`, `TIE_R` | 21.0, 38.0, 9.5, 2.4, 5.0, (24.0, 35.0), 2.5, 3.0 | |
| `PRY_W`, `PRY_DEPTH`, `PRY_H`, `PRY_YB` | 10.0, 1.2, 1.2, 11.6 | |
| `TEXT`, `TEXT_H`, `TEXT_DEPTH`, `TEXT_AT`, `TEXT_FONT` | TRACKENCODER, 2.8, 0.4, (19.5, -2.0), DejaVu Sans Bold | deboss on the lid top; `--no-text` leaves it out |

The board numbers (`HOLES`, `ATOM_*`, `USB_C*`, `CAN_WIRE_*`, ...) are in the same block and are
checked against the JSON by `verify_case.py`.

## Estimated or unverified

- **Nothing has been printed, sliced or fitted.** Fits (0.2 tongue, 0.15 fillers, 0.1 hook preload,
  2.8 pegs in 3.2 holes) are the K-line case's values, and that case was not printed either.
- **Board heights that are estimates in the JSON:** pin length under the board (2.0), CAN wire height
  (2.5) and screw positions, the GPS board's top (14.0) and its position on its socket (two photos
  disagreed by 0.3 mm, and post H2 is 0.50 mm from that board), the u.FL position, the 2.5 mm header
  plastic the Atom stands on. The Atom's port positions are from M5Stack's shell model, not a unit.
  A 0.4 mm error in the Atom's height closes or doubles the 0.4 mm gap under the lid.
- **The Atom in the STEP is a square block.** Its real corners (R2.5), buttons and side openings were
  not checked against the walls.
- **SMA bulkhead dimensions are typical values from memory**, not a datasheet or a part in hand: D-flat
  5.95, hex 8 mm, 10 mm body inside, thread length. Whether the nut goes inside or outside depends on
  the part. The hole will print undersize.
- **The pigtail route is arithmetic on a centreline**, not a modelled cable. Only the coil's envelope
  and the connector are in the model.
- **Snap force** uses an assumed modulus; retention has not been tried. The strain figure is the
  simple cantilever formula.
- **Overhang, bridge and thickness figures** come from this folder's own mesh script, not a slicer.
  The thickness rays are a sample (5000 per part on a coarser mesh), not a full analysis.
- **Pressing the Atom's button** onto the pad: the pad touches the board in the model (0.000); the load
  path was not analysed.
- **Not run:** the parameter walk of the SolidCraft checking skill (the design has no SolidCraft
  parameters), `compare_step.py` (needs build123d, not installed here), a regression test file.
- **Tool version:** the installed `solidcraft-cli` reports 0.47.0, not 0.40.0.
- **Font:** the deboss uses `/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf`; without it the
  script falls back to SolidCraft's built-in font and the letters come out thinner.
