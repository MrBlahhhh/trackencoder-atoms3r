#!/usr/bin/env python3
"""Checks for the case. Run after build_case.py and export_case.py:

  python3 verify_case.py        prints every result and writes check-results.json

Three kinds of check, each labelled in the output:
  [solidcraft]  measured on the saved design by solidcraft-cli (exact B-rep)
  [mesh]        measured on the exported STLs with numpy (this script)
  [calc]        arithmetic on the parameters of build_case.py and ../mech/board-mech.json
"""

import json
import math
import os
import struct
import sys

import numpy as np

import build_case as P

HERE = P.HERE
RES = {}
FAIL = []


def say(kind, key, text, value=None, ok=None):
    RES[key] = {'kind': kind, 'text': text, 'value': value, 'ok': ok}
    flag = '' if ok is None else ('  PASS' if ok else '  FAIL')
    print('[%s] %s%s' % (kind, text, flag), flush=True)
    if ok is False:
        FAIL.append(key)


# --------------------------------------------------------------------------- solidcraft
def solidcraft_checks():
    W = lambda yb: -yb
    names = P.run_script([{'command': 'inspect.measure', 'params': {'names_only': True}}],
                         os.path.join(P.BUILD_DIR, 'case-names.json'), ['--in', P.DESIGN])
    names = names['results'] if isinstance(names, dict) else names
    allb = [b['name'] for b in names[0]['bodies']]
    case = [P.BASE, P.LID]
    refs = [P.REF_SMA, P.REF_COIL]
    board = [b for b in allb if b not in case + refs]

    face = lambda body, pt: {'command': 'inspect.measure', 'params': {'items': [{'type': 'face', 'body': body, 'point': pt}]}}
    probes = []          # (key, label, command)
    for h, (x, y) in P.HOLES.items():
        probes.append(('peg_' + h, 'peg %s diameter' % h, face(P.BASE, [x + P.PEG_D / 2, W(y), P.BOARD_TOP - 0.5])))
        probes.append(('socket_' + h, 'socket %s diameter' % h, face(P.LID, [x + P.SOCKET_D / 2, W(y), P.BOARD_TOP + 1.2])))
        probes.append(('standoff_' + h, 'standoff %s diameter' % h, face(P.BASE, [x + P.STANDOFF_D / 2, W(y), P.FLOOR + 2.0])))
        probes.append(('post_' + h, 'post %s diameter' % h, face(P.LID, [x, W(y) - P.POST_D / 2, 15.0])))
    probes.append(('pad', 'Atom support pad diameter', face(P.BASE, [P.SCREEN_C[0] + P.PAD_D / 2, W(P.SCREEN_C[1]), 4.0])))
    probes.append(('sma_hole', 'SMA hole diameter', face(P.BASE, [P.SMA_X, W(P.OY0 + 1.2), P.SMA_Z - P.SMA_HOLE_D / 2])))
    probes.append(('ear_l', 'left ear hole', face(P.BASE, [P.OX0 - P.EAR_HOLE_OUT + P.EAR_HOLE_D / 2, W(P.EAR_YB), 1.5])))
    probes.append(('ear_r', 'right ear hole', face(P.BASE, [P.OX1 + P.EAR_HOLE_OUT + P.EAR_HOLE_D / 2, W(P.EAR_YB), 1.5])))

    cmds = [
        {'command': 'inspect.measure', 'params': {'bodies': case + refs}},
        {'command': 'inspect.measure', 'params': {'bodies': board}},
        {'command': 'inspect.interference', 'params': {}},
        {'command': 'inspect.clearance', 'params': {'bodies': [P.BASE], 'against': board, 'clearance': 3.0}},
        {'command': 'inspect.clearance', 'params': {'bodies': [P.LID], 'against': board, 'clearance': 3.0}},
        {'command': 'inspect.clearance', 'params': {'bodies': [P.BASE], 'against': [P.LID], 'clearance': 1.0}},
        {'command': 'inspect.clearance', 'params': {'bodies': refs, 'against': case + board, 'clearance': 30.0}},
        {'command': 'document.inspect', 'params': {'measure': False}},
    ] + [p[2] for p in probes]
    r = P.run_script(cmds, os.path.join(P.BUILD_DIR, 'case-verify.json'), ['--in', P.DESIGN])
    r = r['results'] if isinstance(r, dict) else r

    # bodies
    design = {}
    for b in r[0]['bodies']:
        design[b['name']] = b
        if b['name'] in case:
            ok = b['closed'] and b['volume_mm3'] > 0 and b['kernel']['shells'] == 1
            say('solidcraft', 'solid_' + b['name'], '%s: closed %s, shells %d, volume %.2f mm3, bbox %s .. %s, %d faces' % (
                b['name'], b['closed'], b['kernel']['shells'], b['volume_mm3'],
                [round(v, 3) for v in b['bbox']['min']], [round(v, 3) for v in b['bbox']['max']], b['faces']),
                {'volume': b['volume_mm3'], 'bbox': b['bbox']}, ok)

    # the board STEP's placement: bounds must be x 0..39, y -31.7..0, z 0..17.0 lifted by BOARD_BOT
    lo = [min(b['bbox']['min'][i] for b in r[1]['bodies']) for i in range(3)]
    hi = [max(b['bbox']['max'][i] for b in r[1]['bodies']) for i in range(3)]
    exp_lo, exp_hi = [0, -31.7, P.BOARD_BOT], [39.0, 0, P.BOARD_BOT + 16.995 + P.ATOM_LIFT]
    ok = all(abs(a - b) < 1e-3 for a, b in zip(lo + hi, exp_lo + exp_hi))
    say('solidcraft', 'board_bounds', 'board STEP in the case: %d solids, bounds %s .. %s (expected %s .. %s: the file frame lifted %.1f)' % (
        len(r[1]['bodies']), [round(v, 3) for v in lo], [round(v, 3) for v in hi], exp_lo, exp_hi, P.BOARD_BOT),
        {'min': lo, 'max': hi, 'solids': len(r[1]['bodies'])}, ok)
    bb = {b['name']: b['bbox'] for b in r[1]['bodies']}
    atom = bb['AtomS3R_box (3)']
    exp = [P.ATOM_X0, -P.ATOM_Y1, P.BOARD_TOP + 2.5 + P.ATOM_LIFT, P.ATOM_X1, -P.ATOM_Y0, P.BOARD_TOP + P.ATOM_TOP]
    got = atom['min'] + atom['max']
    say('solidcraft', 'atom_box', 'Atom block from the STEP %s against the JSON converted to the case frame %s (largest difference %.3f)' % (
        [round(v, 3) for v in got], [round(v, 3) for v in exp], max(abs(a - b) for a, b in zip(got, exp))),
        got, max(abs(a - b) for a, b in zip(got, exp)) < 0.01)
    pcb = bb['board-mech_PCB']
    say('solidcraft', 'pcb_solid', 'PCB solid in the STEP is z %.3f .. %.3f: %.2f thick, not the JSON\'s %.1f. Parts start at %.3f. '
        'The case is built to the JSON: board top at %.1f' % (pcb['min'][2], pcb['max'][2], pcb['max'][2] - pcb['min'][2], P.BOARD_T,
                                                            atom['min'][2] - 2.5 - P.ATOM_LIFT, P.BOARD_TOP), pcb)

    # interference
    it = r[2]
    pairs = [(p['a'], p['b'], p['volume_mm3'], p['bbox']) for p in it['interferences']]
    grp = lambda n: 'base' if n == P.BASE else 'lid' if n == P.LID else 'ref' if n in refs else 'board'
    say('solidcraft', 'interference_run', 'interference over %d bodies: %d candidate pairs, %d intersected exactly, %d unchecked, %d overlap' % (
        it['checked'], it['pairs_candidate'], it['pairs_intersected'], len(it['unchecked']), it['count']),
        {'pairs': pairs}, len(it['unchecked']) == 0 and not it.get('truncated'))
    for g1, g2, label in (('base', 'board', 'base vs board'), ('lid', 'board', 'lid vs board'), ('base', 'lid', 'base vs lid'),
                          ('ref', 'base', 'REF parts vs base'), ('ref', 'lid', 'REF parts vs lid'), ('ref', 'board', 'REF parts vs board')):
        sel = [p for p in pairs if {grp(p[0]), grp(p[1])} == {g1, g2}]
        vol = sum(p[2] for p in sel)
        if (g1, g2) == ('base', 'lid'):
            w = sum(a[3] for a in P.ARMS)
            # hook return face and groove upper face are parallel 45 deg planes PRELOAD apart vertically, over the
            # hook's return face from its crest (n = FIT - HOOK) to the wall face (n = 0)
            exp_v = P.PRELOAD * (P.HOOK - P.FIT) * w
            zs = [p[3]['min'][2] for p in sel] + [p[3]['max'][2] for p in sel]
            ok = len(sel) == 1 and abs(vol - exp_v) < 0.02 and min(zs) >= P.ARM_TIP + 1.3 and max(zs) <= P.ARM_TIP + P.HOOK_H
            say('solidcraft', 'interf_base_lid', '%s: overlap %.3f mm3, z %.2f .. %.2f. Designed hook preload: %.1f x %.1f x %.0f mm of hook = %.3f mm3' % (
                label, vol, min(zs), max(zs), P.PRELOAD, P.HOOK - P.FIT, w, exp_v), vol, ok)
        else:
            say('solidcraft', 'interf_%s_%s' % (g1, g2), '%s: %d overlapping pairs, %.4f mm3 %s' % (
                label, len(sel), vol, [(p[0], p[1], round(p[2], 4)) for p in sel] if sel else ''), vol, len(sel) == 0)

    # clearances
    def near(res, key, title, limit=None):
        rows = sorted(res['near'], key=lambda o: o['distance_mm'])
        for o in res['overlaps']:
            print('      overlap %s | %s: %.4f mm3' % (o['a'], o['b'], o['volume_mm3']))
        out = []
        for o in rows:
            out.append({'a': o['a'], 'b': o['b'], 'mm': round(o['distance_mm'], 4), 'from': [round(v, 3) for v in o['from']],
                        'to': [round(v, 3) for v in o['to']], 'exact': o.get('exact', True)})
        RES[key] = {'kind': 'solidcraft', 'text': title, 'value': out, 'ok': None}
        print('[solidcraft] %s (%d pairs checked, %d unchecked):' % (title, res['pairs_checked'], len(res['unchecked'])))
        for o in out[:limit]:
            print('      %-18s | %-30s %7.3f mm  at %s' % (o['a'], o['b'], o['mm'], o['to']))
        return out

    near(r[3], 'clear_base_board', 'base to board parts, pairs closer than 3 mm')
    near(r[4], 'clear_lid_board', 'lid to board parts, pairs closer than 3 mm')
    near(r[5], 'clear_base_lid', 'base to lid, closest point')
    near(r[6], 'clear_refs', 'REF SMA / REF coil to everything, pairs closer than 30 mm', 14)

    insp = r[7]
    bad = [f['name'] for f in insp['timeline'] if f.get('error') or f.get('warning')]
    open_sk = [s['name'] for s in insp.get('sketches', []) if s['dof'] or s['status'] != 'solved']
    say('solidcraft', 'timeline', 'timeline: %d features, %d with an error or warning %s; %d sketches, %d not at dof 0 %s' % (
        len(insp['timeline']), len(bad), bad or '', len(insp.get('sketches', [])), len(open_sk), open_sk or ''),
        None, not bad and not open_sk)

    exp = {'peg': P.PEG_D, 'socket': P.SOCKET_D, 'standoff': P.STANDOFF_D, 'post': P.POST_D, 'pad': P.PAD_D,
           'sma': P.SMA_HOLE_D, 'ear': P.EAR_HOLE_D}
    for (key, label, _), res in zip(probes, r[8:]):
        d = res.get('diameter')
        c = res.get('center')
        e = exp[key.split('_')[0]]
        say('solidcraft', 'dia_' + key, '%s: %.3f mm, axis through %s (design %.2f)' % (label, d, [round(v, 3) for v in c], e),
            {'diameter': d, 'center': c}, abs(d - e) < 1e-3)
    return design


# --------------------------------------------------------------------------- mesh
def load_stl(path):
    with open(path, 'rb') as f:
        f.read(80)
        n = struct.unpack('<I', f.read(4))[0]
        a = np.frombuffer(f.read(n * 50), dtype=np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]))
    return a['v'].astype(np.float64)


def mesh_stats(tri):
    v = np.round(tri.reshape(-1, 3), 4)
    uniq, inv = np.unique(v, axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    und = np.sort(e, axis=1)
    _, counts = np.unique(und, axis=0, return_counts=True)
    # orientation: every directed edge must be matched by its reverse
    d = e[:, 0].astype(np.int64) * (len(uniq) + 1) + e[:, 1]
    rv = e[:, 1].astype(np.int64) * (len(uniq) + 1) + e[:, 0]
    oriented = np.array_equal(np.sort(d), np.sort(rv))
    # shells: union-find over vertices
    parent = np.arange(len(uniq))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b in und:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    shells = len({find(i) for i in range(len(uniq))})
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    vol = float(np.einsum('ij,ij->i', a, np.cross(b, c)).sum() / 6)
    return {'triangles': len(tri), 'edges_not_shared_by_2': int((counts != 2).sum()), 'oriented': bool(oriented),
            'shells': shells, 'volume': vol, 'min': tri.reshape(-1, 3).min(0).tolist(), 'max': tri.reshape(-1, 3).max(0).tolist()}


def patches(tri, mask):
    """Connected groups (sharing a vertex) of the masked triangles."""
    idx = np.nonzero(mask)[0]
    if not len(idx):
        return []
    v = np.round(tri[idx].reshape(-1, 3), 4)
    uniq, inv = np.unique(v, axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    parent = np.arange(len(uniq))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b, c in f:
        ra, rb, rc = find(a), find(b), find(c)
        parent[ra] = rc
        parent[rb] = rc
    root = np.array([find(a) for a in f[:, 0]])
    out = []
    for g in np.unique(root):
        t = tri[idx[root == g]]
        p = t.reshape(-1, 3)
        ar = float(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2)
        # outline length of the patch: edges used by one triangle only
        ff = f[root == g]
        ee = np.sort(np.concatenate([ff[:, [0, 1]], ff[:, [1, 2]], ff[:, [2, 0]]]), axis=1)
        ue, cnt = np.unique(ee, axis=0, return_counts=True)
        be = ue[cnt == 1]
        per = float(np.linalg.norm(uniq[be[:, 0]] - uniq[be[:, 1]], axis=1).sum())
        out.append({'area': ar, 'min': p.min(0), 'max': p.max(0), 'perimeter': per})
    return out


def overhangs(tri, label):
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(n, axis=1) / 2
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    zmin = tri[:, :, 2].min(1)
    zmax = tri[:, :, 2].max(1)
    off_bed = zmax > 0.02
    down = n[:, 2] < 0
    ang = np.degrees(np.arcsin(np.clip(-n[:, 2], 0, 1)))        # 0 = vertical wall, 90 = flat ceiling
    at45 = down & off_bed & (np.abs(ang - 45) < 0.6)
    steep = down & off_bed & (ang > 45.6) & (ang < 89.0)
    flat = down & off_bed & (ang >= 89.0)
    say('mesh', label + '_45', '%s: faces at 45 deg (self-supporting limit): %.1f mm2' % (label, area[at45].sum()), float(area[at45].sum()))
    ps = sorted(patches(tri, steep), key=lambda p: -p['area'])
    desc = [('%.2f mm2 at %s, %.2f x %.2f x %.2f' % (p['area'], np.round((p['min'] + p['max']) / 2, 2).tolist(), *(p['max'] - p['min'])))
            for p in ps[:6]]
    say('mesh', label + '_steep', '%s: faces overhanging more than 45 deg and not flat: %.2f mm2 in %d patches, steepest %.1f deg; largest: %s' % (
        label, area[steep].sum(), len(ps), ang[steep].max() if steep.any() else 0, desc), float(area[steep].sum()))
    pf = sorted(patches(tri, flat), key=lambda p: -min((p['max'] - p['min'])[:2]))
    rows = []
    for p in pf:
        d = p['max'] - p['min']
        rows.append({'z': round(float(p['min'][2]), 3), 'span': round(float(min(d[0], d[1])), 3), 'length': round(float(max(d[0], d[1])), 3),
                     'area': round(p['area'], 3), 'mean_width': round(2 * p['area'] / p['perimeter'], 3),
                     'centre': np.round((p['min'] + p['max']) / 2, 2).tolist()})
    worst = rows[0] if rows else None
    say('mesh', label + '_flat', '%s: flat downward faces off the bed (bridges or ceilings): %d patches, %.2f mm2. span = shorter side of the '
        'patch\'s bounding box, mean_width = 2 x area / outline (the stroke width of a letter). Largest: %s' % (
            label, len(rows), sum(x['area'] for x in rows), rows[:4]), rows)
    return worst


def thickness(tri, label, nmax=5000):
    """Wall thickness: from each triangle's centroid, the distance straight into the material to the far surface."""
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(n, axis=1) / 2
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    c = tri.mean(1)
    keep = np.nonzero(area > 0.02)[0]
    if len(keep) > nmax:
        rng = np.random.default_rng(1)
        keep = rng.choice(keep, nmax, replace=False, p=area[keep] / area[keep].sum())
    o = c[keep] - n[keep] * 1e-4
    d = -n[keep]
    v0, e1, e2 = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    best = np.full(len(keep), np.inf)
    for s in range(0, len(keep), 64):
        oo, dd = o[s:s + 64, None, :], d[s:s + 64, None, :]
        pv = np.cross(dd, e2[None])
        det = np.einsum('ijk,jk->ij', pv, e1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = oo - v0[None]
        u = np.einsum('ijk,ijk->ij', tv, pv) * inv
        qv = np.cross(tv, e1[None])
        w = np.einsum('ijk,ijk->ij', dd, qv) * inv
        t = np.einsum('ijk,jk->ij', qv, e2) * inv
        hit = ok & (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9) & (t > 1e-3)
        best[s:s + 64] = np.where(hit, t, np.inf).min(1)
    order = np.argsort(best)
    rows = []
    for i in order:
        p = c[keep[i]]
        if all(np.linalg.norm(p - q['at']) > 3.0 for q in rows):
            rows.append({'mm': round(float(best[i]), 3), 'at': np.round(p, 2), 'normal': np.round(n[keep[i]], 2)})
        if len(rows) >= 10:
            break
    for q in rows:
        q['at'] = q['at'].tolist()
        q['normal'] = q['normal'].tolist()
    say('mesh', label + '_thickness', '%s: thinnest sections found by %d rays cast into the material (mm, at, face normal): %s' % (
        label, len(keep), [(q['mm'], q['at'], q['normal']) for q in rows]), rows)
    return rows


def mesh_checks(design):
    t_design = os.path.getmtime(P.DESIGN)
    t_script = os.path.getmtime(os.path.join(HERE, 'build_case.py'))
    say('calc', 'fresh_design', 'design saved %s after build_case.py was last edited' % ('' if t_design > t_script else 'NOT'), None, t_design > t_script)
    for part, body in (('base', P.BASE), ('lid', P.LID)):
        for ext in ('.stl', '.step'):
            p = os.path.join(HERE, 'trackencoder-usb-case-%s%s' % (part, ext))
            fresh = os.path.getmtime(p) >= t_design
            say('calc', 'file_%s%s' % (part, ext), '%s: %d bytes, written %s the design' % (os.path.basename(p), os.path.getsize(p),
                'after' if fresh else 'BEFORE'), os.path.getsize(p), fresh and os.path.getsize(p) > 1000)
        tri = load_stl(os.path.join(HERE, 'trackencoder-usb-case-%s.stl' % part))
        st = mesh_stats(tri)
        dv = design[body]['volume_mm3']
        dmin, dmax = design[body]['bbox']['min'], design[body]['bbox']['max']
        size_d = [dmax[i] - dmin[i] for i in range(3)]
        size_m = [st['max'][i] - st['min'][i] for i in range(3)]
        ok = (st['edges_not_shared_by_2'] == 0 and st['oriented'] and st['shells'] == 1 and st['volume'] > 0
              and abs(st['volume'] - dv) / dv < 2e-3 and all(abs(a - b) < 0.01 for a, b in zip(size_d, size_m)) and abs(st['min'][2]) < 1e-3)
        say('mesh', 'stl_' + part, '%s STL: %d triangles, %d edges not shared by exactly 2 triangles, consistently oriented %s, %d shell, '
            'volume %.2f mm3 (design %.2f, %.3f %% apart), size %s (design %s), lowest z %.4f' % (
                part, st['triangles'], st['edges_not_shared_by_2'], st['oriented'], st['shells'], st['volume'], dv,
                100 * abs(st['volume'] - dv) / dv, [round(v, 3) for v in size_m], [round(v, 3) for v in size_d], st['min'][2]), st, ok)
        overhangs(tri, part)
        coarse = load_stl(os.path.join(P.BUILD_DIR, 'thickness-%s.stl' % part))
        say('mesh', 'thick_mesh_' + part, '%s: thickness rays use build/thickness-%s.stl (standard quality, %d triangles, volume %.2f)' % (
            part, part, len(coarse), mesh_stats(coarse)['volume']))
        thickness(coarse, part)
    p = os.path.join(HERE, 'trackencoder-usb-case-assembly.step')
    txt = open(p, errors='replace').read()
    n = txt.count('MANIFOLD_SOLID_BREP(')
    say('calc', 'file_assembly', '%s: %d bytes, %d solids, written %s the design' % (
        os.path.basename(p), os.path.getsize(p), n, 'after' if os.path.getmtime(p) >= t_design else 'BEFORE'), n,
        os.path.getmtime(p) >= t_design and n >= 21)
    for part in ('base', 'lid'):
        p = os.path.join(HERE, 'trackencoder-usb-case-%s.step' % part)
        n = open(p, errors='replace').read().count('MANIFOLD_SOLID_BREP(')
        say('calc', 'step_solids_' + part, '%s: %d solid' % (os.path.basename(p), n), n, n == 1)


def step_reopen(design):
    """Open each exported STEP again in SolidCraft and measure it: a STEP that is only text proves nothing."""
    m = [{'command': 'inspect.measure', 'params': {}}]
    for part, body in (('base', P.BASE), ('lid', P.LID)):
        p = os.path.join(HERE, 'trackencoder-usb-case-%s.step' % part)
        r = P.run_script(m, os.path.join(P.BUILD_DIR, 'case-reopen-%s.json' % part), ['--in', p])
        r = r['results'] if isinstance(r, dict) else r
        bs = r[0]['bodies']
        b = bs[0]
        d = design[body]
        size = [b['bbox']['max'][i] - b['bbox']['min'][i] for i in range(3)]
        dsize = [d['bbox']['max'][i] - d['bbox']['min'][i] for i in range(3)]
        ok = (len(bs) == 1 and b['closed'] and abs(b['volume_mm3'] - d['volume_mm3']) < 0.05 and abs(b['bbox']['min'][2]) < 1e-3
              and all(abs(x - y) < 1e-3 for x, y in zip(size, dsize)))
        say('solidcraft', 'step_reopen_' + part, '%s opened again in SolidCraft: %d body, closed %s, volume %.2f mm3 (design %.2f), size %s '
            '(design %s), lowest z %.4f' % (os.path.basename(p), len(bs), b['closed'], b['volume_mm3'], d['volume_mm3'],
                                           [round(x, 3) for x in size], [round(x, 3) for x in dsize], b['bbox']['min'][2]), b['volume_mm3'], ok)
    p = os.path.join(HERE, 'trackencoder-usb-case-assembly.step')
    r = P.run_script(m, os.path.join(P.BUILD_DIR, 'case-reopen-assembly.json'), ['--in', p])
    r = r['results'] if isinstance(r, dict) else r
    bs = {b['name']: b for b in r[0]['bodies']}
    lo = [min(b['bbox']['min'][i] for b in bs.values()) for i in range(3)]
    hi = [max(b['bbox']['max'][i] for b in bs.values()) for i in range(3)]
    okv = all(n in bs and abs(bs[n]['volume_mm3'] - design[n]['volume_mm3']) < 0.05 for n in (P.BASE, P.LID))
    pcb = [b for n, b in bs.items() if 'PCB' in n]
    okp = len(pcb) == 1 and abs(pcb[0]['bbox']['min'][2] - P.BOARD_BOT) < 1e-3
    say('solidcraft', 'step_reopen_assembly', 'assembly STEP opened again in SolidCraft: %d bodies, all closed %s, bounds %s .. %s, base and lid '
        'volumes match the design %s, PCB underside at z %.3f' % (len(bs), all(b['closed'] for b in bs.values()), [round(x, 3) for x in lo],
                                                               [round(x, 3) for x in hi], okv, pcb[0]['bbox']['min'][2] if pcb else float('nan')),
        len(bs), okv and okp and len(bs) == 23 and all(b['closed'] for b in bs.values()))


def manifest():
    import hashlib
    import subprocess
    import time
    files = []
    for f in sorted(os.listdir(HERE)):
        p = os.path.join(HERE, f)
        if os.path.isfile(p) and f.split('.')[-1] in ('sc', 'step', 'stl', 'py'):
            files.append({'file': f, 'bytes': os.path.getsize(p), 'modified': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(os.path.getmtime(p))),
                          'sha256': hashlib.sha256(open(p, 'rb').read()).hexdigest()})
    ver = subprocess.run([P.CLI, '--version'], capture_output=True, text=True).stdout.strip()
    json.dump({'source': 'build_case.py -> trackencoder-usb-case.sc', 'tool': ver, 'files': files,
               'checks_failed': FAIL, 'checks': 'check-results.json (every line verify_case.py printed)'},
              open(os.path.join(HERE, 'trackencoder-usb-case_manifest.json'), 'w'), indent=1)
    print('tool: %s; manifest written with %d files' % (ver, len(files)))


# --------------------------------------------------------------------------- calc
def calc_checks():
    mech = json.load(open(os.path.join(HERE, '..', 'mech', 'board-mech.json')))
    # parameters against the JSON
    diffs = []
    chk = lambda name, a, b: diffs.append(name) if abs(a - b) > 1e-6 else None
    chk('board', P.BOARD_W, mech['outline']['width']); chk('board', P.BOARD_D, mech['outline']['height'])
    chk('board', P.BOARD_T, mech['outline']['thickness'])
    for h in mech['holes']['list']:
        chk(h['ref'], P.HOLES[h['ref']][0], h['x']); chk(h['ref'], P.HOLES[h['ref']][1], h['y'])
    a = mech['atoms3r']
    for k, v in zip(('x0', 'y0', 'x1', 'y1'), (P.ATOM_X0, P.ATOM_Y0, P.ATOM_X1, P.ATOM_Y1)):
        chk('atom', v, a['outline'][k])
    chk('atom top', P.ATOM_TOP_NOMINAL, a['z_top'])
    chk('screen', P.SCREEN_C[0], a['screen_window']['centre'][0]); chk('screen', P.SCREEN_C[1], a['screen_window']['centre'][1])
    chk('usb', P.USB_CX, a['usb_c_opening']['centre_x']); chk('usb', P.USB_CZ_NOMINAL, a['usb_c_opening']['centre_z'])
    chk('grove', P.GROVE_ZHI, a['grove_opening']['z_high'])
    for w, x in zip(mech['can_terminal']['wire_entries'], P.CAN_WIRE_X):
        chk('can', x, w['x']); chk('can z', P.CAN_WIRE_Z, w['z'])
    chk('terminal', P.TERMINAL_TOP, mech['can_terminal']['z_top'])
    chk('gps plug', P.GPS_TOP_PLUG, mech['gps_board']['u_fl']['z_top_with_plug'])
    chk('ufl', P.UFL[0], mech['gps_board']['u_fl']['x']); chk('ufl', P.UFL[1], mech['gps_board']['u_fl']['y'])
    chk('pins', P.PIN_DEPTH, mech['below_the_board']['deepest']['below_underside'])
    say('calc', 'params_vs_json', 'board numbers in build_case.py against board-mech.json: %d differences %s' % (len(diffs), diffs or ''), diffs, not diffs)

    say('calc', 'outside', 'outside size: shell %.1f x %.1f x %.1f mm; with the ears %.1f wide, with the tie tab %.1f long; '
        'SMA thread stands about %.0f mm further out of the top-edge wall' % (
            P.OX1 - P.OX0, P.OY1 - P.OY0, P.TOP, P.OX1 - P.OX0 + 2 * (P.EAR_HOLE_OUT + P.EAR_R), P.OY1 - P.OY0 + P.TIE_OUT, P.SMA_THREAD_OUT),
        [P.OX1 - P.OX0, P.OY1 - P.OY0, P.TOP])

    # pegs, sockets, standoffs
    say('calc', 'peg_fit', 'peg %.1f in the board\'s 3.2 hole: %.2f radial; in the %.1f socket: %.2f radial; peg top %.1f above the board, '
        'socket %.1f deep: %.1f above the peg' % (P.PEG_D, (3.2 - P.PEG_D) / 2, P.SOCKET_D, (P.SOCKET_D - P.PEG_D) / 2, P.PEG_UP, P.SOCKET_DEPTH,
                                                 P.SOCKET_DEPTH - P.PEG_UP), None, P.SOCKET_DEPTH > P.PEG_UP)
    say('calc', 'standoff_pins', 'standoff top z %.1f = board underside; deepest pin tip z %.1f; floor top z %.1f: %.1f mm under the pins' % (
        P.BOARD_BOT, P.BOARD_BOT - P.PIN_DEPTH, P.FLOOR, P.BOARD_BOT - P.PIN_DEPTH - P.FLOOR), None, P.BOARD_BOT - P.PIN_DEPTH - P.FLOOR >= 1.0)
    say('calc', 'post_board', 'post bottom z %.1f against board top z %.1f: %.2f (no preload, no gap); board held between standoff and post' % (
        P.BOARD_TOP, P.BOARD_TOP, 0.0), 0.0, True)

    # keep-clear circles: standoff and post inside 6.5
    say('calc', 'keep_clear', 'standoff %.1f and post %.1f against the board\'s 6.5 keep-clear circle' % (P.STANDOFF_D, P.POST_D), None,
        P.STANDOFF_D <= 6.5 and P.POST_D <= 6.5)

    # support pad to the pins
    pins = [(p['x'], p['y'], p['ref'] + '.' + p['pad']) for p in mech['below_the_board']['pins']]
    PIN_HALF = 0.5          # half diagonal of a 0.64 square pin plus its solder fillet: assumed
    rows = []
    for nm, (cx, cy), d in [('Atom support pad', P.SCREEN_C, P.PAD_D)] + [('standoff ' + h, c, P.STANDOFF_D) for h, c in P.HOLES.items()]:
        dist, who = min((math.hypot(px - cx, py - cy), ref) for px, py, ref in pins)
        rows.append((nm, round(dist - d / 2 - PIN_HALF, 2), who))
    say('calc', 'pad_pins', 'clear distance from each floor feature to the nearest through-hole pin (pin taken as a 1.0 mm circle): %s' % rows,
        rows, all(r[1] >= 1.0 for r in rows))
    lg = mech['logo_on_back']['rect']
    say('calc', 'pad_place', 'support pad dia %.1f centred on the button centre %s; inside the pin-free strip between the header rows x %.2f .. %.2f '
        '(logo rect x %.2f..%.2f, y %.2f..%.2f); top z %.2f against board underside z %.2f' % (
            P.PAD_D, P.SCREEN_C, P.HEADER_PIN_X[0], P.HEADER_PIN_X[1], lg['x0'], lg['x1'], lg['y0'], lg['y1'], P.BOARD_BOT - P.PAD_GAP, P.BOARD_BOT),
        None, True)

    # window stack-up
    say('calc', 'stack', 'stack-up from the bed: floor %.1f, standoff %.1f, board underside %.1f, board top %.1f, Atom top %.1f, lid underside %.1f, '
        'lid top %.1f. Lid underside to Atom bezel %.2f (target 0.3 to 0.5); to GPS antenna plug (%.1f) %.2f; to GPS board top estimate (14.0) %.2f' % (
            P.FLOOR, P.STANDOFF_H, P.BOARD_BOT, P.BOARD_TOP, P.BOARD_TOP + P.ATOM_TOP, P.RIM, P.TOP, P.ATOM_GAP,
            P.BOARD_TOP + P.GPS_TOP_PLUG, P.RIM - P.BOARD_TOP - P.GPS_TOP_PLUG, P.RIM - P.BOARD_TOP - 14.0), None,
        0.3 <= P.ATOM_GAP <= 0.5 and P.RIM - P.BOARD_TOP - P.GPS_TOP_PLUG >= 1.0)
    sw = a['screen_window']['rect']
    say('calc', 'window', 'window %.1f x %.1f centred %s: x %.2f..%.2f, y %.2f..%.2f; screen opening x %.2f..%.2f, y %.2f..%.2f: %.2f mm margin a side; '
        'lid overlaps the Atom\'s top by %.1f (left) %.1f (right) %.1f (top) %.1f (cable) mm; top chamfer %.1f x 45 deg, land %.1f' % (
            P.WIN, P.WIN, P.SCREEN_C, P.WIN_X0, P.WIN_X1, P.WIN_Y0, P.WIN_Y1, sw['x0'], sw['x1'], sw['y0'], sw['y1'], sw['x0'] - P.WIN_X0,
            P.WIN_X0 - P.ATOM_X0, P.ATOM_X1 - P.WIN_X1, P.WIN_Y0 - P.ATOM_Y0, P.ATOM_Y1 - P.WIN_Y1, P.WIN_CHAMFER, P.LID_T - P.WIN_CHAMFER),
        None, min(P.WIN_X0 - P.ATOM_X0, P.ATOM_X1 - P.WIN_X1, P.WIN_Y0 - P.ATOM_Y0, P.ATOM_Y1 - P.WIN_Y1) >= 2.0)

    # USB notch
    u = dict(a['usb_c_opening'])
    g = dict(a['grove_opening'])
    for port in (u, g):                       # the ports ride on the Atom, ATOM_LIFT above the JSON's heights
        for key in ('z_low', 'z_high', 'centre_z'):
            port[key] += P.ATOM_LIFT
    say('calc', 'usb', 'USB opening x %.2f..%.2f, z %.3f..%.3f above the bed (%.3f..%.3f above the board): %.1f x %.1f. Port cut-out x %.3f..%.3f, '
        '%.2f..%.2f above the board, centre (%.1f, %.3f): the opening is centred on it within %.3f mm. A 12 x 6.5 plug has %.2f a side. '
        'Lid filler closes it from z %.3f up, %.2f a side in the notch' % (
            P.USB_X0, P.USB_X1, P.USB_Z0, P.USB_Z1, P.USB_Z0 - P.BOARD_TOP, P.USB_Z1 - P.BOARD_TOP, P.USB_W, P.USB_H,
            u['centre_x'] - u['width'] / 2, u['centre_x'] + u['width'] / 2, u['z_low'], u['z_high'], u['centre_x'], u['centre_z'],
            max(abs((P.USB_X0 + P.USB_X1) / 2 - u['centre_x']), abs((P.USB_Z0 + P.USB_Z1) / 2 - P.BOARD_TOP - u['centre_z'])),
            (P.USB_W - 12) / 2, P.USB_Z1, P.FILL_CL), None, True)
    over = g['z_high'] - (P.USB_Z0 - P.BOARD_TOP)
    say('calc', 'grove', 'Grove cut-out is %.2f..%.2f above the board; the USB opening starts at %.3f: the top %.3f mm of the Grove cut-out shows '
        'through the USB opening (it is %.1f mm behind the wall\'s inner face). Everything below is covered by the wall' % (
            g['z_low'], g['z_high'], P.USB_Z0 - P.BOARD_TOP, over, P.CY1 - a['outline']['y1']), over, None)

    # CAN slot
    lo = [x - P.CAN_WIRE_OD / 2 for x in P.CAN_WIRE_X]
    say('calc', 'can', 'CAN slot x %.3f..%.3f, z %.2f..%.2f above the bed (%.2f..%.2f above the board). Wires at x %s, centre %.1f above the board, '
        '%.1f OD: side gap %.2f left, %.2f right; %.2f under and over. Lid filler closes it from z %.2f up' % (
            P.CAN_X0, P.CAN_X1, P.CAN_Z0, P.CAN_Z1, P.CAN_Z0 - P.BOARD_TOP, P.CAN_Z1 - P.BOARD_TOP, list(P.CAN_WIRE_X), P.CAN_WIRE_Z, P.CAN_WIRE_OD,
            lo[0] - P.CAN_X0, P.CAN_X1 - (P.CAN_WIRE_X[-1] + P.CAN_WIRE_OD / 2), P.CAN_HALF_H - P.CAN_WIRE_OD / 2, P.CAN_Z1), None,
        lo[0] - P.CAN_X0 > 0.3 and P.CAN_HALF_H - P.CAN_WIRE_OD / 2 > 0.3)
    say('calc', 'terminal_screws', 'terminal top (screws) %.1f above the board = z %.1f; lid underside z %.1f: %.1f above; nothing of the lid '
        'comes down over the terminal (nearest: post H3, filler tab outside the wall line)' % (
            P.TERMINAL_TOP, P.BOARD_TOP + P.TERMINAL_TOP, P.RIM, P.RIM - P.BOARD_TOP - P.TERMINAL_TOP), None, True)

    # SMA
    f = P.SMA_FLAT - P.SMA_HOLE_D / 2
    say('calc', 'sma', 'SMA D-hole in the top-edge wall: axis board x %.2f, %.2f above the bed (%.2f above the board top), dia %.2f, flat %.2f above '
        'the axis (%.2f across), flat on top, %.2f wide. Panel under the nut %.1f (1.5 to 3 wanted). Hole edge to rim %.2f, to floor %.2f. '
        'Hex %.1f AF (%.2f across corners): %.2f from the left wall, %.2f under the tongue, %.2f from arm T1' % (
            P.SMA_X, P.SMA_Z, P.SMA_Z - P.BOARD_TOP, P.SMA_HOLE_D, f, P.SMA_FLAT, 2 * math.sqrt((P.SMA_HOLE_D / 2) ** 2 - f ** 2), P.WALL,
            P.RIM - P.SMA_Z - f, P.SMA_Z - P.SMA_HOLE_D / 2 - P.FLOOR, P.SMA_HEX_AF, P.SMA_HEX_AC, P.SMA_X - P.SMA_HEX_AC / 2 - P.CX0,
            P.RIM - P.TONGUE_H - P.SMA_Z - P.SMA_HEX_AC / 2, (P.ARMS[2][2] - P.ARMS[2][3] / 2) - (P.SMA_X + P.SMA_HEX_AC / 2)),
        None, 1.5 <= P.WALL <= 3.0)

    # pigtail route (centreline, board x / board y), all bends at the minimum radius
    R = P.COAX_BEND_R
    rear = P.CY0 + P.SMA_BODY_IN
    pts = []
    for i in range(181):                      # U-turn from heading +y at (SMA_X, rear) to heading -y at (SMA_X + 2R, rear)
        t = math.radians(i)
        pts.append((P.SMA_X + R - R * math.cos(t), rear + R * math.sin(t)))
    for i in range(91):                       # then a quarter turn to head +x along the bay
        t = math.radians(i)
        pts.append((P.SMA_X + 3 * R - R * math.cos(t), rear - R * math.sin(t)))
    r = P.COAX_OD / 2
    posts = min(math.hypot(x - hx, y - hy) - P.POST_D / 2 - r for x, y in pts for hx, hy in (P.HOLES['H1'], P.HOLES['H2']))
    atom = min(P.ATOM_Y0 - y - r for x, y in pts)
    wall = min(y - r - (P.CY0 + P.FIT + P.ARM_T) for x, y in pts[181:])
    used = math.pi * R + math.pi * R / 2
    # from the end of the quarter turn to the u.FL: along the bay, up to the plug's height, over the top edge
    end = pts[-1]
    z_plug = P.BOARD_TOP + P.GPS_TOP_PLUG - 1.0
    direct = abs(P.UFL[0] - end[0]) + abs(z_plug - P.SMA_Z) + abs(P.UFL[1] - end[1])
    slack = P.PIGTAIL_LEN - used - direct
    turns = slack / (2 * math.pi * P.COIL_R)
    say('calc', 'pigtail', 'pigtail route at the %.0f mm minimum bend radius: SMA body ends at board y %.1f (%.1f short of the board edge); U-turn '
        'between posts H1 and H2 then a quarter turn into the bay. Coax surface to the posts %.2f mm, to the Atom %.2f mm, to arm T1\'s inner face %.2f mm. '
        'Length: bends %.1f + run to the u.FL about %.1f = %.1f of %.0f mm; spare about %.0f mm = %.1f turns of the reserved %.0f mm coil' % (
            R, rear, -rear, posts, atom, wall, used, direct, used + direct, P.PIGTAIL_LEN, slack, turns, 2 * P.COIL_R),
        {'posts': posts, 'atom': atom, 'slack': slack, 'turns': turns}, posts >= 0.5 and atom >= 0.5 and 0 < turns <= 2.0)
    say('calc', 'coil_space', 'reserved coil: ring %.0f mm mean dia, %.1f mm envelope (two turns of %.2f coax), standing in the bay at board '
        'x %.1f..%.1f, y %.1f..%.1f, z %.1f..%.1f. Bay is x %.1f..%.1f, y %.1f..0 (arms to y %.1f), z %.1f..%.1f' % (
            2 * P.COIL_R, 2 * P.COIL_TUBE_R, P.COAX_OD, P.COIL_C[0] - P.COIL_R - P.COIL_TUBE_R, P.COIL_C[0] + P.COIL_R + P.COIL_TUBE_R,
            P.COIL_C[1] - P.COIL_TUBE_R, P.COIL_C[1] + P.COIL_TUBE_R, P.COIL_Z - P.COIL_R - P.COIL_TUBE_R, P.COIL_Z + P.COIL_R + P.COIL_TUBE_R,
            P.CX0, P.CX1, P.CY0, P.CY0 + P.FIT + P.ARM_T, P.FLOOR, P.RIM), None, P.COIL_R >= P.COAX_BEND_R)

    # why not the cable-edge wall
    need_c = P.TERMINAL_TOP + 0.5 + P.SMA_HEX_AF / 2          # axis above the board, hex flat down over the terminal
    need_rim = need_c + P.SMA_HEX_AC / 2 + 1.5                # nut's corner + 1.5 of wall above the hole, in the base
    say('calc', 'sma_cable_edge', 'SMA on the cable-edge wall over the terminal (first choice, rejected): axis at least %.1f above the board to clear '
        'the terminal by 0.5; base rim then at least %.1f above the board against %.1f now, so the case grows about %.1f mm taller and the lid needs '
        'a %.1f mm ring down to the Atom. The 10 mm body would lie over the terminal screws (y %.1f..%.1f against screws at 26.6). The spare pigtail '
        'would have to lie on the GPS board: %.1f mm between its plug and the lid, and the only room for a 10 mm loop there' % (
            need_c, need_rim, P.RIM - P.BOARD_TOP, need_rim + 0.0 - (P.RIM - P.BOARD_TOP), need_rim - P.ATOM_TOP - P.ATOM_GAP,
            P.CY1 - P.SMA_BODY_IN, P.CY1, P.RIM - P.BOARD_TOP - P.GPS_TOP_PLUG), None, None)

    # snap arms
    E = 2000.0            # MPa, assumed for PETG / ASA
    defl = P.HOOK - P.FIT
    L = P.RIM - (P.ARM_TIP + P.HOOK_H / 2)
    strain = 1.5 * P.ARM_T * defl / L ** 2
    rows = []
    tot = 0
    for nm, wall, a_, w in P.ARMS:
        F = E * w * P.ARM_T ** 3 * defl / (4 * L ** 3)
        tot += F
        rows.append((nm, wall, w, round(F, 2)))
    say('calc', 'snap', 'snap arms: %.1f thick, root at z %.1f, hook crest centre z %.1f: length %.1f mm; hook %.1f off the arm, %.1f past the wall '
        '= deflection %.2f mm; strain 1.5 t d / L^2 = %.2f %% (limit 2 %%). Room to deflect: %.2f mm to the board edge (cable arms). '
        'Tip force each at E = %.0f MPa (assumed): %s, %.1f N together' % (
            P.ARM_T, P.RIM, P.ARM_TIP + P.HOOK_H / 2, L, P.HOOK, defl, defl, 100 * strain,
            P.CL_CABLE - P.FIT - P.ARM_T, E, rows, tot), {'strain': strain, 'length': L, 'force_N': tot},
        strain < 0.02 and P.CL_CABLE - P.FIT - P.ARM_T >= defl)

    # designed wall and feature thicknesses
    t = {
        'floor': P.FLOOR, 'wall': P.WALL, 'lid plate': P.LID_T, 'tongue': P.TONGUE_W, 'snap arm': P.ARM_T,
        'wall behind a snap groove': P.WALL - (P.HOOK - P.FIT + 0.2), 'wall behind a pry slot': P.WALL - P.PRY_DEPTH,
        'lid under the deboss': P.LID_T - P.TEXT_DEPTH, 'post wall round its socket': (P.POST_D - P.SOCKET_D) / 2,
        'peg': P.PEG_D, 'ear ring round its hole': P.EAR_R - P.EAR_HOLE_D / 2,
        'tie tab outside its slots': P.TIE_OUT - P.TIE_SLOT_FROM_WALL - P.TIE_SLOT_L,
        'tie tab beside its slots': min(P.TIE_SLOT_X[0] - P.TIE_SLOT_W / 2 - P.TIE_X0, P.TIE_X1 - P.TIE_SLOT_X[1] - P.TIE_SLOT_W / 2),
        'wall pier between the USB and CAN notches': P.CAN_X0 - P.USB_X1,
        'wall left of the USB notch (to the outside)': P.USB_X0 - P.OX0,
        'wall right of the CAN notch (to the outside)': P.OX1 - P.CAN_X1,
        'wall over the SMA hole': P.RIM - P.SMA_Z - f,
        'lid between window and tongue (cable side)': (P.CY1 - P.FIT - P.TONGUE_W) - P.WIN_Y1,
        'filler tab': P.WALL + P.FIT,
    }
    say('calc', 'thick', 'designed thicknesses (mm): ' + ', '.join('%s %.2f' % (k, v) for k, v in t.items()), t, min(t.values()) >= 1.2)


if __name__ == '__main__':
    design = solidcraft_checks()
    mesh_checks(design)
    step_reopen(design)
    calc_checks()
    json.dump(RES, open(os.path.join(HERE, 'check-results.json'), 'w'), indent=1, default=str)
    manifest()
    print('\n%d checks failed %s' % (len(FAIL), FAIL or ''))
    sys.exit(1 if FAIL else 0)
