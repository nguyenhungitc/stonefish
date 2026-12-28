#!/usr/bin/env python3
"""Training records from refereed games.

  python3 tools/games2rec.py RUN [RUN ...] --out FILE.bin [--side NAME ...]

Replays the games of runs/RUN/games.jsonl (played with match.py --scores) through the referee and appends one
TrainRecord (train/recfile.py) for every position searched by the chosen engines (default: every engine with recorded
scores): the position as the referee says that engine saw it, its recorded score and the result of the game from its
side. The depth bits of the flags are 0 (training does not use them).
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "train")]
from stonefish.referee import StonefishGame, StonefishRules, Verdict, Viewer, deal  # noqa: E402
import recfile  # noqa: E402


def square(name):
    return int(name[1]) * 9 + "abcdefghi".index(name[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--side", action="append", help="engine name(s) whose positions are written (default: all with scores)")
    args = ap.parse_args()
    rules = StonefishRules()
    ngames = nrec = skipped = 0
    tally = {}
    if os.path.exists(args.out) and os.path.getsize(args.out):
        recfile.count(args.out)  # refuses to append to a file of another format
    with open(args.out, "ab") as out:
        if out.tell() == 0:
            out.write(recfile.HEADER)
        for run in args.runs:
            for line in open(ROOT / "runs" / run / "games.jsonl"):
                g = json.loads(line)
                if g["reason"].startswith(("engine failure", "illegal move", "TIME", "MAX_PLIES")):
                    skipped += 1
                    continue
                dark = deal(int(g["seed"]))  # the pieces still face down
                recs = []
                with StonefishGame(rules) as game:
                    for ply, m in enumerate(g["moves"]):
                        a, b = square(m["m"][:2]), square(m["m"][2:])
                        reveal, taken = dark.pop(a, None), dark.pop(b, None)
                        if (reveal, taken) != (m["r"], m["c"]):
                            raise RuntimeError(f"{run} pair {g['pair']} ply {ply}: the pieces differ from the record")
                        state = game.state()
                        name, res = (g["red"], g["result"]) if state.red_to_move else (g["black"], 1 - g["result"])
                        if m.get("s") is not None and (not args.side or name in args.side):
                            fen = game.fen(Viewer.RED if state.red_to_move else Viewer.BLACK)
                            r = bytearray(recfile.from_fen(fen, int(m["s"]), round(2 * res - 1), 0, ply, a | b << 7))
                            r[recfile.FLAGS] = state.check | (r[b] != 0) << 1 | (reveal is not None) << 2
                            recs.append(bytes(r))
                            tally.setdefault(name, [0, 0.0])[0] += 1
                        if game.play(m["m"] + (reveal or "") + (taken or "")) is not Verdict.ACCEPTED:
                            raise RuntimeError(f"{run} pair {g['pair']} ply {ply}: the referee refuses {m['m']}")
                out.write(b"".join(recs))
                nrec += len(recs)
                ngames += 1
                for name, points in ((g["red"], g["result"]), (g["black"], 1 - g["result"])):
                    if name in tally:
                        tally[name][1] += points
    print(f"{ngames} games ({skipped} skipped: failures, forfeits), {nrec} records -> {args.out}")
    for name, (n, points) in sorted(tally.items()):
        print(f"  {name}: {n} records, {points:.1f} game points")


if __name__ == "__main__":
    main()
