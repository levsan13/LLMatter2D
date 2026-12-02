#!/usr/bin/env bash
# Run the Quantum ESPRESSO workflow written by `python experiments/dft/qe.py setup`.
#
#   bash experiments/dft/run.sh              # every job in experiments/dft/runs
#   bash experiments/dft/run.sh C_kagome     # selected jobs
#
# Steps already finished (output file containing "JOB DONE") are skipped, so the script can
# be stopped and started again. Executables and MPI layout come from the environment, e.g.
#   PW="mpirun -np 16 pw.x" PH="mpirun -np 16 ph.x" bash experiments/dft/run.sh
# (with a GPU build of QE, one MPI rank per GPU: PW="mpirun -np 1 pw.x").
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RUNS="$HERE/runs"
PW=${PW:-"mpirun -np 8 pw.x"}
PH=${PH:-"mpirun -np 8 ph.x"}
BANDS=${BANDS:-"bands.x"}
Q2R=${Q2R:-"q2r.x"}
MATDYN=${MATDYN:-"matdyn.x"}
# Python with llmatter2d installed: the repository's .venv if there is one (a conda python
# earlier in PATH would not have it), otherwise python3
if [ -z "${PY:-}" ]; then
    if [ -x "$HERE/../../.venv/bin/python" ]; then PY="$HERE/../../.venv/bin/python"; else PY=python3; fi
fi

finished() { [ -f "$1" ] && grep -q "JOB DONE" "$1"; }

# step EXE INPUT [stdin]: run EXE on INPUT unless its output is complete
step() {
    local exe="$1" inp="$2" out="${2%.in}.out"
    [ -f "$inp" ] || return 0
    if finished "$out"; then
        echo "    done  $inp"
        return 0
    fi
    echo "    run   $inp  ($(date +%H:%M))"
    if [ "${3:-}" = "stdin" ]; then
        $exe < "$inp" > "$out"
    else
        $exe -in "$inp" > "$out"
    fi
    finished "$out" || { echo "    FAILED $inp (see $out)"; return 1; }
}

run_job() {
    local dir="$1"
    echo "== $(basename "$dir")"
    cd "$dir"
    if [ -f relax.in ]; then                       # elemental reference
        step "$PW" relax.in || return 1
        return 0
    fi
    step "$PW" relax_planar.in || return 1         # 2D structure
    step "$PW" relax_buckled.in || return 1
    [ -f scf.in ] || "$PY" "$HERE/qe.py" post "$dir" || return 1
    # pw.x with calculation='bands' overwrites the SCF data in ./tmp that ph.x reads, so the
    # phonons run before the bands. A job whose bands ran before its phonons (the order of
    # earlier versions of this script) has invalid phonons: redo SCF, phonons and bands.
    if finished bands.out && { ! finished ph.out || [ bands.out -ot ph.out ]; }; then
        echo "    bands ran before the phonons: redoing scf, phonons and bands"
        for f in scf bands bands_pp ph q2r matdyn; do
            [ -f "$f.out" ] && mv "$f.out" "$f.out.stale"
        done
    fi
    step "$PW" scf.in || return 1
    # a phonon run cut short (node failure, time limit) resumes from the q points it finished
    if [ -f ph.out ] && ! finished ph.out && ! grep -q recover ph.in; then
        sed -i 's/^&INPUTPH$/&\n  recover = .true./' ph.in
    fi
    step "$PH" ph.in || return 1
    step "$Q2R" q2r.in stdin || return 1
    step "$MATDYN" matdyn.in stdin || return 1
    step "$PW" bands.in || return 1
    step "$BANDS" bands_pp.in || return 1
    step "$PW" scf_soc.in || return 1
    step "$PW" bands_soc.in || return 1
    step "$BANDS" bands_soc_pp.in || return 1
}

if [ "$#" -gt 0 ]; then
    jobs=()
    for j in "$@"; do jobs+=("$RUNS/$j"); done
else
    jobs=("$RUNS"/*/)
fi
status=0
for dir in "${jobs[@]}"; do
    ( run_job "${dir%/}" ) || { echo "   job $(basename "$dir") stopped"; status=1; }
done
"$PY" "$HERE/qe.py" analyze || true
exit $status
