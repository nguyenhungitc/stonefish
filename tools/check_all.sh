#!/usr/bin/env bash
# The check of a clean clone: fetch the network (scripts/net.sh) if one is published, build the engine and the referee, test the
# engine's rules against the referee, and check perft, the bench signatures, invalid input, reproducible search,
# random games, the network evaluator, the threat features and their incremental update, which network the engine
# loads (EvalFile, the embedded one), pondering, the referee's library, the referee of chaotic jieqi and the engine
# against docs/rules_reference.py, refereed matches, the local board and the trainer.
# Run it from anywhere; it works on the repository it is in.
#
#   bash tools/check_all.sh
#
# It needs CMake 3.20 or later, a C++20 compiler and Python 3.11 or later, and git to fetch the network of
# refs/assets/net (an existing nets/stonefish.nnue is kept when the ref cannot be fetched).
# Settings (environment variables):
#   JOBS=4            parallel build jobs
#   NICE=19           niceness of every build and test; NICE= runs them without nice
#   BUILD=build/check build directory, relative to the repository or absolute
#   CMAKE_OPTIONS=... more options of the build, e.g. CMAKE_OPTIONS=-DSTONEFISH_PEXT=ON to check the PEXT build
#                     (the same signature: use a BUILD directory of its own)
#   DIFFTEST_GAMES=1000 DIFFTEST_SEED=1   the differential test of the engine against the referee
#   THREAT_GAMES=500  random games of the threat features' test (build/stonefish_threattest)
#   UNIVERSAL=1       also build the universal binary (BUILD/universal-bin, -DSTONEFISH_UNIVERSAL=ON) and check every
#                     build of it this CPU runs (tests/universal_smoke.py); off by default (it builds the engine
#                     once per instruction set)
#   PYTHON=...        the Python of the trainer's smoke test (default: .venv/bin/python when it exists, as the
#                     training scripts; else python3); the other steps use python3 (standard library only)
# The bench signature is made with the test network of tests/testnet.py (a fixed file made
# from a seeded generator), so it does not depend on the published network; the bench with nets/stonefish.nnue
# is run as well and its node count printed.
# The exit status is 0 only if every step passes.
set -u
cd "$(dirname "$0")/.." || exit 2
ROOT=$(pwd)
JOBS=${JOBS:-4}
NICE=${NICE-19}
BUILD=${BUILD:-build/check}
case "$BUILD" in /*) ;; *) BUILD="$ROOT/$BUILD" ;; esac
DIFFTEST_GAMES=${DIFFTEST_GAMES:-1000}
DIFFTEST_SEED=${DIFFTEST_SEED:-1}
NET="$ROOT/nets/stonefish.nnue"
TESTNET="$BUILD/testnet.hnn"
TESTNET_THREATS="$BUILD/testnet-threats.hnn"
BENCH_NODES=166769  # bench at its default depth with the test network (tests/testnet.py), on any CPU
BENCH_NODES_THREATS=179511  # the same with the test network with palace inputs and threat features (tests/testnet.py --threats)
LOG="$BUILD/logs"
if [ -z "${PYTHON:-}" ]; then
    if [ -x "$ROOT/.venv/bin/python" ]; then PYTHON="$ROOT/.venv/bin/python"; else PYTHON=python3; fi
fi
mkdir -p "$LOG"

run() { if [ -n "$NICE" ]; then nice -n "$NICE" "$@"; else "$@"; fi; }
names=() results=()
step() {  # step NAME COMMAND...: run, keep the output in $LOG/NAME.log, record pass or fail
    local name=$1; shift
    local t0=$SECONDS
    printf '%-26s ' "$name"
    if "$@" > "$LOG/$name.log" 2>&1; then
        results+=("PASS"); echo "pass ($((SECONDS - t0)) s)"
    else
        results+=("FAIL"); echo "FAIL ($((SECONDS - t0)) s), see $LOG/$name.log"; tail -n 15 "$LOG/$name.log" | sed 's/^/    /'
    fi
    names+=("$name")
}

build() {  # the engine, the differential test and the referee's shared library (BUILD/lib)
    run cmake -S . -B "$BUILD" -DCMAKE_BUILD_TYPE=Release ${CMAKE_OPTIONS:-} &&
    run cmake --build "$BUILD" -j "$JOBS" --target stonefish stonefish_difftest stonefish_threattest stonefish_rules stonefish_netpack
}
difftest() { run "$BUILD/stonefish_difftest" "$DIFFTEST_GAMES" "$DIFFTEST_SEED"; }
perft() {
    local out
    out=$(printf 'position startpos\nperft 1\nperft 2\nperft 3\nquit\n' | run "$BUILD/stonefish") || return 1
    echo "$out"
    echo "$out" | grep -q '^perft 1 50 ' && echo "$out" | grep -q '^perft 2 2488 ' && echo "$out" | grep -q '^perft 3 119536 '
}
network() {  # no network yet: the test network takes its place where one is needed
    run sh scripts/net.sh || return 1
    if [ -f "$NET" ]; then echo "net sha256 $(sha256sum "$NET" | cut -d' ' -f1)"; else echo "no published network"; fi
}
net() { if [ -f "$NET" ]; then echo "$NET"; else echo "$TESTNET"; fi; }
bench() {  # the signatures with the test networks (without and with threat features), then the published network
    local out
    python3 tests/testnet.py "$TESTNET" || return 1
    out=$(printf 'setoption name EvalFile value %s\nbench\nquit\n' "$TESTNET" | run "$BUILD/stonefish") || return 1
    echo "$out"
    echo "$out" | grep -qx "Nodes searched: $BENCH_NODES" || { echo "the signature is not $BENCH_NODES"; return 1; }
    python3 tests/testnet.py "$TESTNET_THREATS" --threats || return 1
    out=$(printf 'setoption name EvalFile value %s\nbench\nquit\n' "$TESTNET_THREATS" | run "$BUILD/stonefish") || return 1
    echo "with threat features: $(echo "$out" | grep -E 'Nodes searched')"
    echo "$out" | grep -qx "Nodes searched: $BENCH_NODES_THREATS" ||
        { echo "the signature with threat features is not $BENCH_NODES_THREATS"; return 1; }
    [ -f "$NET" ] || return 0
    out=$(printf 'setoption name EvalFile value %s\nbench\nquit\n' "$NET" | run "$BUILD/stonefish") || return 1
    echo "with nets/stonefish.nnue: $(echo "$out" | grep -E 'EvalFile|Nodes searched' | tr '\n' ' ')"
    echo "$out" | grep -q "EvalFile loaded" && echo "$out" | grep -q "Nodes searched"
}
hnn_smoke() { run python3 tests/hnn_smoke.py "$BUILD/stonefish"; }  # the network evaluator (src/hnn/)
# threat features: the generators, the active sets, the index tables and the incremental update (random games)
threat_test() {
    python3 tests/testnet.py "$TESTNET_THREATS" --threats > /dev/null || return 1
    run "$BUILD/stonefish_threattest" "$TESTNET_THREATS" "${THREAT_GAMES:-500}" 1
}
# refused positions, moves and option values; fuzzing; the engine survives them
invalid_input() { run python3 tests/invalid_input.py "$BUILD/stonefish"; }
# random games with reveals and captures of face-down pieces, searched along the way
random_games() { run python3 tests/random_games.py "$BUILD/stonefish" --games 4; }
# the same searches give the same results after ucinewgame and in a new engine
reprosearch() { run python3 tests/reprosearch.py "$BUILD/stonefish" --evalfile "$(net)"; }
# EvalFile first, then the embedded network (nets/stonefish.nnue, embedded by the build), else an error
evalfile_smoke() {
    if [ -f "$NET" ]; then run python3 tests/evalfile_smoke.py "$BUILD/stonefish" --net "$NET"
    else run python3 tests/evalfile_smoke.py "$BUILD/stonefish"; fi
}
universal() {
    run cmake -S . -B "$BUILD/universal-bin" -DCMAKE_BUILD_TYPE=Release -DSTONEFISH_UNIVERSAL=ON &&
    run cmake --build "$BUILD/universal-bin" -j "$JOBS" --target stonefish &&
    run python3 tests/universal_smoke.py "$BUILD/universal-bin/stonefish" &&
    if [ -f "$NET" ]; then run python3 tests/evalfile_smoke.py "$BUILD/universal-bin/stonefish" --net "$NET"
    else run python3 tests/evalfile_smoke.py "$BUILD/universal-bin/stonefish"; fi
}
ponder_smoke() { run python3 tests/ponder_smoke.py "$BUILD/stonefish" "$(net)"; }
referee_smoke() {  # the referee's Python side loads the library just built
    STONEFISH_NATIVE_LIBRARY="$BUILD/lib/libstonefish_rules.so" run python3 -c '
import sys; sys.path.insert(0, "tools")
from stonefish.referee import StonefishGame, StonefishRules, deal
print("referee library loaded:", len(StonefishGame(StonefishRules()).legal_moves()), "moves at the start,", len(deal(1)), "pieces dealt")'
}
# the referee of chaotic jieqi against docs/rules_reference.py, the cases and the sample games of docs/
stonefish_referee() { run python3 tests/stonefish_referee.py "$BUILD/lib/libstonefish_rules.so" --jobs "$JOBS"; }
# the engine through UCI against the cases and the sample games of docs/, and how its search sees the ends of games
stonefish_uci() { run python3 tests/stonefish_uci.py "$BUILD/stonefish"; }

# refereed games against random moves (tools/match.py)
match_smoke() { STONEFISH_NATIVE_LIBRARY="$BUILD/lib/libstonefish_rules.so" run python3 tests/match_smoke.py --engine "$BUILD/stonefish"; }

play_smoke() {  # the local board (tools/play.py): two games over HTTP, no hidden identity reaches the browser
    STONEFISH_NATIVE_LIBRARY="$BUILD/lib/libstonefish_rules.so" run python3 tests/play_smoke.py 2 "${PLAY_PORT:-8791}" --engine "$BUILD/stonefish"
}
# fishtest plays a pair of games with the referee of this repository, and one that it builds itself
fishtest_smoke() { STONEFISH_NATIVE_LIBRARY="$BUILD/lib/libstonefish_rules.so" run python3 tests/fishtest_smoke.py "$BUILD/stonefish"; }
# the training records read back and replayed with the referee
record_test() { STONEFISH_NATIVE_LIBRARY="$BUILD/lib/libstonefish_rules.so" run python3 tests/record_test.py "$BUILD/stonefish"; }
train_smoke() { run "$PYTHON" tests/train_smoke.py "$BUILD/stonefish" --netpack "$BUILD/stonefish_netpack"; }  # needs PyTorch, else skipped

echo "repository $ROOT"
echo "build      $BUILD (jobs $JOBS, nice ${NICE:-off})"
echo "compiler   $(c++ --version 2>/dev/null | head -n 1); $(cmake --version | head -n 1); $(python3 --version)"
echo
step network             network
step build               build
step "difftest-$DIFFTEST_GAMES" difftest
step perft-1-2-3         perft
step bench               bench
step invalid-input       invalid_input
step reprosearch         reprosearch
step random-games        random_games
step hnn-smoke           hnn_smoke
step threat-test         threat_test
step evalfile-smoke      evalfile_smoke
step ponder-smoke        ponder_smoke
step referee-smoke       referee_smoke
step stonefish-referee    stonefish_referee
step stonefish-uci        stonefish_uci
step match-smoke         match_smoke
step play-smoke          play_smoke
step fishtest-smoke      fishtest_smoke
step record-test         record_test
step train-smoke         train_smoke
if [ "${UNIVERSAL:-0}" = 1 ]; then step universal universal; fi

echo
fail=0
for i in "${!names[@]}"; do
    printf '  %-4s %s\n' "${results[$i]}" "${names[$i]}"
    [ "${results[$i]}" = PASS ] || fail=1
done
grep -h '^games .* failures' "$LOG/difftest-$DIFFTEST_GAMES.log" 2>/dev/null | sed 's/^/  difftest: /'
if [ "$fail" = 0 ]; then echo "all steps passed"; else echo "some steps FAILED"; fi
exit "$fail"
