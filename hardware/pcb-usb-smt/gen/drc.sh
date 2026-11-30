#!/bin/bash
# kicad-cli DRC at every severity, with schematic parity; prints the counts by type.
cd "$(dirname "$0")/.."
out=${1:-build/drc.json}; shift
kicad-cli pcb drc --format json --severity-all --schematic-parity "$@" -o "$out" trackencoder-smt.kicad_pcb >/dev/null || true
python3 - "$out" <<'P'
import json,sys
from collections import Counter
d=json.load(open(sys.argv[1]))
v=d['violations'];u=d['unconnected_items'];p=d.get('schematic_parity',[])
print(f'DRC: {len(v)} violations, {len(u)} unconnected, {len(p)} parity')
for (s,t),n in Counter((x['severity'],x['type']) for x in v+p).most_common(): print(f'  {n:4d} {s:8s} {t}')
P
