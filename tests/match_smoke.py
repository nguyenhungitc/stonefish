#!/usr/bin/env python3
"""Smoke test of tools/match.py: the engine against random moves, refereed, on a few deals in colour-swapped pairs.
No void game, no illegal move, no loss on time, and the engine loses only by a king taken face down, which nobody can see. An engine that crashes loses its
games; one that is killed from outside or does not start has no result; --resume continues only the same match.

  python3 tests/match_smoke.py [--engine build/stonefish] [--games 24]
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--engine", default=str(ROOT / "build/stonefish"))
ap.add_argument("--games", type=int, default=24)
args = ap.parse_args()
engine = Path(args.engine).resolve()

with tempfile.TemporaryDirectory(prefix="stonefish-match-") as out:
    for limit in (["--nodes", "1000"], ["--tc", "2+0.02"]):
        run = Path(out) / limit[0].strip("-")
        subprocess.run([sys.executable, str(ROOT / "tools/match.py"), "--engine", f"stonefish={engine}", "--engine", "random=random",
                        "--games", str(args.games), "--hash", "4", "--concurrency", "4", "--out", str(run), *limit],
                       check=True, stdout=subprocess.DEVNULL, timeout=300)
        s = json.loads((run / "summary.json").read_text())
        void = (run / "void.jsonl").read_text().splitlines()
        bad = [r for r in s["reasons"] if r.startswith(("illegal", "engine failure", "TIME_FORFEIT", "MAX_PLIES"))]
        print(f"match_smoke: {' '.join(limit)}: {s['games']} games +{s['w']}={s['d']}-{s['l']} {s['reasons']}, void {len(void)}")
        unlucky = 0  # lost by the capture of a face-down king
        for g in map(json.loads, (run / "games.jsonl").read_text().splitlines()):
            if g["result"] == (0 if g["red"] == "stonefish" else 1):
                unlucky += g["moves"][-1]["c"] in ("K", "k")
        if void or bad or s["games"] != args.games or unlucky != s["l"] or s["score"] < 0.7:
            sys.exit("match_smoke: FAILED")


def match(out, new, *more):
    r = subprocess.run([sys.executable, str(ROOT / "tools/match.py"), "--engine", f"new={new}", "--engine", "random=random", "--games", "6",
                        "--nodes", "100", "--concurrency", "3", "--out", str(out), *more], capture_output=True, text=True, timeout=120)
    f = out / "summary.json"
    return r, json.loads(f.read_text()) if f.is_file() else {}


def check(what, ok, r):
    print(f"match_smoke: {what}: {'ok' if ok else 'FAILED'}")
    if not ok:
        sys.exit(r.stdout + r.stderr)


with tempfile.TemporaryDirectory(prefix="stonefish-match-") as d:
    d = Path(d)
    for name, action in dict(crash="kill -SEGV $$", quits="exit 1", killed="kill -TERM $$").items():
        (d / name).write_text("#!/bin/sh\nwhile read -r line; do case $line in uci) echo uciok;; isready) echo readyok;; "
                              f"go*) {action};; esac; done\n")
        (d / name).chmod(0o755)
    for name in ("crash", "quits"):
        r, s = match(d / f"out-{name}", d / name)
        check(f"{name}: all games lost", r.returncode == 0 and s["l"] == 6 and s["failures"] == {"new": 6, "random": 0} and not s["void"], r)
    for name in ("killed", "missing"):
        r, s = match(d / f"out-{name}", d / name)
        check(f"{name}: no result", r.returncode != 0 and s["void"] == 6 and not s.get("games"), r)
    out = d / "resume"
    r, s = match(out, engine)
    games = (out / "games.jsonl").read_text().splitlines(True)
    (out / "games.jsonl").write_text("".join(games[:4]))
    r, s = match(out, engine, "--resume")
    check("resume: the same match goes on", "resume: 4 games kept" in r.stdout and s["games"] == 6, r)
    r, s = match(out, f"{engine}:Contempt=1", "--resume")
    check("resume: another engine starts again", "other settings (engines)" in r.stdout and s["games"] == 6
          and (out / "games.old1.jsonl").read_text().count("\n") == 6, r)
print("match_smoke: pass")
