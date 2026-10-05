#!/usr/bin/env python3
"""
The board in 3D with its modules on: an STL for drawing the housing, and the
renders that go in order/ for review.

  python gen/make_models.py      # once, or after a model changes
  python gen/export_3d.py

Writes stl/atoms3r-carrier.stl and order/board-top.png, board-bottom.png,
board-iso.png.

The routed board is not touched. KiCad has no model for the AtomS3R, the
MP1584, the GPS or the Xinya terminals (the terminals' library path points at
a file KiCad 10 does not ship), so the models from make_models.py are put on
a copy, plots/board-3d.kicad_pcb, and everything here is exported from that.
The assembly sheet keeps rendering the board itself: a module body over the
parts under it is the wrong picture for fitting them.

Run it with any Python 3. Putting the models on needs pcbnew, so it
re-invokes itself under KiCad's bundled Python for that one step.
"""

from __future__ import annotations

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(PROJ, "atoms3r-carrier.kicad_pcb")
BOARD_3D = os.path.join(PROJ, "plots", "board-3d.kicad_pcb")
MODELS = os.path.join(PROJ, "footprints", "AtomCarrier.3dshapes")
STL = os.path.join(PROJ, "stl", "atoms3r-carrier.stl")
ORDER = os.path.join(PROJ, "order")

# Footprint name -> model file in MODELS.
MODEL_FOR = {
    "AtomS3R_Header": "AtomS3R.wrl",
    "MP1584_DSUN_TH": "MP1584_DSUN.wrl",
    "MAX-M10S_Socket": "MAX-M10S.wrl",
    "TerminalBlock_Xinya_XY308-2.54-3P_1x03_P2.54mm_Horizontal": "XY308_3P.wrl",
    "TerminalBlock_Xinya_XY308-2.54-4P_1x04_P2.54mm_Horizontal": "XY308_4P.wrl",
}


def put_models_on(out_path):
    """Under KiCad's Python: copy the board with MODEL_FOR's models on."""
    import pcbnew

    board = pcbnew.LoadBoard(PCB)
    done = set()
    for fp in board.GetFootprints():
        name = str(fp.GetFPID().GetLibItemName())
        if name not in MODEL_FOR:
            continue
        model = pcbnew.FP_3DMODEL()
        model.m_Filename = os.path.join(MODELS, MODEL_FOR[name]).replace("\\", "/")
        model.m_Show = True
        fp.Models().clear()
        fp.Models().push_back(model)
        done.add(name)
        print("  %-6s %s" % (fp.GetReference(), MODEL_FOR[name]))
    missing = set(MODEL_FOR) - done
    if missing:
        raise SystemExit("no footprint on the board for: " + ", ".join(sorted(missing)))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    pcbnew.SaveBoard(out_path, board)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--models":
        put_models_on(sys.argv[2])
        return

    from build_board import kicad_python
    from export_plots import find_cli, run

    for name in set(MODEL_FOR.values()):
        if not os.path.exists(os.path.join(MODELS, name)):
            raise SystemExit("missing %s: run gen/make_models.py first" % name)

    cli = find_cli()
    print("kicad-cli   : %s" % cli)
    subprocess.run([kicad_python(), os.path.abspath(__file__), "--models", BOARD_3D], check=True)

    os.makedirs(os.path.dirname(STL), exist_ok=True)
    # --no-dnp: the STL is the CAN build, without the K-line option's parts.
    run(cli, ["pcb", "export", "stl", "--force", "--no-dnp", "-o", STL, BOARD_3D], "stl")

    os.makedirs(ORDER, exist_ok=True)
    views = [
        ("board-top.png", ["--side", "top"]),
        ("board-bottom.png", ["--side", "bottom"]),
        ("board-iso.png", ["--side", "top", "--rotate", "-45,0,30", "--zoom", "0.9"]),
    ]
    for name, view in views:
        run(cli, ["pcb", "render"] + view + ["--quality", "high", "-w", "2400", "-h", "1900",
                                             "-o", os.path.join(ORDER, name), BOARD_3D], name)
    print("wrote %s and %d renders in %s" % (os.path.relpath(STL, PROJ), len(views),
                                             os.path.relpath(ORDER, PROJ)))


if __name__ == "__main__":
    main()
