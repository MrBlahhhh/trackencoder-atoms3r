#!/usr/bin/env python3
"""Exports and renders for the case, from the saved design (run build_case.py first).

  python3 export_case.py            exports, then renders
  python3 export_case.py --no-render

Exports (print orientation: base as modelled with its floor on Z = 0; lid turned half a
turn about X so its plate lies on Z = 0):
  trackencoder-usb-case-base.step / .stl
  trackencoder-usb-case-lid.step  / .stl
  trackencoder-usb-case-assembly.step   base + lid + board (+ the REF envelopes) as assembled
"""

import json
import math
import os
import subprocess
import sys

import build_case as P

HERE = P.HERE
N = 'trackencoder-usb-case'
OUT = lambda s: os.path.join(HERE, N + s)
RENDER = os.path.join(HERE, 'renders')

FLIP_LID = {'command': 'solid.move', 'params': {
    'bodies': [P.LID], 'axis': [1, 0, 0], 'angle': '180 deg', 'origin': [0, 0, 0],
    'translate': [0, 0, P.TOP], 'name': 'Lid to print orientation'}}


def exports():
    cmds = [
        {'command': 'file.export_step', 'params': {'path': OUT('-assembly.step')}},
        {'command': 'file.export_step', 'params': {'path': OUT('-base.step'), 'bodies': [P.BASE]}},
        {'command': 'file.export_stl', 'params': {'path': OUT('-base.stl'), 'bodies': [P.BASE], 'quality': 'fine'}},
        # coarser copies for the wall-thickness rays of the checks only (not for printing)
        {'command': 'file.export_stl', 'params': {'path': os.path.join(P.BUILD_DIR, 'thickness-base.stl'), 'bodies': [P.BASE]}},
        FLIP_LID,
        {'command': 'file.export_step', 'params': {'path': OUT('-lid.step'), 'bodies': [P.LID]}},
        {'command': 'file.export_stl', 'params': {'path': OUT('-lid.stl'), 'bodies': [P.LID], 'quality': 'fine'}},
        {'command': 'file.export_stl', 'params': {'path': os.path.join(P.BUILD_DIR, 'thickness-lid.stl'), 'bodies': [P.LID]}},
        {'command': 'inspect.measure', 'params': {'bodies': [P.BASE, P.LID]}},
    ]
    res = P.run_script(cmds, os.path.join(P.BUILD_DIR, 'case-export.json'), ['--in', P.DESIGN])
    res = res['results'] if isinstance(res, dict) else res
    for r in res:
        if 'bytes' in r:
            print('wrote %s, %d bytes' % (os.path.basename(r['path']), r['bytes']))
    for b in res[-1]['bodies']:
        print('print orientation %s: bbox %s .. %s, volume %.2f' % (
            b['name'], [round(v, 3) for v in b['bbox']['min']], [round(v, 3) for v in b['bbox']['max']], b['volume_mm3']))


def snapshot(name, script_cmds=None, view='iso', extra=()):
    os.makedirs(RENDER, exist_ok=True)
    out = os.path.join(RENDER, name + '.png')
    args = [P.CLI, 'snapshot']
    if script_cmds:
        sp = os.path.join(P.BUILD_DIR, 'render-%s.json' % name)
        with open(sp, 'w') as f:
            json.dump({'commands': script_cmds}, f, indent=1)
        args += [sp, '--in', P.DESIGN]
    else:
        args += ['--in', P.DESIGN]
    args += ['--out', out, '--width', '1600', '--height', '1200', '--no-grid', '--no-axes', *extra]
    if view is not None:
        args += ['--view', view]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True), name


def cam(target, yaw, pitch, dist):
    return ['--camera', json.dumps({'target': target, 'yaw': yaw, 'pitch': pitch, 'distance': dist})]


def renders():
    hide = lambda names: [{'command': 'solid.remove', 'params': {'bodies': names}}]
    refs = [P.REF_SMA, P.REF_COIL]
    mid = [19.5, -11.6, 12.0]
    explode = [
        {'command': 'solid.move', 'params': {'bodies': [P.LID], 'translate': [0, 0, 42]}},
        {'command': 'occurrence.move', 'params': {'occurrence': 'board:1', 'translate': [0, 0, 20], 'move_grounded': True}},
    ]
    no_sk = {'command': 'browser.visibility', 'params': {'visible': False, 'folder': 'sketches'}}
    explode.append(no_sk)
    only_base = [{'command': 'occurrence.move', 'params': {'occurrence': 'board:1', 'translate': [0, 0, 500], 'move_grounded': True}},
                 {'command': 'solid.move', 'params': {'bodies': [P.LID] + refs, 'translate': [0, 0, 500]}}, no_sk]
    only_lid = [{'command': 'occurrence.move', 'params': {'occurrence': 'board:1', 'translate': [0, 0, 500], 'move_grounded': True}},
                {'command': 'solid.move', 'params': {'bodies': [P.BASE] + refs, 'translate': [0, 0, 500]}},
                FLIP_LID, no_sk]
    H = math.pi / 2
    jobs = [
        snapshot('assembled', view=None, extra=cam(mid, -0.75, 0.6, 105)),
        snapshot('assembled-cable-edge', view=None, extra=cam(mid, 0.45, 0.35, 105)),
        snapshot('assembled-top-lid-clear', view=None, extra=['--body', P.LID + ':opacity=0.3'] + cam(mid, 0.0, H, 100)),
        snapshot('exploded', explode, view=None, extra=cam([19.5, -11.6, 30.0], 0.6, 0.4, 150)),
        # a section hides what lies on the plane's positive side, so each camera looks back along that axis
        snapshot('section-atom-window-x12.4', view=None,
                 extra=['--section', json.dumps({'plane': 'YZ', 'at': P.SCREEN_C[0]})] + cam(mid, -H + 0.3, 0.2, 95)),
        snapshot('section-peg-post-H1-H2', view=None,
                 extra=['--section', json.dumps({'plane': 'XZ', 'at': -3.25})] + cam(mid, math.pi - 0.3, 0.2, 95)),
        snapshot('section-sma-x8.0', view=None,
                 extra=['--section', json.dumps({'plane': 'YZ', 'at': P.SMA_X})] + cam(mid, -H + 0.3, 0.2, 95)),
        snapshot('section-terminal-x29.51', view=None,
                 extra=['--section', json.dumps({'plane': 'YZ', 'at': P.CAN_WIRE_X[1]})] + cam(mid, -H + 0.3, 0.2, 95)),
        snapshot('section-sma-terminal-z14', view=None,
                 extra=['--section', json.dumps({'plane': 'XY', 'at': P.SMA_Z})] + cam([19.5, -11.6, 8.0], 0.0, 1.25, 105)),
        snapshot('print-base', only_base, view=None, extra=cam([19.5, -16.0, 8.0], 0.6, 0.95, 125)),
        snapshot('print-lid', only_lid, view=None, extra=cam([19.5, 11.6, 8.0], 0.6, 0.7, 105)),
    ]
    bad = 0
    for p, name in jobs:
        err = p.communicate()[1]
        if p.returncode:
            bad += 1
            print('RENDER FAILED %s: %s' % (name, err.strip()[-400:]))
        else:
            print('rendered renders/%s.png' % name)
    return bad


if __name__ == '__main__':
    exports()
    if '--no-render' not in sys.argv:
        sys.exit(1 if renders() else 0)
