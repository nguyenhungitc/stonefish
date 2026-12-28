#!/usr/bin/env python3
"""Reads the training records of the engine's self-play back and replays them with the referee. Standard library only.

  python3 tests/record_test.py [BUILD/stonefish] [--games 60] [--seed 1] [--evalfile NET]

Every record becomes a FEN that the referee and the engine read; in that position the recorded move is legal, the flags
(check, capture, reveal) are right and the counters are those of the referee. Playing the move gives the board, the
counters, the reveal squares of the kings and the side to move of the next record; a face-down piece taken
leaves the pool of the side that took it, and stays in that of the other side. The
results of a game agree with each other and with a king taken at the end, face up or face down. tools/games2rec.py writes the same format.
Files of another format are refused, by the readers and by the engine.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "train")]
import recfile  # noqa: E402
from stonefish.referee import StonefishGame, StonefishRules, Verdict, Viewer, square_name  # noqa: E402


def need(condition, what, *detail):
    if not condition:
        sys.exit(f"record_test: FAIL, {what}: {' '.join(map(str, detail))}")


def engine(binary, *commands):
    r = subprocess.run([binary], input="\n".join(commands) + "\nquit\n", capture_output=True, text=True, timeout=300)
    need(r.returncode == 0, "the engine failed", r.stderr[-500:])
    return r.stdout


def letter(code):
    c = recfile.KINDS[code & 15]
    return c.lower() if code >> 4 else c


def unseen(r):
    """The face-down pieces that left the board without this side seeing them: they are still in its pool."""
    return sum(map(sum, r["pool"])) - sum(p & 15 == 8 for p in r["board"])


def after(rules, r, move, following):
    """The record's position after its move: (board, stm, quiet, own counters), or None when no letters lead to
    `following` (a taken face-down piece is not in the next record, so each possible one is tried)."""
    a, b = move & 127, move >> 7
    board = r["board"]
    reveal = letter(following["board"][b]) if board[a] & 15 == 8 else ""
    pool = [k if c == 0 else k.lower() for c in range(2) for i, k in enumerate(recfile.SLOTS) if r["pool"][c][i]]
    for taken in pool if board[b] & 15 == 8 else [""]:
        with StonefishGame(rules, recfile.to_fen(r)) as game:
            if game.play(square_name(a) + square_name(b) + reveal + taken) is Verdict.ACCEPTED:
                fen = game.fen(Viewer.REFEREE)
                return recfile.unpack(recfile.from_fen(fen, 0, 0, 0, r["ply"] + 1))
    return None


STATE = ("board", "stm", "quiet", "own_quiet", "king_home")


def check_file(rules, binary, path):
    n = recfile.count(path)
    data = Path(path).read_bytes()
    need(data[:recfile.SIZE] == recfile.HEADER and len(data) == (n + 1) * recfile.SIZE, "header", path)
    records = [recfile.unpack(data[i:i + recfile.SIZE]) for i in range(recfile.SIZE, len(data), recfile.SIZE)]
    fens = [recfile.to_fen(r) for r in records]
    for i, (r, fen) in enumerate(zip(records, fens)):
        raw = data[(i + 1) * recfile.SIZE:(i + 2) * recfile.SIZE]
        need(recfile.pack(r) == raw, "pack(unpack)", i)
        need(recfile.from_fen(fen, r["score"], r["result"], r["flags"], r["ply"], r["move"]) == raw, "from_fen(to_fen)", i, fen)
        a, b = r["move"] & 127, r["move"] >> 7
        with StonefishGame(rules, fen) as game:
            state = game.state()
            need(game.fen(Viewer.REFEREE) == fen, "the referee reads another position", fen)
            need(square_name(a) + square_name(b) in game.legal_moves(), "illegal move", fen, r["move"])
        want = state.check | (r["board"][b] != 0) << 1 | (r["board"][a] & 15 == 8) << 2
        need(r["flags"] >> 3 or path.name == "m.bin", "a record without a search depth", fen)
        need(r["flags"] & 7 == want, "flags", fen, r["flags"] & 7, want)
        for c in range(2):
            need(all(h < 0 for h in r["king_home"][c:c + 1]) == bool(r["pool"][c][6]), "king_home and the pool", i, fen)
    out = [line[4:].strip() for line in engine(binary, *(c for f in fens for c in ("position fen " + f, "d"))).splitlines()
           if line.startswith("fen ")]
    need(out == fens, "the engine reads other positions", len(out), len(fens))
    games = steps = kings = hidden = blind = 0
    target_of = lambda r: r["board"][r["move"] >> 7] & 15
    # A king ends the game, face up or face down; the next game may start at a higher ply.
    reached = [None] * (n + 1)  # the position after record i, when record i + 1 may be of the same game
    for i in range(n - 1):
        r, following = records[i], records[i + 1]
        if following["ply"] == r["ply"] + 1 and target_of(r) != 1:
            got = after(rules, r, r["move"], following)
            if target_of(r) != 8 or got and all(got[key] == following[key] for key in STATE):
                reached[i] = got
    for i, r in enumerate(records):
        following = records[i + 1] if i + 1 < n else None
        step = following["ply"] - r["ply"] if following else 0
        target, got = target_of(r), reached[i]
        if step > 0 and target != 1 and (got or target != 8):
            need(following["result"] == (-r["result"] if step % 2 else r["result"]), "the results of a game differ", i)
            if step > 1:  # a search that ended before it had a score is not recorded
                continue
            need(got is not None, "the move cannot be played", fens[i])
            for key in STATE:
                need(got[key] == following[key], f"{key} after the move", fens[i], got[key], following[key])
            steps += 1
            if reached[i + 1] is not None:  # the same side again
                taken = following["board"][following["move"] >> 7] & 15 == 8  # by the enemy: it saw the piece, this side did not
                need(unseen(records[i + 2]) - unseen(r) == taken, "what a side knows of the pieces taken", fens[i], fens[i + 2])
                blind += taken
        elif step > 1 and target == 8 and sum(map(bool, following["board"])) < sum(map(bool, r["board"])):
            continue  # a record left out: a new game would start with more pieces
        else:
            games += 1
            if target == 1:
                kings += 1
                need(r["result"] == 1, "a king is taken and the side does not win", fens[i])
            elif target == 8 and r["result"]:  # a hidden king: the enemy's wins, the own one loses
                hidden += 1
                need(r["pool"][r["stm"] ^ (r["result"] > 0)][6] == 1, "a hidden king is taken that was not hidden", fens[i])
    need(blind > 0, "no face-down piece was taken")
    return n, games, steps, kings, hidden


def refused(function, *args):
    try:
        function(*args)
    except ValueError:
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary", nargs="?", default=str(ROOT / "build/stonefish"))
    ap.add_argument("--games", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--evalfile", default="")
    args = ap.parse_args()
    binary, rules = str(Path(args.binary).resolve()), StonefishRules()
    net = f"evalfile {Path(args.evalfile).resolve()} " if args.evalfile else ""
    with tempfile.TemporaryDirectory(prefix="stonefish-records-") as d:
        d = Path(d)
        play = lambda out, games, seed: engine(binary, f"selfplay {net}games {games} nodes 3000 threads 4 seed {seed} out {out}")
        play(d / "a.bin", args.games, args.seed)
        first = recfile.count(d / "a.bin")
        play(d / "a.bin", 4, args.seed + 1)  # appended, with one header
        need(recfile.count(d / "a.bin") > first, "selfplay does not append")
        n, games, steps, kings, hidden = check_file(rules, binary, d / "a.bin")
        need(games == args.games + 4 and kings + hidden > games // 2 and steps + games > 0.95 * n, "games", games, kings, hidden, steps, n)
        print(f"record_test: selfplay: {n} records of {games} games, {steps} moves replayed, {kings} kings taken and {hidden} hidden ones")

        subprocess.run([sys.executable, str(ROOT / "tools/match.py"), "--engine", f"x={binary}", "--engine", f"y={binary}", "--games",
                        "8", "--nodes", "300", "--hash", "1", "--concurrency", "4", "--scores", "--out", str(d / "run")],
                       check=True, stdout=subprocess.DEVNULL, timeout=300)
        subprocess.run([sys.executable, str(ROOT / "tools/games2rec.py"), str(d / "run"), "--out", str(d / "m.bin")],
                       check=True, stdout=subprocess.DEVNULL, timeout=300)
        n, games, steps, kings, hidden = check_file(rules, binary, d / "m.bin")
        plies = sum(m["s"] is not None for line in open(d / "run/games.jsonl") for m in json.loads(line)["moves"])
        need(games == 8 and n == plies, "games2rec", games, n, plies)
        print(f"record_test: games2rec.py: {n} records of {games} games, {steps} moves replayed")

        good = (d / "a.bin").read_bytes()
        bad = {"headerless": bytes(112 * 100), "another variant": good[:12] + b"\1" + good[13:], "another version": good[:8] + b"\3" + good[9:],
               "cut": good[:-5], "header only in part": good[:50]}
        for name, content in bad.items():
            (d / "bad.bin").write_bytes(content)
            need(refused(recfile.count, d / "bad.bin"), "accepted a file", name)
            if name != "cut":  # the engine looks at the header only
                need("not a file of these training records" in play(d / "bad.bin", 1, 1), "the engine appends to a file", name)
                need((d / "bad.bin").read_bytes() == content, "the engine changed a file", name)
        print(f"record_test: {len(bad)} files of other formats refused")

        (d / "bad.bin").write_bytes(good[:-5])  # a run that was killed: the partial record goes, the others stay
        play(d / "bad.bin", 1, 1)
        kept = len(good) // recfile.SIZE - 2  # without the header and the cut record
        need(recfile.count(d / "bad.bin") > kept and (d / "bad.bin").read_bytes().startswith(good[:-recfile.SIZE]),
             "selfplay does not append to a file that was cut")
    print("record_test: pass")


if __name__ == "__main__":
    main()
