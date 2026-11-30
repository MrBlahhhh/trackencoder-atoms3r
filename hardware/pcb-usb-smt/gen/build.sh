#!/bin/bash
# Full rebuild, from the tables in gen/design.py to a routed, checked board.
#   bash gen/build.sh          everything
#   bash gen/build.sh finish   checks and fab outputs on the routed board as it stands
# Freerouting 1.9 is deterministic and shuffling the net order does not change its
# result on this board, so the retry varies its pass limit; the first board with
# 0 DRC violations, 0 unconnected items and clean parity is kept.
set -eo pipefail
cd "$(dirname "$0")/.."
export PATH=$HOME/.local/bin:$PATH
JAVA=${JAVA:-$HOME/Applications/java17-desktop/java-17-openjdk-amd64/bin/java}
[ -x "$JAVA" ] || JAVA=/usr/bin/java
ROUTER=${ROUTER:-$HOME/Applications/freerouting-1.9.0.jar}
N=trackencoder-smt
mkdir -p build fab docs
quiet(){ grep -v "Debug\|swig" || true; }
counts(){ python3 -c "
import json;d=json.load(open('$1'))
print(len(d['violations']),len(d['unconnected_items']),len(d.get('schematic_parity',[])))"; }

if [ "$1" != finish ]; then
  python3 gen/generate.py
  kicad-cli sch export netlist --format kicadxml -o build/netlist.xml $N.kicad_sch >/dev/null
  kicad-python gen/board.py 2>&1 | quiet
  cp $N.kicad_pcb build/placed.kicad_pcb
  clean=
  for passes in ${PASSES:-60 30 100}; do
    cp build/placed.kicad_pcb $N.kicad_pcb
    kicad-python gen/route.py export 2>&1 | quiet >/dev/null
    rm -f build/board.ses
    timeout 900 xvfb-run -a "$JAVA" -Djava.awt.headless=false -Xmx2g -jar "$ROUTER" \
      -de build/board.dsn -do build/board.ses -mp $passes -mt 0 -oit 1 -dct 1 -da > build/router-$passes.log 2>&1 || true
    rm -f freerouting.json
    [ -s build/board.ses ] || { echo "$passes passes: router wrote no session"; continue; }
    kicad-python gen/route.py import 2>&1 | quiet
    cp $N.kicad_pcb build/routed.kicad_pcb
    kicad-python gen/finish.py 2>&1 | quiet
    kicad-cli pcb drc --format json --severity-all --schematic-parity -o build/drc-$passes.json $N.kicad_pcb >/dev/null || true
    c=$(counts build/drc-$passes.json); echo "$passes router passes: violations unconnected parity = $c"
    if [ "$c" = "0 0 0" ]; then clean=$passes; break; fi
  done
  [ -n "$clean" ] || { echo "no pass limit gave a clean board"; exit 1; }
  echo "kept the board routed with a $clean-pass limit"
fi
kicad-cli sch erc --format json --severity-all -o build/erc.json $N.kicad_sch >/dev/null
kicad-cli sch export netlist --format kicadxml -o build/netlist.xml $N.kicad_sch >/dev/null
kicad-cli pcb drc --format json --severity-all --schematic-parity --refill-zones -o build/drc.json $N.kicad_pcb >/dev/null || true
kicad-python gen/checks.py 2>&1 | quiet
cp build/checks.txt docs/checks.txt
kicad-python gen/export.py 2>&1 | quiet
